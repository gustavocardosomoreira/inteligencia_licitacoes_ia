"""Import and lifecycle contracts; these tests do not establish LLM interpretation quality."""

from io import BytesIO
from types import SimpleNamespace

from openpyxl import Workbook
import pytest

from app.api.entry_preparation_endpoints import get_entry_preparation_agent
from app.entry_preparation import EntryPreparationStore
from app.entry_preparation.agent import AgyEntryPreparationAgent, _proposal_tool_input_schema
from app.entry_preparation.cases import EntryPreparationCases
from app.entry_preparation.item_table import ItemTableError, read_item_table
from app.entry_preparation.proposal import EntryProposal, EntryProposalValidationError
from app.workspace_core import ExecutionContext, PermitAllAuthorizationPolicy
from main import app
from tests.test_entry_preparations_174 import (
    client, _create, _sse_events, _price_proposal, _RecordingBridge,
    _RecordingAgyAgent, _EmptyChunks, _pdf_bytes,
)


HEADER = "Item;Descrição;Unidade;Quantidade"


def csv_table(tmp_path, text):
    path = tmp_path / "itens.csv"
    path.write_text(text, encoding="utf-8-sig", newline="")
    return read_item_table(path, path.name)


@pytest.mark.parametrize("separator", [",", ";"])
def test_csv_preserves_rows_hierarchy_multiline_text_and_ignores_extra_columns(tmp_path, separator):
    text = '\n ITEM ; Descrição ;UNIDADE;Quantidade;Outra\n1.10;"Aço, preto\n95 cm";UN;"1.000,50";ignorar\n1.10;Mesa;; ;extra\n;;;;somente extra\n'
    if separator == ",":
        text = text.replace(";", ",")
    result = csv_table(tmp_path, text)
    assert result["items"] == [
        {"numero": "1.10", "descricao": "Aço, preto\n95 cm", "unidade": "UN", "quantidade": 1000.5, "incluir_na_pesquisa": True},
        {"numero": "1.10", "descricao": "Mesa", "unidade": None, "quantidade": None, "incluir_na_pesquisa": True},
    ]
    assert len(result["warnings"]) == 3


@pytest.mark.parametrize("suffix", ["csv", "xlsx"])
def test_optional_search_column_controls_inclusion_without_inferring_official_basis(tmp_path, suffix):
    rows = [
        ["Item", "Descrição", "Unidade", "Quantidade", " PeSqUiSaR ", "Extra"],
        ["1", "Serviço SINAPI 12345", "UN", 1, " NÃO ", "ignorar"],
        ["2", "Mesa", "UN", 2, " sIM ", "ignorar"],
        ["3", "Cadeira", "UN", 3, "", "ignorar"],
        ["", "", "", "", "Não", "somente extra"],
    ]
    path = tmp_path / f"itens.{suffix}"
    if suffix == "csv":
        path.write_text("\n".join(";".join(map(str, row)) for row in rows), encoding="utf-8")
    else:
        workbook = Workbook()
        for row in rows:
            workbook.active.append(row)
        workbook.save(path)
    items = read_item_table(path, path.name)["items"]
    assert [item["incluir_na_pesquisa"] for item in items] == [False, True, True]
    assert items[0]["descricao"] == "Serviço SINAPI 12345"


def test_invalid_search_value_and_duplicate_header_are_rejected(tmp_path):
    with pytest.raises(ItemTableError) as info:
        csv_table(tmp_path, HEADER + ";Pesquisar\n1;Mesa;UN;1;Talvez")
    assert info.value.field_errors == [{
        "field": "linha.2.Pesquisar", "message": "use Sim ou Não; vazio significa Sim",
    }]
    with pytest.raises(ItemTableError):
        csv_table(tmp_path, HEADER + ";Pesquisar; PESQUISAR \n1;Mesa;UN;1;Sim;Não")


def test_xlsx_search_formulas_are_not_evaluated(tmp_path):
    workbook = Workbook()
    workbook.active.append(["Item", "Descrição", "Unidade", "Quantidade", "Pesquisar"])
    workbook.active.append(["1", "Mesa", "UN", 1, '=IF(1=1,"Sim","Não")'])
    path = tmp_path / "itens.xlsx"
    workbook.save(path)
    with pytest.raises(ItemTableError, match="fórmulas"):
        read_item_table(path, path.name)


@pytest.mark.parametrize("quantity,expected", [
    ("10", 10), ("1.000", 1000), ("1.000,50", 1000.5), ("0,5", .5), ("", None),
])
def test_csv_quantities_use_brazilian_format(tmp_path, quantity, expected):
    result = csv_table(tmp_path, HEADER + f"\n1;Mesa;UN;{quantity}")
    assert result["items"][0]["quantidade"] == expected


