import json
import pytest
from unittest.mock import patch
from types import SimpleNamespace
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.db.price_evidence_models import PriceComparabilityAssessment, PriceObservation
from app.domain.hitl import HitlCheckpointInterrupt
from app.domain.tools import create_domain_tools
from app.domain.verification import ItemExtraido
from app.services.price_evidence_service import PriceEvidenceService

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

def test_solicitar_decisao_usuario_raises_hitl_interrupt(db_session):
    ws = Workspace(
        id="ws-test-123",
        descricao_necessidade="Teste HITL Tool",
        criterios_json='{"objeto": "test"}'
    )
    db_session.add(ws)
    db_session.commit()

    tools_dict = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-test-123")}
    assert "solicitar_decisao_usuario" in tools_dict
    
    solicitar_tool = tools_dict["solicitar_decisao_usuario"]

    with pytest.raises(HitlCheckpointInterrupt) as exc_info:
        solicitar_tool(
            pergunta="Deseja aceitar o candidato parcial?",
            opcoes=["aprovar", "rejeitar"]
        )

    err = exc_info.value
    assert err.pergunta == "Deseja aceitar o candidato parcial?"
    assert err.opcoes == ["aprovar", "rejeitar"]
    assert err.checkpoint_id.startswith("cp_")

def test_listar_candidatos_scopes_by_workspace(db_session):
    ws1 = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")
    ws2 = Workspace(id="ws-2", descricao_necessidade="WS 2", criterios_json="{}")
    db_session.add_all([ws1, ws2])
    db_session.commit()

    cand1 = WorkspaceCandidate(workspace_id="ws-1", numero_controle_pncp="111", orgao_nome="Org 1")
    cand2 = WorkspaceCandidate(workspace_id="ws-2", numero_controle_pncp="222", orgao_nome="Org 2")
    db_session.add_all([cand1, cand2])
    db_session.commit()

    tools1 = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    cands_ws1 = tools1["listar_candidatos"]()

    assert len(cands_ws1) == 1
    assert cands_ws1[0]["numero_controle_pncp"] == "111"

def test_obter_detalhes_candidato(db_session):
    """Tool delegates enrichment to FileEnrichmentService."""
    arquivos_mock = [
        {"id": 1, "titulo": "Termo_de_Referencia.pdf", "tipo_documento_id": 4, "tipo_documento_nome": "Termo de Referência", "source": "compra"},
        {"id": 2, "titulo": "Ata_de_Sessao_Lances.pdf", "tipo_documento_id": 16, "tipo_documento_nome": "Outros", "source": "compra"}
    ]
    ws = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")
    cand = WorkspaceCandidate(
        workspace_id="ws-1",
        numero_controle_pncp="111",
        orgao_nome="Org 1",
        arquivos_json=json.dumps(arquivos_mock)
    )
    db_session.add_all([ws, cand])
    db_session.commit()

    with patch("app.domain.tools.FileEnrichmentService") as MockEnrichment:
        mock_instance = MockEnrichment.return_value
        mock_instance.enrich_candidate_files.return_value = arquivos_mock
        tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
        details = tools["obter_detalhes_candidato"](candidate_id=cand.id)

        # Verify service was called with the candidate
        mock_instance.enrich_candidate_files.assert_called_once()
        call_args = mock_instance.enrich_candidate_files.call_args[0][0]
        assert call_args.id == cand.id

    assert "arquivos" in details
    assert len(details["arquivos"]) == 2

    # tipo_documento_nome should be populated based on the enums
    doc_4 = next(a for a in details["arquivos"] if a["id"] == 1)
    doc_16 = next(a for a in details["arquivos"] if a["id"] == 2)

    assert doc_4["tipo_documento_nome"] == "Termo de Referência"
    assert doc_16["tipo_documento_nome"] == "Outros"

    # source field should be present
    assert "source" in doc_4
    assert "source" in doc_16


def test_ler_documento_with_strategy(db_session):
    ws = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")
    cand = WorkspaceCandidate(
        workspace_id="ws-1",
        numero_controle_pncp="111",
        title="Servidor HP",
        arquivos_json=json.dumps([{"id": 1, "nome": "edital.pdf", "tipo": "edital"}])
    )
    db_session.add_all([ws, cand])
    db_session.commit()

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    res = tools["ler_documento"](
        candidate_id=cand.id,
        pergunta="Qual o prazo de garantia?",
        estrategia="auto"
    )

    # The response may be an error (no real PDF to download) or a success
    # We verify the structure is correct
    assert "candidate_id" in res or "erro" in res
    if "candidate_id" in res:
        assert res["candidate_id"] == cand.id
        assert "resposta" in res or "texto" in res


