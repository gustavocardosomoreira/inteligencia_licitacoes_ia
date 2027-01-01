from types import SimpleNamespace
from io import BytesIO

import pytest

from app.entry_preparation import EntryPreparationStore
from app.entry_preparation.cases import EntryPreparationCases
from app.entry_preparation.proposal import EntryProposalValidationError, validate_entry_proposal
from app.workspace_core import ExecutionContext, PermitAllAuthorizationPolicy
from tests.test_entry_preparations_174 import _pdf_bytes


def proposal(mode="benchmarking"):
    return {
        "schema_version": 1,
        "modo_operacao": mode,
        "titulo_workspace": "Aquisição",
        "objeto": "Aquisição de equipamentos.",
        "fontes": [],
        "itens": [{
            "item_key": "item-1",
            "numero": "1",
            "descricao": "Monitor de 27 polegadas",
            "unidade": None,
            "quantidade": None,
        }],
        "intencao_inicial": None,
        "termos_busca": ["monitor 27 polegadas"],
        "lacunas": [],
    }


def test_imported_table_keeps_documentary_gaps():
    preparation = SimpleNamespace(
        mode="pesquisa_precos", sources=[], item_table=SimpleNamespace(source_id="table")
    )
    payload = proposal("pesquisa_precos")
    payload["lacunas"] = ["O objeto diverge entre o edital e o TR."]
    result = validate_entry_proposal(preparation, payload)
    assert "O objeto diverge entre o edital e o TR." in result["lacunas"]


