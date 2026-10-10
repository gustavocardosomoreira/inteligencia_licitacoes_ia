"""Shared PNCP procurement acquisition and cache coordination."""

from app.integrations.pncp_enums import PNCPFileSource
from app.procurement.acquisition import (
    ExecutionClass,
    HydrationResult,
    ProcurementAcquisition,
    ResourceKind,
    ResourceRef,
    ResourceResult,
    ResourceState,
    SharedAcquisitionTimeout,
    get_procurement_acquisition,
)
from app.procurement.documents import (
    DocumentSizeLimitExceeded,
    PNCPDocumentTransport,
    ProcurementDocumentService,
    ProcurementDocumentStore,
)
from app.procurement.discovery import ProcurementDiscovery
from app.procurement.identity import DocumentRef
from app.procurement.files import FileAcquisitionResult, ProcurementFileService
from app.procurement.archive_manifests import ArchiveIndexPolicy, ProcurementArchiveManifestService
from app.procurement.projection import ProcurementIdentityProjection

__all__ = [
    "ExecutionClass",
    "PNCPFileSource",
    "HydrationResult",
    "ProcurementAcquisition",
    "ResourceKind",
    "ResourceRef",
    "ResourceResult",
    "ResourceState",
    "SharedAcquisitionTimeout",
    "get_procurement_acquisition",
    "ProcurementDiscovery",
    "DocumentRef",
    "ProcurementIdentityProjection",
    "DocumentSizeLimitExceeded",
    "PNCPDocumentTransport",
    "ProcurementDocumentService",
    "ProcurementDocumentStore",
    "FileAcquisitionResult",
    "ProcurementFileService",
    "ArchiveIndexPolicy",
    "ProcurementArchiveManifestService",
]
