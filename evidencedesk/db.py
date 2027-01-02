"""SQLite storage. One database per workspace (default ~/.evidencedesk/evidencedesk.db).

Entity model
  record   – one hit as returned by one source (raw payload preserved verbatim)
  report   – one publication / registry entry / abstract; deduplicated from >=1 records
  study    – the underlying investigation; linked to >=1 reports (never merged into them)
"""
from __future__ import annotations

import contextvars
import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, evidence_type TEXT NOT NULL DEFAULT 'human',
  description TEXT, created_at TEXT NOT NULL, settings_json TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS protocols (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL REFERENCES reviews(id), version INTEGER NOT NULL,
  picos_json TEXT NOT NULL, change_note TEXT, created_at TEXT NOT NULL, created_by TEXT,
  UNIQUE(review_id, version));
CREATE TABLE IF NOT EXISTS saved_queries (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL REFERENCES reviews(id), name TEXT NOT NULL,
  query_text TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(review_id, name));
CREATE TABLE IF NOT EXISTS search_runs (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL REFERENCES reviews(id), saved_query_id INTEGER,
  query_text TEXT NOT NULL, ast_json TEXT NOT NULL, filters_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT, created_by TEXT, max_records INTEGER);
CREATE TABLE IF NOT EXISTS source_runs (
  id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES search_runs(id), source TEXT NOT NULL,
  platform TEXT, native_query TEXT, compiled_json TEXT, fidelity TEXT, approved INTEGER NOT NULL DEFAULT 0,
  approved_by TEXT, connector_status TEXT, status TEXT NOT NULL, reported_hits INTEGER, retrieved INTEGER DEFAULT 0,
  new_records INTEGER DEFAULT 0, pages INTEGER DEFAULT 0, cursor_json TEXT, complete INTEGER DEFAULT 0,
  incomplete_reason TEXT, platform_notes TEXT, error TEXT, retries INTEGER DEFAULT 0, started_at TEXT, finished_at TEXT,
  executed_at TEXT, heartbeat_at TEXT, worker TEXT, UNIQUE(run_id, source));
