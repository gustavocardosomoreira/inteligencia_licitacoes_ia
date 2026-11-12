"""Public-seam tests for the compact Workspace Directory projection."""

import json
import pytest

from app.domain.workspace_directory import WorkspaceDirectoryBuilder
from app.candidate_dossier import FocusPacket
from app.services.workspace_context import WorkspaceTurnContext


def _candidate(candidate_id: int, **overrides):
    value = {
        "id": candidate_id,
        "numero_controle_pncp": f"00000000000191-1-{candidate_id:06d}/2026",
        "title": f"Computadores profissionais {candidate_id}",
        "description": "Fornecimento de computadores para a administração pública",
        "orgao_nome": "Órgão Público",
        "uf": "SP",
        "modalidade": "Pregão Eletrônico",
        "data_publicacao": "2026-01-01",
        "data_encerramento_proposta": "2026-02-01",
        "valor_estimado": 1000.0,
        "valor_homologado": 900.0,
        "semantic_triage": "MATCH",
        "user_disposition": None,
        "analysis_status": "completed",
        "evidence_status": "eligible",
        "es_rank": candidate_id,
        "evidence_count": 2,
        "file_count": 3,
        "file_size_bytes": 4096,
        "metadata_fetched_at": "2026-01-01T00:00:00Z",
        "arquivos_fetched_at": "2026-01-01T00:00:01Z",
        "updated_at": "2026-01-01T00:00:02Z",
    }
    value.update(overrides)
    return value


def test_directory_contains_decision_useful_card_fields_without_eager_payloads():
    candidates = [
        _candidate(
            7,
            metadata_json='{"itens":[{"descricao":"raw item"}],"api_key":"secret"}',
            items=[{"descricao": "raw item"}],
            pdf_text="document text must never enter the directory",
            raw_document={"content": "raw document"},
        )
    ]

    directory = WorkspaceDirectoryBuilder().build(candidates)

    assert directory.total_candidates == 1
    card = directory.candidates[0].to_dict()
    assert card["candidate_id"] == "7"
    assert card["reference"] == "@candidate-7"
    assert card["pncp_id"] == "00000000000191-1-000007/2026"
    assert card["object_summary"]
    assert card["file_count"] == 3
    assert card["file_size_bytes"] == 4096
    assert card["evidence_status"] == "eligible"
    assert "metadata_json" not in card
    assert "items" not in card
    assert "pdf_text" not in card
    assert "raw_document" not in card

    encoded = json.dumps(directory.to_dict(), ensure_ascii=False)
    assert "raw item" not in encoded
    assert "document text" not in encoded
    assert "secret" not in encoded


def test_directory_preserves_natural_rank_and_aggregates_only_compact_statistics():
    candidates = [_candidate(2, es_rank=2), _candidate(1, es_rank=1, semantic_triage=None)]

    directory = WorkspaceDirectoryBuilder().build(candidates)

    assert [card.candidate_id for card in directory.candidates] == ["1", "2"]
    assert directory.statistics["total_candidates"] == 2
    assert directory.statistics["triage_counts"]["PENDENTE"] == 1
    assert directory.statistics["triage_counts"]["MATCH"] == 1
    assert directory.to_dict()["statistics"]["triage_counts"]["MATCH"] == 1
    assert directory.statistics["total_evidence"] == 4
    assert directory.statistics["total_file_size_bytes"] == 8192


def test_paged_directory_uses_supplied_global_candidate_total():
    directory = WorkspaceDirectoryBuilder().build(
        [_candidate(201), _candidate(202)],
        statistics={"total_candidates": 225},
    )

    assert len(directory.candidates) == 2
    assert directory.total_candidates == 225
    assert directory.statistics["total_candidates"] == 225


def test_two_hundred_candidate_directory_stays_within_prompt_budget():
    candidates = [_candidate(index) for index in range(1, 201)]

    directory = WorkspaceDirectoryBuilder().build(candidates)
    prompt = directory.to_prompt()

    # ADR-011's complete card directory is approximately 36.6k tokens. Keep
    # this projection comfortably below that ceiling using a conservative
    # character-to-token estimate for the prompt JSON.
    assert len(prompt) / 4 <= 36_561
    assert directory.prompt_size_bytes == len(prompt.encode("utf-8"))
    assert directory.estimated_prompt_tokens <= 36_561
    assert '"items"' not in prompt
    assert '"metadata_json"' not in prompt
    assert '"document_text"' not in prompt


