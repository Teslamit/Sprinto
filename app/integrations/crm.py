"""CRM adapters.

The local database is always the system of record. When a HubSpot private-app
token is configured, the CRM agent also upserts the company there; otherwise
the sync is recorded as "local only" and never reported as an external update.
"""
from __future__ import annotations

import httpx

from app import config, problems


class CRMError(Exception):
    service = "crm"

    def __init__(self, message: str, kind: str = "unexpected"):
        super().__init__(message)
        self.kind = kind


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
                raise CRMError(f"HubSpot search failed (HTTP {found.status_code})", problems.kind_for(found.status_code))
            results = found.json().get("results") or []
            if results:
                cid = results[0]["id"]
                r = self.http.patch(f"{self.BASE}/crm/v3/objects/companies/{cid}", json={"properties": properties})
            else:
                r = self.http.post(f"{self.BASE}/crm/v3/objects/companies", json={"properties": {"domain": domain, **properties}})
            if r.status_code >= 400:
                raise CRMError(f"HubSpot upsert failed (HTTP {r.status_code})", problems.kind_for(r.status_code))
            return str(r.json().get("id", ""))
        except httpx.HTTPError as exc:
            raise CRMError(f"HubSpot request failed: {exc.__class__.__name__}", "down") from exc

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        try:
            r = self.http.request(method, self.BASE + path, json=body)
        except httpx.HTTPError as exc:
            raise CRMError(f"HubSpot request failed: {exc.__class__.__name__}", "down") from exc
        if r.status_code >= 400:
            raise CRMError(f"HubSpot refused the update (HTTP {r.status_code})", problems.kind_for(r.status_code))
        return r.json() if r.content else {}

    def upsert_contact(self, email: str, properties: dict, company_id: str) -> str:
        """One contact per email address, linked to the company."""
        found = self._call("POST", "/crm/v3/objects/contacts/search", {
            "filterGroups": [{"filters": [{"propertyName": "email", "operator": "EQ", "value": email}]}], "limit": 1}).get("results") or []
        if found:
            cid = str(found[0]["id"])
            self._call("PATCH", f"/crm/v3/objects/contacts/{cid}", {"properties": properties})
        else:
            cid = str(self._call("POST", "/crm/v3/objects/contacts", {"properties": {"email": email, **properties}})["id"])
        self._call("PUT", f"/crm/v4/objects/contacts/{cid}/associations/default/companies/{company_id}")
        return cid

    def save_activity(self, kind: str, external_id: str | None, properties: dict, company_id: str, contact_id: str | None) -> str:
        """An email or a meeting (`kind` is "emails" or "meetings"). With an external id it updates that same record."""
        if external_id:
            self._call("PATCH", f"/crm/v3/objects/{kind}/{external_id}", {"properties": properties})
            return external_id
        new = str(self._call("POST", f"/crm/v3/objects/{kind}", {"properties": properties})["id"])
        self._call("PUT", f"/crm/v4/objects/{kind}/{new}/associations/default/companies/{company_id}")
        if contact_id:
            self._call("PUT", f"/crm/v4/objects/{kind}/{new}/associations/default/contacts/{contact_id}")
        return new


_override = None


def set_crm(adapter) -> None:
    global _override
    _override = adapter


def get_external_crm():
    if _override is not None:
        return _override
    token = config.settings.hubspot_token
    return HubSpotCRM(token) if token else None
