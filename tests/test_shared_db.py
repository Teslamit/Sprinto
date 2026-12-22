"""Guarantees that matter once several server instances share one database (Turso on Vercel)."""
import os
import threading

import pytest
from datetime import datetime, timedelta, timezone

from app import config, db
from app import orchestrator as orch


def test_concurrent_workers_never_claim_the_same_task(client):
    for i in range(30):
        orch.enqueue("crm", input={"n": i})
    claimed, lock = [], threading.Lock()

    def worker():
        try:
            while True:
                t = orch.claim_next(ignore_backoff=True)
                if not t:
                    return
                with lock:
                    claimed.append(t["id"])
        finally:
            db.close_thread_connection()

    threads = [threading.Thread(target=worker) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(claimed) == 30 and len(set(claimed)) == 30  # every task claimed exactly once
    assert db.scalar("SELECT COUNT(*) FROM tasks WHERE status = 'running'") == 30


def test_shared_mode_recovery_leaves_recent_work_to_its_instance(client, monkeypatch):
    now = datetime.now(timezone.utc)
    fresh = orch.enqueue("crm", input={})
    stale = orch.enqueue("crm", input={})
    db.update("tasks", fresh, {"status": "running", "started_at": (now - timedelta(minutes=2)).isoformat()})
    db.update("tasks", stale, {"status": "running", "started_at": (now - timedelta(minutes=30)).isoformat()})
    monkeypatch.setattr(type(config.settings), "shared_db", property(lambda self: True))
    assert orch.recover_interrupted() == 1
    assert db.one("SELECT status FROM tasks WHERE id = ?", (fresh,))["status"] == "running"  # another instance may own it
    assert db.one("SELECT status FROM tasks WHERE id = ?", (stale,))["status"] == "queued"   # clearly abandoned


def test_single_database_recovery_requeues_everything_running(client):
    t = orch.enqueue("crm", input={})
    db.update("tasks", t, {"status": "running", "started_at": datetime.now(timezone.utc).isoformat()})
    assert orch.recover_interrupted() == 1
    assert db.one("SELECT status FROM tasks WHERE id = ?", (t,))["status"] == "queued"


@pytest.mark.skipif(not os.environ.get("SPRINTO_TEST_PG_URL"), reason="needs Postgres (SPRINTO_TEST_PG_URL)")
def test_instances_starting_together_never_deadlock_on_schema_setup(client):
    """A deploy starts several instances at once; each sets up the schema on an empty database. Unserialised, the
    table DDL deadlocks in Postgres and an instance fails to start. Six at once must all succeed."""
    import threading
    import psycopg
    with psycopg.connect(os.environ["SPRINTO_TEST_PG_URL"], autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    errors, start = [], threading.Barrier(6)

    def boot():
        conn = db._connect("")
        try:
            start.wait()
            db._pg_ensure_schema(conn)
        except Exception as exc:  # noqa: BLE001 - the test reports any failure
            errors.append(repr(exc))
        finally:
            conn.close()

    threads = [threading.Thread(target=boot) for _ in range(6)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    assert not errors, errors
    assert db.scalar("SELECT COUNT(*) FROM companies") == 0  # the schema is complete and usable
