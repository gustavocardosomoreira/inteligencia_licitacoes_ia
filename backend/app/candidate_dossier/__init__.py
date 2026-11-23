"""Public Candidate Dossier seam with lazy compatibility exports."""

from importlib import import_module

_EXPORTS = {
    "CandidateDossierNotFound": ".errors",
    "CandidateDossierCases": ".cases",
    "ProjectionBudgetExceeded": ".errors",
    "ReferentialRevisionConflict": ".errors",
    "SourceIdentityConflict": ".errors",
    "ArchiveManifestPage": ".models",
    "ArchiveManifestQuery": ".models",
    "CandidateDetailProjection": ".models",
    "CandidateDossier": ".models",
    "DossierSection": ".models",
    "FocusPacket": ".models",
    "SectionState": ".models",
    "focus_packet_candidate_id": ".models",
    "focus_packet_evidence_refs": ".models",
    "normalize_focus_packet": ".models",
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
