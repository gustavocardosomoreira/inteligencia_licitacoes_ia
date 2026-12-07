"""Durable Workspace-scoped Investigation application seam.

Public compatibility exports are resolved lazily so importing persistence/model
registration does not load Investigation application cases, projections, retention,
or evaluation code. Internal callers should prefer concrete modules.
"""

from importlib import import_module

_EXPORTS = {
    "InvestigationCases": ".cases",
    "InvestigationProjectionService": ".projection",
    "InvestigationConversationRetention": ".retention",
    "CanonicalNarrativeTrace": ".evaluation",
    "InvestigationEvalFailure": ".evaluation",
    "SynthesisClaim": ".evaluation",
    "evaluate_canonical_narratives": ".evaluation",
    "evaluate_maestro_synthesis": ".evaluation",
    "CapabilityAdmission": ".models",
    "CaptureInvestigationScopeRequest": ".models",
    "CheckpointState": ".models",
    "CreateInvestigationCheckpointRequest": ".models",
    "InvestigationCheckpointView": ".models",
    "InvestigationFinishRequest": ".models",
    "InvestigationLifecycleStatus": ".contracts",
    "InvestigationOrigin": ".models",
    "InvestigationReassessmentReason": ".models",
    "InvestigationScopeSnapshot": ".models",
    "InvestigationSynthesisClaim": ".models",
    "InvestigationSnapshot": ".models",
    "InvestigationStartRequest": ".models",
    "InvestigationWideCoveragePlan": ".models",
    "InvestigationWideCoverageSummary": ".models",
    "InvestigationTrajectoryView": ".models",
    "InvestigationTrajectoryEvaluation": ".models",
    "InvestigationTrajectoryIntent": ".models",
    "InvestigationTrajectoryMode": ".models",
    "InvestigationTrajectoryPlan": ".models",
    "LinkInvestigationCandidatesRequest": ".models",
    "LinkInvestigationTrajectoryRequest": ".models",
    "PrepareInvestigationTrajectoryRequest": ".models",
    "PrepareFocusedInvestigationRequest": ".models",
    "PrepareWideInvestigationRequest": ".models",
    "RecordWideCoverageRequest": ".models",
    "ScopeAcquisitionProvenance": ".models",
    "TrajectoryContinuationStatus": ".models",
    "WideCoverageDisposition": ".models",
    "WideCoverageProgressEntry": ".models",
    "WideCoverageUnitResult": ".models",
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> object:
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module_name, __name__), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
