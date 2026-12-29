"""The ledger: one row for every operation that changes a review, with who did it, through which door, and every
row it touched. Undo, replay, version comparison and the live view all read from here.

  event   - one operation (search started, 20 screening proposals, a claim approved, an undo)
  change  - one row written by that event: table, row id, the row before and after

Each finished event carries the SHA-256 of its content and of the event before it, so a later edit to the record
of what happened is detectable with verify_chain().
"""
from __future__ import annotations

import contextvars
import functools
import hashlib
import inspect
import json
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass

from .credentials import redact
from .db import DB, TRACKED, current_event, loads, now


@dataclass
class Caller:
    """Who is behind the current call. Set by the door the call came through (MCP, CLI, REST, web page)."""
    name: str | None = None
    kind: str = "reviewer"  # reviewer | agent | system
    session_id: int | None = None
    channel: str = "python"


caller: contextvars.ContextVar[Caller] = contextvars.ContextVar("evidencedesk_caller", default=Caller())


@contextmanager
def acting(name=None, kind="reviewer", session_id=None, channel="python"):
    tok = caller.set(Caller(name, kind, session_id, channel))
    try:
        yield
    finally:
        caller.reset(tok)


def is_agent() -> bool:
    return caller.get().kind == "agent"


def _short(v, n=400):
    if isinstance(v, str):
        return v if len(v) <= n else v[:n] + "…"
    if isinstance(v, dict):
        return {k: _short(x, n) for k, x in list(v.items())[:40]}
    if isinstance(v, (list, tuple)):
        return [_short(x, n) for x in v[:40]] + ([f"…{len(v) - 40} more"] if len(v) > 40 else [])
    return v if isinstance(v, (int, float, bool, type(None))) else str(v)[:n]


@contextmanager
def event(db: DB, op: str, review_id: int | None = None, args: dict | None = None, actor: str | None = None,
          undo_of: int | None = None):
    """Record one operation. A call made inside another one belongs to the outer event."""
    if current_event.get() is not None:
        yield None
        return
    who = caller.get()
    name = who.name or actor or "user"
    kind = "agent" if who.kind == "agent" or str(name).startswith("agent") else ("system" if str(name).startswith("system")
                                                                              else who.kind)
    eid = db.insert("events", {"review_id": review_id, "at": now(), "op": op, "actor": name, "actor_kind": kind,
                               "session_id": who.session_id, "channel": who.channel, "status": "running",
                               "args_json": redact(json.dumps(_short(args or {}), default=str, ensure_ascii=False)),
                               "undo_of": undo_of})
    tok = current_event.set(eid)
    box = {"id": eid, "summary": None, "review_id": review_id}
    t0 = time.monotonic()
    try:
        yield box
    except Exception as e:
        current_event.reset(tok)
        _finish(db, eid, {"status": "failed", "error": redact(f"{type(e).__name__}: {e}")[:600], "summary": box["summary"],
                          "review_id": box["review_id"], "ms": int((time.monotonic() - t0) * 1000)})
        raise
    else:
        current_event.reset(tok)
        if box.get("quiet"):
            db.x("DELETE FROM events WHERE id=?", (eid,))
            return
        _finish(db, eid, {"status": "done", "summary": (box["summary"] or "")[:400] or None, "review_id": box["review_id"],
                          "ms": int((time.monotonic() - t0) * 1000)})


