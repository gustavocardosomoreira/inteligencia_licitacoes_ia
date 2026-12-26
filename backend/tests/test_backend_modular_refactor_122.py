import ast
from pathlib import Path

from app.db.workspace_models import Workspace, WorkspaceCandidate


BACKEND_ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = BACKEND_ROOT / "app"

RETIRED_PRETRIAGE_FIELDS = {
    "auto_triage_enabled",
    "blended_rank",
    "triagem_resultado",
    "triagem_justificativa",
    "triagem_avaliado_em",
    "user_flag",
    "user_flag_at",
}

WORKSPACE_RETIRED_ROUTES = {
    "toggle_auto_triage",
    "toggle_llm_batch",
    "evaluate_batch",
    "rerank_workspace",
    "confirm_referential_successor",
}

WORKSPACE_SUPPORTED_ROUTES = {
    "create_workspace",
    "list_workspaces",
    "get_workspace",
    "list_investigations",
    "get_investigation_research_artifact",
    "finish_investigation",
    "inspect_investigation_trajectory",
    "list_workspace_conversations",
    "create_workspace_conversation",
    "get_workspace_conversation",
    "rename_workspace_conversation",
    "delete_workspace_conversation",
    "get_workspace_candidates",
    "list_candidate_decisions",
    "get_candidate_decisions",
    "record_quick_viability",
    "record_semantic_triage",
    "set_candidate_disposition",
    "set_candidate_analysis_lifecycle",
    "set_candidate_evidence_eligibility",
    "advance_candidate_referential_revision",
    "list_research_cohorts",
    "create_research_cohort",
    "add_research_cohort_member",
    "remove_research_cohort_member",
    "download_research_cohort_files",
    "update_criteria",
    "switch_research_capability",
    "list_referential_revisions",
    "get_referential_edit",
    "get_referential_edit_sources",
    "confirm_referential_proposal",
    "get_analysis_criteria",
    "save_analysis_criteria",
    "cancel_workspace_turn",
    "answer_workspace_turn",
    "enqueue_workspace_conversation_message",
    "get_workspace_conversation_queue",
    "workspace_chat_stream",
    "get_workspace_activity",
    "get_conversation_chat",
    "get_candidate_detail",
    "set_candidate_hydration_focus",
    "get_workspace_browser",
    "get_workspace_browser_references",
    "get_initial_discovery",
    "retry_initial_discovery",
    "get_entry_reference",
    "get_entry_source",
    "prepare_candidate_base",
    "get_candidate_ata_files",
    "get_candidate_archive_manifest",
    "create_document_export",
    "get_document_export",
    "download_document_export",
    "download_candidate_files_zip",
    "report_preview",
    "report_export",
    "list_issued_report_pdfs",
    "download_issued_report_pdf",
}

PRICE_RESEARCH_SUPPORTED_ROUTES = {
    "create_price_observation",
    "list_price_observations",
    "get_price_observation",
    "list_price_assessments",
    "list_price_basis_transformations",
    "get_price_evidence_summary",
    "get_price_evidence_report_projection",
    "get_price_research_targets",
    "get_price_research_state",
}

DOMAIN_TOOL_NAMES = {
    "contratacoes_listar", "contratacao_detalhes", "itens_referencia_listar",
    "documentos_listar", "documento_ler", "pncp_expandir",
    "pergunta_iniciar", "progresso_consultar", "progresso_registrar", "pergunta_concluir",
    "precos_consultar", "precos_salvar",
    "precos_observacao_excluir_registro_indevido",
    "criterios_analise_consultar", "criterios_analise_salvar",
}


def _route_function_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            call = decorator if isinstance(decorator, ast.Call) else None
            func = call.func if call else decorator
            if (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == "router"
                and func.attr in {"get", "post", "put", "patch", "delete"}
            ):
                names.add(node.name)
                break
    return names


def test_every_refactor_owned_http_route_is_explicitly_inventoried():
    workspace_routes = _route_function_names(APP_ROOT / "api" / "workspace_endpoints.py")
    assert workspace_routes == WORKSPACE_SUPPORTED_ROUTES | WORKSPACE_RETIRED_ROUTES

    price_routes = _route_function_names(APP_ROOT / "api" / "price_evidence_endpoints.py")
    assert price_routes == PRICE_RESEARCH_SUPPORTED_ROUTES


