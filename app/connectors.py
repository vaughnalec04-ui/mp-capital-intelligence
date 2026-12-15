"""Enterprise connector contracts. No external reads or writes are implied by a card."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


class ConnectorUnavailable(RuntimeError):
    pass


class EnterpriseConnector(Protocol):
    """Adapters must implement authorization and idempotency before execution."""

    def describe(self) -> dict[str, Any]: ...
    def fetch_records(self, cursor: str | None = None) -> dict[str, Any]: ...
    def submit_authorized_action(self, action: dict, authorization: dict) -> dict: ...


@dataclass(frozen=True)
class PlannedConnector:
    id: str
    name: str
    description: str
    capabilities: tuple[str, ...]
    requirements: tuple[str, ...]

    def describe(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "status": "not_connected",
                "kind": "planned", "description": self.description,
                "read_supported": False, "write_supported": False,
                "capabilities": list(self.capabilities), "requirements": list(self.requirements)}

    def fetch_records(self, cursor: str | None = None) -> dict[str, Any]:
        raise ConnectorUnavailable(f"{self.name} has no configured read adapter.")

    def submit_authorized_action(self, action: dict, authorization: dict) -> dict:
        raise ConnectorUnavailable(f"{self.name} writebacks are unavailable. Local proposals are not external approvals.")


CONNECTORS: tuple[EnterpriseConnector, ...] = (
    PlannedConnector("sap", "SAP", "Purchase orders, service entries, AP postings and payment evidence.",
                     ("Purchase-order versions and line limits", "Service-entry acceptance", "Invoice and credit posting status"),
                     ("Approved read-only API or export", "Company code and PO-line identity mapping", "SAP authorization and a sandbox for future writes")),
    PlannedConnector("mytrack", "MyTrack", "Labor allocations, skill assignments, schedules and override decisions.",
                     ("Effective-dated labor and rate records", "Badge and timekeeping reconciliation", "Override approval history"),
                     ("Source identifiers and time-zone definitions", "Approved export or API", "Historical rule and approval records")),
    PlannedConnector("sharepoint", "SharePoint", "Contracts, amendments and supporting-document versions.",
                     ("Document-library synchronization", "Version and permission metadata", "Changed-document detection"),
                     ("Tenant-approved application permissions", "Approved site and library scope", "Document-level access controls")),
)


def connection_catalog(llm: dict | None = None) -> dict:
    local = {"id": "local", "name": "Document upload", "status": "operational", "kind": "local",
             "description": "Files are retained locally, indexed and evaluated by applicable deterministic controls.",
             "read_supported": True, "write_supported": False,
             "capabilities": ["Multiple files and ZIP packages", "Source citations and original previews", "Local exception and action records"],
             "requirements": ["Keep registered originals available", "Inspect extraction warnings and control coverage"]}
    return {"connections": [local, *[c.describe() for c in CONNECTORS]], "llm": llm or {},
            "runtime": {"mode": "local_pilot", "authenticated": False, "external_writebacks": False,
                        "identity_basis": "Reviewer names are descriptive local labels, not authenticated identities."}}