def _digest(ev: dict, changes: list[dict], prev: str) -> str:
    body = {k: ev[k] for k in ("id", "review_id", "at", "op", "summary", "actor", "actor_kind", "channel", "args_json",
                               "status", "error", "undo_of")}
    body["changes"] = [[c["tbl"], c["row_id"], c["kind"], c["old_json"], c["new_json"]] for c in changes]
    return hashlib.sha256((prev + json.dumps(body, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()


def _finish(db: DB, eid: int, row: dict) -> None:
    with db.conn() as c:
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")  # one writer at a time decides which event comes next in the chain
        db.update("events", eid, row)
        last = db.one("SELECT seq, hash FROM events WHERE seq IS NOT NULL ORDER BY seq DESC LIMIT 1") or {"seq": 0, "hash": ""}
        ev = db.one("SELECT * FROM events WHERE id=?", (eid,))
        ch = db.q("SELECT * FROM changes WHERE event_id=? ORDER BY id", (eid,))
        db.update("events", eid, {"seq": last["seq"] + 1, "prev_hash": last["hash"], "hash": _digest(ev, ch, last["hash"])})


def verify_chain(db: DB) -> dict:
    """Recompute every hash in order. Changes written after an event ended (background work) are not covered."""
    prev, n = "", 0
    for ev in db.q("SELECT * FROM events WHERE seq IS NOT NULL ORDER BY seq"):
        ch = db.q("SELECT * FROM changes WHERE event_id=? ORDER BY id", (ev["id"],))
        if ev["prev_hash"] != prev or _digest(ev, ch, prev) != ev["hash"]:
            return {"ok": False, "events": n, "first_bad_event": ev["id"]}
        prev, n = ev["hash"], n + 1
    return {"ok": True, "events": n, "head": prev[:16] if prev else None}


# --------------------------------------------------------------------------------------------------- reading
def feed(db: DB, review_id: int | None = None, after: int = 0, limit: int = 200, newest=False) -> list[dict]:
    where, params = ["id>?", "status!='running'"], [after]
    if review_id:
        where.append("review_id=?")
        params.append(review_id)
    rows = db.q(f"SELECT id, seq, review_id, at, op, summary, actor, actor_kind, session_id, channel, status, error, ms, undo_of, "
                f"undone_by, (SELECT COUNT(*) FROM changes c WHERE c.event_id=events.id) touched FROM events WHERE "
                f"{' AND '.join(where)} ORDER BY id {'DESC' if newest else 'ASC'} LIMIT ?", (*params, limit))
    for r in rows:
        r["can_undo"] = bool(r["touched"]) and r["status"] == "done" and not r["undone_by"] and r["op"] not in NOT_UNDOABLE
    return rows


def detail(db: DB, event_id: int) -> dict:
    ev = db.one("SELECT * FROM events WHERE id=?", (event_id,))
    if not ev:
        raise ValueError(f"no event {event_id}")
    ch = db.q("SELECT tbl, row_id, kind, old_json, new_json FROM changes WHERE event_id=? ORDER BY id LIMIT 400", (event_id,))
    out = []
    for c in ch:
        a, b = loads(c["old_json"], {}) or {}, loads(c["new_json"], {}) or {}
        diff = {k: [a.get(k), b.get(k)] for k in (b or a) if a.get(k) != b.get(k) and k not in ("id", "review_id", "created_at")}
        out.append({"table": c["tbl"], "row": c["row_id"], "kind": c["kind"], "diff": _short(diff, 300)})
    return {**{k: ev[k] for k in ev if k not in ("prev_hash",)}, "args": loads(ev["args_json"], {}), "changes": out}


def history(db: DB, table: str, row_id: int) -> list[dict]:
    """Every version of one row, oldest first."""
    if table not in TRACKED:
        raise ValueError(f"no history kept for {table}")
    return [{"event": c["event_id"], "at": c["at"], "actor": c["actor"], "summary": c["summary"], "kind": c["kind"],
             "row": loads(c["new_json"])} for c in db.q(
        "SELECT c.*, e.at, e.actor, e.summary FROM changes c LEFT JOIN events e ON e.id=c.event_id WHERE c.tbl=? AND c.row_id=? "
        "ORDER BY c.id", (table, row_id))]


# ------------------------------------------------------------------------------------------------------ undo
NOT_UNDOABLE = {"start_search", "search", "retrieve_fulltext", "fulltext", "upload_fulltext", "import_records",
                "citation_chase", "import_project", "create_branch"}


def undo(db: DB, event_id: int, actor: str) -> dict:
    """Put every row an event touched back as it was. Refused when a later event has changed the same rows, because
    putting them back would silently discard that later work. Undoing an undo does the thing again."""
    ev = db.one("SELECT * FROM events WHERE id=?", (event_id,))
    if not ev:
        raise ValueError(f"no event {event_id}")
    if ev["undone_by"]:
        raise ValueError(f"event {event_id} was already undone by event {ev['undone_by']}")
    if ev["op"] in NOT_UNDOABLE:
        raise ValueError(f"'{ev['op']}' brought in outside material and cannot be undone; exclude the records instead")
    ch = db.q("SELECT * FROM changes WHERE event_id=? ORDER BY id DESC", (event_id,))
    if not ch:
        raise ValueError(f"event {event_id} changed nothing")
    last = {}
    for c in ch:
        last.setdefault((c["tbl"], c["row_id"]), c["id"])
    for (tbl, row), cid in last.items():
        later = db.one("""SELECT c.event_id, e.summary, e.op FROM changes c LEFT JOIN events e ON e.id=c.event_id
                          WHERE c.tbl=? AND c.row_id=? AND c.id>? AND c.event_id IS NOT ? ORDER BY c.id DESC LIMIT 1""",
                       (tbl, row, cid, event_id))
        if later:
            raise ValueError(f"event {later['event_id']} ({later['summary'] or later['op']}) changed the same row later; "
                             f"undo that one first")
    with event(db, "undo", ev["review_id"], {"event_id": event_id}, actor, undo_of=event_id) as box:
        with db.conn() as c:
            c.execute("PRAGMA defer_foreign_keys=ON")
            for x in ch:
                old = loads(x["old_json"])
                if x["kind"] == "insert":
                    c.execute(f"DELETE FROM {x['tbl']} WHERE rowid=?", (x["row_id"],))
                elif x["kind"] == "update":
                    c.execute(f"UPDATE {x['tbl']} SET {','.join(k + '=?' for k in old)} WHERE rowid=?", (*old.values(), x["row_id"]))
                else:
                    c.execute(f"INSERT INTO {x['tbl']} (rowid,{','.join(old)}) VALUES (?{',?' * len(old)})",
                              (x["row_id"], *old.values()))
            c.execute("UPDATE events SET undone_by=? WHERE id=?", (box["id"], event_id))
            if ev["undo_of"]:  # undoing an undo: the first event stands again
                c.execute("UPDATE events SET undone_by=NULL WHERE id=?", (ev["undo_of"],))
        if ev["review_id"]:  # what a report shows is derived from its records, so derive it again
            from .dedup import Deduper
            touched = {x["row_id"] for x in ch if x["tbl"] == "reports"}
            for x in ch:
                if x["tbl"] == "record_report":
                    touched |= {(loads(x[k]) or {}).get("report_id") for k in ("old_json", "new_json")}
            for rid in touched - {None}:
                Deduper(db, ev["review_id"]).refresh(rid)
        box["summary"] = f"Undid: {ev['summary'] or ev['op']}"
        new = box["id"]
    return {"undone": event_id, "event": new, "rows": len(ch), "note": f"undo {new} to do it again"}


# ----------------------------------------------------------------------------------------- wrapping operations
def _n(x, one, many=None):
    return f"{x} {one if x == 1 else (many or one + 's')}"


def _rpt(x) -> str:
    m = re.search(r"(\d+)$", str(x))
    return f"RPT-{m.group(1)}" if m else str(x)


SAY = {
    "create_review": lambda a, r: f"Started the review “{a.get('title')}”",
    "save_protocol": lambda a, r: f"Saved the protocol, version {r.get('version')}",
    "start_search": lambda a, r: f"Started search #{r.get('run_id')}",
    "approve_source": lambda a, r: f"Allowed the approximate search on {a.get('source')}",
    "skip_source": lambda a, r: f"Skipped {a.get('source')}",
    "import_records": lambda a, r: f"Imported {_n(r.get('records', 0), 'record')} from {a.get('file_name')}",
    "decide_candidate": lambda a, r: f"Possible duplicate {a.get('candidate_id')}: {str(a.get('decision')).replace('_', ' ')}",
    "decide_study_link": lambda a, r: "Two papers joined as one study" if a.get("accept") else "Two papers kept as separate studies",
    "merge_reports": lambda a, r: f"Merged {_rpt(a.get('source'))} into {_rpt(a.get('target'))}",
    "propose_screening": lambda a, r: f"Proposed {a.get('decision')} for {_rpt(a.get('report_id'))}",
    "reviewer_decision": lambda a, r: f"Decided {a.get('decision')} for {_rpt(a.get('report_id'))}",
    "adjudicate": lambda a, r: f"Settled {_rpt(a.get('report_id'))}: {a.get('decision')}",
    "verify_extraction": lambda a, r: f"Confirmed extracted row {a.get('row_id')}",
    "reject_extraction": lambda a, r: f"Rejected extracted row {a.get('row_id')}",
    "retrieve_fulltext": lambda a, r: f"Looked for {_n(r.get('reports', 0), 'full text')}",
    "upload_fulltext": lambda a, r: f"Added a file to {_rpt(a.get('report_id'))}",
    "export_analysis": lambda a, r: "Ran the R analysis",
    "citation_chase": lambda a, r: f"Followed citations: {_n(r.get('new_records', 0), 'new record')}",
}


def recorded(fn, db_of, name: str | None = None):
    """Wrap a service operation so that calling it writes an event."""
    op = name or fn.__name__
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def run(*args, **kwargs):
        if current_event.get() is not None:
            res = fn(*args, **kwargs)
            if isinstance(res, dict):
                res.pop("_say", None)
            return res
        try:
            bound = dict(sig.bind(*args, **kwargs).arguments)
        except TypeError:
            return fn(*args, **kwargs)  # let the function itself raise the clearer error
        rid = bound.get("review_id")
        m = re.search(r"(\d+)$", str(rid)) if rid is not None else None
        rid = int(m.group(1)) if m else None
        actor = next((bound[k] for k in ("reviewer", "adjudicator", "actor", "agent") if bound.get(k)), None)
        if actor and "agent" in bound and bound["agent"] == actor and not str(actor).startswith("agent"):
            actor = f"agent:{actor}"
        shown = {k: v for k, v in bound.items() if k not in ("content_b64", "value", "password")}
        with event(db_of(), op, rid, shown, actor) as box:
            res = fn(*args, **kwargs)
            if isinstance(res, dict):
                box["review_id"] = rid or res.get("review_id")
                say = res.pop("_say", None)
                if op == "reporting_checklist" and not bound.get("answers"):
                    box["quiet"] = True  # reading, not changing
            else:
                say = None
            try:
                box["summary"] = say or (SAY[op](bound, res if isinstance(res, dict) else {}) if op in SAY
                                         else op.replace("_", " ").capitalize())
            except Exception:
                box["summary"] = op.replace("_", " ").capitalize()
            return res
    return run