CREATE TABLE IF NOT EXISTS imports (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL REFERENCES reviews(id), source TEXT NOT NULL,
  platform TEXT, file_name TEXT, file_format TEXT, file_sha256 TEXT, native_query TEXT, search_date TEXT,
  record_count INTEGER, notes TEXT, run_id INTEGER, imported_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS records (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL REFERENCES reviews(id), source TEXT NOT NULL,
  source_record_id TEXT NOT NULL, first_run_id INTEGER, first_source_run_id INTEGER, import_id INTEGER,
  title TEXT, abstract TEXT, authors_json TEXT, year INTEGER, pub_date TEXT, journal TEXT, volume TEXT,
  issue TEXT, pages TEXT, doi TEXT, pmid TEXT, pmcid TEXT, nct_ids_json TEXT, other_ids_json TEXT,
  pub_types_json TEXT, keywords_json TEXT, mesh_json TEXT, language TEXT, url TEXT, is_oa INTEGER,
  report_kind TEXT, raw_format TEXT, raw TEXT, retrieved_at TEXT NOT NULL,
  UNIQUE(review_id, source, source_record_id));
CREATE INDEX IF NOT EXISTS ix_records_doi ON records(review_id, doi);
CREATE INDEX IF NOT EXISTS ix_records_pmid ON records(review_id, pmid);
CREATE TABLE IF NOT EXISTS record_hits (
  record_id INTEGER NOT NULL REFERENCES records(id), run_id INTEGER, source_run_id INTEGER, import_id INTEGER,
  rank INTEGER, hit_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_hits_run ON record_hits(run_id);
CREATE TABLE IF NOT EXISTS reports (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL REFERENCES reviews(id), title TEXT, abstract TEXT,
  authors_json TEXT, year INTEGER, journal TEXT, doi TEXT, pmid TEXT, pmcid TEXT, nct_ids_json TEXT,
  report_kind TEXT, merged_into INTEGER REFERENCES reports(id), created_at TEXT NOT NULL,
  ft_status TEXT NOT NULL DEFAULT 'not_sought', ft_unavailable_reason TEXT);
CREATE TABLE IF NOT EXISTS record_report (
  record_id INTEGER PRIMARY KEY REFERENCES records(id), report_id INTEGER NOT NULL REFERENCES reports(id),
  method TEXT NOT NULL, score REAL, linked_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_rr_report ON record_report(report_id);
CREATE TABLE IF NOT EXISTS dedup_candidates (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, report_a INTEGER NOT NULL, report_b INTEGER NOT NULL,
  score REAL, reason TEXT, status TEXT NOT NULL DEFAULT 'pending', decided_by TEXT, decided_at TEXT,
  created_at TEXT NOT NULL, UNIQUE(report_a, report_b));
CREATE TABLE IF NOT EXISTS merge_events (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, kind TEXT NOT NULL, target_report INTEGER,
  source_report INTEGER, record_ids_json TEXT, method TEXT, actor TEXT, reason TEXT, created_at TEXT NOT NULL,
  undone_at TEXT, undone_by TEXT);
CREATE TABLE IF NOT EXISTS studies (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, label TEXT NOT NULL, notes TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS report_study (
  report_id INTEGER NOT NULL REFERENCES reports(id), study_id INTEGER NOT NULL REFERENCES studies(id),
  role TEXT, actor TEXT, evidence TEXT, linked_at TEXT NOT NULL, PRIMARY KEY(report_id, study_id));
CREATE TABLE IF NOT EXISTS study_link_suggestions (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, report_a INTEGER NOT NULL, report_b INTEGER NOT NULL,
  reason TEXT, status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL, UNIQUE(report_a, report_b));
CREATE TABLE IF NOT EXISTS cohort_links (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, study_a INTEGER NOT NULL, study_b INTEGER NOT NULL,
  kind TEXT NOT NULL, notes TEXT, actor TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, report_id INTEGER REFERENCES reports(id), kind TEXT NOT NULL,
  path TEXT NOT NULL, sha256 TEXT, mime TEXT, size INTEGER, origin TEXT, origin_url TEXT, license TEXT,
  original_name TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fulltext_attempts (
  id INTEGER PRIMARY KEY, report_id INTEGER NOT NULL REFERENCES reports(id), route TEXT NOT NULL, url TEXT,
  status TEXT NOT NULL, http_status INTEGER, detail TEXT, file_id INTEGER, attempted_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS text_extractions (
  id INTEGER PRIMARY KEY, report_id INTEGER NOT NULL, file_id INTEGER NOT NULL, method TEXT NOT NULL,
  status TEXT NOT NULL, text_path TEXT, segments_path TEXT, pages INTEGER, chars INTEGER, ocr_pages INTEGER,
  error TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS screening_decisions (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, report_id INTEGER NOT NULL REFERENCES reports(id),
  stage TEXT NOT NULL, decision TEXT NOT NULL, criterion_id TEXT, exclusion_reason TEXT, passage TEXT,
  location TEXT, missing_info TEXT, confidence REAL, rationale TEXT, protocol_version INTEGER NOT NULL,
  actor_type TEXT NOT NULL, actor TEXT NOT NULL, status TEXT NOT NULL, based_on INTEGER, passage_verified INTEGER,
  superseded_by INTEGER, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_sd_report ON screening_decisions(report_id, stage);
CREATE TABLE IF NOT EXISTS agent_priorities (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, report_id INTEGER NOT NULL, stage TEXT NOT NULL,
  score REAL NOT NULL, rationale TEXT, actor TEXT, protocol_version INTEGER, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS extraction_rows (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, report_id INTEGER NOT NULL, study_id INTEGER,
  experiment TEXT, model TEXT, outcome TEXT NOT NULL, outcome_type TEXT NOT NULL DEFAULT 'continuous',
  timepoint TEXT, timepoint_value REAL, timepoint_unit TEXT, arm TEXT NOT NULL, arm_role TEXT,
  control_group_id TEXT, n REAL, mean REAL, sd REAL, se REAL, ci_low REAL, ci_high REAL, ci_level REAL,
  median REAL, iqr_low REAL, iqr_high REAL, events REAL, unit TEXT, direction TEXT, value_origin TEXT NOT NULL,
  derivation TEXT, source_location TEXT, source_passage TEXT, actor_type TEXT NOT NULL, actor TEXT,
  status TEXT NOT NULL, verified_by TEXT, verified_at TEXT, notes TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rob_assessments (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, report_id INTEGER, study_id INTEGER, tool TEXT NOT NULL,
  domain TEXT NOT NULL, judgement TEXT NOT NULL, support TEXT, location TEXT, actor_type TEXT NOT NULL,
  actor TEXT, status TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS analysis_plans (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, version INTEGER NOT NULL, plan_json TEXT NOT NULL,
  created_at TEXT NOT NULL, UNIQUE(review_id, version));
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY, review_id INTEGER, actor TEXT, action TEXT NOT NULL, payload_json TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS benchmark_sets (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, name TEXT NOT NULL, items_json TEXT NOT NULL,
  created_at TEXT NOT NULL);
"""


# Added in 0.2. Every statement only adds tables or nullable columns, so an older EvidenceDesk still opens the file.
SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS citation_cache (identifier TEXT PRIMARY KEY, checked INTEGER NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY, seq INTEGER, review_id INTEGER, at TEXT NOT NULL, op TEXT NOT NULL, summary TEXT,
  actor TEXT, actor_kind TEXT, session_id INTEGER, channel TEXT, args_json TEXT, status TEXT NOT NULL, error TEXT,
  ms INTEGER, undo_of INTEGER, undone_by INTEGER, prev_hash TEXT, hash TEXT);
CREATE INDEX IF NOT EXISTS ix_events_review ON events(review_id, id);
CREATE TABLE IF NOT EXISTS changes (
  id INTEGER PRIMARY KEY, event_id INTEGER, tbl TEXT NOT NULL, row_id INTEGER NOT NULL, kind TEXT NOT NULL,
  old_json TEXT, new_json TEXT);
CREATE INDEX IF NOT EXISTS ix_changes_event ON changes(event_id);
CREATE INDEX IF NOT EXISTS ix_changes_row ON changes(tbl, row_id);
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, client TEXT, scope TEXT NOT NULL DEFAULT 'propose', review_id INTEGER,
  doing TEXT, calls INTEGER NOT NULL DEFAULT 0, max_calls INTEGER, started_at TEXT NOT NULL, seen_at TEXT NOT NULL,
  ended_at TEXT, worker TEXT);
CREATE TABLE IF NOT EXISTS leases (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, kind TEXT NOT NULL, item_id INTEGER NOT NULL,
  session_id INTEGER NOT NULL, until TEXT NOT NULL, UNIQUE(review_id, kind, item_id));
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, step TEXT, title TEXT NOT NULL, detail TEXT, needs_json TEXT,
  status TEXT NOT NULL DEFAULT 'todo', session_id INTEGER, who TEXT, note TEXT, created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS memory (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL, refs_json TEXT,
  actor TEXT, created_at TEXT NOT NULL, retired_at TEXT);
CREATE TABLE IF NOT EXISTS facts (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, report_id INTEGER NOT NULL, field TEXT NOT NULL, value TEXT,
  passage TEXT, location TEXT, passage_verified INTEGER, actor_type TEXT NOT NULL, actor TEXT, status TEXT NOT NULL,
  verified_by TEXT, verified_at TEXT, superseded_by INTEGER, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_facts_report ON facts(report_id, field);
CREATE TABLE IF NOT EXISTS findings (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, report_id INTEGER NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL,
  target TEXT, method TEXT, reference TEXT, counted TEXT, tp INTEGER, fp INTEGER, fn INTEGER, tn INTEGER,
  events INTEGER, total INTEGER, value REAL, low REAL, high REAL, value_unit TEXT, value_origin TEXT NOT NULL,
  derivation TEXT, passage TEXT, location TEXT, passage_verified INTEGER, null_result INTEGER, actor_type TEXT NOT NULL,
  actor TEXT, status TEXT NOT NULL, verified_by TEXT, verified_at TEXT, edited INTEGER, note TEXT,
  created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_findings_review ON findings(review_id, kind);
CREATE TABLE IF NOT EXISTS claims (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, text TEXT NOT NULL, topic TEXT, stage TEXT, avoid TEXT,
  version INTEGER NOT NULL DEFAULT 1, status TEXT NOT NULL, actor_type TEXT NOT NULL, actor TEXT, decided_by TEXT,
  decided_at TEXT, note TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS claim_links (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, claim_id INTEGER NOT NULL, report_id INTEGER, finding_id INTEGER,
  analysis_id INTEGER, how TEXT NOT NULL, passage TEXT, location TEXT, passage_verified INTEGER, why TEXT,
  actor_type TEXT NOT NULL, actor TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_claim_links ON claim_links(claim_id);
CREATE TABLE IF NOT EXISTS grades (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, claim_id INTEGER NOT NULL, start TEXT NOT NULL,
  ratings_json TEXT NOT NULL, certainty TEXT NOT NULL, actor_type TEXT NOT NULL, actor TEXT, status TEXT NOT NULL,
  decided_by TEXT, decided_at TEXT, superseded_by INTEGER, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS flags (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, kind TEXT NOT NULL, key TEXT, refs_json TEXT NOT NULL,
  title TEXT NOT NULL, detail TEXT, side_a TEXT, side_b TEXT, severity TEXT NOT NULL DEFAULT 'look', found_by TEXT,
  status TEXT NOT NULL DEFAULT 'open', resolution TEXT, decided_by TEXT, decided_at TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gaps (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, claim_id INTEGER, topic TEXT, stage TEXT, question TEXT NOT NULL,
  why TEXT, actor_type TEXT NOT NULL, actor TEXT, status TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS adoption (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, use_case TEXT NOT NULL, part TEXT NOT NULL, rating TEXT NOT NULL,
  summary TEXT, missing TEXT, refs_json TEXT, actor_type TEXT NOT NULL, actor TEXT, status TEXT NOT NULL,
  decided_by TEXT, decided_at TEXT, created_at TEXT NOT NULL, UNIQUE(review_id, use_case, part));
CREATE TABLE IF NOT EXISTS analysis_runs (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, name TEXT NOT NULL, spec_json TEXT NOT NULL, input_json TEXT NOT NULL,
  input_hash TEXT NOT NULL, result_json TEXT NOT NULL, r_check_json TEXT, confirmed_only INTEGER NOT NULL, actor TEXT,
  created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1, status TEXT NOT NULL, actor_type TEXT NOT NULL, actor TEXT, decided_by TEXT,
  decided_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS document_versions (
  id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL, version INTEGER NOT NULL, title TEXT, body TEXT NOT NULL,
  actor TEXT, note TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS comments (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, ref TEXT NOT NULL, author TEXT, text TEXT NOT NULL, reply TEXT,
  replied_by TEXT, status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS checklist (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, document_id INTEGER NOT NULL, list TEXT NOT NULL, item TEXT NOT NULL,
  answer TEXT NOT NULL, place TEXT, note TEXT, actor_type TEXT NOT NULL, actor TEXT, status TEXT NOT NULL, decided_by TEXT,
  created_at TEXT NOT NULL, UNIQUE(document_id, list, item));
CREATE TABLE IF NOT EXISTS citations (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, from_report INTEGER NOT NULL, to_report INTEGER, to_doi TEXT, to_pmid TEXT,
  to_title TEXT, to_year INTEGER, context TEXT, how TEXT, source TEXT, created_at TEXT NOT NULL,
  UNIQUE(review_id, from_report, to_doi, to_pmid, to_title));
CREATE TABLE IF NOT EXISTS manuscripts (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, title TEXT NOT NULL, file_name TEXT, sha256 TEXT, refs_json TEXT,
  created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS assertions (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, manuscript_id INTEGER NOT NULL, n INTEGER NOT NULL, section TEXT,
  text TEXT NOT NULL, cites_json TEXT, factual INTEGER, verdict TEXT, report_id INTEGER, passage TEXT, location TEXT,
  passage_verified INTEGER, note TEXT, actor_type TEXT, actor TEXT, status TEXT, decided_by TEXT);
CREATE TABLE IF NOT EXISTS snapshots (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, name TEXT NOT NULL, note TEXT, event_id INTEGER, sha256 TEXT NOT NULL,
  counts_json TEXT NOT NULL, pack BLOB NOT NULL, actor TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS branches (
  review_id INTEGER PRIMARY KEY, parent_id INTEGER NOT NULL, snapshot_id INTEGER, why TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS watches (
  id INTEGER PRIMARY KEY, review_id INTEGER NOT NULL, query TEXT NOT NULL, approve_json TEXT, every_days INTEGER NOT NULL,
  next_at TEXT, last_run_id INTEGER, last_new INTEGER, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
"""
NEW_COLUMNS = {
    "rob_assessments": ["passage TEXT", "passage_verified INTEGER", "verified_by TEXT", "verified_at TEXT",
                        "superseded_by INTEGER", "concern TEXT"],
    "extraction_rows": ["passage_verified INTEGER", "edited INTEGER"],
    "reviews": ["recipe TEXT"],
    "protocols": ["approved_by TEXT", "approved_at TEXT"],
}
# Tables whose rows hold judgements. Every change to them is written to `changes`, which is what undo and replay read.
TRACKED = ["reviews", "protocols", "saved_queries", "reports", "record_report", "dedup_candidates", "merge_events", "studies",
           "report_study", "study_link_suggestions", "cohort_links", "screening_decisions", "agent_priorities",
           "extraction_rows", "rob_assessments", "analysis_plans", "tasks", "memory", "facts", "findings", "claims",
           "claim_links", "grades", "flags", "gaps", "adoption", "analysis_runs", "documents", "document_versions",
           "comments", "checklist", "manuscripts", "assertions", "snapshots", "watches"]
# Large generated values are kept out of the change log; they are rebuilt or stay in their own table.
UNTRACKED_COLUMNS = {"snapshots": {"pack"}, "analysis_runs": {"input_json", "result_json"},
                     "reports": {"abstract", "authors_json"}}
# Filled in bulk by searches; only changes made as part of a recorded operation are logged.
BULK = {"reports", "record_report"}
current_event: contextvars.ContextVar[int | None] = contextvars.ContextVar("evidencedesk_event", default=None)


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def data_dir() -> Path:
    d = Path(os.environ.get("EVIDENCEDESK_HOME", Path.home() / ".evidencedesk"))
    d.mkdir(parents=True, exist_ok=True)
    return d


class DB:
    def __init__(self, path: str | Path | None = None):
        self.path = str(path or data_dir() / "evidencedesk.db")
        self._local = threading.local()
        self._lock = threading.RLock()
        self._ready = False
        self._back_up_before_upgrade()
        with self.conn() as c:
            c.executescript(SCHEMA)
            c.executescript(SCHEMA_V2)
            for table, cols in NEW_COLUMNS.items():
                have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
                for col in cols:
                    if col.split()[0] not in have:
                        c.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
            self._track(c)
        self._ready = True

    def _back_up_before_upgrade(self) -> None:
        """A database written by 0.1 is copied once, next to itself, before the new tables are added."""
        p = Path(self.path)
        if not p.exists() or not p.stat().st_size:
            return
        old = sqlite3.connect(self.path, timeout=30)
        try:
            names = {r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            copy = p.with_name(p.stem + ".before-0.2.db")
            if "reviews" in names and "events" not in names and not copy.exists():
                part = copy.with_suffix(".part")
                dst = sqlite3.connect(part)
                with dst:
                    old.backup(dst)
                dst.close()
                part.rename(copy)
        finally:
            old.close()

    def _connect(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=30000")
        c.execute("PRAGMA recursive_triggers=ON")  # so a row replaced by INSERT OR REPLACE is logged as deleted
        if self._ready:
            self._track(c)
        return c

    def _track(self, c: sqlite3.Connection) -> None:
        """Temporary triggers: they live in this connection only, so other programs reading the file are unaffected."""
        c.create_function("ed_event", 0, lambda: current_event.get())
        for t in TRACKED:
            cols = [r["name"] for r in c.execute(f"PRAGMA table_info({t})")]
            keep = [x for x in cols if x not in UNTRACKED_COLUMNS.get(t, ())]
            old, new = ("json_object(" + ",".join(f"'{x}',{side}.{x}" for x in keep) + ")" for side in ("OLD", "NEW"))
            changed = " OR ".join(f"OLD.{x} IS NOT NEW.{x}" for x in keep)
            only = "ed_event() IS NOT NULL" if t in BULK else "1"
            for kind, when, a, b, row in (("insert", f"WHEN {only}", "NULL", new, "NEW"),
                                          ("update", f"WHEN {only} AND ({changed})", old, new, "NEW"),
                                          ("delete", f"WHEN {only}", old, "NULL", "OLD")):
                c.execute(f"CREATE TEMP TRIGGER IF NOT EXISTS track_{t}_{kind} AFTER {kind.upper()} ON main.{t} {when} BEGIN "
                          f"INSERT INTO changes (event_id, tbl, row_id, kind, old_json, new_json) "
                          f"VALUES (ed_event(), '{t}', {row}.rowid, '{kind}', {a}, {b}); END")

    @contextmanager
    def conn(self):
        c = getattr(self._local, "c", None)
        if c is None:
            c = self._local.c = self._connect()
        if getattr(self._local, "depth", 0):
            self._local.depth += 1
            try:
                yield c
            finally:
                self._local.depth -= 1
            return
        self._local.depth = 1
        try:
            with self._lock:
                yield c
                c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            self._local.depth = 0

    def q(self, sql: str, params=()) -> list[dict]:
        with self.conn() as c:
            return [dict(r) for r in c.execute(sql, params).fetchall()]

    def one(self, sql: str, params=()) -> dict | None:
        r = self.q(sql, params)
        return r[0] if r else None

    def x(self, sql: str, params=()) -> int:
        with self.conn() as c:
            cur = c.execute(sql, params)
            return cur.lastrowid

    def insert(self, table: str, row: dict) -> int:
        cols = list(row)
        vals = [json.dumps(v) if isinstance(v, (dict, list)) else v for v in row.values()]
        return self.x(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)

    def update(self, table: str, id_: int, row: dict) -> None:
        if not row:
            return
        vals = [json.dumps(v) if isinstance(v, (dict, list)) else v for v in row.values()]
        self.x(f"UPDATE {table} SET {','.join(f'{k}=?' for k in row)} WHERE id=?", [*vals, id_])

    def audit(self, review_id, actor, action, payload=None):
        self.insert("audit_log", {"review_id": review_id, "actor": actor, "action": action,
                                  "payload_json": json.dumps(payload or {}, default=str), "at": now()})


def loads(s, default=None):
    if s is None or s == "":
        return default
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return default
