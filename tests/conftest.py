import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ["SPRINTO_DISABLE_WORKER"] = "1"
os.environ["SPRINTO_DISABLE_LLM"] = "1"
os.environ["SPRINTO_DISABLE_WEB"] = "1"
os.environ.pop("HUNTER_API_KEY", None)
os.environ.pop("GROQ_API_KEY", None)
os.environ.pop("HUBSPOT_ACCESS_TOKEN", None)
os.environ.pop("OUTREACH_LIVE_SEND", None)
for _k in ("TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN", "LIBSQL_URL", "LIBSQL_AUTH_TOKEN",
           "DATABASE_URL", "POSTGRES_URL", "NEON_DATABASE_URL"):  # tests never touch a real shared database
    os.environ.pop(_k, None)
# SPRINTO_TEST_PG_URL points the whole suite at a throwaway local Postgres, wiped before every test.
_TEST_PG = os.environ.get("SPRINTO_TEST_PG_URL")
if _TEST_PG:
    os.environ["DATABASE_URL"] = _TEST_PG


def _wipe_test_pg():
    import psycopg
    with psycopg.connect(_TEST_PG, autocommit=True) as c:
        c.execute("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPRINTO_DB_PATH", str(tmp_path / "test.db"))
    from app import config, db, llm
    from app.integrations import calendar, crm
    config.reload_settings()
    if _TEST_PG:
        db.close_thread_connection()
        _wipe_test_pg()
        # The suite models one server instance; shared-mode restart recovery has its own tests in test_shared_db.py.
        monkeypatch.setattr(type(config.settings), "shared_db", property(lambda self: False))
    db.init(str(tmp_path / "test.db"))
    llm.set_llm(None)
    calendar.set_calendar(None)
    crm.set_crm(None)
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c
    llm.set_llm(None)
    calendar.set_calendar(None)
    crm.set_crm(None)
    db.close_thread_connection()


def drain():
    from app import orchestrator
    return orchestrator.run_until_idle()


@pytest.fixture()
def demo(client):
    """Demo companies imported and run through the pipeline up to the approval gate."""
    client.post("/api/discovery/demo")
    drain()
    return {c["domain"]: c for c in client.get("/api/companies").json()}


def draft_for(client, domain):
    from app import db
    return db.one("SELECT d.* FROM drafts d JOIN companies c ON c.id = d.company_id "
                  "WHERE c.domain = ? AND d.kind = 'initial' AND d.status != 'superseded' ORDER BY d.id DESC", (domain,))


def send_initial(client, domain):
    d = draft_for(client, domain)
    r = client.post(f"/api/drafts/{d['id']}/approve", json={"send": True})
    assert r.status_code == 200, r.text
    drain()
    return d
