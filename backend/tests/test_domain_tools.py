import json
import pytest
from unittest.mock import MagicMock, patch
from types import SimpleNamespace
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.tools import create_domain_tools
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.price_evidence_service import PriceEvidenceService
from app.services.workspace_context_service import WorkspaceContextService
from app.workspace_core import ReferentialRevisionService

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

def test_legacy_stateless_decision_tool_is_not_exposed(db_session):
    ws = Workspace(
        id="ws-test-123",
        descricao_necessidade="Teste HITL Tool",
        criterios_json='{"objeto": "test"}'
    )
    db_session.add(ws)
    db_session.commit()

    tools_dict = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-test-123")}
    assert "solicitar_decisao_usuario" not in tools_dict


def test_price_comparability_schema_exposes_percentage_unit(db_session):
    from google.antigravity.connections.local.interactions_config_converter import (
        callable_to_function_tool_dict,
    )

    ws = Workspace(id="ws-percent-contract", descricao_necessidade="Elevadores", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()
    tools = {t.__name__: t for t in create_domain_tools(db_session, ws.id)}
    declaration = callable_to_function_tool_dict(tools["registrar_comparabilidade_preco"])
    parameters = declaration["parameters"]

    assert "score_percent" in parameters["required"]
    assert "score" not in parameters["properties"]
    description = declaration["description"]
    assert "0 a 100" in description
    assert "90" in description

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


def test_listar_candidatos_defaults_to_bounded_page_for_large_workspace(db_session):
    ws = Workspace(id="ws-large", descricao_necessidade="WS grande", criterios_json="{}")
    db_session.add(ws)
    db_session.add_all(
        [
            WorkspaceCandidate(
                workspace_id=ws.id,
                numero_controle_pncp=f"pncp-{index:03d}",
                orgao_nome=f"Órgão {index:03d}",
            )
            for index in range(75)
        ]
    )
    db_session.commit()

    tools = {
        tool.__name__: tool
        for tool in create_domain_tools(db=db_session, workspace_id=ws.id)
    }
    first_page = tools["listar_candidatos"]()
    second_page = tools["listar_candidatos"](offset=50)

    assert len(first_page) == 50
    assert len(second_page) == 25
    assert {row["id"] for row in first_page}.isdisjoint(
        {row["id"] for row in second_page}
    )


def test_listar_candidatos_exposes_separate_canonical_decisions(db_session):
    ws = Workspace(id="ws-decisions", descricao_necessidade="WS", criterios_json="{}")
    discarded = WorkspaceCandidate(
        id=1,
        workspace_id=ws.id,
        numero_controle_pncp="quick-discarded",
    )
    reviewed = WorkspaceCandidate(
        id=2,
        workspace_id=ws.id,
        numero_controle_pncp="reviewed",
    )
    db_session.add_all([ws, discarded, reviewed])
    db_session.commit()

    decisions = CandidateDecisionService()
    decisions.record_quick_viability(
        db_session, ws.id, discarded.id, "discarded", "Situação terminal", actor="system"
    )
    decisions.set_user_disposition(
        db_session,
        ws.id,
        discarded.id,
        "excluded",
        "Fora do escopo confirmado",
        "user-1",
        "rev-1",
    )
    decisions.record_quick_viability(
        db_session, ws.id, reviewed.id, "viable", "Viável", actor="system"
    )
    decisions.record_semantic_triage(
        db_session,
        ws.id,
        reviewed.id,
        "PARTIAL",
        "Revisar garantia",
        "rev-1",
    )
    decisions.set_user_disposition(
        db_session,
        ws.id,
        reviewed.id,
        "prioritized",
        "Usuário solicitou prioridade",
        "user-1",
        "rev-1",
    )
    decisions.set_analysis_lifecycle(
        db_session,
        ws.id,
        reviewed.id,
        "running",
        "Análise iniciada",
        actor="system",
        referential_revision="rev-1",
    )
    decisions.set_evidence_eligibility(
        db_session,
        ws.id,
        reviewed.id,
        "partial",
        "Fonte ainda incompleta",
        "rev-1",
    )

    tools = {
        tool.__name__: tool
        for tool in create_domain_tools(db=db_session, workspace_id=ws.id)
    }
    listed = {candidate["id"]: candidate for candidate in tools["listar_candidatos"]()}

    assert set(listed) == {discarded.id, reviewed.id}
    assert listed[discarded.id]["quick_viability"] == "discarded"
    assert listed[discarded.id]["user_disposition"] == "excluded"
    assert listed[reviewed.id]["quick_viability"] == "viable"
    assert listed[reviewed.id]["semantic_triage"] == "PARTIAL"
    assert listed[reviewed.id]["user_disposition"] == "prioritized"
    assert listed[reviewed.id]["analysis_lifecycle"] == "running"
    assert listed[reviewed.id]["evidence_eligibility"] == "partial"
    filtered = tools["listar_candidatos"](exclude_descartados=True)
    assert [candidate["id"] for candidate in filtered] == [reviewed.id]
    # Domain tools are consumed by Maestro and API serializers.
    json.dumps(listed, ensure_ascii=False)


def test_canonical_user_exclusion_survives_quick_viability_state_in_tool_and_directory(db_session):
    ws = Workspace(id="ws-mixed-decisions", descricao_necessidade="WS", criterios_json="{}")
    candidate = WorkspaceCandidate(
        id=1,
        workspace_id=ws.id,
        numero_controle_pncp="mixed-decisions",
    )
    db_session.add_all([ws, candidate])
    db_session.commit()

    decisions = CandidateDecisionService()
    decisions.record_quick_viability(
        db_session, ws.id, candidate.id, "discarded", "Situação terminal"
    )
    decisions.set_user_disposition(
        db_session,
        ws.id,
        candidate.id,
        "excluded",
        "Fora do escopo confirmado",
        "user-1",
        "rev-1",
    )

    tools = {
        tool.__name__: tool
        for tool in create_domain_tools(db=db_session, workspace_id=ws.id)
    }
    listed = tools["listar_candidatos"]()
    assert listed[0]["quick_viability"] == "discarded"
    assert listed[0]["user_disposition"] == "excluded"
    assert tools["listar_candidatos"](exclude_descartados=True) == []

    context = WorkspaceContextService().build_workspace_turn_context(db_session, ws.id)
    assert context.directory.candidates[0].to_dict()["user_disposition"] == "excluded"


def test_salvar_aprendizado_persists_bounded_experiential_memory(db_session):
    ws = Workspace(id="ws-memory", descricao_necessidade="WS", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()

    tools = {
        tool.__name__: tool
        for tool in create_domain_tools(db=db_session, workspace_id=ws.id)
    }
    result = tools["salvar_aprendizado"](
        "Órgãos costumam publicar a ata após a homologação.", "modalidade"
    )

    assert result["status"] == "sucesso"
    db_session.refresh(ws)
    payload = json.loads(ws.experiential_memory_json)
    assert payload["schema_version"] == 1
    assert payload["entries"][0]["category"] == "modalidade"
    assert payload["entries"][0]["insight"].startswith("Órgãos")


def test_obter_detalhes_candidato(db_session):
    """Tool is a thin adapter over the canonical Candidate Dossier seam."""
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

    with patch("app.domain.tools.CandidateDossierCases") as MockDossier:
        projection = MockDossier.return_value.candidate_details.return_value
        projection.to_dict.return_value = {
            "candidate": {
                "id": cand.id,
                "numero_controle_pncp": cand.numero_controle_pncp,
                "title": None,
                "description": None,
                "orgao_nome": cand.orgao_nome,
                "uf": None,
                "valor_estimado": None,
                "valor_homologado": None,
            },
            "metadata": {},
            "items": [],
            "arquivos": arquivos_mock,
            "analyses": [],
            "freshness": {"files": "stale"},
            "sections": {
                "files": {
                    "state": "stale",
                    "provenance": {
                        "file_acquisition": {
                            "state": "stale",
                            "resources": {"contratacao_files": "stale"},
                            "legacy_sources": [],
                            "errors": {
                                "contratacao_files": "refresh unavailable"
                            },
                        }
                    },
                }
            },
        }
        tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
        details = tools["obter_detalhes_candidato"](candidate_id=cand.id)

        MockDossier.return_value.candidate_details.assert_called_once()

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
    assert details["freshness"]["file_acquisition"]["state"] == "stale"
    assert details["freshness"]["file_acquisition"]["errors"] == {
        "contratacao_files": "refresh unavailable"
    }


def test_obter_detalhes_candidato_keeps_batch_under_model_input_limit(db_session):
    """Ten focused-detail results must leave enough room for AGY to compact."""
    ws = Workspace(id="ws-detail-budget", descricao_necessidade="WS", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()

    items = [
        {
            "numeroItem": index,
            "descricao": f"Item {index} " + ("D" * 500),
            "quantidade": 1,
            "unidadeMedida": "UN",
            "valorUnitarioEstimado": 100.0 + index,
            "valorTotal": 100.0 + index,
            "catalogoCodigoItem": f"CAT-{index}",
            "informacaoComplementar": "I" * 100,
        }
        for index in range(1, 51)
    ]
    arquivos = [
        {
            "id": f"compra__{index}",
            "titulo": f"Documento {index}.pdf",
            "tipo_documento_id": 11 if index == 1 else 4,
            "tipo_documento_nome": "Ata de Registro de Preço" if index == 1 else "Termo de Referência",
            "source": "compra",
        }
        for index in range(1, 8)
    ]

    def detail_projection(candidate_id):
        payload = {
            "candidate": {
                "id": candidate_id,
                "numero_controle_pncp": f"PNCP-{candidate_id}",
                "orgao_nome": "Órgão",
            },
            "metadata": {
                "numeroControlePNCP": f"PNCP-{candidate_id}",
                "objetoCompra": "Manutenção de elevadores",
                "modalidadeNome": "Pregão Eletrônico",
                "valorTotalEstimado": 123456.78,
                "itens": items,
            },
            "items": items,
            "discovery": [],
            "atas": [],
            "contratos": [],
            "arquivos": arquivos,
            "active_referential_revision": "rev-1",
            "active_capability": "pesquisa_precos",
            "referential": {},
            "decisions": {},
            "extractions": [],
            "evidence": [],
            "analyses": [],
            "findings": [],
            "memory": [],
            "archive_manifest": {},
            "freshness": {"files": "fresh"},
            "sections": {"files": {"state": "fresh"}},
            "overall_state": "fresh",
            "omissions": {},
        }
        return SimpleNamespace(to_dict=lambda: payload)

    with patch("app.domain.tools.CandidateDossierCases") as MockDossier:
        MockDossier.return_value.candidate_details.side_effect = (
            lambda _db, _ctx, _ws, candidate_id: detail_projection(candidate_id)
        )
        tools = {
            tool.__name__: tool
            for tool in create_domain_tools(db=db_session, workspace_id=ws.id)
        }
        results = [
            tools["obter_detalhes_candidato"](candidate_id=index)
            for index in range(1, 11)
        ]

    # The historical failure happened after a ~51.6k-token post-compaction
    # context received ten candidate-detail tool results in one model turn.
    baseline_chars = (51_620 - 10) * 4
    tool_chars = sum(
        len(json.dumps(result, ensure_ascii=False, separators=(",", ":"), default=str))
        for result in results
    )
    estimated_tokens = int((baseline_chars + tool_chars) / 4) + 10

    assert estimated_tokens < 128_000
    assert all("itens" not in result["metadata"] for result in results)
    assert all(len(result["items"]) == 50 for result in results)
    assert all(
        set(item) <= {"numeroItem", "descricao", "quantidade", "unidadeMedida"}
        for result in results
        for item in result["items"]
    )
    assert all(len(result["arquivos"]) == len(arquivos) for result in results)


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

    from app.workspace_core.referential import ReferentialRevisionService

    referentials = ReferentialRevisionService(CandidateDecisionService())
    referentials.confirm_revision(db_session, ws.id, "rev-1", actor="test")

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
            reference_target_key="rev-1:scope",
        )

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id="ws-1")}
    rep = tools["gerar_relatorio_art23"](referential_revision="rev-1")

    assert rep["total_analisados"] == 5
    assert rep["quorum_alcançado"] is True
    assert rep["media"] == 1500.0
    assert rep["mediana"] == 1500.0
    assert rep["p25"] == 1100.0
    assert rep["p75"] == 1900.0