@pytest.mark.parametrize("row", [
    ";Mesa;UN;1", "1;;UN;1", "A-03;Mesa;UN;1", "1;Mesa;UN;0",
    "1;Mesa;UN;-1", "1;Mesa;UN;NaN", "1;Mesa;UN;1.5", "1;Mesa;UN;1,234.5",
])
def test_invalid_row_is_rejected_with_location(tmp_path, row):
    with pytest.raises(ItemTableError) as info:
        csv_table(tmp_path, HEADER + "\n" + row)
    assert info.value.field_errors[0]["field"].startswith("linha.2.")


@pytest.mark.parametrize("header", [
    "Item;Descrição;Unidade", "Item;Descrição;Descrição;Unidade;Quantidade",
    "Título da relação", "Item;Descricao;Unidade;Quantidade",
])
def test_wrong_or_ambiguous_header_is_not_guessed(tmp_path, header):
    with pytest.raises(ItemTableError):
        csv_table(tmp_path, header + "\n1;Mesa;UN;1")


def test_xlsx_uses_first_sheet_and_keeps_numeric_quantity_and_formatted_item(tmp_path):
    workbook = Workbook()
    first = workbook.active
    first.append([None])
    first.append(["Quantidade", "Descrição", "Item", "Unidade", "Extra"])
    first.append([1.5, "Texto completo\n95 cm", 1.1, "UN", "=1+1"])
    first["C3"].number_format = "0.00"
    second = workbook.create_sheet("Ignorada")
    second.append(["qualquer conteúdo"])
    path = tmp_path / "itens.xlsx"
    workbook.save(path)
    result = read_item_table(path, path.name)
    assert result["items"][0] == {
        "numero": "1.10", "descricao": "Texto completo\n95 cm", "unidade": "UN", "quantidade": 1.5, "incluir_na_pesquisa": True,
    }
    first["B3"] = "=1+1"
    workbook.save(path)
    with pytest.raises(ItemTableError, match="fórmulas"):
        read_item_table(path, path.name)


def test_xlsx_does_not_choose_later_valid_sheet(tmp_path):
    workbook = Workbook()
    workbook.active.append(["Título"])
    sheet = workbook.create_sheet("Itens")
    sheet.append(["Item", "Descrição", "Unidade", "Quantidade"])
    sheet.append(["1", "Mesa", "UN", 1])
    path = tmp_path / "itens.xlsx"
    workbook.save(path)
    with pytest.raises(ItemTableError):
        read_item_table(path, path.name)


def test_replacement_is_atomic_and_uses_existing_storage_limits(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "store", max_session_files=1)
    preparation, _ = store.create(mode="pesquisa_precos", text="")
    original = store.add_file(preparation, filename="a.csv", role="items",
                              fileobj=BytesIO((HEADER + "\n1;Mesa;UN;2").encode()))
    version = preparation.version
    with pytest.raises(ItemTableError):
        store.add_file(preparation, filename="bad.csv", role="items", fileobj=BytesIO(b"bad"))
    assert preparation.sources == [original]
    assert original.path.exists() and preparation.version == version
    replacement = store.add_file(preparation, filename="b.csv", role="items",
                                 fileobj=BytesIO((HEADER + "\n2.1;Cadeira;UN;3").encode()))
    assert preparation.sources == [replacement]
    assert not original.path.exists()
    store.close()


class MetadataAgent(_RecordingAgyAgent):
    async def chat(self, prompt):
        tools = {tool.__name__: tool for tool in self.config.tools}
        assert "solicitar_tabela_itens" not in tools
        schema = _proposal_tool_input_schema(imported_items=True)
        assert "itens" not in schema["properties"]["proposta"]["properties"]
        assert "lacunas" in schema["properties"]["proposta"]["properties"]
        assert "lacunas documentais" in self.config.system_instructions
        proposal = _price_proposal()
        proposal.pop("itens")
        proposal.pop("lacunas")
        assert tools["publicar_proposta"](proposta=proposal)["status"] == "ok"
        return SimpleNamespace(chunks=_EmptyChunks())


