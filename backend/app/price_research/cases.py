"""Scoped application cases for revision-aware Price Research."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Callable, Optional, Protocol, Sequence

from sqlalchemy.orm import Session
from pydantic import ValidationError

from app.domain.research_capability import is_price_research
from app.procurement.discovery import ProcurementDiscovery
from app.investigation.progress_persistence import lock_progress_workspace
from app.services.price_evidence_service import PriceEvidenceService
from app.price_research.source_observations import PriceObservationProposal
from app.workspace_core.execution import AuthorizationDenied, AuthorizationPolicy, ExecutionContext
from app.workspace_core.referential import ReferentialRevisionService
from app.workspace_core.service import WorkspaceCoreService


class _ReportGateway(Protocol):
    async def obter_dados_relatorio_consolidado(self, **kwargs: Any) -> dict[str, Any]: ...

    def gerar_planilha_excel(self, dados: dict[str, Any]) -> Any: ...

    def gerar_relatorio_pdf(self, dados: dict[str, Any]) -> Any: ...


class PriceResearchCases:
    """Coordinate scope/revision checks around the existing price-evidence module."""

    def __init__(
        self,
        evidence: PriceEvidenceService,
        policy: AuthorizationPolicy,
        referentials: ReferentialRevisionService,
        *,
        reports: Optional[_ReportGateway] = None,
        discovery: Optional[ProcurementDiscovery] = None,
        workspace_core: Optional[WorkspaceCoreService] = None,
        document_sources: Optional[Any] = None,
    ) -> None:
        self._evidence = evidence
        self._policy = policy
        self._referentials = referentials
        self._reports = reports
        self._discovery = discovery
        self._workspace_core = workspace_core
        self._document_sources = document_sources

    @property
    def policy(self):
        return self._evidence.policy

    def _authorize(
        self,
        context: ExecutionContext,
        *,
        action: str,
        workspace_id: str,
        resource_kind: Optional[str] = None,
        resource_id: Optional[str] = None,
    ) -> None:
        if context.workspace_id is not None and context.workspace_id != workspace_id:
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        self._policy.authorize(
            context,
            action=action,
            workspace_id=workspace_id,
            resource_kind=resource_kind,
            resource_id=resource_id,
        )

    def revalidate_scope(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        action: str = "price_research.access",
    ) -> None:
        self._authorize(context, action=action, workspace_id=workspace_id)
        self._evidence._workspace(db, workspace_id)

    def authorize_scope(
        self,
        context: ExecutionContext,
        workspace_id: str,
        *,
        action: str = "price_research.access",
    ) -> None:
        """Authorize a scoped adapter before it performs its own child lookup."""
        self._authorize(context, action=action, workspace_id=workspace_id)

    def _require_workflow_dependencies(
        self,
    ) -> tuple[ProcurementDiscovery, WorkspaceCoreService]:
        if self._discovery is None or self._workspace_core is None:
            raise RuntimeError("Dependências do workflow de Price Research não configuradas")
        return self._discovery, self._workspace_core

    def _after_external_wait(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        action: str,
        referential_revision: Optional[str],
    ) -> None:
        if db.in_transaction():
            db.rollback()
        db.expire_all()
        self.revalidate_scope(db, context, workspace_id, action=action)
        if referential_revision:
            self.require_active_revision(
                db, context, workspace_id, referential_revision
            )

    @staticmethod
    def _source_value(result: Any, *names: str) -> Optional[float]:
        for name in names:
            value = getattr(result, name, None)
            if value is None and isinstance(result, dict):
                value = result.get(name)
            if value in (None, ""):
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if number > 0:
                return number
        return None

    @classmethod
    def _source_basis(cls, result: Any) -> Optional[str]:
        if cls._source_value(result, "valorTotalHomologado", "valor_homologado") is not None:
            return "homologated"
        if cls._source_value(result, "valorTotalEstimado", "valor_estimado") is not None:
            return "estimated"
        return None

    @staticmethod
    def _source_field(result: Any, *names: str) -> Any:
        for name in names:
            value = getattr(result, name, None)
            if value is None and isinstance(result, dict):
                value = result.get(name)
            if value is not None:
                return value
        return None

    @classmethod
    def _source_identity(cls, result: Any) -> Optional[str]:
        identity = cls._source_field(
            result, "numero_controle_pncp", "numeroControlePNCP", "numero_controle_pncp_ata"
        )
        clean = str(identity or "").strip()
        return clean or None

    @classmethod
    def _candidate_record(cls, result: Any) -> Optional[dict[str, Any]]:
        identity = cls._source_identity(result)
        if identity is None:
            return None
        return {
            "numero_controle_pncp": identity,
            "title": cls._source_field(result, "title", "numero_ata") or identity,
            "description": cls._source_field(result, "description", "objeto"),
            "valor_estimado": cls._source_value(
                result, "valorTotalEstimado", "valor_estimado"
            ),
            "valor_homologado": cls._source_value(
                result, "valorTotalHomologado", "valor_homologado"
            ),
            "sigiloso": bool(cls._source_field(result, "sigiloso") or False),
            "orgao_nome": cls._source_field(result, "orgao_nome"),
            "uf": cls._source_field(result, "uf"),
            "data_publicacao": cls._source_field(
                result, "data_publicacao_pncp", "data_publicacao"
            ),
            "tipo_documento": cls._source_field(result, "tipo_documento") or "edital",
            "permite_adesao": cls._source_field(result, "permite_adesao"),
            "data_encerramento_proposta": cls._source_field(
                result, "data_encerramento_proposta"
            ),
            "tem_resultado": bool(
                cls._source_field(result, "tem_resultado", "existe_resultado") or False
            ),
        }

    def require_active_revision(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        revision: str,
        *,
        client_actor: Optional[str] = None,
    ) -> str:
        self._authorize(
            context,
            action="price_research.revision.use",
            workspace_id=workspace_id,
        )
        return self._referentials.require_active(
            db,
            workspace_id,
            revision,
            actor=context.audit_actor(client_actor),
        )

    def create_observation(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        **fields: Any,
    ) -> dict[str, Any]:
        candidate_id = fields["candidate_id"]
        if candidate_id is not None:
            candidate_id = int(candidate_id)
        self._authorize(
            context,
            action="price_research.observation.create",
            workspace_id=workspace_id,
            resource_kind="candidate" if candidate_id is not None else "document",
            resource_id=str(candidate_id) if candidate_id is not None else fields.get("source_document_id"),
        )
        discovery_revision = fields.get("discovery_referential_revision")
        if discovery_revision:
            fields["discovery_referential_revision"] = self.require_active_revision(
                db, context, workspace_id, discovery_revision
            )
        observation = self._evidence.create_observation(db, workspace_id, **fields)
        return self._evidence.observation_payload(observation)

    def _authorize_document_proof(
        self, db: Session, context: ExecutionContext, workspace_id: str,
        metadata: dict[str, Any], *, action: str,
    ) -> None:
        candidate_id = metadata["candidate_id"]
        self._authorize(
            context, action=action, workspace_id=workspace_id,
            resource_kind="candidate" if candidate_id is not None else "document",
            resource_id=str(candidate_id) if candidate_id is not None else str(metadata["arquivo_id"]),
        )
        if candidate_id is not None:
            candidate = self._evidence._candidate(db, workspace_id, int(candidate_id))
            if str(candidate.numero_controle_pncp) != str(metadata["numero_controle_pncp"]):
                raise ValueError("Fonte não pertence à contratação autorizada.")

    def admit_source_observation(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        source_ref: str,
        proposal: PriceObservationProposal | dict[str, Any],
        referential_revision: Optional[str] = None,
        document_sources: Optional[Any] = None,
        contract_fact: bool = False,
        observed_at: Optional[str] = None,
        notes: Optional[str] = None,
        replace_id: Optional[str] = None,
        replacement_evaluations: Optional[list[tuple[str, dict]]] = None,
    ) -> dict[str, Any]:
        """Admit or explicitly correct a fact against server-owned document evidence."""
        self.revalidate_scope(
            db, context, workspace_id, action="price_research.observation.admit"
        )
        try:
            proposed = PriceObservationProposal.model_validate(proposal)
        except ValidationError as exc:
            return {
                "status": "rejected",
                "code": "invalid_observation",
                "errors": exc.errors(include_input=False, include_context=False),
            }
        revision = self._workflow_revision(
            db, context, workspace_id, referential_revision
        )
        sources = document_sources or self._document_sources
        if sources is None:
            from app.procurement.document_sources import DocumentSourceStore

            sources = DocumentSourceStore()
        if db.in_transaction():
            db.rollback()
        from app.procurement.document_sources import DocumentSourceError

        try:
            metadata = sources.describe(source_ref, workspace_id=workspace_id)
            self._authorize_document_proof(
                db, context, workspace_id, metadata, action="price_research.observation.create",
            )
            if db.in_transaction():
                db.rollback()
            source = sources.resolve(
                source_ref, workspace_id=workspace_id,
                passage_ids=proposed.passage_ids,
            )
        except DocumentSourceError as exc:
            code = str(exc.code)
            return {
                "status": code if code in {"source_unavailable", "source_changed"} else "rejected",
                "code": code,
                "error": str(exc),
            }
        self._after_external_wait(
            db, context, workspace_id,
            action="price_research.observation.admit",
            referential_revision=revision,
        )
        self._authorize_document_proof(
            db, context, workspace_id, source, action="price_research.observation.create",
        )
        candidate_id = source["candidate_id"]
        candidate = (
            self._evidence._candidate(db, workspace_id, int(candidate_id))
            if candidate_id is not None else None
        )
        if candidate is None:
            return {
                "status": "rejected", "code": "source_candidate_mismatch",
                "error": "A fonte de preço deve pertencer a uma contratação do workspace. "
                         "Documentos referenciais da tela Início servem para compreender a necessidade.",
            }
        if candidate is not None and str(candidate.numero_controle_pncp) != str(source["numero_controle_pncp"]):
            return {"status": "rejected", "code": "source_candidate_mismatch"}
        pending = []
        if not proposed.unit:
            pending.append("unit")
        if proposed.unit_price is None and proposed.total_price is None:
            pending.append("unit_price_or_total_price")
        if pending and not contract_fact:
            return {
                "status": "needs_more_evidence",
                "source_ref": source_ref,
                "pending_fields": pending,
                "observation_id": None,
            }
        from app.services.evidence_verification import DEFAULT_EVIDENCE_QUOTE_VERIFIER

        quote = str(source["evidence_quote"])
        verification = DEFAULT_EVIDENCE_QUOTE_VERIFIER.verify(
            quote, source["texto"]
        )
        if not verification.verified:
            return {
                "status": "needs_more_evidence", "code": "evidence_not_verified",
                "source_ref": source_ref, "pending_fields": ["evidence"],
                "observation_id": None,
            }
        facts = proposed.model_dump(exclude={"passage_ids"})
        if contract_fact:
            facts["observed_at"] = observed_at
        identity = json.dumps(
            {"source_ref": source_ref, "facts": facts,
             "passage_ids": sorted(set(proposed.passage_ids))},
            sort_keys=True, ensure_ascii=False, separators=(",", ":"),
        )
        operation_id = "price-source:" + hashlib.sha256(identity.encode("utf-8")).hexdigest()
        if contract_fact or replace_id is not None:
            lock_progress_workspace(db, workspace_id)
            if revision:
                self.require_active_revision(db, context, workspace_id, revision)
        existing = next((
            item for item in self._evidence.list_observations(
                db, workspace_id, candidate_id=candidate_id,
                source_identity=source["source_identity"],
            ) if item.admission_operation_id == operation_id
        ), None)
        if not contract_fact:
            facts["observed_at"] = (
                candidate.data_publicacao.isoformat()
                if hasattr(candidate.data_publicacao, "isoformat")
                else str(candidate.data_publicacao) if candidate.data_publicacao else None
            )
        evaluations = replacement_evaluations or []
        current_by_target = {}
        if replace_id is not None:
            self._authorize(context, action="price_research.observation.create",
                            workspace_id=workspace_id, resource_kind="price_observation",
                            resource_id=replace_id)
            self._evidence._observation(db, workspace_id, replace_id)
            current_by_target = {
                row.reference_target_key: row
                for row in self._evidence.list_assessments(
                    db, workspace_id, replace_id, referential_revision=revision,
                )
                if row.qualitative_json
            }
            current_targets = set(current_by_target)
            if not current_targets.issubset({key for key, _ in evaluations}):
                raise ValueError("Informe as avaliações completas de todos os alvos já avaliados.")
        try:
            result = self.create_observation(
                db, context, workspace_id,
                candidate_id=candidate_id,
                source_identity=source["source_identity"],
                source_kind=source.get("source_type"),
                source_reference=source["numero_controle_pncp"],
                source_document_id=str(source["arquivo_id"]),
                source_document_name=source.get("source_document_name"),
                source_hash=source["source_hash"],
                evidence_quote=quote,
                evidence_page=source.get("evidence_page"),
                evidence_locator=json.dumps({"source_ref": source_ref,
                    "passage_ids": proposed.passage_ids}, sort_keys=True),
                evidence_pdf_path=source.get("pdf_path"),
                notes=notes,
                verification_state="verified",
                verification_reason=verification.details,
                discovery_referential_revision=revision,
                price_origin="source_document",
                admission_operation_id=operation_id,
                allow_incomplete_source=contract_fact,
                replace_id=replace_id,
                commit=replace_id is None and not contract_fact,
                **facts,
            )
            assessment_results = []
            if contract_fact or replace_id is not None:
                assessment_results = self._save_qualitative_evaluations(
                    db, context, workspace_id, revision, result["id"], evaluations,
                    correction_targets=current_by_target if replace_id is not None else None,
                )
                db.commit()
        except Exception:
            db.rollback()
            raise
        return {
            "status": "replaced" if replace_id else "already_recorded" if existing is not None else "recorded",
            "observation_id": result["id"],
            "observation": result,
            "assessments": assessment_results,
            "source_ref": source_ref,
        }

    def delete_observation(self, db, context, workspace_id, observation_id, *, rationale):
        self._authorize(context, action="price_research.observation.delete",
                        workspace_id=workspace_id, resource_kind="price_observation",
                        resource_id=observation_id)
        self._evidence.delete_observation(
            db, workspace_id, observation_id, rationale=rationale,
        )

    def list_observations(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        candidate_id: Optional[int] = None,
        source_identity: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        self._authorize(
            context,
            action="price_research.observation.list",
            workspace_id=workspace_id,
        )
        return [
            self._evidence.observation_payload(row)
            for row in self._evidence.list_observations(
                db,
                workspace_id,
                candidate_id=candidate_id,
                source_identity=source_identity,
            )
        ]

    def research_targets(
        self, db: Session, context: ExecutionContext, workspace_id: str,
        *, referential_revision: Optional[str] = None,
    ) -> dict[str, Any]:
        self.revalidate_scope(db, context, workspace_id)
        revision = self._workflow_revision(db, context, workspace_id, referential_revision)
        return {
            "status": "sucesso" if revision else "needs_referential",
            "referential_revision": revision,
            "targets": self._referentials.targets(db, workspace_id, revision) if revision else [],
        }

    def research_state(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        referential_revision: Optional[str] = None,
        reference_target_key: Optional[str] = None,
        candidate_id: Optional[int] = None,
        observation_id: Optional[str] = None,
        cursor: Optional[str] = None,
        qualitative: Optional[bool] = None,
    ) -> dict[str, Any]:
        """Project a bounded continuation view from the actual evidence ledger."""
        self.revalidate_scope(db, context, workspace_id)
        revision = self._workflow_revision(
            db, context, workspace_id, referential_revision
        )
        if revision is None:
            return {
                "status": "needs_referential", "targets": [],
                "observations": [], "next_cursor": None,
            }
        targets = self._referentials.targets(db, workspace_id, revision)
        if reference_target_key is not None:
            target = self._referentials.require_target(
                db, workspace_id, revision, reference_target_key
            )
            targets = [target]
        if candidate_id is not None:
            self._evidence._candidate(db, workspace_id, candidate_id)
        query_identity = hashlib.sha256(json.dumps(
            [workspace_id, revision, reference_target_key, candidate_id, observation_id],
            separators=(",", ":"),
        ).encode()).hexdigest()[:16]
        offset = 0
        if cursor:
            try:
                prefix, identity, raw_offset = cursor.split(":")
                offset = int(raw_offset)
                if prefix != "prices" or identity != query_identity or offset < 0:
                    raise ValueError
            except (ValueError, AttributeError):
                return {"status": "erro", "code": "invalid_cursor"}
        observations = self.list_observations(
            db, context, workspace_id, candidate_id=candidate_id
        )
        if observation_id is not None:
            observation = self.get_observation(db, context, workspace_id, observation_id)
            if candidate_id is not None and observation["candidate_id"] != candidate_id:
                return {"status": "erro", "code": "observation_candidate_mismatch"}
            observations = [observation]
        page = observations[offset:offset + 50]
        page_ids = {item["id"] for item in page}
        latest = {}
        for assessment in self.list_assessments(
            db, context, workspace_id, referential_revision=revision
        ):
            if not assessment.get("qualitative"):
                continue
            key = assessment.get("reference_target_key")
            if assessment["observation_id"] not in page_ids:
                continue
            if reference_target_key is None or key == reference_target_key:
                latest[(assessment["observation_id"], key)] = assessment
        details = []
        compact_fields = (
            "id", "candidate_id", "source_identity", "source_document_name",
            "item_key", "description", "unit", "quantity", "unit_price",
            "total_price", "price_basis", "verification_state", "observed_at",
        )
        for observation in page:
            item = dict(observation) if observation_id is not None else {
                key: observation.get(key) for key in compact_fields
            }
            locator = observation.get("evidence_locator")
            if locator:
                try:
                    item["source_evidence"] = json.loads(locator)
                except (TypeError, ValueError):
                    pass
            item["assessments"] = [
                value for (oid, _), value in latest.items() if oid == observation["id"]
            ]
            details.append(item)
        collections = {
            target["key"]: self.collection_status(
                db, context, workspace_id, revision,
                reference_target_key=target["key"],
                qualitative=qualitative,
            )
            for target in targets if target.get("included", True)
        }
        return {
            "status": "sucesso", "referential_revision": revision,
            "targets": targets, "observations": details,
            "collections": collections,
            "collection": collections.get(reference_target_key) if reference_target_key else None,
            "next_cursor": (
                f"prices:{query_identity}:{offset + 50}"
                if offset + 50 < len(observations) else None
            ),
        }

    def compact_research_state(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        referential_revision: Optional[str] = None,
        focus_target_key: Optional[str] = None,
        target_direct_observations_by_key: Optional[dict[str, int]] = None,
    ) -> dict[str, Any]:
        """Project compact canonical progress for every confirmed research target."""
        self.revalidate_scope(db, context, workspace_id)
        revision = self._workflow_revision(
            db, context, workspace_id, referential_revision
        )
        if revision is None:
            return {
                "status": "needs_referential",
                "referential_revision": None,
                "targets": [],
                "focused_target": None,
                "remaining_target_keys": [],
                "satisfied_target_keys": [],
                "pending_target_keys": [],
                "blocked_target_keys": [],
                "all_targets_satisfied": False,
            }

        confirmed_targets = [
            target
            for target in self._referentials.targets(db, workspace_id, revision)
            if target.get("included", True)
        ]
        requested_goals = dict(target_direct_observations_by_key or {})
        confirmed_keys = {target["key"] for target in confirmed_targets}
        unknown_keys = set(requested_goals) - confirmed_keys
        if unknown_keys:
            raise ValueError(
                "Meta solicitada referencia alvo inexistente: "
                + ", ".join(sorted(unknown_keys))
            )
        for key, value in requested_goals.items():
            if isinstance(value, bool) or int(value) < 1:
                raise ValueError(
                    f"Meta solicitada para {key} deve ser um inteiro positivo"
                )
            requested_goals[key] = int(value)
        if focus_target_key is not None:
            self._referentials.require_target(
                db, workspace_id, revision, focus_target_key
            )

        target_states: list[dict[str, Any]] = []
        for target in confirmed_targets:
            collection = self.collection_status(
                db,
                context,
                workspace_id,
                revision,
                reference_target_key=target["key"],
            )
            direct_count = int(collection.get("direct_observations", 0) or 0)
            minimum = int(
                collection.get(
                    "minimum_direct_observations",
                    self.policy.minimum_direct_observations,
                )
            )
            requested_goal = requested_goals.get(target["key"])
            goal = (
                requested_goal
                if requested_goal is not None
                else int(
                    collection.get(
                        "target_direct_observations",
                        self.policy.target_direct_observations,
                    )
                )
            )
            target_met = direct_count >= goal
            material_gaps: list[dict[str, Any]] = []
            if direct_count < minimum:
                material_gaps.append(
                    {
                        "code": "below_minimum",
                        "missing_observations": minimum - direct_count,
                    }
                )

            limitation_state = None
            if minimum <= direct_count < goal:
                limitation_state = "usable_below_target"
            elif direct_count < minimum:
                limitation_state = "below_minimum"

            terminal_state = (
                "satisfied"
                if target_met and not material_gaps
                else "open"
            )
            target_states.append(
                {
                    "reference_target_key": target["key"],
                    "description": target.get("description"),
                    "unit": target.get("unit"),
                    "quantity": target.get("quantity"),
                    "direct_valid_observations": direct_count,
                    "distinct_valid_sources": int(
                        collection.get("distinct_sources", 0) or 0
                    ),
                    "minimum_direct_observations": minimum,
                    "target_direct_observations": goal,
                    "target_goal_source": (
                        "user_request" if requested_goal is not None else "policy_default"
                    ),
                    "minimum_met": bool(collection.get("minimum_met", False)),
                    "target_met": target_met,
                    "material_gaps": material_gaps,
                    "limitation_state": limitation_state,
                    "terminal_state": terminal_state,
                    "terminal": terminal_state in {"satisfied", "blocked"},
                }
            )

        satisfied = [
            target["reference_target_key"]
            for target in target_states
            if target["terminal_state"] == "satisfied"
        ]
        pending = [
            target["reference_target_key"]
            for target in target_states
            if target["terminal_state"] == "open"
        ]
        blocked = [
            target["reference_target_key"]
            for target in target_states
            if target["terminal_state"] == "blocked"
        ]
        remaining = [
            target["reference_target_key"]
            for target in target_states
            if target["terminal_state"] != "satisfied"
        ]
        focused = next(
            (
                target
                for target in target_states
                if target["reference_target_key"] == focus_target_key
            ),
            None,
        )
        return {
            "status": "sucesso",
            "referential_revision": revision,
            "targets": target_states,
            "focused_target": focused,
            "remaining_target_keys": remaining,
            "satisfied_target_keys": satisfied,
            "pending_target_keys": pending,
            "blocked_target_keys": blocked,
            "all_targets_satisfied": bool(target_states) and not remaining,
        }

    def get_observation(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        observation_id: str,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="price_research.observation.read",
            workspace_id=workspace_id,
            resource_kind="price_observation",
            resource_id=observation_id,
        )
        return self._evidence.observation_payload(
            self._evidence._observation(db, workspace_id, observation_id)
        )

    def admit_finding(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        investigation_id: str,
        referential_revision: str,
        claim_text: str,
        evidence_refs: Sequence[str],
        admission_operation_id: str,
        scope_snapshot_id: Optional[str] = None,
        candidate_id: Optional[int] = None,
        assessment_refs: Sequence[str] = (),
        requires_comparability: bool = False,
        category: Optional[str] = None,
    ) -> dict[str, Any]:
        """Admit one canonical Price Research Finding with exact provenance."""

        self._authorize(
            context,
            action="price_research.finding.admit",
            workspace_id=workspace_id,
            resource_kind="investigation",
            resource_id=investigation_id,
        )
        revision = self.require_active_revision(
            db, context, workspace_id, referential_revision
        )
        # Import lazily: candidate_dossier and investigation cases are peers
        # and both assemble this capability adapter during application startup.
        from app.investigation import InvestigationCases

        investigation_cases = InvestigationCases(self._policy)
        investigation = investigation_cases.get(
            db, context, workspace_id, investigation_id
        )
        if investigation is None:
            raise ValueError("Investigation não pertence ao workspace solicitado")
        if (
            investigation.referential_revision is not None
            and str(investigation.referential_revision) != str(revision)
        ):
            raise ValueError(
                "Investigation está vinculada a uma Referential Revision histórica; "
                "abra uma Investigation sucessora antes de admitir o Finding"
            )
        if not is_price_research(investigation.primary_capability):
            raise ValueError(
                "Finding canônico só pode ser admitido pela capability pesquisa_precos"
            )
        scope_candidate_ids: Optional[tuple[int, ...]] = None
        if scope_snapshot_id is not None:
            scope = next(
                (
                    item
                    for item in investigation_cases.list_scopes(
                        db, context, workspace_id, investigation_id
                    )
                    if item.id == scope_snapshot_id
                ),
                None,
            )
            if scope is None:
                raise ValueError("Scope snapshot não pertence à Investigation solicitada")
            if scope.referential_revision != revision:
                raise ValueError(
                    "Finding não pode usar scope snapshot de outra Referential Revision"
                )
            scope_candidate_ids = tuple(int(candidate_id) for candidate_id in scope.candidate_ids)
            if candidate_id is not None and int(candidate_id) not in set(scope_candidate_ids):
                raise ValueError(
                    "Finding de candidato não pertence ao scope snapshot informado"
                )
        finding = self._evidence.create_finding(
            db,
            workspace_id,
            investigation_id=investigation_id,
            scope_snapshot_id=scope_snapshot_id,
            referential_revision=revision,
            candidate_id=candidate_id,
            claim_text=claim_text,
            evidence_refs=evidence_refs,
            assessment_refs=assessment_refs,
            admission_operation_id=admission_operation_id,
            created_by=context.audit_actor(),
            requires_comparability=requires_comparability,
            category=category,
            scope_candidate_ids=scope_candidate_ids,
        )
        return self._evidence.finding_payload(finding)

    def list_findings(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        investigation_id: Optional[str] = None,
        referential_revision: Optional[str] = None,
        scope_snapshot_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        self._authorize(
            context,
            action="price_research.finding.list",
            workspace_id=workspace_id,
        )
        return [
            self._evidence.finding_payload(row)
            for row in self._evidence.list_findings(
                db,
                workspace_id,
                investigation_id=investigation_id,
                referential_revision=referential_revision,
                scope_snapshot_id=scope_snapshot_id,
            )
        ]

    def _save_qualitative_evaluations(
        self, db, context, workspace_id, revision, observation_id, evaluations, *,
        correction_targets=None,
    ):
        if not evaluations:
            return []
        prior = {
            row.reference_target_key: row.id
            for row in self._evidence.list_assessments(
                db, workspace_id, observation_id, referential_revision=revision,
            )
            if row.qualitative_json
        }
        results = []
        for key, evaluation in evaluations:
            evaluation = dict(evaluation)
            supersedes = evaluation.pop("substitui", None)
            if correction_targets is not None:
                current = correction_targets.get(key)
                supersedes = current.id if current is not None else None
            row = self.assess_qualitative(
                db, context, workspace_id, revision=revision, target_key=key,
                evaluation={**evaluation, "observacao": observation_id},
                supersedes=supersedes, commit=False,
            )
            status = "created" if key not in prior else "updated" if supersedes else "existing"
            results.append({"assessment": row, "status": status})
        return results

    def assess_price_observation(
        self, db, context, workspace_id, observation_id, *, revision, evaluations,
    ):
        """Save judgments together, leaving source facts and omitted targets untouched."""
        try:
            lock_progress_workspace(db, workspace_id)
            self.require_active_revision(db, context, workspace_id, revision)
            observation = self.get_observation(db, context, workspace_id, observation_id)
            assessments = self._save_qualitative_evaluations(
                db, context, workspace_id, revision, observation_id, evaluations,
            )
            db.commit()
            return {"observation": observation, "assessments": assessments}
        except Exception:
            db.rollback()
            raise

    def assess_qualitative(
        self, db: Session, context: ExecutionContext, workspace_id: str, *,
        revision: str, target_key: str, evaluation: dict[str, Any],
        supersedes: Optional[str], commit: bool = True,
    ) -> dict[str, Any]:
        self._authorize(
            context, action="price_research.assessment.create", workspace_id=workspace_id,
            resource_kind="price_observation", resource_id=evaluation["observacao"],
        )
        lock_progress_workspace(db, workspace_id)
        self.require_active_revision(db, context, workspace_id, revision)
        self._referentials.require_target(db, workspace_id, revision, target_key)
        scale = self._referentials.comparability_scale(db, workspace_id, revision)
        if evaluation["escala"] != scale["referencia"] or evaluation["grau"] not in {
            category["rotulo"] for category in scale["categorias"]
        }:
            raise ValueError("Avaliação deve utilizar uma categoria da escala vigente.")
        evaluation = {**evaluation, "conversao": evaluation.get("conversao")}
        conversion = evaluation["conversao"]
        relation = evaluation["relacao_base"]
        if conversion is not None and relation not in {"derivada_global", "convertida"}:
            raise ValueError("Conversão incompatível com a relação de base avaliada.")
        try:
            row = self._evidence.assess_qualitative(
                db, workspace_id, evaluation["observacao"], referential_revision=revision,
                reference_target_key=target_key, evaluation=evaluation, supersedes=supersedes,
                commit=False,
            )
            if conversion is not None and not self._evidence.list_price_basis_transformations(
                db, workspace_id, assessment_id=row.id,
            ):
                self.create_price_basis_transformation(
                    db, context, workspace_id, evaluation["observacao"], row.id,
                    relation={"derivada_global": "derived_from_global", "convertida": "converted_basis"}[relation],
                    source_basis=conversion["base_origem"], target_basis=conversion["base_destino"],
                    source_value_field={"unitario": "unit_price", "total": "total_price"}[conversion["campo_valor"]],
                    divisors=[{"name": item["nome"], "value": item["valor"], "support": item["suporte"]}
                              for item in conversion["divisores"]],
                    rationale=conversion["justificativa"], provenance="maestro_contract",
                    commit=False,
                )
            if commit:
                db.commit()
                db.refresh(row)
            return self._evidence.assessment_payload(row)
        except Exception:
            db.rollback()
            raise

    def list_assessments(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        observation_id: Optional[str] = None,
        *,
        referential_revision: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        self._authorize(
            context,
            action="price_research.assessment.list",
            workspace_id=workspace_id,
            resource_kind="price_observation",
            resource_id=observation_id,
        )
        return [
            self._evidence.assessment_payload(row)
            for row in self._evidence.list_assessments(
                db,
                workspace_id,
                observation_id,
                referential_revision=referential_revision,
            )
        ]


    def create_price_basis_transformation(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        observation_id: str,
        assessment_id: str,
        **fields: Any,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="price_research.transformation.create",
            workspace_id=workspace_id,
            resource_kind="price_assessment",
            resource_id=assessment_id,
        )
        assessment = self._evidence._assessment(db, workspace_id, assessment_id)
        if assessment.observation_id != observation_id:
            raise ValueError("Avaliação não pertence à observação")
        observation = self._evidence._observation(db, workspace_id, observation_id)
        self.require_active_revision(
            db,
            context,
            workspace_id,
            assessment.referential_revision,
        )
        verified_fields = dict(fields)
        if assessment.qualitative_json:
            verified_fields["divisors"] = self._verify_contract_divisors(
                db, context, workspace_id, observation, fields.get("divisors") or [],
                relation=fields["relation"],
            )
        else:
            verified_fields["divisors"] = self._verify_transformation_divisors(
                observation,
                fields.get("divisors") or [],
            )
        transformation = self._evidence.create_price_basis_transformation(
            db,
            workspace_id,
            observation_id=observation_id,
            assessment_id=assessment_id,
            **verified_fields,
        )
        return self._evidence.transformation_payload(transformation)

    def _verify_contract_divisors(
        self, db: Session, context: ExecutionContext, workspace_id: str,
        observation: Any, divisors: Sequence[dict[str, Any]],
        *, relation: str,
    ) -> list[dict[str, Any]]:
        """Resolve opaque proof references; never trust model-supplied quotes."""
        from app.procurement.document_sources import DocumentSourceStore
        import re
        from decimal import Decimal, InvalidOperation

        source = json.loads(observation.evidence_locator or "{}")
        store = self._document_sources or DocumentSourceStore()
        verified = []
        for divisor in divisors:
            supports = divisor.get("support")
            if not isinstance(supports, list) or not supports:
                raise ValueError("Cada divisor exige referências aos trechos documentais em support.")
            if any(
                not isinstance(support, dict)
                or not support.get("documento")
                or not support.get("trechos")
                for support in supports
            ):
                raise ValueError("Informe documento e trechos para cada suporte do divisor.")
            proofs = []
            for support in supports:
                if relation == "derived_from_global" and support["documento"] != source.get("source_ref"):
                    raise ValueError("A derivação global exige divisores comprovados no documento observado.")
                metadata = store.describe(support["documento"], workspace_id=workspace_id)
                self._authorize_document_proof(
                    db, context, workspace_id, metadata, action="price_research.transformation.create",
                )
                proofs.append(store.resolve(
                    support["documento"], workspace_id=workspace_id, passage_ids=support["trechos"],
                ))
            quote = "\n".join(proof["evidence_quote"] for proof in proofs)
            values = set()
            for match in re.findall(r"(?<![\w.,])\d+(?:[.,]\d+)*(?![\w.,])", quote):
                for normalized in {match.replace(".", "").replace(",", "."), match.replace(",", "")}:
                    try:
                        values.add(Decimal(normalized))
                    except InvalidOperation:
                        pass
            if Decimal(str(divisor["value"])) not in values:
                raise ValueError("O valor do divisor não foi localizado nos trechos comprovados.")
            verified.append({
                **divisor, "evidence": {
                    "quote": quote,
                    "locator": json.dumps(supports, ensure_ascii=False),
                    "verification_state": "verified",
                    "verification_details": "document source proof",
                },
            })
        return verified

    @staticmethod
    def _verify_transformation_divisors(
        observation: Any,
        divisors: Sequence[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Ground every transformation operand in the observation source document."""
        from app.domain.verification import _normalize_text, _verificar_evidencia
        from app.services.pdf_extraction import extrair_de_arquivo

        if observation.verification_state != "verified":
            raise ValueError("Transformação exige PriceObservation previamente verificada")

        source_quote = _normalize_text(observation.evidence_quote or "")
        source_path = str(observation.evidence_pdf_path or "").strip()
        page_text: Any = None
        verified: list[dict[str, Any]] = []

        for raw in divisors:
            if not isinstance(raw, dict):
                verified.append(raw)
                continue
            item = dict(raw)
            evidence = dict(item.get("evidence") or {})
            quote = str(evidence.get("quote") or "").strip()
            normalized_quote = _normalize_text(quote)

            if normalized_quote and normalized_quote == source_quote:
                evidence.update(
                    {
                        "page": observation.evidence_page,
                        "pdf_path": source_path or observation.evidence_pdf_path,
                        "verification_state": "verified",
                        "verification_details": "reused verified PriceObservation excerpt",
                    }
                )
                item["evidence"] = evidence
                verified.append(item)
                continue

            if not source_path:
                raise ValueError(
                    "Operando usa trecho distinto da observação, mas a fonte verificada não possui pdf_path"
                )
            if page_text is None:
                extraction = extrair_de_arquivo(source_path)
                pages = extraction.get("paginas") or []
                page_text = (
                    {
                        page.get("pagina"): page.get("texto", "")
                        for page in pages
                        if page.get("pagina") is not None
                    }
                    or extraction.get("texto", "")
                )

            result = _verificar_evidencia([quote], page_text)[0]
            if not result.verified:
                raise ValueError(
                    "Evidência do operando não localizada na fonte. "
                    "Use uma evidence_quote literal do documento e tente novamente."
                )
            evidence.update(
                {
                    "page": (
                        result.pagina
                        if result.pagina is not None
                        else evidence.get("page")
                    ),
                    "pdf_path": source_path,
                    "verification_state": "verified",
                    "verification_details": result.match_details,
                }
            )
            item["evidence"] = evidence
            verified.append(item)

        return verified

    def list_price_basis_transformations(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        **filters: Any,
    ) -> list[dict[str, Any]]:
        self._authorize(
            context,
            action="price_research.transformation.list",
            workspace_id=workspace_id,
        )
        return [
            self._evidence.transformation_payload(row)
            for row in self._evidence.list_price_basis_transformations(
                db,
                workspace_id,
                **filters,
            )
        ]


    def _target_policy_kwargs(
        self, db: Session, workspace_id: str, revision: str,
        kwargs: dict[str, Any], *, include_quantity: bool = False,
    ) -> dict[str, Any]:
        target_key = kwargs.get("reference_target_key")
        if not target_key:
            raise ValueError("reference_target_key confirmado é obrigatório para a pesquisa atual")
        target = self._referentials.require_target(db, workspace_id, revision, target_key)
        if not target.get("included", True):
            raise ValueError("O alvo não participa da pesquisa confirmada")
        from app.price_research.search_state import PriceSearchState

        result = {
            **kwargs,
            "estimated_supplement_authorized": PriceSearchState.estimated_supplement_authorized(
                db, workspace_id, revision, target_key,
            ),
        }
        if include_quantity:
            # The confirmed Referential is the only authority for current
            # research quantity, including an explicit unknown (None).
            result["research_quantity"] = target.get("quantity")
        return result

    def collection_status(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        referential_revision: str,
        **kwargs: Any,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="price_research.collection.read",
            workspace_id=workspace_id,
        )
        return self._evidence.collection_status(
            db, workspace_id, referential_revision,
            **self._target_policy_kwargs(db, workspace_id, referential_revision, kwargs)
        )

    def report_projection(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        referential_revision: str,
        **kwargs: Any,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="price_research.report.read",
            workspace_id=workspace_id,
        )
        return self._evidence.report_projection(
            db,
            workspace_id,
            referential_revision=referential_revision,
            **self._target_policy_kwargs(
                db, workspace_id, referential_revision, kwargs, include_quantity=True
            ),
        )



    def latest_referential_revision(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
    ) -> Optional[str]:
        self._authorize(
            context,
            action="price_research.revision.read",
            workspace_id=workspace_id,
        )
        return self._evidence.latest_referential_revision(db, workspace_id)

    def _workflow_revision(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        requested: Optional[str],
    ) -> Optional[str]:
        clean = str(requested or "").strip()
        if clean:
            return self.require_active_revision(db, context, workspace_id, clean)
        active = self._referentials.active_revision_id(db, workspace_id)
        if active:
            return self.require_active_revision(db, context, workspace_id, active)
        return None

    def _persist_discovery_candidates(
        self,
        db: Session,
        workspace_id: str,
        results: Sequence[Any],
        *,
        basis: str,
    ) -> list[dict[str, Any]]:
        _, workspace_core = self._require_workflow_dependencies()
        normalized: list[dict[str, Any]] = []
        for result in results:
            if self._source_basis(result) != basis:
                continue
            record = self._candidate_record(result)
            if record is None:
                continue
            normalized.append(record)
        persisted = workspace_core.upsert_candidate_discoveries(
            db, workspace_id, normalized
        )
        payloads: list[dict[str, Any]] = []
        for candidate, record in zip(persisted, normalized):
            source_value = (
                record["valor_homologado"]
                if basis == "homologated"
                else record["valor_estimado"]
            )
            payloads.append(
                {
                    "candidate_id": candidate["candidate_id"],
                    "numero_controle_pncp": candidate["numero_controle_pncp"],
                    "title": candidate["title"],
                    "orgao": candidate["orgao_nome"],
                    "uf": candidate["uf"],
                    "valor_estimado": candidate["valor_estimado"],
                    "valor_homologado": candidate["valor_homologado"],
                    "price_basis": basis,
                    "price_value": source_value,
                    "price_origin": "source_document",
                    "source_identity": f"pncp:{candidate['numero_controle_pncp']}",
                    "evidence_status": "candidate_only",
                    "requires_document_verification": True,
                    "new_candidate": candidate["new_candidate"],
                }
            )
        return payloads

    def expand_evidence(
        self, db: Session, context: ExecutionContext, workspace_id: str,
        *, query: str, referential_revision: Optional[str] = None,
        reference_target_key: Optional[str] = None,
        objective: str = "neutral", search_limit: int = 20,
        price_basis: str = "homologated",
    ) -> dict[str, Any]:
        """Expand PNCP sources and persist the actual target-specific outcome."""
        self.revalidate_scope(db, context, workspace_id, action="price_research.tool.expand")
        revision = self._workflow_revision(db, context, workspace_id, referential_revision)
        if reference_target_key is not None:
            if not revision:
                raise ValueError("Expansão por alvo exige referencial confirmado")
            self._referentials.require_target(db, workspace_id, revision, reference_target_key)
        result = self._expand_evidence(
            db, context, workspace_id, query=query, referential_revision=revision,
            reference_target_key=reference_target_key,
            objective=objective, search_limit=search_limit, price_basis=price_basis,
        )
        if reference_target_key is not None and revision:
            from app.price_research.search_state import PriceSearchState

            result["search_receipt_id"] = PriceSearchState.record(
                db, workspace_id, revision, reference_target_key,
                query=query, result=result, actor=context.audit_actor(),
            )
            result["reference_target_key"] = reference_target_key
        return result

    def _expand_evidence(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        query: str,
        referential_revision: Optional[str] = None,
        reference_target_key: Optional[str] = None,
        objective: str = "neutral",
        search_limit: int = 20,
        price_basis: str = "homologated",
    ) -> dict[str, Any]:
        """Run one bounded Price Research route chosen by the Maestro."""
        discovery, _ = self._require_workflow_dependencies()
        query_text = str(query or "").strip()
        if not query_text:
            return {"status": "erro", "erro": "query é obrigatória"}
        basis = str(price_basis or "").strip().lower()
        if basis not in {"homologated", "estimated"}:
            return {
                "status": "erro",
                "erro": "price_basis deve ser 'homologated' ou 'estimated'",
            }
        try:
            limit = max(1, min(int(search_limit), 50))
        except (TypeError, ValueError):
            return {"status": "erro", "erro": "search_limit deve ser inteiro"}

        self.revalidate_scope(
            db, context, workspace_id, action="price_research.tool.expand"
        )
        active_revision = self._workflow_revision(
            db, context, workspace_id, referential_revision
        )
        if active_revision:
            collection = self.collection_status(
                db,
                context,
                workspace_id,
                active_revision,
                objective=objective,
                reference_target_key=reference_target_key,
            )
        else:
            collection = {
                "referential_revision": None,
                "objective": objective,
                "direct_observations": 0,
                "target_direct_observations": self.policy.target_direct_observations,
                "minimum_direct_observations": self.policy.minimum_direct_observations,
            }

        if (
            basis == "estimated"
            and active_revision
            and reference_target_key
        ):
            from app.price_research.search_state import PriceSearchState

            if not PriceSearchState.has_homologated_search(
                db,
                workspace_id,
                active_revision,
                reference_target_key,
            ):
                return {
                    "status": "estimated_requires_homologated_search",
                    "phase": "estimated",
                    "workspace_id": workspace_id,
                    "query": query_text,
                    "collection": collection,
                    "searches": [],
                    "candidates": [],
                    "errors": [],
                }

        if db.in_transaction():
            db.rollback()
        errors: list[str] = []
        if basis == "homologated":
            contract_status = "encerradas"
            contract_error_label = "contratacoes homologadas"
            ata_error_label = "atas homologadas"
            source_names = ["contratacoes_encerradas", "atas_registro_preco"]
        else:
            contract_status = "todos"
            contract_error_label = "contratacoes estimadas publicadas"
            ata_error_label = "atas estimadas publicadas"
            source_names = ["contratacoes_publicadas", "atas_registro_preco"]

        try:
            contracts = discovery.search_contracts(
                term=query_text,
                max_results=limit,
                status=contract_status,
            ) or []
        except Exception as exc:
            contracts = []
            errors.append(f"{contract_error_label}: {exc}")
        try:
            atas = discovery.search_atas(
                term=query_text,
                only_current=False,
                max_results=limit,
            ) or []
        except Exception as exc:
            atas = []
            errors.append(f"{ata_error_label}: {exc}")

        contracts = [
            result
            for result in contracts
            if self._source_basis(result) == basis
        ]
        atas = [
            result
            for result in atas
            if self._source_basis(result) == basis
        ]
        results = [*contracts, *atas]
        self._after_external_wait(
            db,
            context,
            workspace_id,
            action="price_research.tool.expand",
            referential_revision=active_revision,
        )
        candidates = self._persist_discovery_candidates(
            db,
            workspace_id,
            results,
            basis=basis,
        )
        if basis == "homologated":
            observed_candidate_ids = {
                observation["candidate_id"]
                for observation in self.list_observations(db, context, workspace_id)
            }
            candidates = [
                candidate
                for candidate in candidates
                if candidate["new_candidate"]
                or candidate["candidate_id"] not in observed_candidate_ids
            ]
        searches = [
            {
                "basis": basis,
                "sources": source_names,
                "results": len(results),
                "new_candidates": sum(
                    item["new_candidate"] for item in candidates
                ),
                "returned_below_limit": (
                    len(contracts) < limit and len(atas) < limit
                ),
            }
        ]
        return {
            "status": f"{basis}_search",
            "phase": basis,
            "workspace_id": workspace_id,
            "query": query_text,
            "collection": collection,
            "searches": searches,
            "candidates": candidates,
            "errors": errors,
        }

    def extract_price_table(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        *,
        extractor: Callable[[], dict[str, Any]],
        arquivo: Any = None,
        price_basis: Optional[str] = None,
        referential_revision: Optional[str] = None,
    ) -> dict[str, Any]:
        """Guard deep extraction and persist only revalidated Price Research output."""
        _, workspace_core = self._require_workflow_dependencies()
        self.authorize_scope(
            context, workspace_id, action="price_research.tool.extract"
        )
        clean_revision = str(referential_revision or "").strip()
        requested_revision = (
            self.require_active_revision(db, context, workspace_id, clean_revision)
            if clean_revision
            else None
        )
        if db.in_transaction():
            db.rollback()
        result = extractor()
        if result.get("status") != "sucesso":
            return result

        self._after_external_wait(
            db,
            context,
            workspace_id,
            action="price_research.tool.extract",
            referential_revision=requested_revision,
        )
        candidate = workspace_core.get_candidate_projection(
            db, workspace_id, candidate_id
        )
        if candidate is None:
            return {
                "status": "erro",
                "erro": f"Candidato {candidate_id} não encontrado no workspace {workspace_id}",
            }

        itens = list(result.get("itens") or [])
        workspace_core.append_candidate_extraction(
            db,
            workspace_id,
            candidate_id,
            {
                "arquivo": arquivo,
                "resumo_contextual": result.get("resumo_contextual"),
                "cobertura": result.get("cobertura"),
                "itens": itens,
                "todos_verificados": bool(result.get("todos_verificados")),
            },
        )

        observations: list[dict[str, Any]] = []
        warnings: list[str] = []
        source = dict(result.pop("_source", {}) or {})
        if not price_basis:
            warnings.append(
                "price_basis explícito é obrigatório para persistir observações."
            )
        elif not requested_revision:
            warnings.append(
                "referential_revision confirmado é obrigatório para persistir observações."
            )
        elif not source.get("source_identity"):
            warnings.append(
                "Identidade canônica do documento ausente; observações não persistidas."
            )
        else:
            source_name = source.get("source_document_name")
            for index, item in enumerate(itens):
                if not item.get("verificado"):
                    continue
                unit_price = item.get("valor_unitario")
                total_price = item.get("valor_total")
                if not (
                    (isinstance(unit_price, (int, float)) and unit_price > 0)
                    or (isinstance(total_price, (int, float)) and total_price > 0)
                ):
                    continue
                mode = str(item.get("modo_adjudicacao") or "").lower()
                observation_level = "lot" if "lote" in mode else "item"
                item_key = str(
                    item.get("item_key")
                    or item.get("item_num")
                    or f"{observation_level}-{index + 1}"
                )
                admission_identity = json.dumps(
                    {
                        "workspace_id": workspace_id,
                        "candidate_id": candidate_id,
                        "source_identity": source["source_identity"],
                        "source_document_id": source.get("arquivo_id"),
                        "observation_level": observation_level,
                        "item_key": item_key,
                        "description": str(item.get("descricao") or "").strip(),
                        "quantity": item.get("quantidade"),
                        "unit": str(item.get("unidade") or "").strip(),
                        "unit_price": unit_price,
                        "total_price": total_price,
                        "price_basis": price_basis,
                        "evidence_quote": str(item.get("evidence_quote") or "").strip(),
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                    default=str,
                )
                admission_operation_id = (
                    "price-extraction:"
                    + hashlib.sha256(admission_identity.encode("utf-8")).hexdigest()
                )
                try:
                    observations.append(
                        self.create_observation(
                            db,
                            context,
                            workspace_id,
                            candidate_id=candidate_id,
                            source_identity=source["source_identity"],
                            source_kind=source.get("source_type"),
                            source_reference=candidate["numero_controle_pncp"],
                            source_document_id=(
                                str(source["arquivo_id"])
                                if source.get("arquivo_id") is not None
                                else None
                            ),
                            source_document_name=source_name,
                            observation_level=observation_level,
                            item_key=item_key,
                            description=str(item.get("descricao") or "").strip(),
                            quantity=item.get("quantidade"),
                            unit=str(item.get("unidade") or "").strip(),
                            unit_price=unit_price,
                            total_price=total_price,
                            observed_at=candidate.get("data_publicacao"),
                            price_basis=price_basis,
                            price_origin="source_document",
                            evidence_quote=str(item.get("evidence_quote") or "").strip(),
                            evidence_page=item.get("pagina"),
                            evidence_pdf_path=(
                                item.get("pdf_path")
                                or source.get("pdf_path")
                                or source.get("file_path")
                            ),
                            verification_state="verified",
                            discovery_referential_revision=requested_revision,
                            admission_operation_id=admission_operation_id,
                        )
                    )
                except (TypeError, ValueError) as exc:
                    warnings.append(
                        f"item {item_key}: observação não persistida ({exc})"
                    )

        result.update(
            {
                "observations": observations,
                "observation_ids": [item["id"] for item in observations],
                "observations_created": len(observations),
                "observation_warnings": warnings,
                "referential_revision": requested_revision,
            }
        )
        return result

    async def consolidated_report(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        **kwargs: Any,
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="price_research.report.generate",
            workspace_id=workspace_id,
        )
        if self._reports is None:
            raise RuntimeError("ReportService não configurado para este caso")
        requested_revision = kwargs.get("referential_revision")
        if requested_revision is None:
            requested_revision = self._referentials.active_revision_id(db, workspace_id)
            if requested_revision is not None:
                kwargs["referential_revision"] = requested_revision
        if requested_revision:
            self.require_active_revision(
                db, context, workspace_id, requested_revision
            )
        if requested_revision is None:
            raise ValueError("Relatório atual exige uma revisão referencial ativa")
        kwargs = self._target_policy_kwargs(
            db,
            workspace_id,
            requested_revision,
            kwargs,
            include_quantity=True,
        )
        result = await self._reports.obter_dados_relatorio_consolidado(
            db=db,
            workspace_id=workspace_id,
            **kwargs,
        )
        # Report generation may have overlapped a different request that
        # superseded the workspace Referential. Never revalidate from an ORM
        # identity-map snapshot captured before that wait.
        if db.in_transaction():
            db.rollback()
        db.expire_all()
        self.revalidate_scope(
            db,
            context,
            workspace_id,
            action="price_research.report.generate",
        )
        if requested_revision:
            self.require_active_revision(
                db, context, workspace_id, requested_revision
            )
        from app.price_research.report_criteria import sample_analysis_criteria
        from app.workspace_core.analysis_criteria import AnalysisCriteriaCases

        current = None
        try:
            criteria = AnalysisCriteriaCases(self._policy, self._referentials).get(db, context, workspace_id)
            if criteria.referential_revision in (None, requested_revision):
                current = criteria
        except AuthorizationDenied:
            # Report access can stand on the applied assessments without reading current Workspace criteria.
            pass
        result["analysis_criteria"] = sample_analysis_criteria(
            (result.get("price_evidence") or {}).get("observations", []), current,
        )
        return result

    def render_report_export(
        self,
        context: ExecutionContext,
        workspace_id: str,
        report_data: dict[str, Any],
        format_name: str,
    ) -> tuple[bytes, str, str]:
        """Render an already-scoped report without another database/network operation."""
        self._authorize(
            context,
            action="price_research.report.export",
            workspace_id=workspace_id,
        )
        if self._reports is None:
            raise RuntimeError("ReportService não configurado para este caso")
        normalized = str(format_name or "excel").strip().lower()
        if normalized == "excel":
            stream = self._reports.gerar_planilha_excel(report_data)
            return (
                stream.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "xlsx",
            )
        if normalized == "pdf":
            stream = self._reports.gerar_relatorio_pdf(report_data)
            return stream.getvalue(), "application/pdf", "pdf"
        if normalized == "json":
            content = json.dumps(
                report_data, ensure_ascii=False, indent=2, default=str
            ).encode("utf-8")
            return content, "application/json", "json"
        raise ValueError(
            f"Formato de exportação '{format_name}' inválido. Use excel, pdf ou json."
        )