def test_salvar_analise_persists_to_db(db_session):
    ws = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")
    cand = WorkspaceCandidate(workspace_id="ws-1", numero_controle_pncp="111", orgao_nome="Org 1")
    db_session.add_all([ws, cand])
    db_session.commit()

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    res = tools["salvar_analise"](
        candidate_id=cand.id,
        analise_dict={"compatibilidade": "ALTA", "valor_estimado": 150000.0},
        raciocinio_comparacao={"RAM": "MATCH", "Garantia": "PARCIAL"},
        duvidas_pendentes="Prazo de entrega não explicitado no anexo"
    )

    assert res["status"] == "sucesso"

    db_cand = db_session.query(WorkspaceCandidate).filter_by(id=cand.id).first()
    assert db_cand.analise_profunda_status == "analyzed"
    assert "150000.0" in db_cand.analise_profunda_json
    assert "PARCIAL" in db_cand.raciocinio_comparacao
    assert db_cand.duvidas_pendentes == "Prazo de entrega não explicitado no anexo"

def test_gerar_relatorio_art23_statistics(db_session):
    ws = Workspace(id="ws-1", descricao_necessidade="WS 1", criterios_json="{}")

    # Candidate estimates alone are not report evidence.  Seed five explicit,
    # verified item observations and revisioned comparability assessments.
    cands = []
    for i, val in enumerate([1000.0, 1200.0, 1500.0, 1800.0, 2000.0]):
        cands.append(WorkspaceCandidate(
            workspace_id="ws-1",
            numero_controle_pncp=f"pncp_{i}",
            analise_profunda_status="analyzed",
            valor_estimado=999999.0,
        ))
    db_session.add(ws)
    db_session.add_all(cands)
    db_session.commit()

    evidence_service = PriceEvidenceService()
    for i, (candidate, value) in enumerate(zip(cands, [1000.0, 1200.0, 1500.0, 1800.0, 2000.0])):
        observation = evidence_service.create_observation(
            db_session,
            ws.id,
            candidate.id,
            source_identity=f"source-{i}",
            source_reference=f"source-{i}/record",
            item_key="item-1",
            description="Item de teste",
            quantity=1,
            unit="UN",
            unit_price=value,
            total_price=value,
            evidence_quote=f"Item de teste — R$ {value}",
            evidence_page=1,
            verification_state="verified",
        )
        evidence_service.assess_comparability(
            db_session,
            ws.id,
            observation.id,
            referential_revision="rev-1",
            score=90,
            rationale="Evidência conferida",
        )

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    rep = tools["gerar_relatorio_art23"](referential_revision="rev-1")

    assert rep["total_analisados"] == 5
    assert rep["quorum_alcançado"] is True
    assert rep["legacy_candidate_values_excluded"] is True
    assert rep["media"] == 1500.0
    assert rep["mediana"] == 1500.0
    assert rep["p25"] == 1100.0
    assert rep["p75"] == 1900.0


def test_gerar_relatorio_art23_excludes_legacy_candidate_values(db_session):
    ws = Workspace(id="ws-legacy-report", descricao_necessidade="WS 1", criterios_json="{}")
    candidate = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="legacy-1",
        analise_profunda_status="analyzed",
        valor_estimado=12345.0,
        analise_profunda_json=json.dumps({
            "valores_encontrados": True,
            "valor_global_estimado": 12345.0,
        }),
    )
    db_session.add_all([ws, candidate])
    db_session.commit()

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id=ws.id)}
    report = tools["gerar_relatorio_art23"]()

    assert report["total_candidatos"] == 1
    assert report["total_analisados"] == 0
    assert report["media"] == 0.0
    assert report["quorum_alcançado"] is False
    assert report["price_evidence"] is None
    assert report["legacy_candidate_values_excluded"] is True


