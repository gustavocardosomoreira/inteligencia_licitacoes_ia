import json
from pathlib import Path
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import ResearchReferentialRevision, Workspace, WorkspaceCandidate, WorkspaceConversation, WorkspaceTurn
from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext
from app.domain.evidence_support import semantic_support_error
from app.domain.research_capability import (
    ResearchCapability,
    is_price_research,
    normalize_research_capability,
)
from app.domain.tools import InvestigationToolContext, create_domain_tools
from app.investigation import (
    CanonicalNarrativeTrace,
    CaptureInvestigationScopeRequest,
    CheckpointState,
    CreateInvestigationCheckpointRequest,
    InvestigationCases,
    InvestigationEvalFailure,
    InvestigationOrigin,
    InvestigationProjectionService,
    InvestigationStartRequest,
    InvestigationTrajectoryMode,
    LinkInvestigationTrajectoryRequest,
    SynthesisClaim,
    TrajectoryContinuationStatus,
    evaluate_canonical_narratives,
    evaluate_maestro_synthesis,
)
from app.investigation.retention import InvestigationConversationRetention
from app.price_research import PriceResearchAdmittedStateAdapter
from app.services.maestro_agent import MaestroAgentService
from app.services.price_evidence_service import PriceEvidenceService
from app.services.turn_steering import TurnSteeringService
from app.workspace_core import ConversationCases, ExecutionContext, PermitAllAuthorizationPolicy, WorkspaceCoreService


def _artifact(*, capability="pesquisa_precos"):
    return {
        "investigation_id": "inv-151",
        "selected_scope_id": "scope-151",
        "referential_revision": "rev-151",
        "primary_capability": capability,
        "admitted_evidence": [
            {
                "id": "obs-1",
                "candidate_id": 15101,
                "source_reference": "evidence:obs-1",
                "quote": "A garantia mínima exigida é de 36 meses para o equipamento.",
                "verification_state": "verified",
            },
            {
                "id": "obs-2",
                "candidate_id": 15102,
                "source_reference": "evidence:obs-2",
                "quote": "Preço homologado do item: R$ 4.850,00 por unidade.",
                "verification_state": "verified",
            },
        ],
        "limitations": ["um candidato permaneceu sem anexo legível"],
        "open_questions": ["confirmar assistência técnica"],
    }


def test_product_eval_normalizes_one_maestro_synthesis_with_complete_provenance():
    result = evaluate_maestro_synthesis(
        _artifact(),
        [
            SynthesisClaim(
                "O candidato 15101 exige garantia explícita de 36 meses.",
                ("evidence:obs-1",),
                candidate_id=15101,
            ),
            SynthesisClaim(
                "A síntese comparativa também usa o preço homologado do candidato 15102.",
                ("evidence:obs-2",),
                candidate_id=15102,
            ),
        ],
        require_all_admitted_sources=True,
    )

    assert result["synthesis_owner"] == "maestro"
    assert result["investigation_id"] == "inv-151"
    assert result["scope_snapshot_id"] == "scope-151"
    assert result["source_references"] == [
        "evidence:obs-1",
        "evidence:obs-2",
    ]
    assert result["limitations"]
    assert result["open_questions"]


@pytest.mark.parametrize(
    "claim",
    [
        SynthesisClaim("Afirmação sem fonte admitida.", ()),
        SynthesisClaim("Fonte inventada.", ("evidence:inexistente",)),
        SynthesisClaim(
            "Fonte real atribuída ao candidato errado.",
            ("evidence:obs-2",),
            candidate_id=15101,
        ),
    ],
)
def test_product_eval_hard_fails_unsupported_or_misattributed_evidence(claim):
    with pytest.raises(InvestigationEvalFailure):
        evaluate_maestro_synthesis(_artifact(), [claim])


def test_product_eval_hard_fails_when_synthetic_conclusion_hides_supporting_sources():
    with pytest.raises(InvestigationEvalFailure, match="provenance is incomplete"):
        evaluate_maestro_synthesis(
            _artifact(),
            [
                SynthesisClaim(
                    "A garantia mínima exigida é de 36 meses.",
                    ("evidence:obs-1",),
                )
            ],
            require_all_admitted_sources=True,
        )


def test_product_eval_pre_100_benchmarking_cannot_invent_canonical_evidence():
    artifact = _artifact(capability="benchmarking")
    artifact["benchmarking_notice"] = (
        "Nenhum Benchmarking Finding canônico foi admitido; a síntese permanece conversacional."
    )

    with pytest.raises(InvestigationEvalFailure, match="Benchmarking"):
        evaluate_maestro_synthesis(
            artifact,
            [SynthesisClaim("Síntese comparativa.", ("evidence:obs-1",))],
        )


