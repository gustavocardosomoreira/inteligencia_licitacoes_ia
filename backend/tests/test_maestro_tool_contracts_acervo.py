import json

import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import (
    CandidateDiscoveryOccurrence,
    ResearchReferentialRevision,
    Workspace,
    WorkspaceCandidate,
    WorkspaceToolPopulation,
)
from app.domain.tools import create_scoped_domain_tools
from app.procurement.acquisition import get_procurement_acquisition
from app.workspace_core import (
    ExecutionContext,
    PermitAllAuthorizationPolicy,
    WorkspaceBrowserCases,
    WorkspaceCoreService,
)



@pytest.fixture(autouse=True)
def validate_tool_responses(monkeypatch):
    """Check the output contract on each real scoped tool invocation."""
    from functools import wraps
    from jsonschema import Draft202012Validator
    from app.domain import maestro_tool_schema

    prepare = maestro_tool_schema.prepare_tool

    def validating_prepare(fn):
        execute = prepare(fn)
        validator = Draft202012Validator(
            maestro_tool_schema.tool_schema(fn.__name__, "output"),
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        )

        @wraps(execute)
        def checked(*args, **kwargs):
            result = execute(*args, **kwargs)
            validator.validate(result)
            return result

        return checked

    monkeypatch.setattr(maestro_tool_schema, "prepare_tool", validating_prepare)


