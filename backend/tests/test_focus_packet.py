"""Public-seam tests for on-demand Focus Packet assembly."""

from app.domain.workspace_directory import WorkspaceDirectoryBuilder
from app.services.focus_packet import FocusPacketService
from app.services.workspace_context import WorkspaceContextAssembler


def _directory_entry():
    return WorkspaceDirectoryBuilder().build(
        [
            {
                "id": 4,
                "numero_controle_pncp": "00000000000191-1-000004/2026",
                "title": "Serviço de manutenção",
                "description": "Manutenção preventiva",
                "es_rank": 1,
            }
        ]
    ).candidates[0]


def test_focus_packet_loads_detail_only_when_candidate_is_focused():
    calls = []

    def load_detail(candidate_id):
        calls.append(candidate_id)
        return {
            "candidate": {"description": "Detalhe completo"},
            "metadata": {"itens": [{"descricao": "Servidor", "quantidade": 2}]},
            "items": [{"descricao": "Servidor", "quantidade": 2}],
            "files": [
                {
                    "name": "edital.pdf",
                    "size_bytes": 1234,
                    "compressed_size": 321,
                    "expanded_size": 1234,
                    "page_count": 7,
                    "sha256": "abc123",
                    "source": "pncp",
                    "cache_state": "fresh",
                }
            ],
            "archive_manifest": {"members": []},
            "evidence": [{"quote": "fonte verificável"}],
            "analyses": [{"status": "completed", "summary": "compatível"}],
            "active_referential_revision": "rev-2",
            "freshness": {"metadata": "2026-01-01T00:00:00Z"},
            "memory": [{"category": "geral", "insight": "mercado"}],
        }

    service = FocusPacketService()
    assert calls == []

    packet = service.build(_directory_entry(), load_detail)

    assert calls == ["4"]
    assert packet.candidate["description"] == "Detalhe completo"
    assert packet.items == [{"descricao": "Servidor", "quantidade": 2}]
    assert packet.files[0]["name"] == "edital.pdf"
    assert packet.evidence[0]["quote"] == "fonte verificável"
    assert packet.active_referential_revision == "rev-2"
    assert packet.files[0]["original_size"] == 1234
    assert packet.files[0]["compressed_size"] == 321
    assert packet.files[0]["page_count"] == 7
    assert packet.files[0]["hash"] == "abc123"


def test_focus_packet_drops_raw_documents_secrets_and_hidden_reasoning():
    def load_detail(_candidate_id):
        return {
            "candidate": {"title": "Objeto"},
            "metadata": {
                "itens": [{"descricao": "item"}],
                "api_key": "must-not-leak",
                "raw_metadata": {"senha": "must-not-leak"},
            },
            "items": [{"descricao": "item", "document_text": "raw text"}],
            "files": [{"name": "x.pdf", "provider_payload": {"token": "secret"}}],
            "evidence": [{"quote": "valid quote", "pdf_text": "raw text"}],
            "analyses": [
                {
                    "summary": "safe summary",
                    "chain_of_thought": "hidden reasoning",
                    "raw_tool_result": {"authorization": "Bearer secret"},
                }
            ],
        }

    packet = FocusPacketService().build(_directory_entry(), load_detail)
    serialized = packet.to_prompt()

    assert "must-not-leak" not in serialized
    assert "hidden reasoning" not in serialized
    assert "raw text" not in serialized
    assert "Bearer secret" not in serialized
    assert "safe summary" in serialized
    assert packet.items == [{"descricao": "item"}]
    assert packet.evidence == [{"quote": "valid quote"}]


def test_focus_packet_rejects_loader_for_wrong_candidate():
    def load_detail(_candidate_id):
        return {"candidate_id": "other"}

    try:
        FocusPacketService().build(_directory_entry(), load_detail)
    except ValueError as error:
        assert "candidate" in str(error)
    else:
        raise AssertionError("a mismatched detail must not become another candidate's packet")


