"""Persistence layer: schema, migrations, and small query helpers.

Local runs use a SQLite file. A hosted deployment can point at Postgres (DATABASE_URL) or Turso instead, so every
server instance shares one database; see the adapters below.

SQLite in WAL mode is enough for a single-team tool and needs no server. All
state the agents produce lives here, so a restart resumes exactly where it
stopped.
"""
from __future__ import annotations

import functools
import json
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from app import config

_local = threading.local()
_init_lock = threading.Lock()
_db_path: str | None = None

SCHEMA_VERSION = 1
SCHEMA_REV = 6  # raise it with every change to the tables, columns or gates below

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY,
    domain TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    website TEXT NOT NULL,
    source TEXT NOT NULL,
    source_detail TEXT,
    is_demo INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'new',
    failed_stage TEXT,
    last_error TEXT,
    funding_stage TEXT,
    business_model TEXT,
    is_saas INTEGER,
    is_b2b INTEGER,
    product TEXT,
    summary TEXT,
    icp_score REAL,
    icp_decision TEXT,
    icp_confidence REAL,
    next_action TEXT,
    follow_up_due TEXT,
    opted_out INTEGER NOT NULL DEFAULT 0,
    last_activity_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    source TEXT NOT NULL,
    status TEXT NOT NULL,
    summary_json TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    run_id INTEGER,
    company_id INTEGER,
    agent TEXT NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    next_attempt_at TEXT,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    input_json TEXT,
    output_json TEXT,
    summary TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, next_attempt_at);
CREATE INDEX IF NOT EXISTS idx_tasks_company ON tasks(company_id);

CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL,
    category TEXT NOT NULL,
    claim TEXT NOT NULL,
    snippet TEXT,
    source_url TEXT,
    confidence REAL NOT NULL,
    kind TEXT NOT NULL,          -- fact | inference
    origin TEXT NOT NULL,        -- live | demo | manual
    basis_json TEXT,             -- evidence ids an inference rests on
    observed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_evidence_company ON evidence(company_id);