def test_public_api_imports_220_rows_without_model_retranscription(client):
    created = _create(client, text="")
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    csv = HEADER + "\n" + "\n".join(f"{i};Descrição completa {i};UN;{i}" for i in range(1, 221))
    upload = client.post(url + "/files", headers=headers, data={"role": "items"},
                         files={"files": ("itens.csv", csv.encode(), "text/csv")})
    assert upload.status_code == 201, upload.text
    agent = AgyEntryPreparationAgent(bridge_factory=_RecordingBridge, agent_factory=MetadataAgent)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        turn = client.post(url + "/turns", headers=headers,
                           json={"expected_version": upload.json()["version"]})
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
    events = _sse_events(turn)
    assert events[-1][1]["status"] == "completed", events
    proposal = next(data["proposal"] for name, data in events if name == "proposal")
    assert len(proposal["itens"]) == 220
    for index, item in enumerate(proposal["itens"], start=1):
        assert item["numero"] == str(index)
        assert item["descricao"] == f"Descrição completa {index}"
        assert item["quantidade"] == index
        assert "especificacao" not in item
    assert proposal["lacunas"] == []


class ComplexAgent(_RecordingAgyAgent):
    async def chat(self, prompt):
        tools = {tool.__name__: tool for tool in self.config.tools}
        assert tools["solicitar_tabela_itens"]()["status"] == "ok"
        return SimpleNamespace(chunks=_EmptyChunks())


def test_complex_input_returns_normal_table_required_state_without_proposal(client):
    created = _create(client)
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    agent = AgyEntryPreparationAgent(bridge_factory=_RecordingBridge, agent_factory=ComplexAgent)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        events = _sse_events(client.post(url + "/turns", headers=headers,
                                         json={"expected_version": created["version"]}))
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
    assert [name for name, _ in events] == ["status", "table_required", "terminal"]
    assert events[-1][1]["status"] == "completed"
    snapshot = client.get(url, headers=headers).json()
    assert snapshot["table_required"] and snapshot["proposal"] is None
    assert snapshot["texto"] == created["texto"]


def test_table_request_during_reinterpretation_preserves_human_context_and_imports_new_rows(client):
    created = _create(client)
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    agent = AgyEntryPreparationAgent(bridge_factory=_RecordingBridge, agent_factory=_RecordingAgyAgent)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        initial = _sse_events(client.post(url + "/turns", headers=headers,
                                          json={"expected_version": created["version"]}))
        reviewed = next(data["proposal"] for name, data in initial if name == "proposal")
        version = reviewed.pop("version")
        reviewed["objeto"] = "Objeto corrigido pelo usuário."
        reviewed["itens"][0]["quantidade"] = 99
        reviewed["intencao_inicial"] = "Comparar requisitos de fornecimento."
        agent = AgyEntryPreparationAgent(bridge_factory=_RecordingBridge, agent_factory=ComplexAgent)
        events = _sse_events(client.post(url + "/turns", headers=headers, json={
            "expected_version": version, "proposal": reviewed, "mensagem": "Considere a relação extensa.",
        }))
        assert [name for name, _ in events] == ["status", "table_required", "terminal"]
        pending = client.get(url, headers=headers).json()
        assert pending["table_required"] and not pending["proposal_confirmable"]
        assert pending["proposal"]["objeto"] == "Objeto corrigido pelo usuário."
        assert pending["proposal"]["itens"][0]["quantidade"] == 99
        assert pending["proposal"]["intencao_inicial"] == "Comparar requisitos de fornecimento."
        # A retained stale proposal cannot be promoted through a manual save or terms-only turn.
        manual = client.put(url + "/proposal", headers=headers, json={
            "expected_version": pending["version"], "proposal": reviewed, "termos_busca_revisados": True,
        })
        assert manual.status_code == 422 and manual.json()["detail"]["code"] == "table_required"
        terms = client.post(url + "/turns", headers=headers, json={
            "expected_version": pending["version"], "proposal": reviewed, "search_terms_only": True,
        })
        assert terms.status_code == 422 and terms.json()["detail"]["code"] == "table_required"
        upload = client.post(url + "/files", headers=headers, data={"role": "items"}, files={
            "files": ("itens.csv", (HEADER + "\n1;Cadeira;UN;8").encode(), "text/csv"),
        })
        assert upload.status_code == 201, upload.text
        result = upload.json()["proposal"]
        assert result["objeto"] == "Objeto corrigido pelo usuário."
        assert result["intencao_inicial"] == "Comparar requisitos de fornecimento."
        assert [(row["descricao"], row["quantidade"]) for row in result["itens"]] == [("Cadeira", 8)]
        assert result["itens"][0]["source_refs"] == [upload.json()["sources"][0]["source_id"]]
        after = client.get(url, headers=headers).json()
        assert not after["table_required"] and not after["proposal_confirmable"]
        assert after["terms_need_review"]
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)


