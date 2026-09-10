"""Shared PNCP procurement acquisition and cache coordination."""

from app.procurement.acquisition import (
    ExecutionClass,
    HydrationResult,
    ProcurementAcquisition,
    ResourceKind,
    ResourceRef,
    ResourceResult,
    ResourceState,
    get_procurement_acquisition,
)
from app.procurement.documents import (
    PNCPDocumentTransport,
    ProcurementDocumentService,
    ProcurementDocumentStore,
)
from app.procurement.discovery import ProcurementDiscovery
from app.procurement.identity import DocumentRef
from app.procurement.files import FileAcquisitionResult, ProcurementFileService

__all__ = [
    "ExecutionClass",
    "HydrationResult",
    "ProcurementAcquisition",
    "ResourceKind",
    "ResourceRef",
    "ResourceResult",
    "ResourceState",
    "get_procurement_acquisition",
    "ProcurementDiscovery",
    "DocumentRef",
    "PNCPDocumentTransport",
    "ProcurementDocumentService",
    "ProcurementDocumentStore",
    "FileAcquisitionResult",
    "ProcurementFileService",
]