def test_extraction_and_comparison_persist_revisioned_price_observation(db_session, tmp_path):
    ws = Workspace(id="ws-price-extraction", descricao_necessidade="Equipamento", criterios_json="{}")
    candidate = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="80881915000192-1-000044/2026",
        atas_json=json.dumps([{"id": 101, "titulo": "ata_homologacao.pdf"}]),
    )
    db_session.add_all([ws, candidate])
    db_session.commit()

    source_file = tmp_path / "source.pdf"
    source_file.write_bytes(b"%PDF-1.4" + b"x" * 100)

    class StructuredExtraction:
        def invoke(self, _messages):
            return SimpleNamespace(
                resumo_contextual="Preço explícito na ata.",
                itens=[ItemExtraido(
                    descricao="Equipamento de teste",
                    quantidade=2,
                    unidade="UN",
                    valor_unitario=450.0,
                    valor_total=900.0,
                    item_key="item-1",
                    evidence_quote="Equipamento de teste — R$ 900,00",
                )],
            )

    class FakeLLM:
        def with_structured_output(self, _schema):
            return StructuredExtraction()

        def chat(self, _messages):
            return {"content": json.dumps({
                "analise_item_a_item": "Item plenamente comparável.",
                "score": 92,
                "usable_item_filter": ["item-1 -> VALID"],
                "justificativa": "Unidade e especificação conferidas.",
            })}

    with patch("app.domain.tools.IngestionService") as MockIngestion, \
         patch("app.services.pdf_extraction.extrair_de_arquivo") as extract_pdf:
        MockIngestion.return_value.download_e_armazenar_arquivo.return_value = str(source_file)
        extract_pdf.return_value = {
            "texto": "Equipamento de teste — R$ 900,00. Observação oficial de preço da ata.",
            "paginas_processadas": 1,
            "ocr_aplicado": False,
            "metodo": "text",
        }
        tools = {
            fn.__name__: fn
            for fn in create_domain_tools(
                db=db_session,
                workspace_id=ws.id,
                router_llm=FakeLLM(),
            )
        }
        extracted = tools["extrair_tabela_de_precos"](
            candidate_id=candidate.id,
            arquivo="ata__101",
            price_basis="homologated",
            referential_revision="rev-price-1",
        )
        compared = tools["comparar_candidato"](
            candidate_id=candidate.id,
            criterios_atuais={},
            referential_revision="rev-price-1",
        )

    assert extracted["observations_created"] == 1
    observation = db_session.query(PriceObservation).one()
    assert observation.observation_level == "item"
    assert observation.item_key == "item-1"
    assert observation.source_identity == (
        "pncp:80881915000192-1-000044/2026:ata:101"
    )
    assert observation.price_basis == "homologated"
    assert observation.price_origin == "source_document"
    assert observation.discovery_referential_revision == "rev-price-1"
    assert observation.evidence_quote == "Equipamento de teste — R$ 900,00"
    assert compared["evidence_assessments"] == 1
    assessment = db_session.query(PriceComparabilityAssessment).one()
    assert assessment.referential_revision == "rev-price-1"
    assert assessment.comparability_status == "direct"
    assert assessment.eligible_for_statistics is True


def test_extraction_does_not_create_observation_without_explicit_price_basis(db_session, tmp_path):
    ws = Workspace(id="ws-price-basis", descricao_necessidade="Equipamento", criterios_json="{}")
    candidate = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="basis-required",
        atas_json=json.dumps([{"id": 102, "titulo": "ata.pdf"}]),
    )
    db_session.add_all([ws, candidate])
    db_session.commit()
    source_file = tmp_path / "source.pdf"
    source_file.write_bytes(b"%PDF-1.4" + b"x" * 100)

    class StructuredExtraction:
        def invoke(self, _messages):
            return SimpleNamespace(
                resumo_contextual="Preço explícito.",
                itens=[ItemExtraido(
                    descricao="Equipamento",
                    quantidade=1,
                    unidade="UN",
                    valor_unitario=100.0,
                    valor_total=100.0,
                    evidence_quote="Equipamento — R$ 100,00",
                )],
            )

    class FakeLLM:
        def with_structured_output(self, _schema):
            return StructuredExtraction()

    with patch("app.domain.tools.IngestionService") as MockIngestion, \
         patch("app.services.pdf_extraction.extrair_de_arquivo") as extract_pdf:
        MockIngestion.return_value.download_e_armazenar_arquivo.return_value = str(source_file)
        extract_pdf.return_value = {
            "texto": "Equipamento — R$ 100,00. Observação oficial de preço da ata.",
            "paginas_processadas": 1,
            "ocr_aplicado": False,
            "metodo": "text",
        }
        tools = {
            fn.__name__: fn
            for fn in create_domain_tools(
                db=db_session,
                workspace_id=ws.id,
                router_llm=FakeLLM(),
            )
        }
        extracted = tools["extrair_tabela_de_precos"](
            candidate_id=candidate.id,
            arquivo="ata__102",
            referential_revision="rev-price-1",
        )

    assert extracted["status"] == "sucesso"
    assert extracted["observations_created"] == 0
    assert extracted["observation_warnings"] == [
        "price_basis explícito é obrigatório para persistir observações."
    ]
    assert db_session.query(PriceObservation).count() == 0


def _search_result(numero: str, *, homologated: float | None = None, estimated: float | None = None):
    return SimpleNamespace(
        numero_controle_pncp=numero,
        orgao_nome="Órgão de teste",
        uf="SP",
        title=f"Objeto {numero}",
        description="Objeto comparável",
        valorTotalHomologado=homologated,
        valorTotalEstimado=estimated,
        valor_homologado=homologated,
        valor_estimado=estimated,
        existe_resultado=homologated is not None,
        sigiloso=False,
        data_publicacao_pncp="2026-08-30",
        data_encerramento_proposta=None,
        tipo_documento="edital",
        permite_adesao=None,
        tem_resultado=homologated is not None,
    )


