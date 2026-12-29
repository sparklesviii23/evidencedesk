"""Working together and picking up again: agent sessions, work leases, the task graph, recipes, project memory and
the hand-over text that lets any agent, from any provider, continue a review it has never seen."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .db import DB, loads, now
from .ledger import caller

SCOPES = ("read", "propose")  # approving is not a scope an agent can hold
LEASE_MINUTES = 20
MEMORY_KINDS = ("decision", "observation", "question", "warning", "plan")
RECIPES = Path(__file__).parent / "recipes"


def _later(minutes: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------------------------------------------- sessions
def open_session(db: DB, name: str, client: str | None = None, scope="propose", max_calls: int | None = None) -> int:
    from .engine import WORKER
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {SCOPES}")
    return db.insert("sessions", {"name": name, "client": client, "scope": scope, "max_calls": max_calls,
                                  "started_at": now(), "seen_at": now(), "worker": WORKER})


def touch(db: DB, session_id: int, doing: str | None = None, review_id: int | None = None, name=None, client=None) -> dict:
    db.x("UPDATE sessions SET seen_at=?, calls=calls+1, ended_at=NULL, doing=COALESCE(?,doing), "
         "review_id=COALESCE(?,review_id), name=COALESCE(?,name), client=COALESCE(?,client) WHERE id=?",
         (now(), doing, review_id, name, client, session_id))
    s = db.one("SELECT * FROM sessions WHERE id=?", (session_id,))
    if s["max_calls"] and s["calls"] > s["max_calls"]:
        raise ValueError(f"this session's budget of {s['max_calls']} calls is used up; a person can start a new one")
    return s


def close_session(db: DB, session_id: int) -> None:
    db.x("UPDATE sessions SET ended_at=?, doing=NULL WHERE id=?", (now(), session_id))
    db.x("DELETE FROM leases WHERE session_id=?", (session_id,))


def active_sessions(db: DB, review_id: int | None = None, minutes=10) -> list[dict]:
    rows = db.q("SELECT id, name, client, scope, review_id, doing, calls, max_calls, started_at, seen_at FROM sessions "
                "WHERE ended_at IS NULL AND seen_at>? ORDER BY id", (_later(-minutes),))
    return [r for r in rows if review_id is None or r["review_id"] in (None, review_id)]


# ------------------------------------------------------------------------------------------------------ leases
def lease(db: DB, review_id: int, kind: str, items: list[int], session_id: int | None, minutes=LEASE_MINUTES) -> list[int]:
    """Reserve items for one session. Items another live session holds are left out of the answer."""
    if not session_id:
        return items
    with db.conn() as c:
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM leases WHERE until<?", (now(),))
        taken = {r["item_id"] for r in db.q("SELECT item_id FROM leases WHERE review_id=? AND kind=? AND session_id<>?",
                                            (review_id, kind, session_id))}
        got = [i for i in items if i not in taken]
        for i in got:
            c.execute("INSERT INTO leases (review_id, kind, item_id, session_id, until) VALUES (?,?,?,?,?) ON CONFLICT"
                      "(review_id, kind, item_id) DO UPDATE SET until=excluded.until", (review_id, kind, i, session_id,
                                                                                      _later(minutes)))
    return got


def held_by_others(db: DB, review_id: int, kind: str, session_id: int | None) -> set[int]:
    return {r["item_id"] for r in db.q("SELECT item_id FROM leases WHERE review_id=? AND kind=? AND session_id IS NOT ? "
                                       "AND until>?", (review_id, kind, session_id, now()))}


def release(db: DB, review_id: int, kind: str, items: list[int]) -> None:
    for i in items:
        db.x("DELETE FROM leases WHERE review_id=? AND kind=? AND item_id=?", (review_id, kind, i))


# ------------------------------------------------------------------------------------------------------- tasks
def tasks(db: DB, review_id: int) -> list[dict]:
    rows = db.q("SELECT * FROM tasks WHERE review_id=? ORDER BY id", (review_id,))
    done = {r["id"] for r in rows if r["status"] == "done"}
    for r in rows:
        r["needs"] = loads(r.pop("needs_json"), [])
        r["ready"] = r["status"] == "todo" and all(n in done for n in r["needs"])
    return rows


def add_tasks(db: DB, review_id: int, items: list[dict]) -> list[int]:
    """items: [{title, detail?, needs?: [task id | step name]}]"""
    ids, steps = [], {r["step"]: r["id"] for r in db.q("SELECT id, step FROM tasks WHERE review_id=? AND step IS NOT NULL",
                                                       (review_id,))}
    for it in items:
        needs = [steps.get(n, n) for n in it.get("needs") or []]
        bad = [n for n in needs if not isinstance(n, int)]
        if bad:
            raise ValueError(f"'{it.get('title')}' needs unknown step {bad}")
        i = db.insert("tasks", {"review_id": review_id, "step": it.get("step"), "title": it["title"], "detail": it.get("detail"),
                                "needs_json": json.dumps(needs), "created_at": now(), "updated_at": now()})
        if it.get("step"):
            steps[it["step"]] = i
        ids.append(i)
    return ids


def update_task(db: DB, review_id: int, task_id: int, status: str, note: str | None = None) -> dict:
    if status not in ("todo", "doing", "done", "blocked"):
        raise ValueError("status must be todo | doing | done | blocked")
    t = next((x for x in tasks(db, review_id) if x["id"] == task_id), None)
    if not t:
        raise ValueError(f"no task {task_id} in this review")
    who = caller.get()
    if status == "doing":
        if t["status"] == "doing" and t["session_id"] and t["session_id"] != who.session_id and any(
                s["id"] == t["session_id"] for s in active_sessions(db)):
            raise ValueError(f"task {task_id} is being done by {t['who']}; take another one")
        if not t["ready"] and t["status"] == "todo":
            raise ValueError(f"task {task_id} waits for {t['needs']}")
    db.update("tasks", task_id, {"status": status, "note": note if note is not None else t["note"], "updated_at": now(),
                                 "session_id": who.session_id if status == "doing" else t["session_id"],
                                 "who": who.name if status == "doing" else t["who"]})
    return {"task": task_id, "status": status}


# ----------------------------------------------------------------------------------------------------- recipes
def recipes() -> list[dict]:
    out = []
    for p in sorted(RECIPES.glob("*.json")):
        r = json.loads(p.read_text())
        out.append({k: r[k] for k in ("id", "version", "name", "for", "spaces") if k in r} | {"steps": len(r["steps"])})
    return out


def recipe(recipe_id: str) -> dict:
    p = RECIPES / f"{Path(str(recipe_id)).name}.json"
    if not p.exists():
        raise ValueError(f"unknown recipe '{recipe_id}'; known: {', '.join(r['id'] for r in recipes())}")
    return json.loads(p.read_text())


def start_recipe(db: DB, review_id: int, recipe_id: str) -> dict:
    r = recipe(recipe_id)
    db.update("reviews", review_id, {"recipe": f"{r['id']}@{r['version']}"})
    have = {t["step"] for t in tasks(db, review_id)}
    ids = add_tasks(db, review_id, [{"step": s["id"], "title": s["title"], "detail": s.get("how"), "needs": s.get("needs")}
                                    for s in r["steps"] if s["id"] not in have])
    return {"recipe": r["id"], "version": r["version"], "tasks": ids}


def review_recipe(db: DB, review_id: int) -> dict | None:
    r = db.one("SELECT recipe FROM reviews WHERE id=?", (review_id,))
    if not r or not r["recipe"]:
        return None
    try:
        return recipe(r["recipe"].split("@")[0])
    except ValueError:
        return None


# ------------------------------------------------------------------------------------------------------ memory
def remember(db: DB, review_id: int, notes: list[dict | str], actor: str) -> list[int]:
    ids = []
    for n in notes:
        n = {"text": n} if isinstance(n, str) else n
        kind = n.get("kind", "observation")
        if kind not in MEMORY_KINDS:
            raise ValueError(f"kind must be one of {MEMORY_KINDS}")
        if not (n.get("text") or "").strip():
            raise ValueError("a note needs text")
        ids.append(db.insert("memory", {"review_id": review_id, "kind": kind, "text": n["text"].strip()[:4000],
                                        "refs_json": json.dumps(n.get("refs") or []), "actor": actor, "created_at": now()}))
    return ids


def memory(db: DB, review_id: int, find: str | None = None, limit=60) -> list[dict]:
    sql, p = "SELECT * FROM memory WHERE review_id=? AND retired_at IS NULL", [review_id]
    if find:
        sql += " AND text LIKE ?"
        p.append(f"%{find}%")
    rows = db.q(sql + " ORDER BY id DESC LIMIT ?", (*p, limit))
    for r in rows:
        r["refs"] = loads(r.pop("refs_json"), [])
    return rows[::-1]


def forget(db: DB, review_id: int, memory_id: int) -> None:
    if not db.one("SELECT 1 FROM memory WHERE id=? AND review_id=?", (memory_id, review_id)):
        raise ValueError(f"no note {memory_id} in this review")
    db.update("memory", memory_id, {"retired_at": now()})
