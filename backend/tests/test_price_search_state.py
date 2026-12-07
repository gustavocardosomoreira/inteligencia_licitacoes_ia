"""Expansion receipts, not model assertions, govern estimated supplementation."""

import json

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.price_research import PriceResearchCases
from app.procurement.discovery import ProcurementDiscovery
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.ingestion import IngestionService
from app.services.price_evidence_service import PriceEvidenceService
from app.workspace_core import (
    ExecutionContext, PermitAllAuthorizationPolicy, ReferentialRevisionService,
    WorkspaceCoreService,
)


class EmptyPNCP:
    def buscar_contratacoes_por_texto(self, **kwargs):
        return {"items": []}

    def search_atas_rp(self, **kwargs):
        return {"items": []}


def test_explicit_target_requires_maestro_estimated_route_before_including_estimates(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'search-state.db').as_posix()}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    context = ExecutionContext.system("search-state")
    decisions = CandidateDecisionService()
    referentials = ReferentialRevisionService(decisions)
    ingestion = IngestionService(pncp_client=EmptyPNCP())
    cases = PriceResearchCases(
        PriceEvidenceService(), PermitAllAuthorizationPolicy(), referentials,
        discovery=ProcurementDiscovery(ingestion),
        workspace_core=WorkspaceCoreService(ingestion_service=ingestion, decision_service=decisions),
    )
    with sessions() as db:
        db.add(Workspace(id="search-state", descricao_necessidade="Papel A4", criterios_json=json.dumps({})))
        db.add(WorkspaceCandidate(id=1, workspace_id="search-state", numero_controle_pncp="source", title="Papel"))
        db.commit()
        referentials.confirm_revision(db, "search-state", "rev-1", actor="test")
        observation = cases.create_observation(
            db, context, "search-state", candidate_id=1,
            source_identity="pncp:price", item_key="1", description="Papel A4",
            unit="resma", unit_price=20, evidence_quote="Resma R$20,00",
            price_basis="estimated", verification_state="verified",
        )
        cases.assess_observation(
            db, context, "search-state", observation["id"],
            referential_revision="rev-1", reference_target_key="rev-1:scope",
            score=95, rationale="Mesma resma", unit_understood=True,
        )

        before = cases.report_projection(
            db, context, "search-state", referential_revision="rev-1",
            reference_target_key="rev-1:scope",
        )
        assert before["primary_statistics"]["quantidade_amostras"] == 0

        homologated = cases.expand_evidence(
            db, context, "search-state", query="papel A4",
            referential_revision="rev-1", reference_target_key="rev-1:scope",
        )
        assert homologated["phase"] == "homologated"
        assert homologated["search_receipt_id"]
        still_before = cases.report_projection(
            db, context, "search-state", referential_revision="rev-1",
            reference_target_key="rev-1:scope",
        )
        assert still_before["primary_statistics"]["quantidade_amostras"] == 0

        estimated = cases.expand_evidence(
            db, context, "search-state", query="papel A4",
            referential_revision="rev-1", reference_target_key="rev-1:scope",
            price_basis="estimated",
        )
        assert estimated["phase"] == "estimated"
        assert estimated["search_receipt_id"]

    with sessions() as db:
        after = cases.report_projection(
            db, context, "search-state", referential_revision="rev-1",
            reference_target_key="rev-1:scope",
        )
        assert after["primary_statistics"]["quantidade_amostras"] == 1
        assert after["primary_statistics"]["mediana"] == 20
        assert after["collection"]["estimated_supplement_authorized"] is True
    engine.dispose()