def test_product_eval_hard_fails_semantically_incompatible_verified_quote():
    with pytest.raises(InvestigationEvalFailure, match="semantically support"):
        evaluate_maestro_synthesis(
            _artifact(),
            [
                SynthesisClaim(
                    "O candidato 15101 exige entrega em cinco dias.",
                    ("evidence:obs-1",),
                    candidate_id=15101,
                )
            ],
        )


def test_product_eval_hard_fails_polarity_contradiction_in_verified_quote():
    with pytest.raises(InvestigationEvalFailure, match="contradict"):
        evaluate_maestro_synthesis(
            _artifact(),
            [
                SynthesisClaim(
                    "A garantia não é exigida para o candidato 15101.",
                    ("evidence:obs-1",),
                    candidate_id=15101,
                )
            ],
        )


def test_product_eval_rejects_written_cardinality_not_shown_by_evidence():
    artifact = _artifact()
    artifact["admitted_evidence"][0]["quote"] = (
        "Quatro de seis referências comparáveis foram encontradas."
    )

    with pytest.raises(InvestigationEvalFailure, match="numeric claim anchors"):
        evaluate_maestro_synthesis(
            artifact,
            [
                SynthesisClaim(
                    "Cinco de seis referências comparáveis foram encontradas.",
                    ("evidence:obs-1",),
                )
            ],
        )


@pytest.mark.parametrize(
    ("claim_text", "evidence_quote"),
    [
        ("Prazo de entrega: 30 dias.", "Preço unitário: R$ 30,00."),
        ("Prazo de entrega: 30 dias.", "Prazo de validade: 30 dias."),
        ("30 dias de prazo de entrega.", "Prazo de validade: 30 dias."),
        ("Garantia de 12 meses.", "Quantidade: 12 unidades."),
    ],
)
def test_product_eval_rejects_numeric_match_without_semantic_field_support(
    claim_text, evidence_quote
):
    artifact = _artifact()
    artifact["admitted_evidence"][0]["quote"] = evidence_quote

    with pytest.raises(InvestigationEvalFailure, match="semantically support"):
        evaluate_maestro_synthesis(
            artifact,
            [
                SynthesisClaim(
                    claim_text,
                    ("evidence:obs-1",),
                    candidate_id=15101,
                )
            ],
        )


def test_semantic_support_requires_field_identity_for_known_numeric_relation():
    assert semantic_support_error(
        "Prazo de entrega: 30 dias",
        ["30 dias"],
    ) is not None
    assert semantic_support_error(
        "Prazo de entrega: 30 dias",
        ["Prazo de entrega: 30 dias"],
    ) is None
    assert semantic_support_error(
        "30 dias de prazo de entrega",
        ["Prazo de entrega: 30 dias"],
    ) is None


def test_semantic_support_keeps_material_number_when_it_matches_candidate_id():
    error = semantic_support_error(
        "Prazo de entrega: 30 dias",
        ["Prazo de entrega: 60 dias"],
        candidate_id=30,
    )

    assert error is not None
    assert semantic_support_error(
        "Candidato 30: prazo de entrega de 30 dias",
        ["Prazo de entrega: 60 dias"],
        candidate_id=30,
    ) is not None
    assert semantic_support_error(
        "Candidato 30: prazo de entrega de 30 dias",
        ["Prazo de entrega: 30 dias"],
        candidate_id=30,
    ) is None


@pytest.mark.parametrize(
    "claim_text",
    [
        "Preço homologado: R$ 4.850,00 por unidade.",
        "4.850,00 BRL por unidade de preço homologado.",
    ],
)
def test_semantic_support_preserves_brl_price_relations(claim_text):
    assert semantic_support_error(
        claim_text,
        ["Preço homologado: R$ 4.850,00 por unidade."],
    ) is None


def test_product_eval_distinguishes_observations_sharing_one_document_reference():
    artifact = _artifact()
    artifact["admitted_evidence"] = [
        {
            **artifact["admitted_evidence"][0],
            "source_reference": "documento-compartilhado",
        },
        {
            **artifact["admitted_evidence"][1],
            "source_reference": "documento-compartilhado",
        },
    ]

    result = evaluate_maestro_synthesis(
        artifact,
        [
            SynthesisClaim(
                "A garantia exigida é de 36 meses.",
                ("obs-1",),
                candidate_id=15101,
            ),
            SynthesisClaim(
                "O preço homologado é R$ 4.850,00 por unidade.",
                ("obs-2",),
                candidate_id=15102,
            ),
        ],
        require_all_admitted_sources=True,
    )

    assert result["source_references"] == ["documento-compartilhado"]
    assert [claim["evidence_ids"] for claim in result["claims"]] == [["obs-1"], ["obs-2"]]