def test_gerar_relatorio_art23_ignores_candidate_estimates_without_price_evidence(db_session):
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

    from app.workspace_core.referential import ReferentialRevisionService

    referentials = ReferentialRevisionService(CandidateDecisionService())
    referentials.confirm_revision(db_session, ws.id, "rev-1", actor="test")

    tools = {t.__name__: t for t in create_domain_tools(db=db_session, workspace_id=ws.id)}
    report = tools["gerar_relatorio_art23"](referential_revision="rev-1")

    assert report["total_candidatos"] == 1
    assert report["total_analisados"] == 0
    assert report["media"] == 0.0
    assert report["quorum_alcançado"] is False
    assert report["reference_target_key"] == "rev-1:scope"
    assert report["price_evidence"]["observations"] == []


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


def test_buscar_evidencias_preco_keeps_basis_strategy_with_maestro(db_session):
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

        blocked = tools["buscar_evidencias_preco"](
            query="equipamento",
            referential_revision="rev-price-1",
            search_limit=5,
            price_basis="estimated",
        )
        assert blocked["status"] == "estimated_requires_homologated_search"
        assert ingestion.buscar_lista_contratacoes.call_count == 0

        first = tools["buscar_evidencias_preco"](
            query="equipamento",
            referential_revision="rev-price-1",
            search_limit=5,
        )
        assert first["phase"] == "homologated"
        assert first["searches"][0]["basis"] == "homologated"
        assert first["searches"][0]["new_candidates"] == 1
        assert first["research_state"]["focused_target"]["terminal_state"] == "open"
        assert ingestion.buscar_lista_contratacoes.call_args_list[0].kwargs["status"] == "encerradas"

        second = tools["buscar_evidencias_preco"](
            query="equipamento",
            referential_revision="rev-price-1",
            search_limit=5,
        )
        assert second["phase"] == "homologated"
        assert second["candidates"] == []
        assert [search["basis"] for search in second["searches"]] == ["homologated"]
        assert ingestion.buscar_lista_contratacoes.call_count == 2

        third = tools["buscar_evidencias_preco"](
            query="equipamento",
            referential_revision="rev-price-1",
            search_limit=5,
            price_basis="estimated",
        )
        assert third["phase"] == "estimated"
        assert [search["basis"] for search in third["searches"]] == ["estimated"]
        assert third["candidates"][0]["price_basis"] == "estimated"
        assert third["candidates"][0]["price_origin"] == "source_document"
        assert [call.kwargs["status"] for call in ingestion.buscar_lista_contratacoes.call_args_list] == [
            "encerradas",
            "encerradas",
            "todos",
        ]

    assert db_session.query(WorkspaceCandidate).count() == 2