@pytest.mark.parametrize("count,accepted", [(15, True), (16, False)])
def test_proposal_limit_without_table(tmp_path, count, accepted):
    store = EntryPreparationStore(root_dir=tmp_path / "store")
    cases = EntryPreparationCases(store, PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(None, subject="test")
    preparation, token = cases.create(context, mode="pesquisa_precos", text="itens")
    claim = cases.claim_turn(context, preparation.preparation_id, token, expected_version=1, message="")
    payload = _price_proposal()
    template = payload["itens"][0]
    payload["itens"] = [dict(template, numero=str(i), item_key=f"row-{i}") for i in range(1, count + 1)]
    if accepted:
        assert len(cases.validate_turn_proposal(claim, payload)["itens"]) == 15
    else:
        with pytest.raises(EntryProposalValidationError, match="15"):
            cases.validate_turn_proposal(claim, payload)
    store.close()


@pytest.mark.parametrize("save_first", [False, True])
def test_human_proposal_can_exceed_extraction_limit_on_reinterpretation(tmp_path, save_first):
    store = EntryPreparationStore(root_dir=tmp_path / "store")
    cases = EntryPreparationCases(store, PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(None, subject="test")
    preparation, token = cases.create(context, mode="pesquisa_precos", text="itens")
    claim = cases.claim_turn(context, preparation.preparation_id, token,
                             expected_version=preparation.version, message="")
    initial = _price_proposal()
    template = initial["itens"][0]
    initial["itens"] = [dict(template, numero=str(i), item_key=f"row-{i}") for i in range(1, 16)]
    cases.complete_turn(claim, conversation_id="initial", proposal=initial)
    edited = {**initial, "itens": [*initial["itens"], dict(template, numero="16", item_key="human-16")]}
    if save_first:
        cases.edit_proposal(context, preparation.preparation_id, token,
                            expected_version=preparation.version, proposal=edited,
                            search_terms_reviewed=True)
    claim = cases.claim_turn(context, preparation.preparation_id, token,
                             expected_version=preparation.version, message="Rever termos",
                             proposal=None if save_first else edited)
    result = cases.complete_turn(claim, conversation_id="adjusted",
                                 proposal={**edited, "termos_busca": ["mobiliário corporativo"]})
    assert result["proposal"]["itens"][-1]["item_key"] == "human-16"
    assert len(result["proposal"]["itens"]) == 16
    assert result["proposal_confirmable"]
    claim = cases.claim_turn(context, preparation.preparation_id, token,
                             expected_version=preparation.version, message="Rever termos")
    with pytest.raises(EntryProposalValidationError, match="15"):
        cases.validate_turn_proposal(claim, {
            **edited, "itens": [*edited["itens"], dict(template, numero="17", item_key="model-17")],
        })
    store.close()


def test_schema_has_single_description_and_retains_runtime_row_identity():
    fields = EntryProposal.model_json_schema()["$defs"]["EntryProposalItem"]["properties"]
    assert "especificacao" not in fields
    assert "item_key" in fields
    assert "lacunas" in _proposal_tool_input_schema()["properties"]["proposta"]["properties"]


def test_table_preserves_documentary_gaps_and_source_reading_warnings(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "store")
    cases = EntryPreparationCases(store, PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(None, subject="test")
    preparation, token = cases.create(context, mode="pesquisa_precos", text="")
    store.add_file(preparation, filename="itens.csv", role="items",
                   fileobj=BytesIO((HEADER + "\n1;Mesa;UN;1").encode()))
    source = store.add_file(preparation, filename="TR.pdf", fileobj=BytesIO(_pdf_bytes("Objeto")))
    source.warning = "Leitura parcial do documento."
    claim = cases.claim_turn(context, preparation.preparation_id, token,
                             expected_version=preparation.version, message="")
    payload = _price_proposal()
    payload["lacunas"] = ["O objeto diverge entre as fontes."]
    result = cases.validate_turn_proposal(claim, payload)
    assert result["lacunas"] == [
        "O objeto diverge entre as fontes.", "Fonte TR.pdf: Leitura parcial do documento."
    ]
    store.close()


def test_confirmed_read_schema_preserves_legacy_text_and_does_not_add_specification_to_new_rows():
    from app.api.workspace_endpoints import EntryReferenceBaseSchema

    current = _price_proposal()["itens"][0]
    legacy = dict(current, numero=1, descricao="Banco CATMAT 616604", especificacao="Aço preto, 95 cm.")
    payload = {"schema_version": 1, "itens": [current, legacy], "fonte_ids": [], "intencao_inicial": None}
    result = EntryReferenceBaseSchema.model_validate(payload).model_dump(mode="json")
    assert "especificacao" not in result["itens"][0]
    assert result["itens"][1] == legacy


@pytest.mark.parametrize("invalid_items", [None, 3, "invalid"])
def test_malformed_item_field_returns_structural_feedback(tmp_path, invalid_items):
    store = EntryPreparationStore(root_dir=tmp_path / "store")
    cases = EntryPreparationCases(store, PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(None, subject="test")
    preparation, token = cases.create(context, mode="pesquisa_precos", text="Objeto")
    claim = cases.claim_turn(context, preparation.preparation_id, token,
                             expected_version=1, message="")
    payload = _price_proposal()
    payload["itens"] = invalid_items
    with pytest.raises(EntryProposalValidationError):
        cases.validate_turn_proposal(claim, payload)
    store.close()


class StructuralRepairAgent(_RecordingAgyAgent):
    calls = 0
    async def chat(self, prompt):
        type(self).calls += 1
        tools = {tool.__name__: tool for tool in self.config.tools}
        proposal = _price_proposal()
        if self.calls == 1:
            proposal["termos_busca"] = []
        result = tools["publicar_proposta"](proposta=proposal)
        assert result["status"] == ("erro" if self.calls == 1 else "ok")
        return SimpleNamespace(chunks=_EmptyChunks())


def test_rejected_publication_gets_a_repair_turn_and_valid_publication_stops(client):
    created = _create(client)
    StructuralRepairAgent.calls = 0
    agent = AgyEntryPreparationAgent(bridge_factory=_RecordingBridge, agent_factory=StructuralRepairAgent)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        events = _sse_events(client.post(
            f"/api/entry-preparations/{created['preparation_id']}/turns",
            headers={"X-Preparation-Token": created["token"]},
            json={"expected_version": 1},
        ))
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
    assert StructuralRepairAgent.calls == 2
    assert events[-1][1]["status"] == "completed"


@pytest.mark.parametrize("input_change", [None, "text", "document", "text_and_document"])
def test_human_corrections_survive_resume_and_update_import_alerts(tmp_path, input_change):
    store = EntryPreparationStore(root_dir=tmp_path / "store")
    cases = EntryPreparationCases(store, PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(None, subject="test")
    preparation, token = cases.create(context, mode="pesquisa_precos", text="")
    table = store.add_file(preparation, filename="itens.csv", role="items",
                           fileobj=BytesIO((HEADER + ";Pesquisar\n1;Mesa;;;Sim\n1;Cadeira;UN;2;Não").encode()))
    claim = cases.claim_turn(context, preparation.preparation_id, token,
                             expected_version=preparation.version, message="")
    published = cases.validate_turn_proposal(claim, _price_proposal())
    assert len(published["lacunas"]) >= 3
    assert published["itens"][1]["incluir_na_pesquisa"] is False
    assert published["itens"][1]["base_oficial"] is None
    cases.complete_turn(claim, conversation_id="test-conversation", proposal=published)
    edited = dict(preparation.proposal)
    edited["itens"] = [dict(item) for item in edited["itens"]]
    edited["itens"][0].update(descricao="Mesa corrigida pelo usuário", unidade="UN", quantidade=3,
                             incluir_na_pesquisa=False)
    edited["itens"][1]["numero"] = "2"
    cases.edit_proposal(context, preparation.preparation_id, token,
                        expected_version=preparation.version, proposal=edited,
                        search_terms_reviewed=True)
    assert not any(gap.startswith("Tabela, posição ") for gap in preparation.proposal["lacunas"])
    if input_change in {"text", "text_and_document"}:
        cases.update(context, preparation.preparation_id, token,
                     expected_version=preparation.version, mode=None, text="Objeto esclarecido")
    if input_change in {"document", "text_and_document"}:
        cases.add_files(context, preparation.preparation_id, token,
                        files=[("complemento.pdf", BytesIO(_pdf_bytes("Complemento do objeto")))])
    if input_change is not None:
        if input_change == "document":
            assert preparation.proposal["itens"][0]["descricao"] == "Mesa corrigida pelo usuário"
        else:
            assert preparation.proposal is None
        assert not preparation.public_snapshot()["proposal_confirmable"]
    assert preparation.table_items[0]["descricao"] == "Mesa corrigida pelo usuário"
    assert table.extraction["items"][0]["descricao"] == "Mesa"
    claim = cases.claim_turn(context, preparation.preparation_id, token,
                             expected_version=preparation.version, message="Rever objeto")
    malicious = _price_proposal()
    malicious["itens"][0]["descricao"] = "Texto reescrito pelo modelo"
    malicious["lacunas"] = ["O objeto precisa de revisão documental."]
    result = cases.validate_turn_proposal(claim, malicious)
    assert result["itens"][0]["descricao"] == "Mesa corrigida pelo usuário"
    assert result["itens"][0]["quantidade"] == 3
    assert result["itens"][1]["numero"] == "2"
    assert result["itens"][0]["source_refs"] == [table.source_id]
    assert result["itens"][0]["incluir_na_pesquisa"] is False
    assert result["itens"][1]["incluir_na_pesquisa"] is False
    assert result["lacunas"] == ["O objeto precisa de revisão documental."] + [
        f"Fonte {source.name}: {source.warning}"
        for source in preparation.sources if source.warning
    ]
    cases.complete_turn(claim, conversation_id="resumed", proposal=malicious)
    replacement = store.add_file(preparation, filename="substituta.csv", role="items",
                                 fileobj=BytesIO((HEADER + "\n1;Armário;UN;5").encode()))
    assert preparation.table_items[0]["descricao"] == "Armário"
    assert preparation.table_items[0]["source_refs"] == [replacement.source_id]
    store.remove_source(preparation, replacement.source_id)
    assert preparation.table_items == []
    store.close()


@pytest.mark.parametrize("with_documents", [False, True])
@pytest.mark.parametrize("legacy_hashes", [False, True])
def test_confirmed_items_survive_cleanup_without_exposing_import_as_referential_source(tmp_path, monkeypatch, with_documents, legacy_hashes):
    import json
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.db.models import Base
    from app.db.workspace_models import ResearchReferentialRevision
    from app.entry_preparation.confirmation import EntryConfirmationService
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.workspace_core import ReferentialRevisionService, WorkspaceCoreService
    from app.workspace_core.referential_sources import EntryReferenceService, ReferentialSourceCases, ReferentialSourceNotFound

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    storage = tmp_path / "references"
    monkeypatch.setattr("app.workspace_core.referential_sources.ENTRY_REFERENCE_STORAGE_ROOT", storage)
    store = EntryPreparationStore(root_dir=tmp_path / "store")
    policy = PermitAllAuthorizationPolicy()
    cases = EntryPreparationCases(store, policy)
    context = ExecutionContext.system(None, subject="test")
    preparation, token = cases.create(context, mode="pesquisa_precos", text="Necessidade original" if with_documents else "")
    if with_documents:
        store.add_file(preparation, filename="TR.pdf", fileobj=BytesIO(_pdf_bytes("Requisitos adicionais")))
    table = store.add_file(preparation, filename="itens.csv", role="items",
                           fileobj=BytesIO((HEADER + ";Pesquisar\n1.1;Mesa de aço;;;Sim\n2;Serviço SINAPI 12345;UN;1;Não").encode()))
    # Fix the intentionally incomplete imported row through the ordinary human review.
    claim = cases.claim_turn(context, preparation.preparation_id, token,
                             expected_version=preparation.version, message="")
    proposal = cases.validate_turn_proposal(claim, _price_proposal())
    cases.complete_turn(claim, conversation_id="test", proposal=proposal)
    edited = dict(preparation.proposal)
    edited["itens"] = [dict(edited["itens"][0], unidade="UN", quantidade=2), edited["itens"][1]]
    cases.edit_proposal(context, preparation.preparation_id, token,
                        expected_version=preparation.version, proposal=edited, search_terms_reviewed=True)
    decisions = CandidateDecisionService()
    service = EntryConfirmationService(WorkspaceCoreService(decision_service=decisions),
                                       ReferentialRevisionService(decisions), storage_root=storage)
    with sessions() as db:
        result = service.confirm(db, preparation, token=token, idempotency_key="confirm-table-183-test",
                                  expected_version=preparation.version, search_scope="ampla")
        if legacy_hashes:
            revision = db.query(ResearchReferentialRevision).filter_by(workspace_id=result.workspace_id).one()
            criteria = json.loads(revision.criterios_json)
            criteria["entry_reference"].pop("source_hashes")
            revision.criterios_json = json.dumps(criteria)
            db.commit()
    source_id = table.source_id
    store.close()
    reader = ReferentialSourceCases(policy)
    with sessions() as db:
        sources = reader.list_sources(db, ExecutionContext.http(result.workspace_id), result.workspace_id)
        assert {entry["type"] for entry in sources["sources"]} == ({"text", "pdf"} if with_documents else set())
        with pytest.raises(ReferentialSourceNotFound):
            reader.read_source(db, ExecutionContext.http(result.workspace_id), result.workspace_id, source_id)
        projection = EntryReferenceService(storage_root=storage).projection(db, result.workspace_id)
        assert all(entry["source_id"] != source_id for entry in projection["sources"])
        item = projection["entry_reference"]["itens"][0]
        assert item["descricao"] == "Mesa de aço"
        assert item["quantidade"] == 2
        assert item["source_refs"] == [source_id]
        excluded = projection["entry_reference"]["itens"][1]
        assert excluded["descricao"] == "Serviço SINAPI 12345"
        assert excluded["incluir_na_pesquisa"] is False
        assert excluded["base_oficial"] is None
    assert len(list((storage / result.workspace_id).glob("*.csv"))) == 1
    engine.dispose()

def test_table_upload_exposes_authoritative_rows_without_publishing_a_partial_proposal(client):
    created = _create(client, text="Complemento da necessidade")
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    upload = client.post(url + "/files", headers=headers, data={"role": "items"}, files={
        "files": ("itens.csv", (HEADER + "\n1;Mesa;UN;8").encode(), "text/csv"),
    })
    assert upload.status_code == 201, upload.text
    body = upload.json()
    assert body["proposal"] is None
    assert [(row["descricao"], row["quantidade"]) for row in body["table_items"]] == [("Mesa", 8)]
    assert body["table_items"][0]["source_refs"] == [body["sources"][0]["source_id"]]
    snapshot = client.get(url, headers=headers).json()
    assert snapshot["proposal"] is None and not snapshot["proposal_confirmable"]


def test_upload_response_belongs_to_its_own_import_even_if_replaced_before_serialization(client, monkeypatch):
    created = _create(client)
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    add_files = EntryPreparationCases.add_files

    def interleaved(cases, context, preparation_id, token, **kwargs):
        first = add_files(cases, context, preparation_id, token, **kwargs)
        add_files(cases, context, preparation_id, token, role="items", files=[
            ("second.csv", BytesIO((HEADER + "\n1;Cadeira;UN;8").encode())),
        ])
        return first

    monkeypatch.setattr(EntryPreparationCases, "add_files", interleaved)
    response = client.post(url + "/files", headers=headers, data={"role": "items"}, files={
        "files": ("first.csv", (HEADER + "\n1;Mesa;UN;2").encode(), "text/csv"),
    })
    assert response.status_code == 201, response.text
    first = response.json()
    assert first["version"] == created["version"] + 1
    assert first["proposal"] is None
    assert [(row["descricao"], row["quantidade"]) for row in first["table_items"]] == [("Mesa", 2)]
    assert first["table_items"][0]["source_refs"] == [first["sources"][0]["source_id"]]
    current = client.get(url, headers=headers).json()
    assert current["version"] == first["version"] + 1
    assert current["sources"][0]["name"] == "second.csv"


@pytest.mark.parametrize("remove_before_text", [True, False, None])
def test_reviewed_table_after_text_change_preserves_current_sources_and_authorization(client, remove_before_text):
    created = _create(client)
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    document = client.post(url + "/files", headers=headers, files={
        "files": ("base.pdf", _pdf_bytes("SINAPI 123456"), "application/pdf"),
    }).json()["sources"][0]["source_id"]
    uploaded = client.post(url + "/files", headers=headers, data={"role": "items"}, files={
        "files": ("items.csv", (HEADER + "\n1;Mesa;UN;2").encode(), "text/csv"),
    }).json()
    table_id = uploaded["sources"][0]["source_id"]
    agent = AgyEntryPreparationAgent(bridge_factory=_RecordingBridge, agent_factory=_RecordingAgyAgent)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        events = _sse_events(client.post(url + "/turns", headers=headers, json={
            "expected_version": uploaded["version"],
        }))
        reviewed = next(data["proposal"] for name, data in events if name == "proposal")
        version = reviewed.pop("version")
        reviewed["fontes"].append(document)
        reviewed["itens"][0].update(source_refs=[table_id, document],
            base_oficial={"sistema": "SINAPI", "codigo": "123456", "source_ref": document},
            incluir_na_pesquisa=True, confirmacao_excepcional=True)
        edited = client.put(url + "/proposal", headers=headers, json={
            "expected_version": version, "proposal": reviewed, "termos_busca_revisados": True,
        })
        assert edited.status_code == 200, edited.text
        if remove_before_text:
            removed = client.delete(url + "/files/" + document, headers=headers)
            assert removed.status_code == 200, removed.text
        current = client.get(url, headers=headers).json()
        changed = client.patch(url, headers=headers, json={
            "expected_version": current["version"], "texto": "Objeto esclarecido",
        })
        assert changed.status_code == 200, changed.text
        if remove_before_text is False:
            removed = client.delete(url + "/files/" + document, headers=headers)
            assert removed.status_code == 200, removed.text
        current = client.get(url, headers=headers).json()
        # One other active row is unnecessary in Benchmarking; switch explicitly
        # so the removed official basis can stay excluded without a Price confirmation.
        changed = client.patch(url, headers=headers, json={
            "expected_version": current["version"], "modo_operacao": "benchmarking",
        })
        assert changed.status_code == 200, changed.text
        from tests.test_entry_preparations_174 import _SequencedPublishingAgent, _benchmark_proposal
        resumed = _SequencedPublishingAgent(_benchmark_proposal(), _benchmark_proposal())
        app.dependency_overrides[get_entry_preparation_agent] = lambda: resumed
        events = _sse_events(client.post(url + "/turns", headers=headers, json={
            "expected_version": changed.json()["version"],
        }))
        result = next(data["proposal"] for name, data in events if name == "proposal")
        row = result["itens"][0]
        if remove_before_text is None:
            assert row["source_refs"] == [table_id, document]
            assert row["base_oficial"]["source_ref"] == document
            assert row["incluir_na_pesquisa"] and row["confirmacao_excepcional"]
        else:
            assert row["source_refs"] == [table_id]
            assert row["base_oficial"] is None
            assert not row["incluir_na_pesquisa"] and not row["confirmacao_excepcional"]
        assert row["descricao"] == "Mesa" and row["quantidade"] == 2
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)


def test_failed_real_agent_retry_keeps_mandatory_table_and_stale_draft(client, monkeypatch):
    class FailingAgent(_RecordingAgyAgent):
        async def chat(self, _prompt):
            raise RuntimeError("test provider failure")

    created = _create(client)
    url = f"/api/entry-preparations/{created['preparation_id']}"
    headers = {"X-Preparation-Token": created["token"]}
    agent = AgyEntryPreparationAgent(bridge_factory=_RecordingBridge, agent_factory=_RecordingAgyAgent)
    app.dependency_overrides[get_entry_preparation_agent] = lambda: agent
    try:
        initial = _sse_events(client.post(url + "/turns", headers=headers, json={
            "expected_version": created["version"],
        }))
        reviewed = next(data["proposal"] for name, data in initial if name == "proposal")
        version = reviewed.pop("version")
        agent = AgyEntryPreparationAgent(bridge_factory=_RecordingBridge, agent_factory=ComplexAgent)
        requested = _sse_events(client.post(url + "/turns", headers=headers, json={
            "expected_version": version, "proposal": reviewed, "mensagem": "Relação extensa",
        }))
        assert [name for name, _ in requested] == ["status", "table_required", "terminal"]
        pending = client.get(url, headers=headers).json()
        agent = AgyEntryPreparationAgent(bridge_factory=_RecordingBridge, agent_factory=FailingAgent)
        failed = _sse_events(client.post(url + "/turns", headers=headers, json={
            "expected_version": pending["version"],
        }))
        assert failed[-1][1]["status"] == "failed"
        current = client.get(url, headers=headers).json()
        assert current["table_required"] and not current["proposal_confirmable"]
        assert current["proposal"] == pending["proposal"]
        for method, suffix, payload in [
            (client.put, "/proposal", {"proposal": reviewed, "termos_busca_revisados": True}),
            (client.post, "/turns", {"search_terms_only": True, "proposal": reviewed}),
        ]:
            response = method(url + suffix, headers=headers, json={
                "expected_version": current["version"], **payload,
            })
            assert response.status_code == 422 and response.json()["detail"]["code"] == "table_required"
        from app.api.entry_preparation_endpoints import get_entry_confirmation_service, get_initial_discovery_waker
        from app.db.session import get_db

        class NoConfirmation:
            def replay(self, *args, **kwargs):
                return None

            def confirm(self, *args, **kwargs):
                pytest.fail("A pending mandatory table must block confirmation")

        monkeypatch.setitem(app.dependency_overrides, get_db, lambda: None)
        monkeypatch.setitem(app.dependency_overrides, get_entry_confirmation_service, NoConfirmation)
        monkeypatch.setitem(app.dependency_overrides, get_initial_discovery_waker, lambda: None)
        rejected = client.post(url + "/confirm", headers={**headers, "Idempotency-Key": "pending-table-205-0001"},
                               json={"expected_version": current["version"]})
        assert rejected.status_code == 422 and rejected.json()["detail"]["code"] == "table_required"
        uploaded = client.post(url + "/files", headers=headers, data={"role": "items"}, files={
            "files": ("items.csv", (HEADER + "\n1;Mesa;UN;2").encode(), "text/csv"),
        })
        assert uploaded.status_code == 201, uploaded.text
        assert not client.get(url, headers=headers).json()["table_required"]
    finally:
        app.dependency_overrides.pop(get_entry_preparation_agent, None)