def test_product_eval_accepts_supported_multi_source_claim_without_fabricated_locators():
    result = evaluate_maestro_synthesis(
        _artifact(),
        [
            SynthesisClaim(
                "A garantia é de 36 meses e o preço homologado é R$ 4.850,00 por unidade.",
                ("evidence:obs-1", "evidence:obs-2"),
            )
        ],
    )

    assert result["source_references"] == ["evidence:obs-1", "evidence:obs-2"]


def test_product_eval_hard_fails_when_evidence_is_not_verifiable():
    artifact = _artifact()
    artifact["admitted_evidence"][0]["verification_state"] = "failed"

    with pytest.raises(InvestigationEvalFailure, match="verified"):
        evaluate_maestro_synthesis(
            artifact,
            [
                SynthesisClaim(
                    "A garantia mínima é de 36 meses.",
                    ("evidence:obs-1",),
                    candidate_id=15101,
                )
            ],
        )


def test_consolidation_removes_first_party_deep_analysis_transport_and_retains_upstream_policy():
    backend_root = Path(__file__).parents[1]
    repo_root = backend_root.parent
    assert not (backend_root / "app" / "api" / "analysis_stream.py").exists()

    main_source = (backend_root / "main.py").read_text(encoding="utf-8")
    store_source = (repo_root / "frontend" / "src" / "store" / "workspaceStore.js").read_text(
        encoding="utf-8"
    )
    adapter_source = (
        repo_root / "frontend" / "src" / "adapters" / "MaestroAgUiRuntimeAdapter.js"
    ).read_text(encoding="utf-8")
    combined = "\n".join((main_source, store_source, adapter_source))
    assert "deep_analysis/stream" not in combined
    assert "deep_analysis/iniciar" not in combined
    assert "deep_analysis/resume" not in combined

    adr = (repo_root / "docs" / "adr" / "ADR-006-subagent-architecture.md").read_text(
        encoding="utf-8"
    )
    assert "ReSum" in adr and "DeerFlow" in adr and "Hermes" in adr and "Step-DeepResearch" in adr
    assert "notices/licenses" in adr
    assert "strategy identity" in adr


def test_issue_151_migration_persists_provider_neutral_eval_and_admission_identity():
    backend_root = Path(__file__).parents[1]
    migration = (
        backend_root
        / "alembic"
        / "versions"
        / "f151c4d5e6a7_finalize_investigation_eval_contract.py"
    ).read_text(encoding="utf-8")

    for column in (
        "admission_operation_id",
        "strategy_id",
        "strategy_version",
        "strategy_origin",
        "strategy_notice",
        "harness_id",
        "harness_version",
        "model_id",
        "target_scope_count",
        "steering_count",
        "proposed_claim_count",
        "admitted_evidence_count",
    ):
        assert f'"{column}"' in migration
    assert '"uq_price_observations_admission_operation"' in migration


def test_price_research_finding_migration_is_chained_and_reversible():
    backend_root = Path(__file__).parents[1]
    migration = (
        backend_root
        / "alembic"
        / "versions"
        / "f152a6b7c8d9_add_price_research_findings.py"
    ).read_text(encoding="utf-8")

    assert 'revision = "f152a6b7c8d9"' in migration
    assert 'down_revision = "f151c4d5e6a7"' in migration
    assert '"price_research_findings"' in migration
    for column in (
        "investigation_id",
        "scope_snapshot_id",
        "referential_revision",
        "candidate_id",
        "claim_text",
        "evidence_refs_json",
        "assessment_refs_json",
        "requires_comparability",
        "admission_operation_id",
    ):
        assert f'"{column}"' in migration
    assert '"uq_price_research_findings_admission_operation"' in migration
    assert 'op.drop_table("price_research_findings")' in migration

    category_migration = (
        backend_root
        / "alembic"
        / "versions"
        / "f153b8c9d1e4_add_price_finding_category.py"
    ).read_text(encoding="utf-8")
    assert 'revision = "f153b8c9d1e4"' in category_migration
    assert 'down_revision = "f152a6b7c8d9"' in category_migration
    assert '"category"' in category_migration
    assert 'server_default="neutral_fact"' in category_migration
    assert 'op.drop_column("price_research_findings", "category")' in category_migration