def test_local_collection_uses_browser_population_and_scoped_frozen_continuations():
    factory = sessionmaker(bind=create_engine("sqlite:///:memory:"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    with factory() as db:
        db.add_all([
            Workspace(id="ws-local", descricao_necessidade="água", criterios_json="{}"),
            Workspace(id="ws-other", descricao_necessidade="água", criterios_json="{}"),
        ])
        candidates = [
            WorkspaceCandidate(
                workspace_id="ws-local",
                numero_controle_pncp=f"00394411000109-1-00000{i}/2026",
                title=f"Água mineral {i}", description="Água mineral",
                uf="RJ", orgao_nome="Prefeitura",
                data_publicacao="2026-10-01", es_rank=i,
            )
            for i in range(1, 4)
        ]
        db.add_all(candidates)
        db.add(WorkspaceCandidate(workspace_id="ws-other", numero_controle_pncp="other", title="Água"))
        db.commit()
        parent = candidates[0]
        db.add(CandidateDiscoveryOccurrence(
            workspace_id="ws-local", candidate_id=parent.id,
            source_type="ata", source_entity_id=f"{parent.numero_controle_pncp}-000001",
            query_text="água", source_rank=1, criteria_json="{}",
            payload_json=json.dumps({"numero_ata": "ARP 1/2026", "objeto": "Água mineral", "uf": "RJ"}),
        ))
        db.commit()
        browser = WorkspaceBrowserCases(
            WorkspaceCoreService(), PermitAllAuthorizationPolicy(), get_procurement_acquisition()
        )
        ui = browser.page(db, ExecutionContext.http("ws-local"), "ws-local", view="editais", q="agua")

    def tool(workspace):
        return next(
            tool for tool in create_scoped_domain_tools(factory, workspace)
            if tool.__name__ == "contratacoes_listar"
        )

    listar = tool("ws-local")
    first = listar("contratacoes", "agua", None, {"limite": 2, "continuacao": None})
    assert first["estado"] == "sucesso"
    assert first["dados"]["colecao"]["total"] == ui["total"] == 3
    assert [row["referencia"] for row in first["dados"]["itens"]] == [
        f'@candidate-{row["candidate_id"]}' for row in ui["rows"][:2]
    ]
    cursor = first["dados"]["colecao"]["continuacao"]
    assert cursor

    with factory() as db:
        db.add(WorkspaceCandidate(
            workspace_id="ws-local", numero_controle_pncp="new",
            title="Água nova", es_rank=0,
        ))
        db.commit()

    second = listar("contratacoes", "agua", None, {"limite": 2, "continuacao": cursor})
    assert second["dados"]["populacao"] == first["dados"]["populacao"]
    assert second["dados"]["colecao"]["total"] == 3
    assert [row["referencia"] for row in second["dados"]["itens"]] == [
        f'@candidate-{ui["rows"][2]["candidate_id"]}'
    ]
    assert second["dados"]["colecao"]["continuacao"] is None
    assert tool("ws-other")("contratacoes", "agua", None, {"limite": 2, "continuacao": cursor})["estado"] == "rejeitado"
    assert listar("contratacoes", "outro", None, {"limite": 2, "continuacao": cursor})["estado"] == "rejeitado"

    filtered = listar("contratacoes", None, {
        "ufs": ["RJ"], "orgaos": ["prefeitura"], "modalidades": [],
        "publicacao_inicio": "2026-10-01", "publicacao_fim": "2026-10-01",
    }, {"limite": 50, "continuacao": None})
    assert filtered["dados"]["colecao"]["total"] == 3
    atas = listar("atas", "água", None, {"limite": 50, "continuacao": None})
    assert atas["dados"]["colecao"]["total"] == 1
    assert atas["dados"]["itens"][0]["contratacao"] == f"@candidate-{parent.id}"
    assert atas["dados"]["itens"][0]["numero"] == "ARP 1/2026"
    with factory() as db:
        assert db.query(WorkspaceToolPopulation).filter_by(workspace_id="ws-local").count() == 3



def test_reference_items_page_only_active_rows_in_both_modes():
    from copy import deepcopy
    from app.domain.maestro_acervo import reference_item_id

    factory = sessionmaker(bind=create_engine("sqlite:///:memory:"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    criteria = {
        "entry_reference": {
            "intencao_inicial": "Comparar contratos",
            "itens": [
                {"item_key": "stable-elevator-1", "numero": "1", "descricao": "Elevador", "especificacao": "com peças",
                 "unidade": "mês", "quantidade": 12},
                {"numero": "2", "descricao": "Elevador oficial oculto", "especificacao": "com peças",
                 "unidade": "mês", "quantidade": 12, "incluir_na_pesquisa": False},
                {"numero": "3", "descricao": "Elevador", "especificacao": "com peças",
                 "unidade": "mês", "quantidade": 12},
            ],
        },
        "sinonimos_tecnicos": ["manutenção"],
        "lacunas": ["Verificar peças"],
    }
    previous = deepcopy(criteria)
    previous["entry_reference"]["itens"][1]["incluir_na_pesquisa"] = True
    with factory() as db:
        for mode in ("benchmarking", "pesquisa_precos"):
            db.add(Workspace(
                id=mode, descricao_necessidade="Manutenção de elevadores",
                criterios_json=json.dumps(criteria), modo_operacao=mode,
                active_referential_revision="rev-1",
            ))
            for revision_id, sequence, payload in [("rev-old", 1, previous), ("rev-1", 2, criteria)]:
                db.add(ResearchReferentialRevision(
                    workspace_id=mode, revision_id=revision_id, sequence=sequence,
                    descricao_necessidade="Manutenção de elevadores",
                    criterios_json=json.dumps(payload), confirmed_by="test",
                ))
        db.commit()

    def tool(workspace):
        return next(
            tool for tool in create_scoped_domain_tools(factory, workspace)
            if tool.__name__ == "itens_referencia_listar"
        )

    page = {"limite": 1, "continuacao": None}
    first = tool("benchmarking")("elevador", None, page)
    assert first["estado"] == "sucesso"
    assert first["dados"]["colecao"]["total"] == 2
    assert first["dados"]["orientacoes"] == {
        "objeto": "Manutenção de elevadores", "objetivo_inicial": "Comparar contratos",
        "termos_busca": ["manutenção"], "pontos_para_conferir": ["Verificar peças"],
    }
    row = first["dados"]["itens"][0]
    assert row["descricao"] == "Elevador\n\ncom peças"
    assert row["item_key"] == "stable-elevator-1"
    assert row["incluido_na_pesquisa"] is True
    continuation = first["dados"]["colecao"]["continuacao"]
    second = tool("benchmarking")("elevador", None, {"limite": 1, "continuacao": continuation})
    second_row = second["dados"]["itens"][0]
    assert second_row["descricao"] == row["descricao"]
    assert "item_key" not in second_row  # a historical row without stable identity is not editable
    assert second_row["referencia"] != row["referencia"]
    assert second_row["identificador_original"] == "3"
    assert second_row["incluido_na_pesquisa"] is True
    assert second["dados"]["colecao"]["continuacao"] is None
    assert tool("pesquisa_precos")("elevador", None, {"limite": 1, "continuacao": continuation})["estado"] == "rejeitado"
    assert tool("pesquisa_precos")(None, [row["referencia"]], page)["estado"] == "rejeitado"
    prices = tool("pesquisa_precos")(None, None, {"limite": 50, "continuacao": None}, False)
    assert prices["dados"]["colecao"]["total"] == 2
    assert prices["dados"]["orientacoes"] is None
    assert tool("benchmarking")("oficial oculto", None, page)["dados"]["colecao"]["total"] == 0
    hidden_ref = reference_item_id("benchmarking", "rev-1:item:2")
    assert tool("benchmarking")(None, [hidden_ref], page)["estado"] == "rejeitado"
    historical_ref = reference_item_id("benchmarking", "rev-old:item:2")
    historical = tool("benchmarking")(None, [historical_ref], page, revisao="rev-old")
    assert historical["estado"] == "sucesso"
    assert historical["dados"]["itens"][0]["referencia"] == historical_ref
    assert historical["dados"]["itens"][0]["incluido_na_pesquisa"] is True
    assert tool("benchmarking")(None, [second_row["referencia"]], page)["dados"]["itens"] == [second_row]



def test_integrated_active_components_are_valid_qualitative_references_not_individual_price_targets():
    from app.domain.maestro_acervo import reference_item_id

    factory = sessionmaker(bind=create_engine("sqlite:///:memory:"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    workspace_id = "integrated-references"
    revision = "rev-1"
    criteria = {"entry_reference": {"comparison_scope": "integrated_scope", "itens": [
        {"numero": "1", "descricao": "Manutenção preventiva", "unidade": "UN", "quantidade": 1},
        {"numero": "2", "descricao": "Peças", "unidade": "UN", "quantidade": 1,
         "incluir_na_pesquisa": False},
        {"numero": "3", "descricao": "Atendimento emergencial", "unidade": "UN", "quantidade": 1},
    ]}}
    with factory() as db:
        db.add(Workspace(
            id=workspace_id, descricao_necessidade="Manutenção integrada", modo_operacao="benchmarking",
            criterios_json=json.dumps(criteria), active_referential_revision=revision,
        ))
        db.add(ResearchReferentialRevision(
            workspace_id=workspace_id, revision_id=revision, sequence=1,
            descricao_necessidade="Manutenção integrada", criterios_json=json.dumps(criteria),
            confirmed_by="test",
        ))
        db.commit()

    tools = {tool.__name__: tool for tool in create_scoped_domain_tools(
        factory, workspace_id, referential_revision=revision,
    )}
    scope = reference_item_id(workspace_id, f"{revision}:scope")
    active_a, hidden_b, active_c = [
        reference_item_id(workspace_id, f"{revision}:item:{i}") for i in (1, 2, 3)
    ]
    listing = tools["itens_referencia_listar"](None, None, {"limite": 50, "continuacao": None})
    assert listing["estado"] == "sucesso", listing
    assert listing["dados"]["colecao"]["total"] == 3
    assert {item["referencia"] for item in listing["dados"]["itens"]} == {scope, active_a, active_c}
    iniciar = tools["pergunta_iniciar"]
    rejected = iniciar("Peças desativadas", "benchmarking", [], [hidden_b])
    assert rejected["estado"] == "rejeitado"
    assert rejected["impedimentos"][0]["codigo"] == "alvo_invalido"
    rejected_price = iniciar("Preço individual do componente", "pesquisa_precos", [], [active_c])
    assert rejected_price["estado"] == "rejeitado"
    assert rejected_price["impedimentos"][0]["codigo"] == "alvo_invalido"
    admitted = iniciar("Como os órgãos estruturam o atendimento?", "benchmarking", [], [active_a, active_c])
    assert admitted["estado"] == "sucesso", admitted


def test_details_and_document_index_share_references_and_paginate_beyond_dossier_limit(monkeypatch):
    from app.procurement import HydrationResult, ResourceKind, ResourceRef, ResourceResult, ResourceState

    class Acquisition:
        result_reads = []

        def hydrate(self, db, ncp, resources, **kwargs):
            assert not db.in_transaction()
            results = {}
            for resource in resources:
                ref = resource if isinstance(resource, ResourceRef) else ResourceRef(resource)
                state = None
                if ref.kind == ResourceKind.METADATA:
                    data = {"numeroControlePNCP": ncp, "valorTotalHomologado": 900}
                elif ref.kind == ResourceKind.ITEMS:
                    data = [
                        {
                            "numeroItem": i, "descricao": f"Item {i}", "unidadeMedida": "UN", "quantidade": i,
                            "valorUnitarioEstimado": 520 if i == 1 else None,
                            "valorTotal": 6240 if i == 1 else None,
                        }
                        for i in range(1, 531)
                    ]
                elif ref.kind == ResourceKind.ITEM_RESULTS:
                    self.result_reads.append((ncp, ref.entity_id))
                    if ref.entity_id == "1":
                        data = [{
                            "situacaoCompraItemResultadoNome": "Informado", "dataResultado": "2025-06-25",
                            "quantidadeHomologada": 12, "valorUnitarioHomologado": 438.91,
                            "valorTotalHomologado": 5266.92, "niFornecedor": "not exposed",
                        }, {
                            "situacaoCompraItemResultadoNome": "Cancelado", "dataResultado": "2025-07-01",
                            "valorUnitarioHomologado": 410,
                        }]
                    else:
                        data = []
                        if ref.entity_id == "51":
                            state = ResourceState.FAILED
                elif ref.kind == ResourceKind.CONTRATACAO_FILES:
                    data = [{"sequencialDocumento": i, "titulo": f"Documento {i:03}.pdf"} for i in range(1, 66)]
                else:
                    data = []
                results[ref.key] = ResourceResult(
                    ref=ref, state=state or (ResourceState.FRESH if data else ResourceState.EMPTY), data=data,
                )
            return HydrationResult(numero_controle_pncp=ncp, resources=results)

    acquisition = Acquisition()
    for module in (
        "app.candidate_dossier.cases", "app.procurement.files", "app.procurement.acquisition",
        "app.domain.maestro_documents",
    ):
        monkeypatch.setattr(f"{module}.get_procurement_acquisition", lambda: acquisition)
    factory = sessionmaker(bind=create_engine("sqlite:///:memory:"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    with factory() as db:
        db.add_all([
            Workspace(id="ws-detail", descricao_necessidade="itens", criterios_json="{}"),
            Workspace(id="ws-foreign", descricao_necessidade="itens", criterios_json="{}"),
        ])
        candidate = WorkspaceCandidate(
            workspace_id="ws-detail", numero_controle_pncp="00394411000109-1-000001/2026",
            title="Itens", analise_profunda_json=json.dumps({"summary": "histórico", "chain_of_thought": "privado"}),
        )
        db.add(candidate)
        db.commit()
        reference = f"@candidate-{candidate.id}"

    def tools(workspace):
        return {t.__name__: t for t in create_scoped_domain_tools(factory, workspace)}

    public = tools("ws-detail")
    first = public["contratacao_detalhes"](reference)
    assert first["estado"] == "sucesso"
    assert public["contratacao_detalhes"](reference, "None") == first
    assert public["contratacao_detalhes"](reference, "continuacao-invalida")["estado"] == "rejeitado"
    data = first["dados"]
    assert data["contratacao"]["valor_homologado"] == 900
    assert data["cobertura_itens"]["total"] == 530
    assert data["cobertura_documentos"]["total"] == 65
    assert data["itens"][0]["descricao"] == "Item 1"
    assert data["itens"][0]["numero_item"] == 1
    assert data["itens"][0]["valor_unitario_estimado"] == 520
    assert data["itens"][0]["valor_total_estimado"] == 6240
    assert "resultado_pncp" not in data["itens"][0]
    assert acquisition.result_reads == []

    focused = public["contratacao_detalhes"](reference, numero_item=1)
    assert focused["estado"] == "sucesso"
    assert len(focused["dados"]["itens"]) == 1
    item = focused["dados"]["itens"][0]
    assert item["valor_unitario_estimado"] == 520
    assert item["resultado_pncp"]["estado"] == "sucesso"
    assert item["resultado_pncp"]["pagina_pncp"] == "https://pncp.gov.br/app/editais/00394411000109/2026/1"
    assert item["resultado_pncp"]["resultados"] == [{
        "situacao": "Informado", "data_resultado": "2025-06-25",
        "quantidade_homologada": 12, "valor_unitario_homologado": 438.91,
        "valor_total_homologado": 5266.92,
    }, {
        "situacao": "Cancelado", "data_resultado": "2025-07-01",
        "quantidade_homologada": None, "valor_unitario_homologado": 410,
        "valor_total_homologado": None,
    }]
    failed = public["contratacao_detalhes"](reference, numero_item=51)
    assert failed["estado"] == "parcial"
    assert failed["dados"]["itens"][0]["resultado_pncp"]["estado"] == "indisponivel"
    empty = public["contratacao_detalhes"](reference, numero_item=530)
    assert empty["dados"]["itens"][0]["resultado_pncp"]["estado"] == "vazio"
    assert empty["dados"]["itens"][0]["resultado_pncp"]["resultados"] == []
    assert public["contratacao_detalhes"](reference, numero_item=999)["estado"] == "rejeitado"
    assert public["contratacao_detalhes"](reference, "cursor", numero_item=1)["estado"] == "rejeitado"
    assert tools("ws-foreign")["contratacao_detalhes"](reference, numero_item=1)["estado"] == "rejeitado"
    assert acquisition.result_reads == [
        ("00394411000109-1-000001/2026", "1"),
        ("00394411000109-1-000001/2026", "51"),
        ("00394411000109-1-000001/2026", "530"),
    ]
    assert "histórico" in data["analises_historicas"][0]["texto"]
    assert "privado" not in data["analises_historicas"][0]["texto"]
    origin = {"tipo": "contratacao", "contratacao": reference}
    listed = public["documentos_listar"](origin, None, None, {"limite": 50, "continuacao": None})
    assert listed["dados"]["documentos"] == data["documentos"]
    assert listed["dados"]["colecao"] == data["cobertura_documentos"]
    next_docs = public["documentos_listar"](origin, None, None, {
        "limite": 50, "continuacao": data["cobertura_documentos"]["continuacao"],
    })
    assert len(next_docs["dados"]["documentos"]) == 15
    assert next_docs["dados"]["colecao"]["continuacao"] is None
    cursor = data["cobertura_itens"]["continuacao"]
    all_items = data["itens"]
    while cursor:
        next_items = public["contratacao_detalhes"](reference, cursor)["dados"]
        all_items += next_items["itens"]
        cursor = next_items["cobertura_itens"]["continuacao"]
    assert len(all_items) == 530
    assert all_items[-1]["descricao"] == "Item 530"
    assert len({item["referencia"] for item in all_items}) == 530
    assert tools("ws-foreign")["contratacao_detalhes"](reference)["estado"] == "rejeitado"
    assert tools("ws-foreign")["documentos_listar"](origin, None, None, {"limite": 50, "continuacao": None})["estado"] == "rejeitado"

def test_public_document_reader_pages_continuation_and_archive_members(monkeypatch, tmp_path):
    import zipfile
    from types import SimpleNamespace
    from reportlab.pdfgen import canvas
    from app.procurement import HydrationResult, ResourceKind, ResourceRef, ResourceResult, ResourceState
    from app.procurement.document_sources import DocumentSourceStore
    from app.services.ingestion import IngestionService

    pdf = tmp_path / "edital.pdf"
    writer = canvas.Canvas(str(pdf))
    for page in range(1, 102):
        writer.drawString(30, 780, f"Pagina {page}: especificacao tecnica e condicoes de fornecimento.")
        writer.drawString(30, 760, "Manutencao preventiva e corretiva de elevadores com pecas.")
        writer.showPage()
    writer.save()
    attachment = tmp_path / "anexo.pdf"
    writer = canvas.Canvas(str(attachment))
    writer.drawString(30, 780, "Anexo: manutencao preventiva e corretiva.")
    writer.drawString(30, 760, "Preco unitario R$ 215,00 por mes.")
    writer.showPage()
    writer.save()
    archive = tmp_path / "anexos.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.write(attachment, "pasta/anexo.pdf")

    real_acquisition = get_procurement_acquisition()

    class Acquisition:
        def __getattr__(self, name):
            return getattr(real_acquisition, name)

        def hydrate(self, db, ncp, resources, **kwargs):
            assert not db.in_transaction()
            results = {}
            for resource in resources:
                ref = resource if isinstance(resource, ResourceRef) else ResourceRef(resource)
                if ref.kind == ResourceKind.CONTRATACAO_FILES:
                    data = [{"sequencialDocumento": 1, "titulo": "edital.pdf"},
                            {"sequencialDocumento": 2, "titulo": "anexos.zip"}]
                elif ref.kind == ResourceKind.METADATA:
                    data = {"numeroControlePNCP": ncp}
                else:
                    data = []
                results[ref.key] = ResourceResult(
                    ref=ref, state=ResourceState.FRESH if data else ResourceState.EMPTY, data=data,
                )
            return HydrationResult(numero_controle_pncp=ncp, resources=results)

    acquisition = Acquisition()
    for module in ("app.candidate_dossier.cases", "app.procurement.files", "app.procurement.acquisition"):
        monkeypatch.setattr(f"{module}.get_procurement_acquisition", lambda: acquisition)

    def materialize(self, db, ref, *, max_bytes):
        assert not db.in_transaction()
        return str(pdf if ref.document_id == 1 else archive)

    monkeypatch.setattr("app.procurement.documents.ProcurementDocumentService.materialize_bounded", materialize)
    def contract_page(self, term, **kwargs):
        contract = SimpleNamespace(
            numero_controle_pncp="00394411000109-1-000001/2026",
            title="Elevadores", description="Manutenção de elevadores",
            valorTotalEstimado=1200, valorTotalHomologado=1000,
            orgao_nome="Prefeitura", uf="RJ", data_publicacao_pncp="2026-10-01",
        )
        return {"items": [contract], "raw_count": 1, "has_more": False, "total": 1}

    monkeypatch.setattr(IngestionService, "buscar_pagina_contratacoes", contract_page)
    monkeypatch.setattr("app.hydration_gateway.wake_after_candidate_commit", lambda _: None)
    factory = sessionmaker(bind=create_engine("sqlite:///:memory:"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    with factory() as db:
        db.add(Workspace(id="docs", descricao_necessidade="Elevadores", criterios_json="{}"))
        db.add(Workspace(id="other-docs", descricao_necessidade="Outro", criterios_json="{}"))
        db.commit()
    store = DocumentSourceStore(tmp_path)
    def tools(workspace):
        return {tool.__name__: tool for tool in create_scoped_domain_tools(
            factory, workspace, document_source_store=store)}

    public = tools("docs")
    expanded = public["pncp_expandir"]("elevadores", "contratacoes", "sem_restricao", 1, 5)
    assert expanded["estado"] == "sucesso"
    assert expanded["dados"]["incorporados"] == 1
    reference = expanded["dados"]["referencias"][0]
    details = public["contratacao_detalhes"](reference)
    assert details["estado"] == "sucesso"
    origin = {"tipo": "contratacao", "contratacao": reference}
    listing = public["documentos_listar"](origin, None, None, {"limite": 50, "continuacao": None})
    assert listing["estado"] == "sucesso"
    documents = listing["dados"]["documentos"]
    assert documents == details["dados"]["documentos"]
    edital = next(doc for doc in documents if doc["nome"] == "edital.pdf")
    zip_doc = next(doc for doc in documents if doc["nome"] == "anexos.zip")
    start = public["documento_ler"](edital["referencia"], {"tipo": "inicio"})
    assert start["estado"] == "parcial"
    version = start["dados"]["documento_lido"]
    cursor = start["dados"]["cobertura"]["continuacao"]
    assert cursor
    assert start["dados"]["trechos"][-1]["pagina"] == 100
    search = public["documento_ler"](version, {"tipo": "busca_literal", "texto": "Pagina 101"})
    assert search["estado"] == "parcial"
    assert search["dados"]["trechos"] == []
    continued = public["documento_ler"](version, {"tipo": "continuacao", "continuacao": cursor})
    assert continued["estado"] == "sucesso"
    assert continued["dados"]["documento_lido"] != version
    assert continued["dados"]["documento"]["referencia"] == edital["referencia"]
    assert continued["dados"]["trechos"][0]["pagina"] == 101
    assert "Pagina 101" in continued["dados"]["trechos"][0]["texto"]
    assert public["documento_ler"](continued["dados"]["documento_lido"],
                                  {"tipo": "continuacao", "continuacao": cursor})["estado"] == "rejeitado"
    assert tools("other-docs")["documento_ler"](version, {"tipo": "inicio"})["estado"] == "rejeitado"
    assert tools("other-docs")["documento_ler"](edital["referencia"], {"tipo": "inicio"})["estado"] == "rejeitado"
    assert public["documento_ler"](zip_doc["referencia"], {"tipo": "inicio"})["estado"] == "rejeitado"
    members = public["documentos_listar"](origin, None, zip_doc["referencia"],
                                         {"limite": 50, "continuacao": None})
    assert members["estado"] == "sucesso"
    member = members["dados"]["documentos"][0]
    assert member["nome"] == "pasta/anexo.pdf"
    assert member["disponibilidade"] == "disponivel"
    member_read = public["documento_ler"](member["referencia"], {"tipo": "inicio"})
    assert member_read["estado"] == "sucesso"
    assert member_read["dados"]["documento"]["membro_de"] == zip_doc["referencia"]
    assert "215,00" in member_read["dados"]["trechos"][0]["texto"]
    proof = store.resolve(member_read["dados"]["documento_lido"], workspace_id="docs",
                          passage_ids=[member_read["dados"]["trechos"][0]["referencia"]])
    assert reference == f'@candidate-{proof["candidate_id"]}'
    assert proof["source_document_name"] == "pasta/anexo.pdf"
    assert proof["evidence_page"] == 1


def test_edit_catalog_exposes_archived_sources_without_expanding_read_authority(tmp_path):
    from hashlib import sha256
    from app.db.workspace_models import EntryConfirmationReceipt

    factory = sessionmaker(bind=create_engine(f"sqlite:///{tmp_path / 'edit-catalog.sqlite'}"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    manifest = [
        {"source_id": key, "name": key + ".txt", "type": "text", "role": role,
         "sha256": sha256(key.encode()).hexdigest(), "relative_path": "ws-edit/" + key + ".txt"}
        for key, role in (("a", "reference"), ("b", "reference"), ("import", "items"))
    ]
    criteria = {"entry_reference": {"source_hashes": {row["source_id"]: row["sha256"] for row in manifest}, "selected_source_ids": ["a"]}}
    with factory() as db:
        db.add(Workspace(id="ws-edit", descricao_necessidade="Banco", criterios_json=json.dumps(criteria), active_referential_revision="rev-2"))
        for sequence, selected in ((1, ["a"]), (2, ["b"])):
            snapshot = {"entry_reference": {**criteria["entry_reference"], "selected_source_ids": selected}}
            db.add(ResearchReferentialRevision(workspace_id="ws-edit", revision_id=f"rev-{sequence}", sequence=sequence,
                descricao_necessidade="Banco", criterios_json=json.dumps(snapshot), confirmed_by="test"))
        db.add(EntryConfirmationReceipt(workspace_id="ws-edit", referential_revision="rev-1", preparation_id="prep-edit", idempotency_key_hash="idem-edit", token_hash="token-edit", command_hash="command-edit", snapshot_hash="snapshot-edit", source_manifest_json=json.dumps(manifest), discovery_plan_json="{}"))
        db.commit()
    tools = {tool.__name__: tool for tool in create_scoped_domain_tools(factory, "ws-edit", referential_revision="rev-1")}
    page = {"limite": 50, "continuacao": None}
    regular = tools["documentos_listar"]({"tipo": "referencia"}, None, None, page)
    assert [row["nome"] for row in regular["dados"]["documentos"]] == ["a.txt"]
    catalog = tools["documentos_listar"]({"tipo": "referencia", "catalogo_edicao": True}, None, None, page)
    assert catalog["estado"] == "sucesso", catalog
    rows = catalog["dados"]["documentos"]
    assert [(row["source_id"], row["selecionada"]) for row in rows] == [("a", True), ("b", False)]
    assert all("relative_path" not in row for row in rows)
    assert tools["documento_ler"](rows[1]["referencia"], {"tipo": "inicio"})["estado"] == "rejeitado"


def test_contract_catalog_reference_reads_share_immutable_source_and_passages(monkeypatch, tmp_path):
    from hashlib import sha256
    from types import SimpleNamespace
    from reportlab.pdfgen import canvas
    from app.db.workspace_models import EntryConfirmationReceipt
    from app.procurement.document_sources import DocumentSourceStore

    factory = sessionmaker(bind=create_engine("sqlite:///:memory:"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    storage = tmp_path / "references"
    folder = storage / "ws-reference"
    folder.mkdir(parents=True)
    original_text = "Texto original: banco preto, preservar condições do TR. Preço homologado R$ 215,00 por unidade, quantidade 2, total R$ 430,00."
    text_file = folder / "text.txt"
    text_file.write_text(original_text, encoding="utf-8")
    pdf_file = folder / "TR.pdf"
    writer = canvas.Canvas(str(pdf_file))
    writer.drawString(30, 780, "Page 1: Technical source; black steel, 95 cm, 150 kg.")
    writer.drawString(30, 760, "Technical procurement reference: bench.")
    writer.showPage()
    writer.save()
    manifest = [
        {"source_id": source_id, "name": path.name, "type": kind,
         "relative_path": f"ws-reference/{path.name}", "sha256": sha256(path.read_bytes()).hexdigest()}
        for source_id, path, kind in (("text-1", text_file, "text"), ("pdf-1", pdf_file, "pdf"))
    ]
    criteria = {"entry_reference": {"source_hashes": {row["source_id"]: row["sha256"] for row in manifest}, "itens": [{"descricao": "Banco preto", "unidade": "unidade", "quantidade": 3, "incluir_na_pesquisa": True}]}}
    monkeypatch.setattr("app.workspace_core.referential_sources.ENTRY_REFERENCE_STORAGE_ROOT", storage)
    with factory() as db:
        db.add(Workspace(id="ws-reference", descricao_necessidade="Banco", criterios_json=json.dumps(criteria),
                         active_referential_revision="rev-1"))
        db.add(ResearchReferentialRevision(workspace_id="ws-reference", revision_id="rev-1", sequence=1,
            descricao_necessidade="Banco", criterios_json=json.dumps(criteria), confirmed_by="test"))
        db.add(EntryConfirmationReceipt(workspace_id="ws-reference", referential_revision="rev-1",
            preparation_id="prep-1", idempotency_key_hash="idem", token_hash="token",
            command_hash="command", snapshot_hash="snapshot", source_manifest_json=json.dumps(manifest),
            discovery_plan_json="{}"))
        db.commit()
    store = DocumentSourceStore(tmp_path / "versions")
    confirmed = SimpleNamespace(sessions=factory, workspace_id="ws-reference", original_text=original_text)
    tools = {tool.__name__: tool for tool in create_scoped_domain_tools(
        factory, "ws-reference", referential_revision="rev-1", document_source_store=store)}
    listing = tools["documentos_listar"]({"tipo": "referencia"}, None, None,
                                        {"limite": 50, "continuacao": None})
    assert listing["estado"] == "sucesso"
    text, pdf = (next(doc for doc in listing["dados"]["documentos"] if doc["tipo"] == kind)
                 for kind in ("text", "pdf"))
    result = tools["documento_ler"](text["referencia"], {"tipo": "inicio"})
    assert result["estado"] == "sucesso"
    assert result["dados"]["documento"]["referencia"] == text["referencia"]
    assert result["dados"]["trechos"][0]["texto"] == confirmed.original_text
    assert result["dados"]["trechos"][0]["pagina"] is None
    assert result["dados"]["cobertura"]["cobertura"] == "completa"
    version = result["dados"]["documento_lido"]
    passage = result["dados"]["trechos"][0]["referencia"]
    resolved = store.resolve(version, workspace_id=confirmed.workspace_id, passage_ids=[passage])
    assert resolved["evidence_quote"] == confirmed.original_text
    assert resolved["candidate_id"] is None

    from app.domain.maestro_acervo import reference_item_id
    target = reference_item_id("ws-reference", "rev-1:item:1")
    page = {"limite": 50, "continuacao": None}
    def consult():
        return tools["precos_consultar"]("relatorio", [target], None, None, page, None, True)

    initial = consult()
    assert initial["estado"] == "sucesso", initial
    assert initial["dados"]["relatorios"][0]["estatisticas"]["media"] is None
    fact = {
        "documento": version, "trechos": [passage], "item_fonte": "1",
        "nivel": "item", "descricao": "Banco preto", "base_preco": "homologado",
        "unidade": "unidade", "quantidade": 2, "preco_unitario": 215,
        "preco_total": 430, "data_preco": "2026-11-01",
    }
    rejected = tools["precos_salvar"](registro=dict(operacao="registrar", observacao=fact))
    assert rejected["estado"] == "rejeitado", rejected
    blocker = rejected["impedimentos"][0]
    assert blocker["codigo"] == "source_candidate_mismatch"
    assert "contratação do workspace" in blocker["mensagem"]
    assert "tela Início" in blocker["mensagem"]
    assert consult()["dados"]["observacoes"] == []
    assert tools["documento_ler"](version, {"tipo": "busca_literal", "texto": "inexistente"})["estado"] == "vazio"
    read = tools["documento_ler"](pdf["referencia"], {"tipo": "paginas", "paginas": [1]})
    assert read["estado"] == "sucesso"
    assert read["dados"]["trechos"][0]["pagina"] == 1
    assert "black steel" in read["dados"]["trechos"][0]["texto"]
    assert tools["documento_ler"](read["dados"]["documento_lido"],
                                 {"tipo": "paginas", "paginas": [2]})["estado"] == "rejeitado"
    with confirmed.sessions() as db:
        db.add(Workspace(id="foreign", descricao_necessidade="Outros", criterios_json="{}"))
        db.commit()
    other = {tool.__name__: tool for tool in create_scoped_domain_tools(
        confirmed.sessions, "foreign", document_source_store=store)}
    assert other["documento_ler"](version, {"tipo": "inicio"})["estado"] == "rejeitado"
    assert other["documento_ler"](text["referencia"], {"tipo": "inicio"})["estado"] == "rejeitado"

def test_pncp_expansion_preserves_source_provenance_and_reconciles_turn(monkeypatch):
    from types import SimpleNamespace
    from app.db.workspace_models import WorkspaceExpansionReceipt
    from app.domain.tools import InvestigationToolContext
    from app.services.ingestion import IngestionService

    factory = sessionmaker(bind=create_engine("sqlite:///:memory:"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    with factory() as db:
        db.add(Workspace(id="expansion", descricao_necessidade="Água", criterios_json="{}"))
        db.commit()

    identity = "00394411000109-1-000001/2026"
    ata_identity = f"{identity}-000001"
    contract = SimpleNamespace(
        numero_controle_pncp=identity, title="Água mineral", description="Água mineral",
        valorTotalEstimado=1000, valorTotalHomologado=800, orgao_nome="Prefeitura",
        uf="RJ", data_publicacao_pncp="2026-10-01",
    )
    ata = SimpleNamespace(
        numero_controle_pncp_ata=ata_identity, numero_controle_pncp_compra=identity,
        numero_ata="ARP 1/2026", objeto="Água mineral", orgao_nome="Prefeitura", uf="RJ",
    )
    calls = []

    def contracts(self, term, **kwargs):
        calls.append(("contratacoes", term, kwargs))
        return {"items": [contract], "raw_count": 1, "has_more": True, "total": 9}

    def atas(self, **kwargs):
        calls.append(("atas", kwargs))
        return {"items": [ata], "raw_count": 1, "filtered_count": 1, "has_more": False, "total": 1}

    monkeypatch.setattr(IngestionService, "buscar_pagina_contratacoes", contracts)
    monkeypatch.setattr(IngestionService, "buscar_pagina_atas_rp", atas)
    monkeypatch.setattr("app.hydration_gateway.wake_after_candidate_commit", lambda _: None)

    def tools(turn):
        return {tool.__name__: tool for tool in create_scoped_domain_tools(
            factory, "expansion",
            investigation_context=InvestigationToolContext(trigger_ref=turn),
        )}

    args = dict(consulta="água", origem="ambas", valor_informado="sem_restricao",
                pagina=1, tamanho_pagina=5, alvo=None, filtros=None)
    preview = tools("preview")["pncp_expandir"](**args, incorporar=False)
    assert preview["estado"] == "sucesso"
    assert preview["dados"]["consultados"] == 2
    assert preview["dados"]["incorporados"] == 0
    assert preview["dados"]["referencias"] == []
    assert all(row["referencia"] is None for row in preview["dados"]["resultados"])
    with factory() as db:
        assert db.query(WorkspaceCandidate).count() == 0
        assert db.query(WorkspaceExpansionReceipt).count() == 1

    result = tools("write")["pncp_expandir"](**args)
    assert result["estado"] == "sucesso", result
    assert result["dados"]["incorporados"] == 2
    assert result["dados"]["proxima_pagina"] == 2
    assert result["dados"]["fontes"][0]["continuacao"] == "2"
    assert result["dados"]["fontes"][1]["continuacao"] is None
    assert result["dados"]["workspace_alterado"] is True
    assert calls[2][2]["tamanho_pagina"] == 5
    assert calls[3][1]["somente_vigentes"] is True
    candidate_ref, ata_ref = result["dados"]["referencias"]
    assert ata_ref == f"@ata-{ata_identity}"
    assert result["dados"]["resultados"][1]["contratacao"] == candidate_ref
    assert set(result["recibo"]["criados"]) == {candidate_ref, ata_ref}

    with factory() as db:
        assert db.query(WorkspaceCandidate).count() == 1
        assert db.query(CandidateDiscoveryOccurrence).count() == 2
    assert tools("write")["pncp_expandir"](**args) == result
    assert len(calls) == 4
    duplicate = tools("another-turn")["pncp_expandir"](**args)
    assert duplicate["dados"]["incorporados"] == 0, (duplicate, result, calls)
    assert duplicate["dados"]["ja_existentes"] == 2
    assert duplicate["dados"]["workspace_alterado"] is False
    assert len(calls) == 6

    listar = tools("read")["contratacoes_listar"]
    assert listar("atas", None, None, {"limite": 5, "continuacao": None})["dados"]["itens"][0]["referencia"] == ata_ref
    with factory() as db:
        assert db.query(WorkspaceCandidate).count() == 1
        assert db.query(CandidateDiscoveryOccurrence).count() == 2
        assert db.query(WorkspaceExpansionReceipt).count() == 3

    def fail_atas(self, **kwargs):
        raise RuntimeError("controlled provider failure")

    monkeypatch.setattr(IngestionService, "buscar_pagina_atas_rp", fail_atas)
    partial = tools("partial")["pncp_expandir"](**args)
    assert partial["estado"] == "parcial"
    assert partial["dados"]["fontes"][1]["estado"] == "erro"
    assert partial["recibo"]["falhas"][0]["codigo"] == "pncp_indisponivel"
    assert tools("partial")["pncp_expandir"](**args) == partial


def test_pncp_expansion_requires_actual_homologated_route_for_target(monkeypatch):
    from app.domain.tools import InvestigationToolContext
    from app.services.ingestion import IngestionService
    from app.price_research.search_state import PriceSearchState

    factory = sessionmaker(bind=create_engine("sqlite:///:memory:"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    criteria = {"entry_reference": {"itens": [
        {"numero": "1", "descricao": "Elevador", "unidade": "mês", "quantidade": 12},
    ]}}
    with factory() as db:
        db.add(Workspace(id="target", descricao_necessidade="Elevadores",
                         criterios_json=json.dumps(criteria), modo_operacao="pesquisa_precos",
                         active_referential_revision="rev-1"))
        db.add(ResearchReferentialRevision(
            workspace_id="target", revision_id="rev-1", sequence=1,
            descricao_necessidade="Elevadores", criterios_json=json.dumps(criteria),
            confirmed_by="test",
        ))
        db.commit()
    calls = []

    def empty_contracts(self, term, **kwargs):
        calls.append(kwargs)
        return {"items": [], "raw_count": 0, "has_more": False, "total": 0}

    def fail_contracts(self, term, **kwargs):
        raise RuntimeError("controlled provider failure")

    def tools(turn):
        return {tool.__name__: tool for tool in create_scoped_domain_tools(
            factory, "target",
            investigation_context=InvestigationToolContext(trigger_ref=turn),
        )}

    reference = tools("read")["itens_referencia_listar"](
        None, None, {"limite": 5, "continuacao": None}
    )["dados"]["itens"][0]["referencia"]
    args = dict(consulta="elevador", origem="contratacoes", pagina=1,
                tamanho_pagina=5, alvo=reference, filtros=None)
    expand = tools("estimated")["pncp_expandir"]
    assert expand(**args, valor_informado="estimado")["estado"] == "rejeitado"
    assert calls == []
    monkeypatch.setattr(IngestionService, "buscar_pagina_contratacoes", fail_contracts)
    assert tools("failed")["pncp_expandir"](**args, valor_informado="homologado")["estado"] == "erro"
    assert expand(**args, valor_informado="estimado")["estado"] == "rejeitado"
    monkeypatch.setattr(IngestionService, "buscar_pagina_contratacoes", empty_contracts)
    assert tools("homologated")["pncp_expandir"](**args, valor_informado="homologado")["estado"] == "vazio"
    assert calls[0]["status"] == "encerradas"
    assert expand(**args, valor_informado="estimado")["estado"] == "vazio"
    assert calls[1]["status"] == "todos"
    with factory() as db:
        from app.db.price_evidence_models import PriceSearchReceipt
        receipts = db.query(PriceSearchReceipt).filter_by(workspace_id="target").all()
        assert len(receipts) == 2
        assert PriceSearchState.estimated_supplement_authorized(
            db, "target", "rev-1", receipts[0].reference_target_key
        )


@pytest.mark.asyncio
async def test_acervo_contracts_are_published_and_executed_by_native_agy(tmp_path):
    from google.antigravity.connections.local.interactions_config_converter import (
        callable_to_function_tool_dict,
    )
    from google.antigravity.tools.tool_runner import ToolRunner
    from jsonschema import Draft202012Validator
    from app.domain.maestro_tool_schema import tool_schema
    from app.domain.agent_contract import AgentInputContext
    from app.services.maestro_agent import MaestroAgentService

    factory = sessionmaker(bind=create_engine(f"sqlite:///{tmp_path / 'tools.sqlite'}"),
                           expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    with factory() as db:
        db.add(Workspace(id="agy", descricao_necessidade="Água", criterios_json="{}"))
        db.commit()

    service = MaestroAgentService(llm=object(), session_factory=factory)
    context = AgentInputContext(
        workspace_id="agy", workspace_type="benchmarking", descricao_necessidade="Água",
        criterios={}, maestro_instructions="", user_message="Consulte.",
    )
    public = service._create_isolated_domain_tools(factory, context, ExecutionContext.system("agy"))
    runner = ToolRunner(public)
    assert set(runner.tool_names) == {
        "contratacoes_listar", "contratacao_detalhes", "itens_referencia_listar",
        "documentos_listar", "documento_ler", "pncp_expandir",
        "pergunta_iniciar", "progresso_consultar", "progresso_registrar", "pergunta_concluir",
        "precos_consultar", "precos_salvar",
        "precos_observacao_excluir_registro_indevido",
        "criterios_analise_consultar", "criterios_analise_salvar",
    }
    for name in runner.tool_names:
        declaration = callable_to_function_tool_dict(runner.get_public_callable(name), runner)
        assert declaration["name"] == name
        assert declaration["description"].strip()
        schema = declaration["parameters"]
        Draft202012Validator.check_schema(schema)
        assert schema["additionalProperties"] is False
        assert set(schema["properties"]) == set(tool_schema(name)["properties"])
        canonical = tool_schema(name)
        nullable = {
            key for key, field in canonical["properties"].items()
            if any(branch.get("type") == "null" for branch in field.get("anyOf", []))
        }
        assert set(schema.get("required", [])) == set(canonical.get("required", [])) - nullable

    response = await runner.execute(
        "contratacoes_listar", visao="contratacoes", busca=None, filtros=None,
        pagina={"limite": 5, "continuacao": None},
    )
    assert response["estado"] == "vazio", response
    Draft202012Validator(tool_schema("contratacoes_listar", "output")).validate(response)
    omitted = await runner.execute(
        "contratacoes_listar", visao="contratacoes",
        pagina={"limite": 5, "continuacao": None},
    )
    assert omitted == response
    empty_search = await runner.execute(
        "contratacoes_listar", visao="contratacoes", busca="",
        pagina={"limite": 5, "continuacao": None},
    )
    assert empty_search == response
    provider_null = await runner.execute(
        "contratacoes_listar", visao="contratacoes",
        pagina={"limite": 5, "continuacao": "None"},
    )
    assert provider_null == response
    invalid = await runner.execute(
        "contratacoes_listar", visao="contratacoes", busca=None, filtros=None,
        pagina={"limite": 5, "continuacao": None}, workspace_id="foreign",
    )
    assert invalid["estado"] == "rejeitado", invalid
    Draft202012Validator(tool_schema("contratacoes_listar", "output")).validate(invalid)


def test_expansion_reports_unreadable_hits_without_losing_valid_results(monkeypatch):
    from types import SimpleNamespace
    from app.services.ingestion import IngestionService

    factory = sessionmaker(bind=create_engine("sqlite:///:memory:"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    with factory() as db:
        db.add(Workspace(id="partial", descricao_necessidade="Água", criterios_json="{}"))
        db.commit()

    identity = "00394411000109-1-000001/2026"
    valid = SimpleNamespace(
        numero_controle_pncp=identity, title="Água mineral", description="Água mineral",
        valorTotalEstimado=1000, valorTotalHomologado=800, orgao_nome="Prefeitura",
        uf="RJ", data_publicacao_pncp="2026-10-01",
    )

    def page(self, term, **kwargs):
        return {"items": [SimpleNamespace(), valid], "item_positions": [1, 2],
                "raw_count": 2, "has_more": False, "total": None}

    monkeypatch.setattr(IngestionService, "buscar_pagina_contratacoes", page)
    monkeypatch.setattr("app.hydration_gateway.wake_after_candidate_commit", lambda _: None)
    expand = next(tool for tool in create_scoped_domain_tools(factory, "partial")
                  if tool.__name__ == "pncp_expandir")
    result = expand("água", "contratacoes", "sem_restricao", 1, 5, None, None)
    assert result["estado"] == "parcial"
    assert result["dados"]["consultados"] == 2
    assert result["dados"]["incorporados"] == 1
    assert result["dados"]["proxima_pagina"] == 2
    assert result["dados"]["fontes"][0]["impedimentos"][0]["codigo"] == "registros_nao_interpretados"
    with factory() as db:
        occurrence = db.query(CandidateDiscoveryOccurrence).one()
        assert occurrence.source_rank == 2


def test_expansion_authorization_precedes_external_acquisition(monkeypatch):
    from app.db.workspace_models import WorkspaceExpansionReceipt
    from app.services.ingestion import IngestionService
    from app.workspace_core.execution import AuthorizationDenied

    factory = sessionmaker(bind=create_engine("sqlite:///:memory:"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    with factory() as db:
        db.add(Workspace(id="denied-expansion", descricao_necessidade="Água", criterios_json="{}"))
        db.commit()

    class DenyExpansion(PermitAllAuthorizationPolicy):
        def authorize(self, context, *, action, **kwargs):
            if action == "workspace.candidates.discover":
                raise AuthorizationDenied("Expansão não autorizada")

    def unexpected_acquisition(*args, **kwargs):
        pytest.fail("PNCP was contacted before expansion authorization")

    monkeypatch.setattr(IngestionService, "buscar_pagina_contratacoes", unexpected_acquisition)
    expand = next(tool for tool in create_scoped_domain_tools(
        factory, "denied-expansion",
        authorization_policy=DenyExpansion(),
    ) if tool.__name__ == "pncp_expandir")
    with pytest.raises(AuthorizationDenied, match="Expansão não autorizada"):
        expand("água", "contratacoes", "sem_restricao", 1, 5, None, None)
    with factory() as db:
        assert db.query(WorkspaceCandidate).count() == 0
        assert db.query(WorkspaceExpansionReceipt).count() == 0


def test_historical_reference_items_are_explicit_and_do_not_rebind_the_turn():
    factory = sessionmaker(bind=create_engine("sqlite:///:memory:"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    with factory() as db:
        db.add_all([
            Workspace(id="history", descricao_necessidade="Banco novo", criterios_json="{}", active_referential_revision="rev-2"),
            Workspace(id="foreign", descricao_necessidade="Outro", criterios_json="{}"),
        ])
        for sequence, description, quantity in ((1, "Banco antigo", 2), (2, "Banco novo", 5)):
            criteria = {"entry_reference": {"itens": [
                {"item_key": "stable-a", "numero": "1", "descricao": description, "unidade": "UN", "quantidade": quantity},
                {"item_key": "stable-b", "numero": "2", "descricao": "Suporte", "unidade": "UN", "quantidade": 1},
            ]}}
            db.add(ResearchReferentialRevision(workspace_id="history", revision_id=f"rev-{sequence}", sequence=sequence,
                descricao_necessidade=description, criterios_json=json.dumps(criteria), confirmed_by="test"))
        db.add(ResearchReferentialRevision(workspace_id="foreign", revision_id="foreign-only", sequence=1,
            descricao_necessidade="Segredo", criterios_json="{}", confirmed_by="test"))
        db.commit()
    read = next(tool for tool in create_scoped_domain_tools(factory, "history", referential_revision="rev-2")
                if tool.__name__ == "itens_referencia_listar")
    page = {"limite": 1, "continuacao": None}
    previous = read(None, None, page, revisao="rev-1")
    assert previous["estado"] == "sucesso", previous
    assert previous["dados"]["revisao"] == "rev-1"
    assert previous["dados"]["orientacoes"]["objeto"] == "Banco antigo"
    old_item = previous["dados"]["itens"][0]
    assert (old_item["item_key"], old_item["descricao"], old_item["quantidade"]) == ("stable-a", "Banco antigo", 2)
    cursor = previous["dados"]["colecao"]["continuacao"]
    assert read(None, None, {**page, "continuacao": cursor}, revisao="rev-1")["dados"]["itens"][0]["descricao"] == "Suporte"
    assert read(None, None, {**page, "continuacao": cursor})["estado"] == "rejeitado"
    current = read(None, None, page)
    assert current["dados"]["revisao"] == "rev-2"
    assert current["dados"]["itens"][0]["quantidade"] == 5
    assert current["dados"]["itens"][0]["referencia"] != old_item["referencia"]
    assert read(None, None, page, revisao="foreign-only")["estado"] == "rejeitado"


def test_historical_referential_sources_can_be_listed_and_read_without_rebinding(monkeypatch, tmp_path):
    from hashlib import sha256
    from app.db.workspace_models import EntryConfirmationReceipt
    from app.procurement.document_sources import DocumentSourceStore

    factory = sessionmaker(bind=create_engine(f"sqlite:///{tmp_path / 'history-sources.sqlite'}"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    storage = tmp_path / "entry"
    folder = storage / "history-sources"
    folder.mkdir(parents=True)
    manifest = []
    for key, content in (("old", "Objeto antigo: banco com encosto."), ("new", "Objeto novo: banco sem encosto.")):
        path = folder / f"{key}.txt"
        path.write_text(content, encoding="utf-8")
        manifest.append({"source_id": key, "name": path.name, "type": "text", "role": "reference",
                         "relative_path": f"history-sources/{path.name}", "sha256": sha256(path.read_bytes()).hexdigest()})
    monkeypatch.setattr("app.workspace_core.referential_sources.ENTRY_REFERENCE_STORAGE_ROOT", storage)
    with factory() as db:
        db.add(Workspace(id="history-sources", descricao_necessidade="Novo", criterios_json="{}", active_referential_revision="rev-2"))
        for sequence, selected in ((1, "old"), (2, "new")):
            criteria = {"entry_reference": {"source_hashes": {row["source_id"]: row["sha256"] for row in manifest},
                                            "selected_source_ids": [selected]}}
            db.add(ResearchReferentialRevision(workspace_id="history-sources", revision_id=f"rev-{sequence}", sequence=sequence,
                descricao_necessidade=selected, criterios_json=json.dumps(criteria), confirmed_by="test"))
        db.add(EntryConfirmationReceipt(workspace_id="history-sources", referential_revision="rev-1",
            preparation_id="prep-history", idempotency_key_hash="idem-history", token_hash="token-history",
            command_hash="command-history", snapshot_hash="snapshot-history", source_manifest_json=json.dumps(manifest), discovery_plan_json="{}"))
        db.commit()
    tools = {tool.__name__: tool for tool in create_scoped_domain_tools(factory, "history-sources", referential_revision="rev-2",
                 document_source_store=DocumentSourceStore(tmp_path / "versions"))}
    page = {"limite": 50, "continuacao": None}
    old = tools["documentos_listar"]({"tipo": "referencia", "revisao": "rev-1"}, None, None, page)
    assert old["estado"] == "sucesso", old
    assert old["dados"]["revisao"] == "rev-1"
    assert [row["nome"] for row in old["dados"]["documentos"]] == ["old.txt"]
    ref = old["dados"]["documentos"][0]["referencia"]
    current = tools["documentos_listar"]({"tipo": "referencia"}, None, None, page)
    assert current["dados"]["revisao"] == "rev-2"
    assert [row["nome"] for row in current["dados"]["documentos"]] == ["new.txt"]
    assert tools["documento_ler"](ref, {"tipo": "inicio"})["estado"] == "rejeitado"
    historical = tools["documento_ler"](ref, {"tipo": "inicio"}, revisao="rev-1")
    assert historical["estado"] == "sucesso", historical
    assert historical["dados"]["trechos"][0]["texto"] == "Objeto antigo: banco com encosto."
    version = historical["dados"]["documento_lido"]
    assert tools["documento_ler"](version, {"tipo": "inicio"})["estado"] == "sucesso"
    assert tools["documento_ler"](version, {"tipo": "inicio"}, revisao="rev-2")["estado"] == "rejeitado"
    assert tools["documento_ler"](current["dados"]["documentos"][0]["referencia"], {"tipo": "inicio"}, revisao="rev-1")["estado"] == "rejeitado"
    assert tools["documentos_listar"]({"tipo": "referencia", "revisao": "unknown"}, None, None, page)["estado"] == "rejeitado"
    assert tools["documentos_listar"]({"tipo": "referencia", "revisao": "rev-1", "catalogo_edicao": True}, None, None, page)["estado"] == "rejeitado"


def test_price_read_remains_bound_to_admitted_revision_after_confirmation():
    from app.domain.maestro_acervo import reference_item_id

    factory = sessionmaker(bind=create_engine("sqlite:///:memory:"), expire_on_commit=False)
    Base.metadata.create_all(factory.kw["bind"])
    with factory() as db:
        db.add(Workspace(id="price-history", descricao_necessidade="Banco novo", criterios_json="{}", active_referential_revision="rev-2"))
        for sequence, quantity in ((1, 2), (2, 5)):
            criteria = {"entry_reference": {"itens": [{"item_key": "stable-a", "numero": "1", "descricao": "Banco",
                "unidade": "UN", "quantidade": quantity, "incluir_na_pesquisa": True}]}}
            db.add(ResearchReferentialRevision(workspace_id="price-history", revision_id=f"rev-{sequence}", sequence=sequence,
                descricao_necessidade="Banco", criterios_json=json.dumps(criteria), confirmed_by="test"))
        db.commit()
    old = {tool.__name__: tool for tool in create_scoped_domain_tools(factory, "price-history", referential_revision="rev-1")}
    current = {tool.__name__: tool for tool in create_scoped_domain_tools(factory, "price-history", referential_revision="rev-2")}
    query = dict(visao="relatorio", alvos=None, contratacao=None, observacao=None,
                 pagina={"limite": 50, "continuacao": None}, transformacao=None, incluir_historico=True)
    previous = old["precos_consultar"](**query)
    assert previous["estado"] != "rejeitado", previous
    assert previous["dados"]["revisao"] == "rev-1"
    assert previous["dados"]["relatorios"][0]["quantidade_confirmada"] == 2
    assert previous["dados"]["alvos"][0]["alvo"] == reference_item_id("price-history", "rev-1:item:1")
    assert any("rev-2" in warning for warning in previous["dados"]["avisos"])
    fresh = current["precos_consultar"](**query)
    assert fresh["dados"]["revisao"] == "rev-2"
    assert fresh["dados"]["relatorios"][0]["quantidade_confirmada"] == 5
    assert old["precos_consultar"](**{**query, "alvos": [reference_item_id("price-history", "rev-2:item:1")]})["estado"] == "rejeitado"