def test_domain_tool_registry_matches_the_final_migration_inventory():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.domain.tools import create_domain_tools

    with Session(create_engine("sqlite:///:memory:")) as db:
        tools = create_domain_tools(db, "inventory")
    assert len(tools) == len(DOMAIN_TOOL_NAMES)
    assert {tool.__name__ for tool in tools} == DOMAIN_TOOL_NAMES



def test_target_orm_schema_has_no_retired_pretriage_fields():
    assert "auto_triage_enabled" not in Workspace.__table__.columns
    assert not (RETIRED_PRETRIAGE_FIELDS - {"auto_triage_enabled"}).intersection(
        WorkspaceCandidate.__table__.columns.keys()
    )


def test_workspace_service_facade_and_retired_pretriage_modules_are_absent():
    retired_paths = {
        APP_ROOT / "services" / "workspace_service.py",
        APP_ROOT / "services" / "workspace_agent.py",
        APP_ROOT / "services" / "pncp_quick_discard.py",
        APP_ROOT / "services" / "triage.py",
        APP_ROOT / "services" / "embedding_service.py",
        APP_ROOT / "services" / "embeddings.py",
        APP_ROOT / "domain" / "ranking.py",
        APP_ROOT / "domain" / "procurement_repository.py",
        APP_ROOT / "workflows" / "hitl.py",
    }
    assert not [path for path in retired_paths if path.exists()]

    for path in APP_ROOT.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "WorkspaceService" not in source, path
        assert "workspace_service" not in source, path


def test_research_adapters_do_not_bypass_owned_workspace_or_procurement_interfaces():
    adapters = [
        APP_ROOT / "api" / "workspace_endpoints.py",
        APP_ROOT / "domain" / "tools.py",
        APP_ROOT / "services" / "scheduler.py",
    ]
    forbidden = (
        "app.db.workspace_models",
        "app.integrations.pncp",
        "PNCPClient",
        ".query(",
    )
    for path in adapters:
        source = path.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in source, f"{path.name} bypasses an owned interface through {token}"


def test_investigation_reads_workspace_through_owner_port_not_workspace_orm():
    """Protect the cross-module boundary while allowing Investigation ORM ownership."""
    investigation_paths = [
        APP_ROOT / "investigation" / "cases.py",
        APP_ROOT / "investigation" / "projection.py",
        APP_ROOT / "investigation" / "retention.py",
    ]
    workspace_models = {
        "Workspace",
        "WorkspaceCandidate",
        "WorkspaceConversation",
        "WorkspaceTurn",
        "WorkspaceTurnActivity",
        "ResearchReferentialRevision",
    }
    for path in investigation_paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or node.module != "app.db.workspace_models":
                continue
            imported = {alias.name for alias in node.names}
            assert not imported.intersection(workspace_models), (
                f"{path.name} imports Workspace-owned ORM directly: "
                f"{sorted(imported.intersection(workspace_models))}"
            )
        assert "app.workspace_core.read_ports" in path.read_text(encoding="utf-8"), (
            f"{path.name} must consume the explicit Workspace read port"
        )


def test_maestro_child_registration_reads_workspace_turns_through_owner_port():
    path = APP_ROOT / "services" / "maestro_agent.py"
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)

    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or node.module != "app.db.workspace_models":
            continue
        imported = {alias.name for alias in node.names}
        assert "WorkspaceTurn" not in imported, (
            "maestro_agent.py must not import WorkspaceTurn for cross-module reads"
        )

    assert ".query(WorkspaceTurn" not in source
    assert "app.workspace_core.read_ports" in source
    assert ".child_runtime_turns(" in source


def test_dependency_direction_keeps_runtime_domain_and_procurement_boundaries_acyclic():
    runtime_sources = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (
            APP_ROOT / "services" / "maestro_agent.py",
            APP_ROOT / "services" / "agent_runtime_binding.py",
        )
    )
    assert "from app.api" not in runtime_sources
    assert "import app.api" not in runtime_sources

    for path in (APP_ROOT / "domain").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "google.antigravity" not in source, path
        assert "agent_runtime_binding" not in source, path
        assert "maestro_agent" not in source, path

    transport = (APP_ROOT / "procurement" / "transport.py").read_text(encoding="utf-8")
    assert "sqlalchemy" not in transport
    assert "app.db" not in transport
    assert "cache_store" not in transport

    cache_store = (APP_ROOT / "procurement" / "cache_store.py").read_text(encoding="utf-8")
    assert "app.integrations.pncp" not in cache_store
    assert "PNCPClient" not in cache_store