def test_capability_vocabulary_accepts_enum_and_preserves_public_values():
    assert normalize_research_capability(ResearchCapability.PRICE_RESEARCH) == (
        "pesquisa_precos"
    )
    assert is_price_research(ResearchCapability.PRICE_RESEARCH)
    assert normalize_research_capability(" benchmarking ") == "benchmarking"


def test_terminal_synthesis_tool_admits_capability_finding_and_projects_exact_provenance(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'terminal-synthesis-151.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    db = factory()
    workspace_id = "ws-terminal-synthesis-151"
    candidate_id = 15191
    db.add(
        Workspace(
            id=workspace_id,
            descricao_necessidade="Aquisição de notebooks",
            criterios_json='{"objeto":"notebook"}',
            active_referential_revision="rev-terminal-151",
            modo_operacao="pesquisa_precos",
        )
    )
    db.add(
        ResearchReferentialRevision(
            workspace_id=workspace_id,
            revision_id="rev-terminal-151",
            sequence=1,
            descricao_necessidade="Aquisição de notebooks",
            criterios_json='{"objeto":"notebook"}',
            confirmed_by="system:test",
            confirmed_at=datetime.now(timezone.utc),
        )
    )
    db.add(
        WorkspaceCandidate(
            id=candidate_id,
            workspace_id=workspace_id,
            numero_controle_pncp="terminal-synthesis-151",
            title="Notebook homologado",
        )
    )
    db.commit()

    policy = PermitAllAuthorizationPolicy()
    context = ExecutionContext.system(workspace_id, subject="test-151")
    cases = InvestigationCases(policy)
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id=workspace_id,
            mission="Confirmar preço homologado do notebook",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Preço homologado",
            candidate_ids=(candidate_id,),
        ),
    )
    scope = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id=workspace_id,
            investigation_id=investigation.id,
            candidate_ids=(candidate_id,),
            reason="terminal_synthesis_scope",
        ),
    )
    evidence = PriceEvidenceService()
    observation = evidence.create_observation(
        db,
        workspace_id,
        candidate_id,
        source_identity="pncp:terminal-synthesis-151",
        source_reference="PNCP-TERMINAL-151",
        item_key="notebook-1",
        description="Notebook i7 16GB",
        quantity=1,
        unit="UN",
        unit_price=4850,
        total_price=4850,
        evidence_quote="Preço homologado: R$ 4.850,00 por unidade.",
        verification_state="verified",
        discovery_referential_revision="rev-discovery-before-terminal-151",
        admission_operation_id="obs:terminal-synthesis-151",
    )
    assessment = evidence.assess_comparability(
        db,
        workspace_id,
        observation.id,
        referential_revision="rev-terminal-151",
        score=92,
        rationale="Escopo, unidade e especificação compatíveis.",
    )
    tools = {
        tool.__name__: tool
        for tool in create_domain_tools(
            db,
            workspace_id,
            investigation_context=InvestigationToolContext(
                investigation_id=investigation.id,
                trigger_ref="turn-terminal-synthesis-151",
            ),
        )
    }
    from google.antigravity.connections.local.local_connection import callable_to_tool_proto
    from google.antigravity.tools.tool_runner import ToolRunner

    runner = ToolRunner(tools=list(tools.values()))
    proto = callable_to_tool_proto(
        tools["registrar_sintese_pesquisa_precos"],
        tool_runner=runner,
    )
    schema = json.loads(proto.parameters_json_schema)
    finding_schema = schema["properties"]["achados"]["items"]
    assert set(finding_schema["required"]) >= {
        "texto",
        "evidence_ids",
        "assessment_ids",
    }

    recorded = tools["registrar_sintese_pesquisa_precos"](
        [
            {
                "texto": "O preço homologado verificável é R$ 4.850,00 por unidade.",
                "candidate_id": candidate_id,
                "evidence_ids": [observation.id],
                "assessment_ids": [assessment.id],
                "comparability_dependent": True,
            }
        ],
        scope.id,
    )

    class _ProjectionAdapter:
        def list_observations(self, active_db, _context, active_workspace_id, *, candidate_id=None):
            return [
                evidence.observation_payload(row)
                for row in evidence.list_observations(
                    active_db,
                    active_workspace_id,
                    candidate_id=candidate_id,
                )
            ]

        def list_findings(
            self,
            active_db,
            _context,
            active_workspace_id,
            *,
            investigation_id=None,
            referential_revision=None,
            scope_snapshot_id=None,
        ):
            return [
                evidence.finding_payload(row)
                for row in evidence.list_findings(
                    active_db,
                    active_workspace_id,
                    investigation_id=investigation_id,
                    referential_revision=referential_revision,
                    scope_snapshot_id=scope_snapshot_id,
                )
            ]

    artifact = InvestigationProjectionService(
        policy,
        price_research=_ProjectionAdapter(),
    ).research_artifact(
        db,
        context,
        workspace_id=workspace_id,
        investigation_id=investigation.id,
    )

    assert len(recorded["canonical_finding_ids"]) == 1
    assert artifact["conclusions"] == [
        {
            "text": "O preço homologado verificável é R$ 4.850,00 por unidade.",
            "candidate_id": candidate_id,
            "evidence_ids": [observation.id],
        }
    ]
    assert [item["id"] for item in artifact["admitted_evidence"]] == [observation.id]
    latest = cases.list_checkpoints(db, context, workspace_id, investigation.id)[-1]
    assert latest.reason == "maestro_terminal_synthesis"
    assert latest.state.admitted_finding_refs == tuple(recorded["canonical_finding_ids"])
    assert latest.state.synthesis_claims[0].finding_ref == recorded["canonical_finding_ids"][0]

    empty_investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id=workspace_id,
            mission="Registrar ausência de achado canônico",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Sem achado admissível",
            candidate_ids=(candidate_id,),
        ),
    )
    empty_scope = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id=workspace_id,
            investigation_id=empty_investigation.id,
            candidate_ids=(candidate_id,),
            reason="empty_terminal_synthesis_scope",
        ),
    )
    empty_tools = {
        tool.__name__: tool
        for tool in create_domain_tools(
            db,
            workspace_id,
            investigation_context=InvestigationToolContext(
                investigation_id=empty_investigation.id,
                trigger_ref="turn-empty-terminal-synthesis-151",
            ),
        )
    }
    empty_recorded = empty_tools["registrar_sintese_pesquisa_precos"]([], empty_scope.id)
    empty_artifact = InvestigationProjectionService(
        policy,
        price_research=_ProjectionAdapter(),
    ).research_artifact(
        db,
        context,
        workspace_id=workspace_id,
        investigation_id=empty_investigation.id,
    )
    assert empty_recorded["canonical_finding_ids"] == []
    assert empty_artifact["conclusions"] == []

    db.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.mark.asyncio