def test_buscar_evidencias_preco_keeps_homologated_phase_before_estimated_fallback(db_session):
    ws = Workspace(id="ws-price-search", descricao_necessidade="Equipamento", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()

    homologated = _search_result("homologated-1", homologated=4500.0)
    estimated = _search_result("estimated-1", estimated=4700.0)

    with patch("app.domain.tools.IngestionService") as MockIngestion:
        ingestion = MockIngestion.return_value
        ingestion.buscar_lista_contratacoes.side_effect = [[homologated], [], [estimated]]
        ingestion.buscar_atas_rp.return_value = []

        tools = {
            fn.__name__: fn
            for fn in create_domain_tools(
                db=db_session,
                workspace_id=ws.id,
            )
        }

        first = tools["buscar_evidencias_preco"](
            query="equipamento",
            referential_revision="rev-price-1",
            search_limit=5,
        )
        assert first["phase"] == "homologated"
        assert first["estimated_fallback_allowed"] is False
        assert first["homologated_search_exhausted"] is False
        assert first["searches"][0]["basis"] == "homologated"
        assert first["searches"][0]["new_candidates"] == 1
        assert ingestion.buscar_lista_contratacoes.call_args_list[0].kwargs["status"] == "encerradas"

        second = tools["buscar_evidencias_preco"](
            query="equipamento",
            referential_revision="rev-price-1",
            search_limit=5,
        )
        assert second["phase"] == "estimated"
        assert second["estimated_fallback_allowed"] is True
        assert second["estimated_fallback_used"] is True
        assert [search["basis"] for search in second["searches"]] == [
            "homologated",
            "estimated",
        ]
        assert second["candidates"][0]["price_basis"] == "estimated"
        assert second["candidates"][0]["price_origin"] == "source_document"
        assert [call.kwargs["status"] for call in ingestion.buscar_lista_contratacoes.call_args_list] == [
            "encerradas",
            "encerradas",
            "todos",
        ]

    assert db_session.query(WorkspaceCandidate).count() == 2


def test_buscar_evidencias_preco_fallback_counts_filtered_homologated_rows(db_session):
    ws = Workspace(id="ws-filtered-price-search", descricao_necessidade="Equipamento", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()
    unpriced_contracts = [
        _search_result(f"unpriced-contract-{i}")
        for i in range(2)
    ]
    unpriced_atas = [
        _search_result(f"unpriced-ata-{i}")
        for i in range(2)
    ]
    estimated = _search_result("estimated-filtered", estimated=4700.0)

    with patch("app.domain.tools.IngestionService") as MockIngestion:
        ingestion = MockIngestion.return_value
        ingestion.buscar_lista_contratacoes.side_effect = [
            unpriced_contracts,
            [estimated],
        ]
        ingestion.buscar_atas_rp.side_effect = [unpriced_atas, []]
        tools = {
            fn.__name__: fn
            for fn in create_domain_tools(db=db_session, workspace_id=ws.id)
        }

        result = tools["buscar_evidencias_preco"](
            query="equipamento",
            referential_revision="rev-filtered",
            search_limit=2,
        )

    assert result["phase"] == "estimated"
    assert result["homologated_search_exhausted"] is True
    assert result["estimated_fallback_used"] is True
    assert result["searches"][0]["results"] == 0
    assert result["candidates"][0]["price_basis"] == "estimated"


def test_buscar_pncp_keeps_generic_unpriced_candidate_discovery(db_session):
    ws = Workspace(id="ws-generic-search", descricao_necessidade="Equipamento", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()
    result = SimpleNamespace(
        numero_controle_pncp="unpriced-1",
        orgao_nome="Órgão de teste",
        uf="RJ",
        title="Objeto sem preço",
        description="A descoberta genérica pode não ter preço ainda",
        valorTotalHomologado=None,
        valorTotalEstimado=None,
        sigiloso=False,
        data_publicacao_pncp="2026-08-30",
        tipo_documento="edital",
    )

    with patch("app.domain.tools.IngestionService") as MockIngestion:
        MockIngestion.return_value.buscar_lista_contratacoes.return_value = [result]
        tools = {
            fn.__name__: fn
            for fn in create_domain_tools(db=db_session, workspace_id=ws.id)
        }
        response = tools["buscar_pncp"]("equipamento")

    assert response["total_novos"] == 1
    assert response["novos_candidatos"][0]["id"]