def test_text_change_prevents_saving_the_previous_proposal(tmp_path):
    from app.entry_preparation.errors import EntryPreparationCaseError

    store = EntryPreparationStore(root_dir=tmp_path / "preparation")
    cases = EntryPreparationCases(store, PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(None, subject="test")
    preparation, token = cases.create(context, mode="benchmarking", text="Monitores")
    args = (context, preparation.preparation_id, token)
    draft = proposal()
    try:
        turn = cases.claim_turn(*args, expected_version=1, message="")
        published = cases.complete_turn(turn, conversation_id="test", proposal=draft)
        cases.release_turn(turn)
        changed = cases.update(*args, expected_version=published["version"], mode=None, text="Cadeiras")

        with pytest.raises(EntryPreparationCaseError) as error:
            cases.edit_proposal(*args, expected_version=changed["version"], proposal=draft,
                                search_terms_reviewed=True)

        assert error.value.code == "stale_proposal"
        assert cases.snapshot(*args) == changed
    finally:
        store.close()


def test_removing_imported_table_preserves_human_metadata_for_reinterpretation(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "preparation")
    cases = EntryPreparationCases(store, PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(None, subject="test")
    preparation, token = cases.create(context, mode="benchmarking", text="Monitores")
    args = (context, preparation.preparation_id, token)
    try:
        document = cases.add_files(*args, role="document", files=[("tr.pdf", BytesIO(_pdf_bytes("Monitores")))])
        document_id = document["sources"][0]["source_id"]
        draft = {**proposal(), "fontes": [document_id]}
        turn = cases.claim_turn(*args, expected_version=document["version"], message="")
        published = cases.complete_turn(turn, conversation_id="test", proposal=draft)
        cases.release_turn(turn)
        draft.update(titulo_workspace="Comparação de monitores", objeto="Monitores para salas de aula",
                     termos_busca=["monitor para sala de aula"])
        edited = cases.edit_proposal(*args, expected_version=published["version"], proposal=draft,
                                     search_terms_reviewed=True)
        cases.update(*args, expected_version=edited["version"], mode=None, text="Salas de aula")
        table = cases.add_files(*args, role="items", files=[("itens.csv", BytesIO(
            "Item;Descrição;Unidade;Quantidade\n1;Monitor;UN;8".encode()))])
        removed = cases.remove_source(*args, table["sources"][0]["source_id"])
        assert removed["proposal"] is None and not removed["proposal_confirmable"]

        turn = cases.claim_turn(*args, expected_version=removed["version"], message="")
        try:
            retained = turn.agent_preparation.proposal
            assert retained is not None
            assert retained["titulo_workspace"] == "Comparação de monitores"
            assert retained["objeto"] == "Monitores para salas de aula"
            assert retained["termos_busca"] == ["monitor para sala de aula"]
            assert retained["fontes"] == [document_id]
            assert retained["itens"] == []
        finally:
            cases.fail_turn(turn)
            cases.release_turn(turn)
    finally:
        store.close()


def test_benchmarking_accepts_items_with_unknown_unit():
    preparation = SimpleNamespace(mode="benchmarking", sources=[], item_table=None)
    result = validate_entry_proposal(preparation, proposal())
    assert result["itens"][0]["unidade"] is None
    assert result["itens"][0]["quantidade"] is None
    assert result["intencao_inicial"] is None


def test_adding_a_document_keeps_the_previous_proposal_for_review(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "preparation")
    preparation, _ = store.create(mode="benchmarking", text="Aquisição")
    preparation.proposal = proposal()
    preparation.proposal["objeto"] = "Objeto corrigido pelo usuário"
    store.add_file(preparation, filename="tr.pdf", role="document",
                   fileobj=BytesIO(_pdf_bytes("Objeto formal da contratação.")))
    assert preparation.proposal["objeto"] == "Objeto corrigido pelo usuário"
    assert not preparation.proposal_confirmable
    store.close()


def test_reinterpretation_requires_review_when_basis_changes_but_terms_do_not(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "preparation")
    preparation, token = store.create(mode="benchmarking", text="Aquisição")
    cases = EntryPreparationCases(store, PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(None, subject="test")
    initial = cases.claim_turn(context, preparation.preparation_id, token,
                               expected_version=preparation.version, message="")
    first = cases.complete_turn(initial, conversation_id="test", proposal=proposal())
    cases.release_turn(initial)
    updated = proposal()
    updated["itens"][0]["descricao"] = "Monitor de 32 polegadas"
    claim = cases.claim_turn(context, preparation.preparation_id, token,
                             expected_version=first["version"], message="Rever item")
    result = cases.complete_turn(claim, conversation_id="test", proposal=updated)
    cases.release_turn(claim)
    assert result["terms_need_review"]
    human = {key: value for key, value in result["proposal"].items() if key != "version"}
    edited = cases.edit_proposal(context, preparation.preparation_id, token,
                        expected_version=result["version"], proposal=human,
                        search_terms_reviewed=True)
    assert not edited["terms_need_review"]
    store.close()


def test_removing_a_document_keeps_edits_and_revokes_its_official_basis(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "preparation")
    preparation, _ = store.create(mode="benchmarking", text="Aquisição")
    source = store.add_file(preparation, filename="tr.pdf", role="document",
                            fileobj=BytesIO(_pdf_bytes("Documento de referência.")))
    preparation.proposal = proposal()
    preparation.proposal["objeto"] = "Objeto corrigido"
    preparation.proposal["fontes"] = [source.source_id]
    preparation.proposal["itens"][0].update(
        source_refs=[source.source_id], base_oficial={"sistema": "SINAPI", "codigo": "1", "source_ref": source.source_id},
        confirmacao_excepcional=True,
    )
    store.remove_source(preparation, source.source_id)
    assert preparation.proposal["objeto"] == "Objeto corrigido"
    assert preparation.proposal["fontes"] == []
    assert preparation.proposal["itens"][0]["base_oficial"] is None
    assert not preparation.proposal["itens"][0]["incluir_na_pesquisa"]
    assert not preparation.proposal_confirmable
    assert preparation.terms_need_review
    store.close()


def test_replacing_table_keeps_corrected_object_and_uses_new_rows(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "preparation")
    preparation, _ = store.create(mode="benchmarking", text="Aquisição")
    original = store.add_file(preparation, filename="a.csv", role="items",
                              fileobj=BytesIO("Item;Descrição;Unidade;Quantidade\n1;Mesa;UN;1".encode()))
    preparation.proposal = proposal()
    preparation.proposal.update(objeto="Objeto corrigido", fontes=[original.source_id],
                                itens=preparation.table_items)
    replacement = store.add_file(preparation, filename="b.csv", role="items",
                                 fileobj=BytesIO("Item;Descrição;Unidade;Quantidade\n2;Cadeira;UN;2".encode()))
    assert preparation.proposal["objeto"] == "Objeto corrigido"
    assert preparation.proposal["fontes"] == [replacement.source_id]
    assert preparation.table_items[0]["descricao"] == "Cadeira"
    assert not preparation.proposal_confirmable
    preparation.terms_need_review = False
    store.add_file(preparation, filename="c.csv", role="items",
                   fileobj=BytesIO("Item;Descrição;Unidade;Quantidade\n2;Cadeira;CX;4".encode()))
    assert not preparation.terms_need_review
    store.close()


def test_benchmark_rejects_initial_transcription_over_limit_but_allows_human_rows(tmp_path):
    store = EntryPreparationStore(root_dir=tmp_path / "preparation")
    cases = EntryPreparationCases(store, PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(None, subject="test")
    preparation, token = cases.create(context, mode="benchmarking", text="Relação extensa")
    payload = proposal()
    payload["itens"] = [
        {**payload["itens"][0], "item_key": f"item-{i}", "numero": str(i)}
        for i in range(1, 17)
    ]
    claim = cases.claim_turn(context, preparation.preparation_id, token,
                             expected_version=preparation.version, message="")
    with pytest.raises(EntryProposalValidationError, match="mais de 15"):
        cases.complete_turn(claim, conversation_id="test", proposal=payload)
    cases.fail_turn(claim)
    cases.release_turn(claim)
    human = cases.claim_turn(context, preparation.preparation_id, token,
                             expected_version=preparation.version, message="", proposal=payload)
    published = cases.complete_turn(human, conversation_id="test", proposal=payload)
    cases.release_turn(human)
    assert len(published["proposal"]["itens"]) == 16
    store.close()



def test_retry_preserves_previous_proposal_but_requires_reinterpretation(tmp_path, monkeypatch):
    store = EntryPreparationStore(root_dir=tmp_path / "preparation")
    try:
        monkeypatch.setattr("app.entry_preparation.extrair_de_arquivo", lambda path: {"texto": ""})
        preparation, _ = store.create(mode="benchmarking", text="Aquisição")
        failed = store.add_file(preparation, filename="tr.pdf", role="document",
                                fileobj=BytesIO(_pdf_bytes("Objeto formal")))
        assert failed.state == "failed"
        preparation.proposal = proposal()
        preparation.proposal["objeto"] = "Objeto humano"
        preparation.proposal_confirmable = True
        preparation.terms_need_review = True
        monkeypatch.setattr("app.entry_preparation.extrair_de_arquivo", lambda path: {"texto": "Objeto formal"})
        store.retry_source(preparation, failed.source_id)
        snapshot = preparation.public_snapshot()
        assert snapshot["sources"][0]["state"] == "ready"
        assert snapshot["proposal"]["objeto"] == "Objeto humano"
        assert not snapshot["proposal_confirmable"]
        assert snapshot["terms_need_review"]
    finally:
        store.close()


@pytest.mark.parametrize("resolution", ["import", "benchmarking"])
def test_input_updates_cannot_resolve_pending_table_without_valid_result(tmp_path, resolution):
    from app.entry_preparation.errors import EntryPreparationCaseError, EntryConfirmationError

    store = EntryPreparationStore(root_dir=tmp_path / "preparation")
    cases = EntryPreparationCases(store, PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(None, subject="test")
    preparation, token = cases.create(context, mode="pesquisa_precos", text="Relação extensa")
    args = (context, preparation.preparation_id, token)
    def current():
        return cases.snapshot(*args)
    def claim(**kwargs):
        return cases.claim_turn(*args, expected_version=current()["version"], message="", **kwargs)
    initial = proposal("pesquisa_precos")
    initial["itens"][0]["unidade"] = "UN"
    try:
        turn = claim()
        cases.complete_turn(turn, conversation_id="test", proposal=initial)
        cases.release_turn(turn)
        turn = claim()
        cases.require_item_table(turn, "test")
        cases.release_turn(turn)
        # Both mode-only and combined mode/text updates must retain the pending gate.
        for mode, text in [("benchmarking", None), ("pesquisa_precos", None),
                           ("benchmarking", "Escopo esclarecido"), ("pesquisa_precos", "Escopo final")]:
            snapshot = cases.update(*args, expected_version=current()["version"], mode=mode, text=text)
            assert snapshot["table_required"] and not snapshot["proposal_confirmable"]
            draft = {**initial, "modo_operacao": mode}
            with pytest.raises(EntryPreparationCaseError) as edit_error:
                cases.edit_proposal(*args, expected_version=snapshot["version"], proposal=draft,
                                    search_terms_reviewed=True)
            assert edit_error.value.code == "table_required"
            with pytest.raises(EntryPreparationCaseError) as terms_error:
                claim(search_terms_only=True, proposal=draft)
            assert terms_error.value.code == "table_required"
            class NoConfirmation:
                def replay(self, *args, **kwargs):
                    return None
                def confirm(self, *args, **kwargs):
                    pytest.fail("pending table reached confirmation")
            with pytest.raises(EntryConfirmationError) as confirm_error:
                cases.confirm(None, *args, idempotency_key="pending-table-mode-205", expected_version=snapshot["version"],
                              search_scope="ampla", confirmation_service=NoConfirmation())
            assert confirm_error.value.code == "table_required"
        turn = claim()
        cases.require_item_table(turn, "test")
        cases.release_turn(turn)
        pending = current()
        assert pending["table_required"] and not pending["proposal_confirmable"]
        assert pending["proposal"] is None
        turn = claim()
        cases.fail_turn(turn)
        cases.release_turn(turn)
        assert current()["table_required"]
        if resolution == "import":
            result = cases.add_files(*args, role="items", files=[("itens.csv", BytesIO(
                "Item;Descrição;Unidade;Quantidade\n1;Mesa;UN;8".encode()))])
            assert result["table_items"][0]["quantidade"] == 8
            assert not current()["table_required"] and not current()["proposal_confirmable"]
        else:
            cases.update(*args, expected_version=current()["version"], mode="benchmarking", text=None)
            turn = claim()
            benchmark = proposal()
            benchmark.update(itens=[], lacunas=["Relação extensa não estruturada."], termos_busca=["equipamentos administrativos"])
            result = cases.complete_turn(turn, conversation_id="test", proposal=benchmark)
            cases.release_turn(turn)
            assert not result["table_required"] and result["proposal_confirmable"]
            assert result["proposal"]["itens"] == []
    finally:
        store.close()


@pytest.mark.parametrize("mode", ["pesquisa_precos", "benchmarking"])
@pytest.mark.parametrize("resolution", ["keep", "human_edit", "remove_source", "replace_table"])
def test_text_invalidation_retains_official_basis_until_valid_replacement(tmp_path, mode, resolution):
    from copy import deepcopy
    from app.entry_preparation.errors import EntryPreparationCaseError

    store = EntryPreparationStore(root_dir=tmp_path / "preparation")
    cases = EntryPreparationCases(store, PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(None, subject="test")
    preparation, token = cases.create(context, mode=mode, text="Equipamentos")
    args = (context, preparation.preparation_id, token)
    def current():
        return cases.snapshot(*args)
    def publish(payload, human=None):
        turn = cases.claim_turn(*args, expected_version=current()["version"], message="", proposal=human)
        try:
            return cases.complete_turn(turn, conversation_id="test", proposal=payload)
        except Exception:
            cases.fail_turn(turn)
            raise
        finally:
            cases.release_turn(turn)
    try:
        uploaded = cases.add_files(*args, role="document", files=[("base.pdf", BytesIO(_pdf_bytes("SINAPI 123456")))])
        source_id = uploaded["sources"][0]["source_id"]
        original = proposal(mode)
        original["fontes"] = [source_id]
        original["itens"][0].update(unidade="UN", source_refs=[source_id],
            base_oficial={"sistema": "SINAPI", "codigo": "123456", "source_ref": source_id},
            incluir_na_pesquisa=False, confirmacao_excepcional=False)
        publish(original)
        if resolution == "keep":
            original["itens"][0].update(incluir_na_pesquisa=True, confirmacao_excepcional=True)
            cases.edit_proposal(*args, expected_version=current()["version"], proposal=original, search_terms_reviewed=True)
        for text in ("Escopo esclarecido", "Escopo final"):
            changed = cases.update(*args, expected_version=current()["version"], mode=None, text=text)
            assert changed["proposal"] is None and not changed["proposal_confirmable"]
        other = "benchmarking" if mode == "pesquisa_precos" else "pesquisa_precos"
        for target in (other, mode):
            changed = cases.update(*args, expected_version=current()["version"], mode=target, text=None)
            assert changed["proposal"] is None
        invalid = deepcopy(original)
        invalid["itens"][0].update(base_oficial=None, incluir_na_pesquisa=True, confirmacao_excepcional=False)
        for key in (original["itens"][0]["item_key"], "replacement-key"):
            invalid["itens"][0]["item_key"] = key
            with pytest.raises(EntryProposalValidationError):
                publish(invalid)
            assert current()["proposal"] is None
        with pytest.raises(EntryPreparationCaseError) as terms_error:
            cases.claim_turn(*args, expected_version=current()["version"], message="", search_terms_only=True)
        assert terms_error.value.code == "missing_proposal"
        if resolution == "keep":
            result = publish(original)
            assert result["proposal"]["itens"][0]["confirmacao_excepcional"]
            assert result["terms_need_review"]
        elif resolution == "human_edit":
            # Explicit human removal of the basis remains legal, including in a turn.
            invalid["itens"][0]["item_key"] = original["itens"][0]["item_key"]
            result = publish(invalid, human=invalid)
            assert result["proposal"]["itens"][0]["base_oficial"] is None
        elif resolution == "remove_source":
            cases.remove_source(*args, source_id)
            invalid["fontes"] = []
            invalid["itens"][0].update(item_key=original["itens"][0]["item_key"], source_refs=[], incluir_na_pesquisa=False)
            result = publish(invalid)
            assert result["proposal"]["itens"][0]["base_oficial"] is None
        else:
            imported = cases.add_files(*args, role="items", files=[("itens.csv", BytesIO(
                "Item;Descrição;Unidade;Quantidade\n1;Mesa;UN;8".encode()))])
            result = publish(proposal(mode))
            assert result["proposal"]["itens"] == imported["table_items"]
            assert result["proposal"]["itens"][0]["quantidade"] == 8
    finally:
        store.close()