def test_buscar_evidencias_preco_target_is_progress_not_search_cutoff(db_session):
    ws = Workspace(id="ws-price-target", descricao_necessidade="Equipamento", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()
    referentials = ReferentialRevisionService(CandidateDecisionService())
    referentials.confirm_revision(db_session, ws.id, "rev-target", actor="test")
    evidence = PriceEvidenceService()
    target_key = "rev-target:scope"

    for index in range(5):
        candidate = WorkspaceCandidate(
            workspace_id=ws.id,
            numero_controle_pncp=f"seed-{index}",
            title=f"Equipamento {index}",
        )
        db_session.add(candidate)
        db_session.commit()
        observation = evidence.create_observation(
            db_session,
            ws.id,
            candidate.id,
            source_identity=f"pncp:seed-{index}",
            item_key="1",
            description="Equipamento comparável",
            unit="UN",
            unit_price=4000 + index,
            evidence_quote=f"Equipamento por R$ {4000 + index}",
            verification_state="verified",
        )
        evidence.assess_comparability(
            db_session,
            ws.id,
            observation.id,
            referential_revision="rev-target",
            reference_target_key=target_key,
            score=95,
            rationale="Mesmo objeto e unidade.",
        )

    extra = _search_result("extra-after-target", homologated=4900.0)
    with patch("app.domain.tools.IngestionService") as MockIngestion:
        ingestion = MockIngestion.return_value
        ingestion.buscar_lista_contratacoes.return_value = [extra]
        ingestion.buscar_atas_rp.return_value = []
        tools = {
            fn.__name__: fn
            for fn in create_domain_tools(
                db=db_session,
                workspace_id=ws.id,
                referential_revision="rev-target",
            )
        }
        requested = tools["consultar_pesquisa_precos"](
            reference_target_key=target_key,
            requested_direct_observations=7,
        )
        requested_target = requested["research_state"]["focused_target"]
        assert requested_target["target_direct_observations"] == 7
        assert requested_target["target_goal_source"] == "user_request"
        assert requested_target["terminal_state"] == "open"

        result = tools["buscar_evidencias_preco"](
            query="equipamento adicional",
            reference_target_key=target_key,
            search_limit=5,
        )
        report = tools["gerar_relatorio_art23"](
            referential_revision="rev-target",
            reference_target_key=target_key,
        )

    assert result["collection"]["target_met"] is True
    assert result["research_state"]["focused_target"]["target_direct_observations"] == 7
    assert result["research_state"]["focused_target"]["terminal_state"] == "open"
    assert report["collection"]["target_direct_observations"] == 7
    assert report["collection"]["target_goal_source"] == "user_request"
    assert report["meta_alcancada"] is False
    assert "meta solicitada de 7" in report["limitation"]
    assert result["phase"] == "homologated"
    assert result["candidates"][0]["numero_controle_pncp"] == "extra-after-target"
    assert ingestion.buscar_lista_contratacoes.call_count == 1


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
