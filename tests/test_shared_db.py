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


def test_a_connection_is_asked_only_after_a_pause():
    class Raw:
        closed, broken, asked = False, False, 0

        def execute(self, *a):
            self.asked += 1
            if self.broken:
                raise OSError("server closed the connection")

    raw = Raw()
    c = db._PgConnection(raw)
    assert c.alive() and raw.asked == 0  # in use: no extra question
    c._used -= 60
    assert c.alive() and raw.asked == 1 and c.alive() and raw.asked == 1
    c._used -= 60
    raw.broken = True
    assert not c.alive()
    raw.closed, raw.broken = True, False
    assert not c.alive()


@pytest.mark.skipif(not os.environ.get("SPRINTO_TEST_PG_URL"), reason="needs Postgres (SPRINTO_TEST_PG_URL)")
def test_a_dropped_connection_is_replaced_but_never_inside_a_transaction(client):
    """Neon hangs up on idle connections. Each worker kept its dead one, so every page failed until a restart."""
    import psycopg

    def hang_up():
        pid = db.scalar("SELECT pg_backend_pid()")
        with psycopg.connect(os.environ["SPRINTO_TEST_PG_URL"], autocommit=True) as other:
            other.execute("SELECT pg_terminate_backend(%s)", (pid,))
        return pid

    old = hang_up()
    db._local.conn._used -= 60  # it sat idle
    assert db.scalar("SELECT pg_backend_pid()") != old

    before = db.scalar("SELECT COUNT(*) FROM tasks")
    with pytest.raises(Exception):
        with db.transaction():
            orch.enqueue("crm", input={"half": 1})
            hang_up()
            db._local.conn._used -= 60
            orch.enqueue("crm", input={"half": 2})
    assert db.scalar("SELECT COUNT(*) FROM tasks") == before  # all or nothing, and the next request works


def test_a_step_the_host_cut_off_starts_again_within_minutes(client, monkeypatch):
    """A live search waited seven minutes for five steps whose instance was gone."""
    ago = lambda m: (datetime.now(timezone.utc) - timedelta(minutes=m)).replace(microsecond=0).isoformat()  # noqa: E731
    lost, fresh, worn = (orch.enqueue("crm", input={"n": i}) for i in range(3))
    db.update("tasks", lost, {"status": "running", "attempts": 1, "started_at": ago(5)})
    db.update("tasks", fresh, {"status": "running", "attempts": 1, "started_at": ago(1)})
    db.update("tasks", worn, {"status": "running", "attempts": 3, "started_at": ago(5)})
    assert orch.requeue_abandoned() == 0  # one local process never loses a step while it runs
    monkeypatch.setattr(type(config.settings), "shared_db", property(lambda self: True))
    assert orch.requeue_abandoned() == 2 and orch.requeue_abandoned() == 0
    assert [db.scalar("SELECT status FROM tasks WHERE id = ?", (t,)) for t in (lost, fresh, worn)] == ["queued", "running", "failed"]


def test_a_paused_instance_never_takes_a_step_it_would_freeze(client, monkeypatch):
    """Vercel pauses instances without an open request. One took four research steps and froze with them in hand."""
    import time
    import dataclasses
    monkeypatch.setattr(config, "settings", dataclasses.replace(config.settings, serverless=True))
    t = orch.enqueue("crm", input={})
    assert orch._take() is None and db.scalar("SELECT status FROM tasks WHERE id = ?", (t,)) == "queued"

    def slow(task):
        time.sleep(1.2)
        db.update("tasks", task["id"], {"status": "succeeded"})

    monkeypatch.setattr(orch, "execute", slow)
    w = orch.Worker(1)
    th = threading.Thread(target=w._loop, daemon=True)
    th.start()
    began = time.monotonic()
    orch.stay_awake(0.6, lambda: True)  # the request is due to end while the step is still running
    assert time.monotonic() - began >= 1 and db.scalar("SELECT status FROM tasks WHERE id = ?", (t,)) == "succeeded"
    late = orch.enqueue("crm", input={"late": 1})
    time.sleep(0.8)
    assert db.scalar("SELECT status FROM tasks WHERE id = ?", (late,)) == "queued" and orch._in_hand == 0 and orch._awake == 0
    w._stop.set()
    th.join(3)
