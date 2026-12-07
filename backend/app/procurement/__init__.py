"""Shared PNCP procurement public seam with lazy compatibility exports."""

from importlib import import_module

_EXPORTS = {
    "PNCPFileSource": "app.integrations.pncp_enums",
    "ExecutionClass": "app.procurement.acquisition",
    "HydrationResult": "app.procurement.acquisition",
    "ProcurementAcquisition": "app.procurement.acquisition",
    "ResourceKind": "app.procurement.acquisition",
    "ResourceRef": "app.procurement.acquisition",
    "ResourceResult": "app.procurement.acquisition",
    "ResourceState": "app.procurement.acquisition",
    "SharedAcquisitionTimeout": "app.procurement.acquisition",
    "get_procurement_acquisition": "app.procurement.acquisition",
    "DocumentSizeLimitExceeded": "app.procurement.documents",
    "PNCPDocumentTransport": "app.procurement.documents",
    "ProcurementDocumentService": "app.procurement.documents",
    "ProcurementDocumentStore": "app.procurement.documents",
    "ProcurementDiscovery": "app.procurement.discovery",
    "DocumentRef": "app.procurement.identity",
    "FileAcquisitionResult": "app.procurement.files",
    "ProcurementFileService": "app.procurement.files",
    "ArchiveIndexPolicy": "app.procurement.archive_manifests",
    "ProcurementArchiveManifestService": "app.procurement.archive_manifests",
    "ProcurementIdentityProjection": "app.procurement.projection",
}

__all__ = list(_EXPORTS)

def __getattr__(name: str) -> object:
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module_name), name)
    globals()[name] = value
    return value

def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
