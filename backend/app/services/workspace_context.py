"""Turn-context façade combining compact directory and optional focus detail."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any, Iterable, Mapping, Optional

from app.candidate_dossier import FocusPacket
from app.domain.workspace_directory import (
    WorkspaceDirectory,
    WorkspaceDirectoryBuilder,
)


@dataclass(frozen=True)
class WorkspaceTurnContext:
    """The context boundary passed to one Maestro turn."""

    directory: WorkspaceDirectory
    focus_packet: Optional[FocusPacket] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "directory": self.directory.to_dict(),
            "focus_packet": self.focus_packet.to_dict() if self.focus_packet else None,
        }

    def to_prompt(self) -> str:
        return json.dumps(
            {
                "directory": self.directory.to_prompt_dict(),
                "focus_packet": self.focus_packet.to_dict() if self.focus_packet else None,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )

    @property
    def prompt_size_bytes(self) -> int:
        return len(self.to_prompt().encode("utf-8"))

    @property
    def estimated_prompt_tokens(self) -> int:
        # Keep this rough smoke-test signal independent of a provider tokenizer.
        # Unicode/JSON and SDK overhead can exceed it; it is not a hard budget.
        return (self.prompt_size_bytes + 3) // 4


class WorkspaceContextAssembler:
    """Build directory context for every turn and focus detail on demand."""

    def __init__(
        self,
        directory_builder: Optional[WorkspaceDirectoryBuilder] = None,
    ) -> None:
        self.directory_builder = directory_builder or WorkspaceDirectoryBuilder()

    def build_directory(
        self,
        candidates: Iterable[Any],
        statistics: Optional[Mapping[str, Any]] = None,
    ) -> WorkspaceDirectory:
        return self.directory_builder.build(candidates, statistics)



def _short_text(value: Any, limit: int = 240) -> Optional[str]:
    if value is None:
        return None
    text = " ".join(str(value).split())
    return (text[:limit - 1] + "…" if len(text) > limit else text) or None


def _mapping(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _json_mapping(raw: Any) -> dict:
    try:
        return _mapping(json.loads(raw))
    except (TypeError, ValueError):
        return {}


class MaestroSnapshotAssembler:
    """Bounded, read-only projection of the confirmed domain at turn entry."""

    MAX_CANDIDATES = 3
    MAX_QUESTIONS = 5
    MAX_TARGETS = 5

    def __init__(self, decisions, policy):
        self.decisions = decisions
        self.policy = policy

    def _authorize(self, context, workspace_id, action, kind=None, resource_id=None):
        if context.workspace_id not in (None, workspace_id):
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        self.policy.authorize(
            context, action=action, workspace_id=workspace_id,
            resource_kind=kind, resource_id=resource_id,
        )

    def _candidates(self, db, context, workspace_id, revision, selected, autonomous,
                    references, resolve_candidates):
        from app.db.workspace_models import WorkspaceCandidate
        from app.db.candidate_decision_models import CandidateDecisionState

        self._authorize(context, workspace_id, "workspace.candidates.read")
        explicit = resolve_candidates(db, workspace_id, references)
        focus = None
        focus_reason = None
        if selected is not None:
            focus = resolve_candidates(db, workspace_id, [selected])[0]
            focus_reason = "explicit_focus"
        elif explicit:
            focus = explicit[0]
            focus_reason = "explicit_reference"
        elif autonomous is not None:
            focus = resolve_candidates(db, workspace_id, [autonomous])[0]
            focus_reason = "autonomous_focus"

        ordered = list(dict.fromkeys(([focus] if focus is not None else []) + list(explicit)))
        for candidate_id in ordered:
            self._authorize(context, workspace_id, "workspace.candidate.read", "candidate", str(candidate_id))
        projected = ordered[:self.MAX_CANDIDATES]
        population = db.query(WorkspaceCandidate.id).filter_by(
            workspace_id=workspace_id, merged_into_candidate_id=None,
        )
        total = population.count()
        cards = []
        if projected:
            rows = db.query(
                WorkspaceCandidate.id, WorkspaceCandidate.title, WorkspaceCandidate.description,
                WorkspaceCandidate.orgao_nome, WorkspaceCandidate.uf, WorkspaceCandidate.situacao,
            ).filter(
                WorkspaceCandidate.workspace_id == workspace_id,
                WorkspaceCandidate.merged_into_candidate_id.is_(None),
                WorkspaceCandidate.id.in_(projected),
            ).all()
            by_id = {row.id: row for row in rows}
            states = db.query(
                CandidateDecisionState.candidate_id, CandidateDecisionState.semantic_triage,
                CandidateDecisionState.semantic_triage_referential_revision,
            ).filter(
                CandidateDecisionState.workspace_id == workspace_id,
                CandidateDecisionState.candidate_id.in_(projected),
            ).all()
            triage = {row.candidate_id: row.semantic_triage for row in states
                      if row.semantic_triage_referential_revision == revision}
            for candidate_id in projected:
                row = by_id[candidate_id]
                cards.append({
                    "ref": f"@candidate-{candidate_id}",
                    "title": _short_text(row.title or row.description),
                    "organization": _short_text(row.orgao_nome),
                    "uf": row.uf,
                    "status": _short_text(row.situacao),
                    "triage": triage.get(candidate_id, "unknown"),
                    "highlight_reason": focus_reason if candidate_id == focus else "explicit_reference",
                })
        return total, explicit, cards, {
            "included": len(cards), "total": len(ordered), "truncated": len(ordered) > len(cards),
        }, ({"candidate_ref": f"@candidate-{focus}", "origin": {
            "explicit_focus": "ui", "explicit_reference": "explicit_reference",
            "autonomous_focus": "autonomous",
        }[focus_reason]} if focus is not None else None)

    def _questions(self, db, context, workspace_id, revision, bound_id, mentioned):
        from app.investigation import InvestigationCases
        from app.investigation.persistence import WorkspaceInvestigation

        self._authorize(context, workspace_id, "investigation.list")
        cases = InvestigationCases(self.policy)
        bound = cases.get(db, context, workspace_id, bound_id) if bound_id else None
        if bound_id and bound is None:
            raise ValueError("Investigation não encontrada no workspace")
        base = db.query(WorkspaceInvestigation).filter_by(
            workspace_id=workspace_id, referential_revision=revision,
        )
        refs = []
        if mentioned:
            rows = db.query(WorkspaceInvestigation.id).filter(
                WorkspaceInvestigation.workspace_id == workspace_id,
                WorkspaceInvestigation.id.in_(mentioned),
            ).all()
            known = {row.id for row in rows}
            refs = [ref for ref in mentioned if ref in known]
            for ref in refs:
                self._authorize(context, workspace_id, "investigation.read", "investigation", ref)

        others = base.filter_by(status="open")
        if bound_id:
            others = others.filter(WorkspaceInvestigation.id != bound_id)
        total = others.count()
        selected = []
        if refs:
            referenced_open = others.with_entities(
                WorkspaceInvestigation.id, WorkspaceInvestigation.summary_line,
            ).filter(WorkspaceInvestigation.id.in_(refs)).all()
            by_id = {row.id: row for row in referenced_open}
            selected = [by_id[ref] for ref in refs if ref in by_id][:self.MAX_QUESTIONS]
        remaining = self.MAX_QUESTIONS - len(selected)
        if remaining:
            recent = others.with_entities(
                WorkspaceInvestigation.id, WorkspaceInvestigation.summary_line,
            ).filter(WorkspaceInvestigation.id.notin_([row.id for row in selected])).order_by(
                WorkspaceInvestigation.updated_at.desc(), WorkspaceInvestigation.id.asc(),
            ).limit(remaining).all()
            selected.extend(recent)

        for row in selected:
            self._authorize(context, workspace_id, "investigation.read", "investigation", row.id)
        active = None
        if bound is not None:
            active = {"id": bound.id, "summary": _short_text(bound.summary_line)}
            if bound.referential_revision != revision:
                active["referential_revision"] = bound.referential_revision
        return bound, active, refs, total, [
            {"id": row.id, "summary": _short_text(row.summary_line)} for row in selected
        ]

    def _question_progress(self, db, workspace_id, revision, bound):
        from app.domain.maestro_progress import progress_scope_key, read_progress_state

        if bound is None or bound.referential_revision != revision:
            return {}
        key = progress_scope_key(workspace_id, {"tipo": "pergunta", "pergunta": bound.id}, revision)
        _, _, state = read_progress_state(db, workspace_id, key, revision)
        return state

    def _referential(self, db, context, workspace, revision, referentials, mentioned,
                     question_progress, goals):
        from app.domain.maestro_acervo import active_reference_targets, price_research_targets
        from app.workspace_core.referential_sources import ReferentialSourceCases, ReferentialSourceError

        workspace_id = workspace.id
        self._authorize(context, workspace_id, "workspace.referential.read")
        confirmed = referentials.get_revision(db, workspace_id, revision) if revision else None
        criteria = _json_mapping(confirmed.criterios_json) if confirmed else {}
        reference = _mapping(criteria.get("entry_reference"))
        targets = referentials.targets(db, workspace_id, revision) if confirmed else []
        items = reference.get("itens") or []
        by_id = active_reference_targets(workspace_id, targets)
        price_by_id = price_research_targets(workspace_id, targets)

        explicit = [ref for ref in mentioned if ref in by_id]
        # A structured goal also names an exact, validated target.
        explicit.extend(ref for ref in goals if ref in price_by_id and ref not in explicit)
        focused = [ref for ref in question_progress.get("alvos", []) if ref in by_id]
        ordered = list(dict.fromkeys([*focused, *explicit, *by_id]))
        selected = ordered[:self.MAX_TARGETS]
        cards = []
        for ref in selected:
            item = by_id[ref]
            original = reference
            if item["kind"] == "item":
                index = int(item["key"].rsplit(":", 1)[1]) - 1
                original = _mapping(items[index]) if index < len(items) else {}
            card = {
                "id": ref,
                "label": _short_text(item["description"] or confirmed.descricao_necessidade),
                "unit": item.get("unit"),
                "quantity": item.get("quantity"),
            }
            period = original.get("periodo") or original.get("period")
            if period is not None:
                card["period"] = _short_text(period)
            cards.append(card)

        conditions = []
        if reference.get("comparison_scope") == "integrated_scope":
            conditions.append("Comparação confirmada do objeto integrado.")
        # Only explicitly confirmed scope/conditions; proposals, lacunas and search terms
        # are not confirmed technical tolerances.
        for section in (criteria, reference):
            for name in ("condicoes_confirmadas", "confirmed_conditions", "tolerancias_confirmadas"):
                values = section.get(name)
                if isinstance(values, str):
                    values = [values]
                if isinstance(values, list):
                    conditions.extend(_short_text(value) for value in values if isinstance(value, str))
        result = {
            "revision": revision,
            "summary": _short_text(confirmed.descricao_necessidade if confirmed else workspace.descricao_necessidade, 600),
            "targets": cards,
            "confirmed_conditions": list(dict.fromkeys(value for value in conditions if value))[:8],
        }
        initial_intent = _short_text(reference.get("intencao_inicial"))
        if initial_intent:
            result["initial_intent"] = initial_intent
        try:
            index = ReferentialSourceCases(self.policy).list_sources(db, context, workspace_id, revision)
            result["source_count"] = len(index["sources"])
            result["source_status"] = index["status"]
        except (LookupError, ReferentialSourceError) as exc:
            result["source_count"] = None
            result["source_status"] = getattr(exc, "code", "source_not_found")
        # The price report has its own bounded, top-level selection. A reference
        # to an integrated component must never become an individual price target.
        price_selected = [ref for ref in ordered if ref in price_by_id][:self.MAX_TARGETS]
        return result, len(by_id), explicit, price_by_id, price_selected

    def _price_progress(self, db, context, workspace_id, revision, referentials, by_id,
                        selected, goals, question_progress):
        from app.price_research.cases import PriceResearchCases
        from app.services.price_evidence_service import PriceEvidenceService
        from app.workspace_core.referential import ReferentialRevisionService

        evidence = PriceEvidenceService()
        cases = PriceResearchCases(evidence, self.policy, referentials)
        rows = []
        for ref in selected:
            target = by_id[ref]
            if error := ReferentialRevisionService.comparison_basis_error(target):
                rows.append({
                    "id": ref, "status": "blocked", "valid_sources": 0,
                    "goal": goals.get(ref) or evidence.policy.target_direct_observations,
                    "blockers": [error],
                })
                continue
            projection = cases.report_projection(
                db, context, workspace_id, referential_revision=revision,
                reference_target_key=target["key"], qualitative=True,
                requested_goal=goals.get(ref),
            )
            state = projection["collection"]
            primary_blockers = projection["primary_blockers"]
            blockers = [blocker["reason"] for blocker in primary_blockers]
            if state["below_minimum"]:
                blockers.append("below_minimum")
            if ref in question_progress.get("alvos", []):
                blockers.extend(_short_text(value) for value in question_progress.get("pendencias", [])
                                if isinstance(value, str))
            status = "open"
            if primary_blockers:
                status = "blocked"
            elif state["target_met"] and not state["below_minimum"]:
                status = "satisfied"
            rows.append({
                "id": ref,
                "status": status,
                "valid_sources": state["distinct_sources"],
                "goal": state["target_direct_observations"],
                "blockers": list(dict.fromkeys(value for value in blockers if value))[:3],
            })
        return {"targets": rows}

    def build(self, db, workspace_id, *, message, context, selected_candidate_id,
              autonomous_candidate_id, referenced_candidate_ids, investigation_id,
              price_collection_goals, resolve_candidates):
        from app.db.workspace_models import Workspace
        from app.domain.research_capability import ResearchCapability, is_price_research
        from app.workspace_core.analysis_criteria import AnalysisCriteriaCases
        from app.workspace_core.execution import AuthorizationDenied
        from app.workspace_core.referential import ReferentialRevisionService

        self._authorize(context, workspace_id, "workspace.read")
        workspace = db.query(Workspace).filter_by(id=workspace_id).one_or_none()
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        referentials = ReferentialRevisionService(self.decisions)
        revision = referentials.active_revision_id(db, workspace_id)
        mentioned = list(dict.fromkeys(re.findall(r"[A-Za-z0-9][A-Za-z0-9_-]*", message or "")))
        total, refs, cards, coverage, focus = self._candidates(
            db, context, workspace_id, revision, selected_candidate_id,
            autonomous_candidate_id, referenced_candidate_ids, resolve_candidates,
        )
        bound, active_question, question_refs, question_total, questions = self._questions(
            db, context, workspace_id, revision, investigation_id, mentioned,
        )
        question_progress = self._question_progress(db, workspace_id, revision, bound)
        active_capability = bound.primary_capability if bound is not None else workspace.modo_operacao
        capability = ResearchCapability.parse(active_capability or "pesquisa_precos")
        referential, target_total, target_refs, price_targets, price_selected = self._referential(
            db, context, workspace, revision, referentials, mentioned,
            question_progress, price_collection_goals,
        )
        progress = {
            "active_capability": capability.name if capability else active_capability,
            "active_question": active_question,
            "other_open_questions": questions,
        }
        active_price_question = (
            bound is not None and bound.status.value == "open"
            and bound.referential_revision == revision and is_price_research(bound.primary_capability)
        )
        if revision and (active_price_question or price_collection_goals
                         or (target_refs and is_price_research(active_capability))):
            progress["active_price_research"] = self._price_progress(
                db, context, workspace_id, revision, referentials, price_targets,
                price_selected, price_collection_goals, question_progress,
            )
        snapshot = {
            "schema": "maestro_context_snapshot.v1",
            "workspace": {"id": workspace_id, "approved_instructions": workspace.maestro_instructions},
            "counts": {
                "candidates_total": total, "other_open_questions": question_total,
                "referential_targets": target_total,
            },
            "referential": referential,
            "progress": progress,
            "turn": {
                "explicit_candidate_refs": [f"@candidate-{ref}" for ref in refs],
                "explicit_question_refs": question_refs,
                "explicit_target_refs": target_refs,
                "focused_candidate": focus["candidate_ref"] if focus else None,
            },
            "candidate_coverage": coverage,
            "candidates": cards,
            "focus": focus,
        }
        if revision and capability is ResearchCapability.PRICE_RESEARCH:
            try:
                criteria = AnalysisCriteriaCases(self.policy, referentials).get(db, context, workspace_id)
            except AuthorizationDenied:
                return snapshot
            if criteria.referential_revision in (None, revision):
                snapshot["analysis_criteria"] = {"version": criteria.version, "text": criteria.text}
        return snapshot