def test_four_hundred_candidate_directory_is_complete_bounded_and_excludes_ata_payloads():
    candidates = [
        _candidate(
            index,
            metadata_json='{"raw":"metadata-must-not-enter"}',
            items=[{"descricao": "item-must-not-enter"}],
            document_text="document-text-must-not-enter",
            ata_files=[
                {"name": f"ata-file-{index}-must-not-enter.pdf", "text": "ata-text-must-not-enter"}
            ],
        )
        for index in range(1, 401)
    ]

    directory = WorkspaceDirectoryBuilder().build(candidates)
    prompt = directory.to_prompt()

    assert directory.total_candidates == 400
    assert len(directory.candidates) == 400
    assert directory.estimated_prompt_tokens <= 75_000
    assert directory.prompt_size_bytes == len(prompt.encode("utf-8"))
    assert "metadata-must-not-enter" not in prompt
    assert "item-must-not-enter" not in prompt
    assert "document-text-must-not-enter" not in prompt
    assert "ata-file-1-must-not-enter.pdf" not in prompt
    assert "ata-text-must-not-enter" not in prompt
    assert '"ata_files"' not in prompt


def test_directory_accepts_attribute_records_without_touching_lazy_detail_properties():
    class Candidate:
        id = 11
        numero_controle_pncp = "00000000000191-1-000011/2026"
        title = "Objeto"
        description = "Resumo"
        orgao_nome = "Órgão"
        uf = "RJ"
        es_rank = 1

        @property
        def metadata_json(self):
            raise AssertionError("directory must not load raw metadata")

        @property
        def items(self):
            raise AssertionError("directory must not load item details")

    directory = WorkspaceDirectoryBuilder().build([Candidate()])

    assert directory.candidates[0].candidate_id == "11"


def test_directory_rejects_duplicate_stable_references():
    with pytest.raises(ValueError, match="unique stable identifiers"):
        WorkspaceDirectoryBuilder().build([_candidate(1), _candidate(1)])


def test_large_turn_prompt_preserves_every_card_without_repeating_column_names():
    directory = WorkspaceDirectoryBuilder().build([
        _candidate(
            index,
            description=("Manutenção preventiva e corretiva de elevadores, com peças. " * 6),
            quick_viability="viable" if index % 2 else "unknown",
            user_disposition="neutral",
            analysis_status="not_started",
            evidence_count=0,
            item_count=3,
        )
        for index in range(1, 280)
    ])
    context = WorkspaceTurnContext(directory=directory)

    payload = json.loads(context.to_prompt())
    model_directory = payload["directory"]
    columns = model_directory["candidate_columns"]
    restored = [
        {key: value for key, value in zip(columns, row, strict=True) if value is not None}
        for row in model_directory["candidates"]
    ]

    assert restored == directory.to_dict()["candidates"]
    assert model_directory["statistics"] == directory.to_dict()["statistics"]
    assert len(restored) == 279
    assert payload["focus_packet"] is None
    legacy_prompt = json.dumps(context.to_dict(), ensure_ascii=False, separators=(",", ":"))
    assert len(context.to_prompt()) < len(legacy_prompt) * 0.75
    assert context.prompt_size_bytes == len(context.to_prompt().encode("utf-8"))


def test_prompt_table_preserves_missing_values_zero_and_independent_decision_states():
    directory = WorkspaceDirectoryBuilder().build([
        _candidate(1, estimated_value=0, quick_viability="discarded", user_disposition="neutral"),
        _candidate(2, title=None, description=None, quick_viability="viable", user_disposition="excluded"),
    ])

    payload = json.loads(directory.to_prompt())
    columns = payload["candidate_columns"]
    restored = [
        {key: value for key, value in zip(columns, row, strict=True) if value is not None}
        for row in payload["candidates"]
    ]

    assert restored == directory.to_dict()["candidates"]
    assert restored[0]["estimated_value"] == 0
    assert restored[0]["quick_viability"] == "discarded"
    assert restored[0]["user_disposition"] == "neutral"
    assert restored[1]["user_disposition"] == "excluded"
    assert "title" not in restored[1]


def test_tabular_directory_keeps_focused_document_data_unchanged():
    directory = WorkspaceDirectoryBuilder().build([_candidate(1)])
    focus = FocusPacket(
        candidate={"candidate_id": "1"},
        items=[{"description": "Manutenção mensal", "quantity": 12}],
        files=[{"file_id": "compra__1", "name": "Contrato.pdf"}],
        active_referential_revision="rev-1",
        omissions={"archive_members": 3},
    )
    context = WorkspaceTurnContext(directory=directory, focus_packet=focus)

    assert json.loads(context.to_prompt())["focus_packet"] == focus.to_dict()
    assert context.to_dict()["directory"] == directory.to_dict()
