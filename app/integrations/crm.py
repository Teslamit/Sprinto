"""CRM adapters.

The local database is always the system of record. When a HubSpot private-app
token is configured, the CRM agent also upserts the company there; otherwise
the sync is recorded as "local only" and never reported as an external update.
"""
from __future__ import annotations

import httpx

from app import config


class CRMError(Exception):
    pass


class HubSpotCRM:
    name = "hubspot"
    BASE = "https://api.hubapi.com"

    def __init__(self, token: str, http: httpx.Client | None = None):
        self.http = http or httpx.Client(timeout=15, headers={"Authorization": f"Bearer {token}"})

    def upsert_company(self, domain: str, properties: dict) -> str:
        try:
            found = self.http.post(f"{self.BASE}/crm/v3/objects/companies/search", json={
                "filterGroups": [{"filters": [{"propertyName": "domain", "operator": "EQ", "value": domain}]}],
                "limit": 1})
            if found.status_code >= 400:
                raise CRMError(f"HubSpot search failed (HTTP {found.status_code})")
            results = found.json().get("results") or []
            if results:
                cid = results[0]["id"]
                r = self.http.patch(f"{self.BASE}/crm/v3/objects/companies/{cid}", json={"properties": properties})
            else:
                r = self.http.post(f"{self.BASE}/crm/v3/objects/companies", json={"properties": {"domain": domain, **properties}})
            if r.status_code >= 400:
                raise CRMError(f"HubSpot upsert failed (HTTP {r.status_code})")
            return str(r.json().get("id", ""))
        except httpx.HTTPError as exc:
            raise CRMError(f"HubSpot request failed: {exc.__class__.__name__}") from exc


_override = None


def set_crm(adapter) -> None:
    global _override
    _override = adapter


def get_external_crm():
    if _override is not None:
        return _override
    token = config.settings.hubspot_token
    return HubSpotCRM(token) if token else None
