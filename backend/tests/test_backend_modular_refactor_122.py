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
}

WORKSPACE_SUPPORTED_ROUTES = {
    "create_workspace",
    "list_workspaces",
    "get_workspace",
    "list_investigations",
    "get_investigation_research_artifact",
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
    "freeze_research_report",
    "get_frozen_research_report",
    "update_criteria",
    "switch_research_capability",
    "list_referential_revisions",
    "confirm_referential_successor",
    "cancel_workspace_turn",
    "answer_workspace_turn",
    "run_agent_task",
    "workspace_chat",
    "workspace_chat_stream",
    "get_workspace_activity",
    "get_workspace_chat",
    "save_workspace_chat",
    "get_conversation_chat",
    "save_conversation_chat",
    "get_candidate_detail",
    "get_candidate_archive_manifest",
    "download_all_files_zip",
    "download_candidate_files_zip",
    "report_preview",
    "report_export",
}

ANALYSIS_SUPPORTED_ROUTES = {
    "deep_analysis_stream",
    "iniciar_analise",
    "resume_analise",
}

PRICE_RESEARCH_SUPPORTED_ROUTES = {
    "create_price_observation",
    "list_price_observations",
    "get_price_observation",
    "assess_price_observation",
    "list_price_assessments",
    "promote_price_assessment",
    "get_price_evidence_summary",
    "get_price_evidence_report_projection",
    "freeze_price_evidence",
    "get_frozen_price_evidence",
    "create_normalization_proposal",
    "list_normalization_proposals",
    "approve_normalization_proposal",
    "create_derived_price_observation",
    "assess_derived_price_observation",
}

DOMAIN_TOOL_NAMES = {
    "salvar_aprendizado",
    "listar_candidatos",
    "obter_detalhes_candidato",
    "ler_documento",
    "salvar_analise",
    "destacar_candidato",
    "gerar_relatorio_art23",
    "buscar_pncp",
    "buscar_evidencias_preco",
    "extrair_tabela_de_precos",
    "comparar_candidato",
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

    analysis_routes = _route_function_names(APP_ROOT / "api" / "analysis_stream.py")
    assert analysis_routes == ANALYSIS_SUPPORTED_ROUTES

    price_routes = _route_function_names(APP_ROOT / "api" / "price_evidence_endpoints.py")
    assert price_routes == PRICE_RESEARCH_SUPPORTED_ROUTES


def test_domain_tool_registry_matches_the_final_migration_inventory():
    tree = ast.parse((APP_ROOT / "domain" / "tools.py").read_text(encoding="utf-8"))
    create_tools = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "create_domain_tools"
    )
    returned = next(
        node.value
        for node in ast.walk(create_tools)
        if isinstance(node, ast.Return) and isinstance(node.value, ast.List)
    )
    assert {item.id for item in returned.elts if isinstance(item, ast.Name)} == DOMAIN_TOOL_NAMES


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
        APP_ROOT / "api" / "analysis_stream.py",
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