CREATE TABLE IF NOT EXISTS qualifications (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL,
    score REAL NOT NULL,
    decision TEXT NOT NULL,
    confidence REAL NOT NULL,
    criteria_json TEXT NOT NULL,
    missing_json TEXT NOT NULL,
    rationale TEXT NOT NULL,
    engine TEXT NOT NULL,
    overridden INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    first_name TEXT,
    title TEXT,
    email TEXT,
    email_status TEXT NOT NULL DEFAULT 'unverified',
    profile_url TEXT,
    source TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 0,
    rationale TEXT,
    rank_score REAL NOT NULL DEFAULT 0,
    is_primary INTEGER NOT NULL DEFAULT 0,
    opted_out INTEGER NOT NULL DEFAULT 0,
    address_confirmed_at TEXT,     -- the Growth Lead said this unverified address is right
    score_json TEXT,               -- points for each contact rule, as they were when this person was found
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_contacts_company ON contacts(company_id);

CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL,
    contact_id INTEGER,
    kind TEXT NOT NULL,            -- initial | follow_up | reply
    status TEXT NOT NULL,          -- draft | approved | rejected | sending | sent | unconfirmed | superseded
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    original_subject TEXT NOT NULL,
    original_body TEXT NOT NULL,
    rationale TEXT,
    evidence_ids_json TEXT,
    confidence REAL,
    engine TEXT,
    preferences_applied_json TEXT,
    in_reply_to INTEGER,
    meeting_id INTEGER,
    approved_at TEXT,
    approved_hash TEXT,
    rejected_reason TEXT,
    sent_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS draft_versions (
    id INTEGER PRIMARY KEY,
    draft_id INTEGER NOT NULL,
    version INTEGER NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    author TEXT NOT NULL,          -- agent | human
    note TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL,
    contact_id INTEGER,
    draft_id INTEGER,
    direction TEXT NOT NULL,       -- out | in
    subject TEXT,
    body TEXT NOT NULL,
    delivery TEXT,                 -- simulated | smtp | gmail | inbound-simulated | inbound
    body_hash TEXT,
    classification TEXT,
    confidence REAL,
    intent TEXT,
    next_action TEXT,
    needs_human INTEGER NOT NULL DEFAULT 0,
    engine TEXT,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_messages_dedupe ON messages(company_id, direction, body_hash);

CREATE TABLE IF NOT EXISTS meetings (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL,
    contact_id INTEGER,
    start_utc TEXT NOT NULL,
    end_utc TEXT NOT NULL,
    status TEXT NOT NULL,          -- confirmed | cancelled
    provider TEXT NOT NULL,        -- demo | google
    simulated INTEGER NOT NULL,
    external_id TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS calendar_busy (
    id INTEGER PRIMARY KEY,
    start_utc TEXT NOT NULL,
    end_utc TEXT NOT NULL,
    title TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS crm_syncs (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL,
    target TEXT NOT NULL,          -- local | hubspot
    status TEXT NOT NULL,          -- ok | failed | skipped
    detail TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS edit_observations (
    id INTEGER PRIMARY KEY,
    draft_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    value TEXT NOT NULL,
    detail_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS preferences (
    id INTEGER PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    value TEXT NOT NULL,
    status TEXT NOT NULL,          -- active | candidate | disabled | removed
    support INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL,          -- learned | manual
    explanation TEXT,
    evidence_json TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    company_id INTEGER,
    run_id INTEGER,
    task_id INTEGER,
    agent TEXT NOT NULL,
    kind TEXT NOT NULL,
    summary TEXT NOT NULL,
    detail_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_company ON events(company_id);

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value_json TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS discovery_candidates (
    id INTEGER PRIMARY KEY,
    name TEXT,
    headline TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL,
    published TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    company_id INTEGER,
    created_at TEXT NOT NULL
);

-- every funding headline a company search has read, and what became of it, so no run repeats another's work
CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY,
    name_key TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    headline TEXT NOT NULL,
    link TEXT,
    source TEXT NOT NULL,
    published TEXT,
    outcome TEXT NOT NULL,         -- new | known | rejected | on_hold
    reason TEXT NOT NULL,
    company_id INTEGER,
    run_id INTEGER,
    created_at TEXT NOT NULL
);

-- one row per outside service that is failing right now (or was), however many times it fails
CREATE TABLE IF NOT EXISTS service_problems (
    id INTEGER PRIMARY KEY,
    service TEXT NOT NULL,
    kind TEXT NOT NULL,            -- connection | limit | down | bad_data | unexpected
    message TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 1,
    steps_json TEXT,
    holds INTEGER NOT NULL DEFAULT 0,
    tries INTEGER NOT NULL DEFAULT 0,
    retry_at TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    resolved_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_problem_open ON service_problems(service) WHERE resolved_at IS NULL;

CREATE TABLE IF NOT EXISTS llm_usage (
    id INTEGER PRIMARY KEY,
    model TEXT NOT NULL,
    agent TEXT,
    company_id INTEGER,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- a private link for one person to book (or move) one call
CREATE TABLE IF NOT EXISTS booking_links (
    id INTEGER PRIMARY KEY,
    token TEXT NOT NULL UNIQUE,
    company_id INTEGER NOT NULL,
    contact_id INTEGER,
    draft_id INTEGER,
    meeting_id INTEGER,
    claimed_at TEXT,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- the Growth Lead's own answers, given before the agent's answer is shown
CREATE TABLE IF NOT EXISTS judgements (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL,
    kind TEXT NOT NULL,            -- fit | website
    answer TEXT NOT NULL,          -- yes | no
    agent_answer TEXT NOT NULL,
    agreed INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(company_id, kind)
);

CREATE TABLE IF NOT EXISTS eval_runs (
    id INTEGER PRIMARY KEY,
    engine TEXT NOT NULL,
    instructions TEXT,
    total INTEGER NOT NULL,
    correct INTEGER NOT NULL,
    wrong_unasked INTEGER NOT NULL,
    duration_ms INTEGER,
    results_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- which record in an outside CRM belongs to which record here, so a repeated sync updates instead of duplicating
CREATE TABLE IF NOT EXISTS crm_links (
    id INTEGER PRIMARY KEY,
    target TEXT NOT NULL,
    kind TEXT NOT NULL,            -- company | contact | email | meeting
    local_id INTEGER NOT NULL,
    external_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(target, kind, local_id)
);
"""

# Columns added after the first version, for databases that already exist. Additive only: nothing is ever dropped.
NEW_COLUMNS = {
    "runs": {"held_by": "TEXT", "held_at": "TEXT"},  # which server instance is doing this company search, and its last sign of life
    "tasks": {"duration_ms": "INTEGER", "waiting_on": "TEXT"},
    "contacts": {"address_confirmed_at": "TEXT", "score_json": "TEXT"},
    "companies": {"employees": "INTEGER", "silent_since": "TEXT"},
    "drafts": {"edit_reason": "TEXT", "disagreement": "INTEGER", "outcome": "TEXT"},
    "messages": {"doubt": "TEXT", "delivered_to": "TEXT", "external_id": "TEXT", "thread_id": "TEXT",
                 "read_at": "TEXT", "why": "TEXT", "second_json": "TEXT", "second_engine": "TEXT"},
    "meetings": {"video_link": "TEXT", "invited_at": "TEXT", "booked_by": "TEXT"},
}

# The approval gate, enforced by the database itself. Whatever code runs, an email that was not approved cannot be
# marked as sent, an approved text cannot change on its way out, and only the approved text can be recorded as sent.
_GATE_1 = ("NEW.status IN ('sending','sent','unconfirmed') AND (NEW.approved_hash IS NULL OR NEW.approved_at IS NULL "
           "OR OLD.status NOT IN ('approved','sending','sent','unconfirmed'))")
_GATE_2 = ("OLD.status IN ('approved','sending','sent','unconfirmed') AND NEW.status IN ('approved','sending','sent','unconfirmed') "
           "AND (NEW.subject <> OLD.subject OR NEW.body <> OLD.body)")
_GATE_3 = ("NEW.direction = 'out' AND NOT EXISTS (SELECT 1 FROM drafts d WHERE d.id = NEW.draft_id AND d.approved_hash IS NOT NULL "
           "AND d.status IN ('sending','sent') AND d.subject = NEW.subject AND d.body = NEW.body)")
_GATES = [("gate_approved_only", "UPDATE", "drafts", _GATE_1, "Not approved: this email cannot be sent"),
          ("gate_text_locked", "UPDATE", "drafts", _GATE_2, "Approved text cannot change without a new approval"),
          ("gate_exact_text", "INSERT", "messages", _GATE_3, "Only an approved email can be recorded as sent")]


def _sqlite_gates() -> str:
    return "\n".join(f"CREATE TRIGGER IF NOT EXISTS {n} BEFORE {ev} ON {t} WHEN {cond}\n"
                     f"BEGIN SELECT RAISE(ABORT, '{msg}'); END;" for n, ev, t, cond, msg in _GATES)


def _pg_gates() -> str:
    out = []
    for n, ev, t, cond, msg in _GATES:
        out.append(f"CREATE OR REPLACE FUNCTION {n}_fn() RETURNS trigger LANGUAGE plpgsql AS $gate$ BEGIN "
                   f"IF {cond} THEN RAISE EXCEPTION '{msg}'; END IF; RETURN NEW; END $gate$;\n"
                   f"DROP TRIGGER IF EXISTS {n} ON {t};\n"
                   f"CREATE TRIGGER {n} BEFORE {ev} ON {t} FOR EACH ROW EXECUTE FUNCTION {n}_fn();")
    return "\n".join(out)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------- shared database (Turso / libSQL)
# On Vercel every server instance has its own /tmp, so a local SQLite file is not shared. With TURSO_DATABASE_URL and
# TURSO_AUTH_TOKEN set, every instance uses one Turso database instead. The libsql driver returns plain tuples and
# expects explicit commits, so a thin adapter makes it behave like the sqlite3 connection the rest of the app uses:
# rows answer both row["col"] and row[0], and every write outside an explicit transaction is committed at once.
# SPRINTO_LIBSQL_LOCAL=1 runs the same adapter on the local file, so the whole test suite exercises this code path.

class Row(dict):
    __slots__ = ("_vals",)

    def __init__(self, cols, vals):
        super().__init__(zip(cols, vals))
        self._vals = tuple(vals)

    def __getitem__(self, key):
        return self._vals[key] if isinstance(key, int) else super().__getitem__(key)


class _Cursor:
    """Reads every row up front, so a write (including UPDATE ... RETURNING) is finished before it is committed."""

    def __init__(self, cur):
        cols = [getattr(d, "name", None) or d[0] for d in (cur.description or [])]
        self._rows = [Row(cols, r) for r in cur.fetchall()] if cols else []
        self.lastrowid, self.rowcount = getattr(cur, "lastrowid", None), cur.rowcount

    def fetchone(self):
        return self._rows.pop(0) if self._rows else None

    def fetchall(self):
        rows, self._rows = self._rows, []
        return rows

    def __iter__(self):
        return iter(self.fetchall())


_libsql_lock = threading.Lock()  # the libsql driver does not support concurrent writers: run statements one at a time per process


class _LibsqlConnection:
    _READ = ("SELECT", "PRAGMA", "WITH", "EXPLAIN")

    def __init__(self, raw):
        self._raw, self._in_tx = raw, False

    def execute(self, sql: str, params: Iterable[Any] = ()):
        head = sql.lstrip().split(None, 1)[0].upper() if sql.strip() else ""
        if head == "BEGIN":
            self._in_tx = True
        # The driver fails at once with "database is locked" when another writer holds the lock (sqlite3 waits instead).
        # A standalone statement is retried with short backoff, so concurrent agent workers queue rather than crash.
        for attempt in range(40):
            try:
                with _libsql_lock:  # one statement at a time in this process; other instances are serialised by the server
                    cur = _Cursor(self._raw.execute(sql, tuple(params)))
                    if head in ("COMMIT", "END", "ROLLBACK"):
                        self._in_tx = False
                    elif not self._in_tx and head not in self._READ:
                        self._raw.commit()
                return cur
            except ValueError as exc:
                if "locked" not in str(exc).lower() or self._in_tx or attempt == 39:
                    raise
                try:
                    self._raw.rollback()
                except Exception:
                    pass
                import time as _t
                _t.sleep(min(0.25, 0.01 * (attempt + 1)))

    def executescript(self, script: str):
        with _libsql_lock:
            self._raw.executescript(script)
            self._raw.commit()

    def commit(self):
        self._raw.commit()

    def close(self):
        self._raw.close()


# ---------------------------------------------------------------- shared database (Postgres, e.g. Neon)
# With DATABASE_URL (or POSTGRES_URL) set to a postgres:// address, every server instance uses that database. The app's
# SQL is written for SQLite; this adapter translates the few differences as statements run: ? placeholders become %s,
# LIKE becomes ILIKE (SQLite's LIKE ignores case), an INSERT returns its new id, and True/False are stored as 1/0 in
# the INTEGER columns. Everything else the app uses is standard SQL that both databases accept.

_TABLES_WITHOUT_ID = {"meta", "settings"}
_INSERT_RE = re.compile(r"^\s*INSERT\s+INTO\s+(\w+)", re.I)
_LIKE_RE = re.compile(r"\bLIKE\b", re.I)


@functools.lru_cache(maxsize=2048)
def _pg_sql(sql: str, has_params: bool) -> tuple[str, bool]:
    """Translate one statement; returns (sql, appended_returning_id)."""
    out, quoted = [], False
    for ch in sql:
        if ch == "'":
            quoted = not quoted
            out.append(ch)
        elif has_params and ch == "%":
            out.append("%%")  # psycopg reads % as a placeholder marker everywhere, quotes included
        elif ch == "?" and not quoted:
            out.append("%s")
        else:
            out.append(ch)
    text = _LIKE_RE.sub("ILIKE", "".join(out))
    head = text.lstrip()[:16].upper()
    if head.startswith("BEGIN"):
        return "BEGIN", False
    m = _INSERT_RE.match(text)
    if m and m.group(1).lower() not in _TABLES_WITHOUT_ID and "RETURNING" not in text.upper():
        return text.rstrip().rstrip(";") + " RETURNING id", True
    return text, False


class _PgCursor(_Cursor):
    def __init__(self, cur, returned_id: bool):
        super().__init__(cur)
        if returned_id:  # the caller wrote a plain INSERT: hand back the id the way sqlite3's lastrowid does
            row = self._rows.pop(0) if self._rows else None
            self.lastrowid, self._rows = (row["id"] if row else None), []


class _PgConnection:
    IDLE = 20  # seconds: Neon drops connections while it or the server sleeps

    def __init__(self, raw):
        self._raw, self._used, self._seen = raw, time.monotonic(), time.time()

    def alive(self) -> bool:
        """False when the database has hung up. Asks it only after a pause, so busy pages pay nothing."""
        if self._raw.closed:
            return False
        # both clocks: while the host pauses this instance, its running clock can stop but the time of day moves on
        if max(time.monotonic() - self._used, time.time() - self._seen) > self.IDLE:
            try:
                self._raw.execute("SELECT 1")
            except Exception:
                return False
            self._used, self._seen = time.monotonic(), time.time()
        return True

    def execute(self, sql: str, params: Iterable[Any] = ()):
        self._used, self._seen = time.monotonic(), time.time()
        params = tuple(int(p) if isinstance(p, bool) else p for p in params)
        text, returned_id = _pg_sql(sql, bool(params))
        return _PgCursor(self._raw.execute(text, params or None), returned_id)

    def executescript(self, script: str):
        self._raw.execute(script)

    def commit(self):
        pass  # autocommit: each statement outside BEGIN ... COMMIT is saved at once, as with the sqlite3 connection

    def close(self):
        self._raw.close()


def _pg_schema() -> str:
    s = re.sub(r"\bINTEGER PRIMARY KEY\b", "INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY", SCHEMA)
    s = re.sub(r"\bREAL\b", "DOUBLE PRECISION", s)  # Postgres REAL is 4-byte: 0.7 would read back as 0.699999988
    s += "".join(f"\nALTER TABLE {t} ADD COLUMN IF NOT EXISTS {c} {typ};" for t, cols in NEW_COLUMNS.items() for c, typ in cols.items())
    return (s + "\n" + _pg_gates() + f"\nINSERT INTO meta(key, value) VALUES ('schema_rev', '{SCHEMA_REV}') "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value;")


_SCHEMA_LOCK = 5172_0001  # any fixed number: the Postgres advisory lock that serialises schema setup


def _pg_schema_ready(conn) -> bool:
    """True once this version's tables, columns and gates are in place, so a starting instance can skip setup entirely."""
    if not conn.execute("SELECT 1 FROM information_schema.tables WHERE table_schema = current_schema() "
                        "AND table_name = 'meta'").fetchone():
        return False
    row = conn.execute("SELECT value FROM meta WHERE key = 'schema_rev'").fetchone()
    return bool(row) and row[0] == str(SCHEMA_REV)


def _pg_ensure_schema(conn) -> None:
    """Several server instances can start at the same moment (a deploy, a traffic burst). Running the schema DDL in
    all of them at once makes Postgres deadlock on table locks, so: skip it when the schema is already in place (the
    normal case: no locks taken at all), and otherwise let one instance at a time run it under an advisory lock."""
    if _pg_schema_ready(conn):
        return
    conn.execute("SELECT pg_advisory_lock(?)", (_SCHEMA_LOCK,))
    try:
        if not _pg_schema_ready(conn):  # another instance may have finished it while this one waited
            conn.executescript(_pg_schema())
    finally:
        conn.execute("SELECT pg_advisory_unlock(?)", (_SCHEMA_LOCK,))


def _use_libsql() -> bool:
    import os
    if config.settings.pg_url:
        return False
    return bool(config.settings.turso_url and config.settings.turso_token) or os.environ.get("SPRINTO_LIBSQL_LOCAL") == "1"


def backend() -> str:
    """'postgres' or 'turso' (shared, remote), 'libsql-local' (test mode) or 'sqlite' (local file)."""
    import os
    if config.settings.pg_url:
        return "postgres"
    if config.settings.turso_url and config.settings.turso_token:
        return "turso"
    return "libsql-local" if os.environ.get("SPRINTO_LIBSQL_LOCAL") == "1" else "sqlite"


def init(path: str | None = None) -> str:
    """Create (or migrate) the database. Safe to call repeatedly."""
    global _db_path
    with _init_lock:
        _db_path = path or config.settings.db_path
        if not config.settings.shared_db:
            Path(_db_path).parent.mkdir(parents=True, exist_ok=True)
        close_thread_connection()
        conn = _connect(_db_path)
        if backend() == "postgres":
            _pg_ensure_schema(conn)
        else:
            conn.executescript(SCHEMA)
            for table, wanted in NEW_COLUMNS.items():
                have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
                for col, typ in wanted.items():
                    if col not in have:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
            conn.executescript(_sqlite_gates())
        conn.execute("INSERT INTO meta(key, value) VALUES ('schema_version', ?) ON CONFLICT(key) DO NOTHING",
                     (str(SCHEMA_VERSION),))
        conn.commit()
        conn.close()
    return _db_path


def _connect(path: str):
    if backend() == "postgres":
        import psycopg
        # prepare_threshold=None: Neon's pooled address runs PgBouncer, where server-side prepared statements misbehave
        raw = psycopg.connect(config.settings.pg_url, autocommit=True, prepare_threshold=None, connect_timeout=15)
        return _PgConnection(raw)
    if _use_libsql():
        import libsql
        if config.settings.shared_db:
            raw = libsql.connect(database=config.settings.turso_url, auth_token=config.settings.turso_token)
        else:
            raw = libsql.connect(database=path)
        c = _LibsqlConnection(raw)
        try:
            c.execute("PRAGMA foreign_keys=ON")
        except Exception:  # a remote database may not accept every PRAGMA; foreign keys are a safety net only
            pass
        return c
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def conn() -> sqlite3.Connection:
    if _db_path is None:
        init()
    c = getattr(_local, "conn", None)
    # never swapped inside a transaction: its first half would be lost and the second half saved
    if isinstance(c, _PgConnection) and not getattr(_local, "in_tx", False) and not c.alive():
        close_thread_connection()
        c = None
    if c is None or getattr(_local, "path", None) != _db_path:
        c = _connect(_db_path)  # type: ignore[arg-type]
        _local.conn, _local.path = c, _db_path
    return c


def close_thread_connection() -> None:
    c = getattr(_local, "conn", None)
    if c is not None:
        try:
            c.close()
        except Exception:
            pass
        _local.conn = None


@contextmanager
def transaction():
    c = conn()
    c.execute("BEGIN IMMEDIATE" if backend() == "sqlite" else "BEGIN")
    _local.in_tx = True
    try:
        yield c
        c.execute("COMMIT")
    except Exception:
        try:
            c.execute("ROLLBACK")
        except Exception:  # the connection is gone, and the database has undone the work itself
            pass
        raise
    finally:
        _local.in_tx = False


def _run(sql: str, params: tuple = ()):
    """Run one statement. If the database hung up a moment ago, a read is asked again on a new connection. A write is not:
    it may have been saved before the line went dead."""
    c = conn()
    try:
        return c.execute(sql, params)
    except Exception:
        if not (isinstance(c, _PgConnection) and c._raw.closed) or getattr(_local, "in_tx", False) or not sql.lstrip().upper().startswith("SELECT"):
            raise
        close_thread_connection()
        return conn().execute(sql, params)


def q(sql: str, params: Iterable[Any] = ()) -> list[dict]:
    return [dict(r) for r in _run(sql, tuple(params)).fetchall()]


def one(sql: str, params: Iterable[Any] = ()) -> dict | None:
    r = _run(sql, tuple(params)).fetchone()
    return dict(r) if r else None


def scalar(sql: str, params: Iterable[Any] = ()) -> Any:
    r = _run(sql, tuple(params)).fetchone()
    return r[0] if r else None


def counts(asked: dict[str, str | tuple]) -> dict[str, int]:
    """Many small counts in one trip to the database: {"name": sql} or {"name": (sql, params)}. On a hosted database the
    trip costs more than the count, so a page asks for all of its numbers together."""
    parts = [(a, ()) if isinstance(a, str) else a for a in asked.values()]
    row = _run("SELECT " + ", ".join(f"({sql}) AS n{i}" for i, (sql, _) in enumerate(parts)),
                         tuple(v for _, params in parts for v in params)).fetchone()
    return {name: row[i] or 0 for i, name in enumerate(asked)}


def execute(sql: str, params: Iterable[Any] = ()) -> int:
    cur = conn().execute(sql, tuple(params))
    return cur.lastrowid


def insert(table: str, row: dict) -> int:
    cols = ", ".join(row.keys())
    marks = ", ".join("?" for _ in row)
    return execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", row.values())


def update(table: str, row_id: int, fields: dict) -> None:
    if not fields:
        return
    sets = ", ".join(f"{k} = ?" for k in fields)
    execute(f"UPDATE {table} SET {sets} WHERE id = ?", [*fields.values(), row_id])


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def loads(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- settings

def get_setting(key: str, default: Any = None) -> Any:
    row = one("SELECT value_json FROM settings WHERE key = ?", (key,))
    return loads(row["value_json"], default) if row else default


def set_setting(key: str, value: Any) -> None:
    execute(
        "INSERT INTO settings(key, value_json) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
        (key, dumps(value)),
    )


def delete_setting(key: str) -> None:
    execute("DELETE FROM settings WHERE key = ?", (key,))


# ---------------------------------------------------------------- events

def log_event(agent: str, kind: str, summary: str, *, company_id: int | None = None, run_id: int | None = None,
              task_id: int | None = None, detail: Any = None) -> int:
    event_id = insert("events", {
        "ts": now_iso(), "company_id": company_id, "run_id": run_id, "task_id": task_id,
        "agent": agent, "kind": kind, "summary": summary[:500],
        "detail_json": dumps(detail) if detail is not None else None,
    })
    if company_id:
        execute("UPDATE companies SET last_activity_at = ? WHERE id = ?", (now_iso(), company_id))
    return event_id