def test_at_ui_and_autonomous_focus_routes_share_the_same_packet_contract():
    directory = WorkspaceDirectoryBuilder().build(
        [
            {"id": 1, "numero_controle_pncp": "pncp-1", "title": "A", "es_rank": 1},
            {"id": 2, "numero_controle_pncp": "pncp-2", "title": "B", "es_rank": 2},
            {"id": 3, "numero_controle_pncp": "pncp-3", "title": "C", "es_rank": 3},
        ]
    )
    calls = []

    def load_detail(candidate_id):
        calls.append(candidate_id)
        return {"candidate": {"candidate_id": candidate_id}, "items": []}

    service = FocusPacketService()
    at_packet = service.resolve_at_reference(directory, "@candidate-1", load_detail)
    ui_packet = service.resolve_ui_focus(directory, "2", load_detail)
    autonomous_packet = service.resolve_autonomous_focus(directory, "3", load_detail)

    assert at_packet.to_dict().keys() == ui_packet.to_dict().keys() == autonomous_packet.to_dict().keys()
    assert [packet.candidate["candidate_id"] for packet in (at_packet, ui_packet, autonomous_packet)] == ["1", "2", "3"]
    assert calls == ["1", "2", "3"]


def test_focus_packet_reuses_detail_cache_and_can_be_invalidated():
    entry = _directory_entry()
    calls = []

    def load_detail(candidate_id):
        calls.append(candidate_id)
        return {"candidate": {"candidate_id": candidate_id}, "items": []}

    service = FocusPacketService()
    first = service.build(entry, load_detail)
    second = service.build(entry, load_detail)
    assert first is second
    assert calls == ["4"]

    service.invalidate("4")
    assert service.build(entry, load_detail) is not second
    assert calls == ["4", "4"]


def test_focus_packet_marks_evidence_from_old_referential_stale():
    packet = FocusPacketService().build(
        _directory_entry(),
        lambda _candidate_id: {
            "active_referential_revision": "rev-2",
            "evidence": [
                {"id": "old", "referential_revision": "rev-1", "quote": "old"},
                {"id": "current", "referential_revision": "rev-2", "quote": "new"},
            ],
        },
    )

    assert packet.evidence[0]["stale"] is True
    assert packet.evidence[0]["freshness"] == "stale"
    assert "stale" not in packet.evidence[1]


def test_focus_packet_marks_nested_assessments_from_old_referential_stale():
    packet = FocusPacketService().build(
        _directory_entry(),
        lambda _candidate_id: {
            "active_referential_revision": "rev-2",
            "evidence": [
                {
                    "id": "observation-1",
                    "referential_revision": "rev-2",
                    "assessments": [
                        {"id": "assessment-old", "referential_revision": "rev-1"},
                        {"id": "assessment-current", "referential_revision": "rev-2"},
                    ],
                }
            ],
        },
    )

    assessments = packet.evidence[0]["assessments"]
    assert assessments[0]["stale"] is True
    assert assessments[0]["freshness"] == "stale"
    assert "stale" not in assessments[1]


def test_focus_packet_keeps_compact_child_findings_with_citations_only():
    packet = FocusPacketService().build(
        _directory_entry(),
        lambda _candidate_id: {
            "focused_findings": [
                {
                    "summary": "prazo de entrega identificado",
                    "citations": [{"file": "tr.pdf", "page": 4}],
                    "document_text": "raw text",
                }
            ]
        },
    )

    assert packet.findings == [
        {
            "summary": "prazo de entrega identificado",
            "citations": [{"file": "tr.pdf", "page": 4}],
        }
    ]


def test_turn_context_records_directory_and_focus_packet_token_sizes_without_eager_focus():
    candidates = [
        {
            "id": index,
            "numero_controle_pncp": f"pncp-{index}",
            "title": f"Objeto {index}",
            "description": "Resumo compacto",
            "es_rank": index,
        }
        for index in range(1, 201)
    ]
    calls = []

    def load_detail(candidate_id):
        calls.append(candidate_id)
        return {"candidate": {"candidate_id": candidate_id}, "items": []}

    assembler = WorkspaceContextAssembler()
    directory_context = assembler.build_turn_context(candidates)
    focused_context = assembler.build_turn_context(
        candidates, detail_loader=load_detail, at_reference="@candidate-100"
    )

    assert calls == ["100"]
    assert directory_context.directory.total_candidates == 200
    assert directory_context.directory.estimated_prompt_tokens <= 36_561
    assert directory_context.focus_packet is None
    assert focused_context.focus_packet is not None
    assert focused_context.directory.estimated_prompt_tokens == directory_context.directory.estimated_prompt_tokens
    assert focused_context.focus_packet.estimated_prompt_tokens > 0
    assert focused_context.estimated_prompt_tokens > directory_context.estimated_prompt_tokens