async def test_product_eval_executes_human_maestro_strategy_flow_and_scores_canonical_narratives(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'product-eval-151.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    db = factory()
    workspace_id = "ws-product-eval-151"
    db.add(Workspace(
        id=workspace_id,
        descricao_necessidade="Aquisição de notebooks",
        criterios_json='{"objeto":"notebook"}',
        active_referential_revision="rev-product-151",
        modo_operacao="pesquisa_precos",
    ))
    db.add(ResearchReferentialRevision(
        workspace_id=workspace_id,
        revision_id="rev-product-151",
        sequence=1,
        descricao_necessidade="Aquisição de notebooks",
        criterios_json='{"objeto":"notebook"}',
        confirmed_by="system:product-eval",
        confirmed_at=datetime.now(timezone.utc),
    ))
    candidates = [
        WorkspaceCandidate(
            id=151000 + index,
            workspace_id=workspace_id,
            numero_controle_pncp=f"pncp-product-{index}",
            title=f"Candidate {index}",
        )
        for index in range(205)
    ]
    db.add_all(candidates[:200])
    db.commit()

    context = ExecutionContext.system(workspace_id, subject="product-eval-151")
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    focus_packet = {
        "candidate": {"id": candidates[0].id, "numero_controle_pncp": "pncp-product-0"},
        "files": [
            {"file_id": "edital", "name": "edital.pdf"},
            {"file_id": "tr", "name": "termo-referencia.pdf"},
            {"file_id": "ata", "name": "ata.pdf"},
        ],
        "evidence": [],
        "active_referential_revision": "rev-product-151",
        "active_capability": "pesquisa_precos",
    }
    focused = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id=workspace_id,
            mission="Verificar garantia, entrega e assistência",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Garantia, entrega e assistência",
            candidate_ids=(candidates[0].id,),
        ),
    )

    focused_conversation = WorkspaceConversation(
        id="conversation-focused-product-151",
        workspace_id=workspace_id,
        title="Eval focado",
    )
    focused_turn_ids = {
        "direct": "turn-direct-product-151",
        "deep": "turn-deep-product-151",
        "later": "turn-later-product-151",
        "independent": "turn-independent-product-151",
    }
    db.add(focused_conversation)
    db.add_all(
        WorkspaceTurn(
            id=turn_id,
            workspace_id=workspace_id,
            conversation_id=focused_conversation.id,
            outcome_status="completed",
        )
        for turn_id in focused_turn_ids.values()
    )
    db.commit()

    class _ProductEvalStrategy:
        def __init__(self):
            self.plans = {}
            self.wide_plan = None
            self.wide_record = None
            self.growth_plan = None
            self.growth_record = None

        def can_resume_child_trajectory(self, provider_ref: str) -> bool:
            return provider_ref == "provider-deep-product-151"

        async def stream_run(self, agent_context, persistence=None):
            scenario = agent_context.metadata.get("eval_scenario")
            plan = agent_context.metadata.get("investigation_trajectory_plan")
            if scenario in {"direct", "deep", "later", "independent", "deletion"}:
                self.plans[scenario] = plan
            if scenario in {"deep", "independent"} and plan is not None:
                with factory() as runtime_db:
                    runtime_db.add(
                        WorkspaceTurn(
                            id=f"child-{scenario}-product-151",
                            workspace_id=workspace_id,
                            conversation_id=agent_context.metadata.get("conversation_id"),
                            parent_turn_id=agent_context.metadata.get("turn_id"),
                            trajectory_id=f"trajectory-{scenario}-product-151",
                            trajectory_kind="child",
                            sdk_trajectory_id=(
                                "provider-deep-product-151"
                                if scenario == "deep"
                                else "provider-independent-product-151"
                            ),
                            outcome_status="completed",
                        )
                    )
                    runtime_db.commit()
            if scenario in {"wide", "growth"}:
                tools = {tool.__name__: tool for tool in agent_context.tools}
                prepared = tools["preparar_cobertura_investigacao"](
                    agent_context.user_message
                )
                candidate_ids = list(prepared["candidate_ids_to_evaluate"])
                ambiguous = {
                    candidates[17].id,
                    candidates[83].id,
                    candidates[149].id,
                }
                units = [
                    {
                        "candidate_id": candidate_id,
                        "disposition": (
                            "unresolved"
                            if scenario == "wide" and candidate_id in ambiguous
                            else "resolved"
                        ),
                    }
                    for candidate_id in candidate_ids
                ]
                reasons = (
                    {
                        f"candidate:{candidate_id}": "ambiguidade material"
                        for candidate_id in ambiguous
                        if candidate_id in candidate_ids
                    }
                    if scenario == "wide"
                    else {}
                )
                recorded = tools["registrar_cobertura_investigacao"](
                    prepared["scope_snapshot_id"], units, reasons
                )
                if scenario == "wide":
                    self.wide_plan = agent_context.metadata["investigation_wide_coverage_plan"]
                    self.wide_record = agent_context.metadata["investigation_wide_coverage_record"]
                else:
                    self.growth_plan = agent_context.metadata["investigation_wide_coverage_plan"]
                    self.growth_record = agent_context.metadata["investigation_wide_coverage_record"]
                assert recorded["checkpoint_id"] == agent_context.metadata[
                    "investigation_wide_coverage_record"
                ]["checkpoint_id"]
            yield AgentEvent(AgentEventType.MESSAGE, {"text": f"eval:{scenario}"})

    strategy = _ProductEvalStrategy()
    maestro = MaestroAgentService(
        llm=object(),
        session_factory=factory,
        authorization_policy=PermitAllAuthorizationPolicy(),
        runtime=strategy,
    )

    async def run_maestro_turn(
        scenario: str,
        message: str,
        *,
        investigation_id: str,
        conversation_id: str,
        turn_id: str,
        candidate_id=None,
        packet=None,
    ):
        metadata = {
            "eval_scenario": scenario,
            "investigation_id": investigation_id,
            "conversation_id": conversation_id,
            "turn_id": turn_id,
        }
        if candidate_id is not None:
            metadata["focused_candidate_id"] = candidate_id
        if packet is not None:
            metadata["workspace_context"] = packet
        agent_context = AgentInputContext(
            workspace_id=workspace_id,
            workspace_type="pesquisa_precos",
            descricao_necessidade="Aquisição de notebooks",
            criterios={"objeto": "notebook"},
            maestro_instructions="",
            user_message=message,
            metadata=metadata,
        )
        events = [event async for event in maestro.stream_run(agent_context)]
        assert not [event for event in events if event.event_type is AgentEventType.ERROR]

    async def run_focused_turn(scenario: str, message: str):
        await run_maestro_turn(
            scenario,
            message,
            investigation_id=focused.id,
            conversation_id=focused_conversation.id,
            turn_id=focused_turn_ids[scenario],
            candidate_id=candidates[0].id,
            packet=focus_packet,
        )

    await run_focused_turn("direct", "Qual é a garantia no edital?")
    await run_focused_turn("deep", "Compare todos os documentos sobre garantia.")
    await run_focused_turn("later", "Retome a análise anterior uma semana depois.")
    await run_focused_turn("independent", "Faça uma revisão independente da garantia.")

    direct = strategy.plans["direct"]
    deep = strategy.plans["deep"]
    later = strategy.plans["later"]
    independent = strategy.plans["independent"]
    assert independent.mode is InvestigationTrajectoryMode.INDEPENDENT_REVIEW
    focused_trajectories = cases.list_trajectories(db, context, workspace_id, focused.id)

    delete_conversation = WorkspaceConversation(
        id="conversation-delete-151",
        workspace_id=workspace_id,
        title="Conversa apagável",
        sdk_conversation_id="provider-delete-151",
    )
    delete_turn = WorkspaceTurn(
        id="turn-delete-151",
        workspace_id=workspace_id,
        conversation_id=delete_conversation.id,
        outcome_status="completed",
    )
    db.add_all((delete_conversation, delete_turn))
    db.commit()
    delete_investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id=workspace_id,
            mission="Continuar após apagar a conversa",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Continuidade após exclusão",
            candidate_ids=(candidates[1].id,),
        ),
    )
    delete_scope = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id=workspace_id,
            investigation_id=delete_investigation.id,
            candidate_ids=(candidates[1].id,),
            reason="initial_scope",
        ),
    )
    cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id=workspace_id,
            investigation_id=delete_investigation.id,
            trajectory_id="delete-trajectory-151",
            purpose="investigate",
            candidate_id=candidates[1].id,
            conversation_id=delete_conversation.id,
            root_turn_id=delete_turn.id,
            provider_trajectory_ref="provider-delete-child-151",
            continuation_status=TrajectoryContinuationStatus.RESUMABLE,
        ),
    )
    conversations = ConversationCases(
        WorkspaceCoreService(),
        PermitAllAuthorizationPolicy(),
        InvestigationConversationRetention(PriceResearchAdmittedStateAdapter()),
    )
    deleted = conversations.delete(db, context, workspace_id, delete_conversation.id)
    delete_successor_conversation = WorkspaceConversation(
        id="conversation-delete-successor-151",
        workspace_id=workspace_id,
        title="Retomada após exclusão",
    )
    delete_successor_turn = WorkspaceTurn(
        id="turn-delete-successor-151",
        workspace_id=workspace_id,
        conversation_id=delete_successor_conversation.id,
        outcome_status="completed",
    )
    db.add_all((delete_successor_conversation, delete_successor_turn))
    db.commit()
    await run_maestro_turn(
        "deletion",
        "Retome o que faltava descobrir após a conversa anterior ter sido removida.",
        investigation_id=delete_investigation.id,
        conversation_id=delete_successor_conversation.id,
        turn_id=delete_successor_turn.id,
        candidate_id=candidates[1].id,
        packet={**focus_packet, "candidate": {"id": candidates[1].id}},
    )
    deletion_continuation = strategy.plans["deletion"]

    steering_conversation = WorkspaceConversation(
        id="conversation-steering-151",
        workspace_id=workspace_id,
        title="Steering",
    )
    steering_turn = WorkspaceTurn(
        id="turn-steering-151",
        workspace_id=workspace_id,
        conversation_id=steering_conversation.id,
        outcome_status="running",
    )
    db.add_all((steering_conversation, steering_turn))
    db.commit()
    steering_service = TurnSteeringService(db)
    steering = steering_service.enqueue(
        workspace_id,
        steering_conversation.id,
        steering_turn.id,
        content="Priorize prazo de entrega e assistência no Rio.",
        client_message_id="steering-product-151",
        idempotency_key="steering-product-151",
        investigation_id=focused.id,
    )
    successor = WorkspaceTurn(
        id="turn-steering-successor-151",
        workspace_id=workspace_id,
        conversation_id=steering_conversation.id,
        outcome_status="running",
    )
    db.add(successor)
    db.commit()
    steering_service.bind_root_message(
        workspace_id, steering_conversation.id, successor.id,
        content= "Priorize prazo de entrega e assistência no Rio.",
        client_message_id="steering-product-151",
    )
    db.refresh(steering)

    wide = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id=workspace_id,
            mission="Responder pergunta focada em cerca de 200 candidatos",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="benchmarking",
            summary_line="Cobertura ampla",
            candidate_ids=tuple(candidate.id for candidate in candidates[:200]),
        ),
    )
    initial_scope = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id=workspace_id,
            investigation_id=wide.id,
            candidate_ids=tuple(candidate.id for candidate in candidates[:200]),
            reason="initial_scope",
        ),
    )
    wide_conversation = WorkspaceConversation(
        id="conversation-wide-product-151",
        workspace_id=workspace_id,
        title="Eval amplo",
    )
    wide_turn = WorkspaceTurn(
        id="turn-wide-product-151",
        workspace_id=workspace_id,
        conversation_id=wide_conversation.id,
        outcome_status="completed",
    )
    growth_turn = WorkspaceTurn(
        id="turn-growth-product-151",
        workspace_id=workspace_id,
        conversation_id=wide_conversation.id,
        outcome_status="completed",
    )
    db.add_all((wide_conversation, wide_turn, growth_turn))
    db.commit()

    await run_maestro_turn(
        "wide",
        "Quais candidatos exigem aprofundamento?",
        investigation_id=wide.id,
        conversation_id=wide_conversation.id,
        turn_id=wide_turn.id,
    )
    wide_plan = strategy.wide_plan
    wide_summary = strategy.wide_record
    assert wide_plan is not None
    assert wide_summary is not None
    ambiguous_ids = {candidates[17].id, candidates[83].id, candidates[149].id}

    db.add_all(candidates[200:])
    db.commit()
    expanded_scope = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id=workspace_id,
            investigation_id=wide.id,
            candidate_ids=tuple(candidate.id for candidate in candidates),
            reason="pagination_expansion",
        ),
    )
    await run_maestro_turn(
        "growth",
        "Atualize a cobertura com os novos candidatos.",
        investigation_id=wide.id,
        conversation_id=wide_conversation.id,
        turn_id=growth_turn.id,
    )
    growth_plan = strategy.growth_plan
    assert growth_plan is not None

    traces = [
        CanonicalNarrativeTrace(
            name="direct_read",
            route=direct.mode.value,
            document_count=len(direct.focus_packet["files"]),
            child_count=0,
        ),
        CanonicalNarrativeTrace(
            name="deep_multi_document",
            route=deep.mode.value,
            document_count=len(deep.focus_packet["files"]),
            child_count=len(
                [trajectory for trajectory in focused_trajectories if trajectory.purpose == "investigate"]
            ),
        ),
        CanonicalNarrativeTrace(
            name="long_later_follow_up",
            reused_prior_work=later.mode is InvestigationTrajectoryMode.RESUME,
        ),
        CanonicalNarrativeTrace(
            name="deletion_restart",
            conversation_deleted=deleted["deleted_conversation_id"] == "conversation-delete-151",
            checkpoint_successor=(
                deletion_continuation.mode is InvestigationTrajectoryMode.SUCCESSOR
                and deletion_continuation.checkpoint is not None
                and deletion_continuation.checkpoint.state.current_scope_snapshot_id == delete_scope.id
            ),
        ),
        CanonicalNarrativeTrace(
            name="steering",
            steering_received=1 if steering.status in {"pending", "applied"} else 0,
            steering_applied=int(steering.status == "applied"),
        ),
        CanonicalNarrativeTrace(
            name="independent_verification",
            independent_trajectory_count=len(
                [
                    trajectory
                    for trajectory in focused_trajectories
                    if trajectory.purpose in {"investigate", "independent_review"}
                ]
            ),
        ),
        CanonicalNarrativeTrace(
            name="batch_before_selective_fan_out",
            population_count=wide_plan.scope_snapshot.population_count,
            batch_coverage_count=len(wide_summary["evaluated_candidate_ids"]),
            selective_deepening_count=len(wide_summary["deepening_reasons"]),
        ),
        CanonicalNarrativeTrace(
            name="workspace_growth",
            old_scope_count=initial_scope.population_count,
            new_scope_count=expanded_scope.population_count,
            new_candidates_evaluated_first=len(growth_plan.candidate_ids_to_evaluate),
            old_candidates_reanalyzed=len(
                set(growth_plan.candidate_ids_to_evaluate) & set(initial_scope.candidate_ids)
            ),
        ),
    ]
    scored = evaluate_canonical_narratives(traces)
    assert scored == {
        "scenario_count": 8,
        "passed": 8,
        "score": 1.0,
        "scenarios": {
            "direct_read": True,
            "deep_multi_document": True,
            "long_later_follow_up": True,
            "deletion_restart": True,
            "steering": True,
            "independent_verification": True,
            "batch_before_selective_fan_out": True,
            "workspace_growth": True,
        },
    }

    db.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
