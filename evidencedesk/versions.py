"""Research version control: named snapshots, what changed between two of them, branches, and the .evidence project file
that carries a whole investigation to another machine."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import secrets
import zipfile
import zlib
from collections import Counter
from pathlib import Path

from . import claims as C
from .db import DB, loads, now

FORMAT = 1
# table -> columns that point at another table. review_id is handled everywhere.
LINKS = {
    "protocols": {}, "saved_queries": {}, "search_runs": {"saved_query_id": "saved_queries"}, "source_runs": {"run_id": "search_runs"},
    "imports": {"run_id": "search_runs"}, "records": {"first_run_id": "search_runs", "first_source_run_id": "source_runs", "import_id": "imports"},
    "record_hits": {"record_id": "records", "run_id": "search_runs", "source_run_id": "source_runs", "import_id": "imports"},
    "reports": {"merged_into": "reports"}, "record_report": {"record_id": "records", "report_id": "reports"},
    "dedup_candidates": {"report_a": "reports", "report_b": "reports"}, "studies": {}, "report_study": {"report_id": "reports", "study_id": "studies"},
    "study_link_suggestions": {"report_a": "reports", "report_b": "reports"}, "cohort_links": {"study_a": "studies", "study_b": "studies"},
    "files": {"report_id": "reports"}, "fulltext_attempts": {"report_id": "reports", "file_id": "files"},
    "text_extractions": {"report_id": "reports", "file_id": "files"},
    "screening_decisions": {"report_id": "reports", "based_on": "screening_decisions", "superseded_by": "screening_decisions"},
    "agent_priorities": {"report_id": "reports"}, "extraction_rows": {"report_id": "reports", "study_id": "studies"},
    "rob_assessments": {"report_id": "reports", "study_id": "studies", "superseded_by": "rob_assessments"}, "analysis_plans": {}, "benchmark_sets": {},
    "tasks": {}, "memory": {}, "facts": {"report_id": "reports", "superseded_by": "facts"}, "findings": {"report_id": "reports"}, "claims": {},
    "claim_links": {"claim_id": "claims", "report_id": "reports", "finding_id": "findings", "analysis_id": "analysis_runs"},
    "grades": {"claim_id": "claims", "superseded_by": "grades"}, "flags": {}, "gaps": {"claim_id": "claims"}, "adoption": {}, "analysis_runs": {},
    "documents": {}, "document_versions": {"document_id": "documents"}, "comments": {}, "checklist": {"document_id": "documents"}, "manuscripts": {},
    "assertions": {"manuscript_id": "manuscripts", "report_id": "reports"}, "citations": {"from_report": "reports", "to_report": "reports"},
    "watches": {"last_run_id": "search_runs"},
}
PARENT = {"source_runs": ("run_id", "search_runs"), "record_hits": ("run_id", "search_runs"), "record_report": ("report_id", "reports"),
          "report_study": ("study_id", "studies"), "fulltext_attempts": ("report_id", "reports"), "text_extractions": ("report_id", "reports"),
          "document_versions": ("document_id", "documents")}
# columns whose text names other rows ("RPT-12"), so the names must move with the rows
NAMED = {"flags": ("refs_json", "key"), "memory": ("refs_json", "text"), "adoption": ("refs_json",), "documents": ("body",), "document_versions": ("body",),
         "comments": ("ref", "text", "reply"), "analysis_runs": ("spec_json", "result_json"), "tasks": ("detail", "note"), "search_runs": ("query_text",),
         "claims": ("note",), "checklist": ("place",)}
PREFIX = {"RPT": "reports", "FND": "findings", "CLM": "claims", "ANL": "analysis_runs", "STU": "studies", "DOC": "documents", "GAP": "gaps", "FLG": "flags",
          "MAN": "manuscripts", "LNK": "claim_links"}


def pack(db: DB, review_id: int) -> dict:
    out = {"reviews": db.q("SELECT * FROM reviews WHERE id=?", (review_id,))}
    for t in LINKS:
        if t in PARENT:
            col, parent = PARENT[t]
            out[t] = db.q(f"SELECT rowid _rowid, * FROM {t} WHERE {col} IN (SELECT id FROM {parent} WHERE review_id=?)", (review_id,))
        else:
            out[t] = db.q(f"SELECT * FROM {t} WHERE review_id=?", (review_id,))
        for r in out[t]:
            r.pop("_rowid", None)
    return out


def _squeeze(p: dict) -> bytes:
    return zlib.compress(json.dumps(p, ensure_ascii=False, sort_keys=True).encode(), 6)


def _open(b: bytes) -> dict:
    return json.loads(zlib.decompress(b))


# ------------------------------------------------------------------------------------------------- the digest
def _final(p: dict) -> dict[int, dict[str, str]]:
    """Final screening decision per report and stage, by the same rules the live review uses."""
    by: dict[tuple, list] = {}
    for d in p["screening_decisions"]:
        if d["superseded_by"] is None:
            by.setdefault((d["report_id"], d["stage"]), []).append(d)
    proto = max(p["protocols"], key=lambda x: x["version"], default=None)
    req = (loads(proto["picos_json"], {}) if proto else {}).get("reviewers_required", {})
    out: dict[int, dict] = {}
    for (rid, stage), ds in by.items():
        adj = [d for d in ds if d["actor_type"] == "adjudicator"]
        rev = [d for d in ds if d["actor_type"] == "reviewer"]
        if adj:
            f = adj[-1]["decision"]
        elif rev and len({d["decision"] for d in rev}) > 1:
            f = "conflict"
        elif rev and len(rev) >= req.get(stage, 2):
            f = rev[0]["decision"]
        else:
            f = "pending"
        out.setdefault(rid, {})[stage] = f
    return out


def digest(p: dict) -> dict:
    """What a review says, in a form that can be compared."""
    fin = _final(p)
    reps = {r["id"]: r for r in p["reports"] if r["merged_into"] is None}
    grades = {g["claim_id"]: g["certainty"] for g in p["grades"] if g["superseded_by"] is None and g["status"] != "rejected"}
    links = {}
    for x in p["claim_links"]:
        links.setdefault(x["claim_id"], []).append(x)
    runs = {}
    for a in p["analysis_runs"]:
        runs[a["name"]] = a  # the newest run of each name
    return {
        "reports": {i: r["title"] for i, r in reps.items()},
        "included": sorted(i for i in reps if fin.get(i, {}).get("full_text") == "include"),
        "decisions": {i: f for i, f in fin.items() if i in reps},
        "findings": {f["id"]: {k: f[k] for k in ("report_id", "label", "tp", "fp", "fn", "tn", "events", "total", "value", "low", "high", "status")} for f in p["findings"]},
        "claims": {c["id"]: {"text": c["text"], "status": c["status"], "certainty": grades.get(c["id"]), "version": c["version"],
                             "supports": sum(x["how"] in ("supports", "partly") for x in links.get(c["id"], [])),
                             "against": sum(x["how"] == "against" for x in links.get(c["id"], []))} for c in p["claims"]},
        "analyses": {n: {"id": a["id"], "result": loads(a["result_json"], {})} for n, a in runs.items()},
        "flags": sorted(f["id"] for f in p["flags"] if f["status"] == "open"),
        "documents": {d["id"]: {"title": d["title"], "body": d["body"], "status": d["status"], "version": d["version"]} for d in p["documents"]},
        "protocol": max((x["version"] for x in p["protocols"]), default=0),
    }


def _counts(d: dict) -> dict:
    return {"reports": len(d["reports"]), "included": len(d["included"]), "findings": sum(f["status"] != "rejected" for f in d["findings"].values()),
            "claims": sum(c["status"] not in ("rejected", "retired") for c in d["claims"].values()),
            "approved": sum(c["status"] == "approved" for c in d["claims"].values()), "analyses": len(d["analyses"]), "documents": len(d["documents"])}


def snapshot(db: DB, review_id: int, name: str, actor: str, note: str | None = None) -> dict:
    if not (name or "").strip():
        raise ValueError("a snapshot needs a name")
    p = pack(db, review_id)
    raw = _squeeze(p)
    ev = db.one("SELECT MAX(id) m FROM events WHERE review_id=?", (review_id,))["m"]
    c = _counts(digest(p))
    sid = db.insert("snapshots", {"review_id": review_id, "name": name.strip()[:120], "note": note, "event_id": ev, "sha256": hashlib.sha256(raw).hexdigest(),
                                  "counts_json": json.dumps(c), "pack": raw, "actor": actor, "created_at": now()})
    return {"snapshot": sid, "name": name.strip(), "counts": c}


def snapshots(db: DB, review_id: int) -> list[dict]:
    rows = db.q("SELECT id, name, note, event_id, sha256, counts_json, actor, created_at, length(pack) bytes FROM snapshots WHERE review_id=? ORDER BY id", (review_id,))
    for r in rows:
        r["counts"] = loads(r.pop("counts_json"), {})
    return rows


def _pack_at(db: DB, review_id: int, which) -> dict:
    if which in (None, "now"):
        return pack(db, review_id)
    s = db.one("SELECT pack, sha256 FROM snapshots WHERE review_id=? AND (id=? OR name=?) ORDER BY id DESC LIMIT 1", (review_id, which if str(which).isdigit() else -1, str(which)))
    if not s:
        raise ValueError(f"no snapshot '{which}' in this review")
    if hashlib.sha256(s["pack"]).hexdigest() != s["sha256"]:
        raise ValueError("this snapshot no longer matches its checksum")
    return _open(s["pack"])


# --------------------------------------------------------------------------------------------------- comparing
def compare(db: DB, review_id: int, before, after="now") -> dict:
    return diff(digest(_pack_at(db, review_id, before)), digest(_pack_at(db, review_id, after)))


def diff(a: dict, b: dict) -> dict:
    from .pooling import headline
    ref = lambda p, i: f"{p}-{i}"
    out: dict = {"reports_new": [{"ref": ref("RPT", i), "title": t} for i, t in b["reports"].items() if i not in a["reports"]],
                 "reports_gone": [{"ref": ref("RPT", i), "title": t} for i, t in a["reports"].items() if i not in b["reports"]],
                 "included_new": [{"ref": ref("RPT", i), "title": b["reports"].get(i)} for i in b["included"] if i not in a["included"]],
                 "included_gone": [{"ref": ref("RPT", i), "title": a["reports"].get(i)} for i in a["included"] if i not in b["included"]],
                 "decisions_changed": [{"ref": ref("RPT", i), "stage": s, "from": a["decisions"].get(i, {}).get(s, "pending"), "to": v}
                                       for i, d in b["decisions"].items() for s, v in d.items() if i in a["reports"] and a["decisions"].get(i, {}).get(s, "pending") != v]}
    changed: set[str] = set()
    fd = []
    for i in sorted(set(a["findings"]) | set(b["findings"])):
        x, y = a["findings"].get(i), b["findings"].get(i)
        if x != y:
            fd.append({"ref": ref("FND", i), "label": (y or x)["label"], "what": "new" if not x else "gone" if not y else "changed",
                       "from": x and {k: v for k, v in x.items() if not y or y[k] != v}, "to": y and {k: v for k, v in y.items() if not x or x[k] != v}})
            if x and {k: v for k, v in x.items() if k != "status"} != {k: v for k, v in (y or {}).items() if k != "status"}:
                changed.add(ref("FND", i))
    out["findings"] = fd
    rank = {None: -1, **{c: n for n, c in enumerate(C.CERTAINTY)}}
    cl = []
    for i in sorted(set(a["claims"]) | set(b["claims"])):
        x, y = a["claims"].get(i), b["claims"].get(i)
        if x == y:
            continue
        what = []
        if not x:
            what.append("new")
        elif not y or y["status"] in ("rejected", "retired") and x["status"] != y["status"]:
            what.append("withdrawn")
        else:
            if x["text"] != y["text"]:
                what.append("reworded")
            if rank[y["certainty"]] != rank[x["certainty"]]:
                what.append("graded" if x["certainty"] is None else "stronger" if rank[y["certainty"]] > rank[x["certainty"]] else "weaker")
            if y["supports"] != x["supports"] or y["against"] != x["against"]:
                what.append("evidence changed")
            if x["status"] != y["status"]:
                what.append(y["status"])
        if not what:
            continue
        cl.append({"ref": ref("CLM", i), "what": what, "from": x, "to": y})
        if set(what) & {"withdrawn", "reworded", "stronger", "weaker", "evidence changed"}:
            changed.add(ref("CLM", i))
    out["claims"] = cl
    an = []
    for n in dict.fromkeys([*a["analyses"], *b["analyses"]]):
        x, y = a["analyses"].get(n), b["analyses"].get(n)
        if not x or not y or x["id"] != y["id"]:
            hx, hy = (headline(z["result"]) if z and z["result"].get("kind") != "script" else None for z in (x, y))
            turned = bool(x and y and x["result"].get("verdict") != y["result"].get("verdict"))
            an.append({"name": n, "ref": ref("ANL", (y or x)["id"]), "from": hx, "to": hy, "turned": turned})
            if x and y and hx != hy:
                changed.add(ref("ANL", x["id"]))
    out["analyses"] = an
    paras = []
    changed |= {x["ref"] for x in out["reports_gone"] + out["included_gone"]}
    for i, d in b["documents"].items():
        for n, para in enumerate(paragraphs(d["body"])):
            hit = sorted(set(re.findall(r"\b(?:RPT|FND|CLM|ANL)-\d+\b", para)) & changed)
            if hit:
                paras.append({"ref": ref("DOC", i), "title": d["title"], "paragraph": n + 1, "because": hit, "text": para[:240]})
    out["paragraphs"] = paras
    out["documents"] = [{"ref": ref("DOC", i), "title": d["title"], "what": "new" if i not in a["documents"] else "changed"}
                        for i, d in b["documents"].items() if a["documents"].get(i, {}).get("body") != d["body"]]
    out["protocol"] = [a["protocol"], b["protocol"]] if a["protocol"] != b["protocol"] else None
    out["flags_open"] = [len(a["flags"]), len(b["flags"])]
    n = lambda k, one, many: f"{k} {one if k == 1 else many}"
    w = Counter(x for c in cl for x in c["what"])
    out["summary"] = [s for k, s in (
        (len(out["reports_new"]), n(len(out["reports_new"]), "new publication found", "new publications found")),
        (len(out["included_new"]), n(len(out["included_new"]), "more study included", "more studies included")),
        (len(out["included_gone"]), n(len(out["included_gone"]), "study no longer included", "studies no longer included")),
        (w["new"], n(w["new"], "new claim", "new claims")), (w["stronger"], n(w["stronger"], "claim stronger", "claims stronger")),
        (w["weaker"], n(w["weaker"], "claim weaker", "claims weaker")), (w["reworded"], n(w["reworded"], "claim reworded", "claims reworded")),
        (sum(x["turned"] for x in an), n(sum(x["turned"] for x in an), "conclusion changed", "conclusions changed")),
        (len(paras), n(len(paras), "paragraph to look at again", "paragraphs to look at again")),
        (out["protocol"], f"protocol v{a['protocol']} to v{b['protocol']}")) if k] or ["nothing changed"]
    return out


def paragraphs(body: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", body or "") if p.strip()]


# ------------------------------------------------------------------------------------------ writing a pack back
def unpack(db: DB, p: dict, title: str | None = None, files: dict[int, dict] | None = None) -> int:
    """Write a packed review as a new review. Every id is new; every reference moves with its row."""
    cols = {t: {r["name"] for r in db.q(f"PRAGMA table_info({t})")} for t in ["reviews", *LINKS]}
    ids: dict[str, dict[int, int]] = {t: {} for t in LINKS}
    later: list[tuple[str, int, str, str, int]] = []
    head = dict(p["reviews"][0])
    head.pop("id", None)
    with db.conn() as c:
        c.execute("PRAGMA defer_foreign_keys=ON")
        rid = db.insert("reviews", {**{k: v for k, v in head.items() if k in cols["reviews"]}, "title": title or head["title"]})
        new_rows: list[tuple[str, int, dict]] = []
        for t, links in LINKS.items():
            for r in p.get(t, []):
                r = {k: v for k, v in r.items() if k in cols[t]}
                old = r.pop("id", None)
                if "review_id" in r:
                    r["review_id"] = rid
                wait = []
                skip = False
                for col, to in links.items():
                    v = r.get(col)
                    if v is None:
                        continue
                    if v in ids[to]:
                        r[col] = ids[to][v]
                    elif to == t or list(LINKS).index(to) > list(LINKS).index(t):
                        wait.append((col, to, v))
                        r[col] = None
                    elif col in ("record_id", "report_id", "study_id", "claim_id", "run_id") and t in PARENT:
                        skip = True
                    else:
                        r[col] = None
                if skip:
                    continue
                if t in ("files", "text_extractions") and files is not None:
                    place = files.get(old if t == "files" else p_file(p, r, old, ids))
                    if t == "files":
                        if not place:
                            continue
                        r["path"] = place["path"]
                    else:
                        if r.get("file_id") is None or not place:
                            continue
                        r["segments_path"], r["text_path"] = place.get("segments"), place.get("text")
                new = db.insert(t, r)
                if old is not None:
                    ids[t][old] = new
                later += [(t, new, col, to, v) for col, to, v in wait]
                if t in NAMED or t in ("tasks", "analysis_runs"):
                    new_rows.append((t, new, r))
        for t, new, col, to, v in later:
            if v in ids[to]:
                db.update(t, new, {col: ids[to][v]})
        move = lambda m: f"{m.group(1)}-{ids[PREFIX[m.group(1)]].get(int(m.group(2)), 0) or 'gone'}"
        for t, new, r in new_rows:
            upd = {}
            for col in NAMED.get(t, ()):
                if r.get(col):
                    s = re.sub(r"\b(RPT|FND|CLM|ANL|STU|DOC|GAP|FLG|MAN|LNK)-(\d+)\b", move, r[col])
                    if s != r[col]:
                        upd[col] = s
            if t == "tasks" and r.get("needs_json"):
                upd["needs_json"] = json.dumps([ids["tasks"][n] for n in loads(r["needs_json"], []) if n in ids["tasks"]])
            if t == "analysis_runs":
                rows, res = loads(r["input_json"], []), loads(upd.get("result_json") or r["result_json"], {})
                for x in (rows if isinstance(rows, list) else []) + (res.get("studies") or []):
                    x["report"] = ids["reports"].get(x.get("report"), x.get("report"))
                    if x.get("finding"):
                        x["finding"] = ids["findings"].get(x["finding"], x["finding"])
                upd["input_json"], upd["result_json"] = json.dumps(rows), json.dumps(res)
                if isinstance(rows, list):
                    from .pooling import _hash
                    upd["input_hash"] = _hash(rows)
            if upd:
                db.update(t, new, upd)
    return rid


def p_file(p, r, old, ids):
    """The old file id behind a text extraction whose file_id has already been rewritten."""
    back = {v: k for k, v in ids["files"].items()}
    return back.get(r.get("file_id"))


def branch(db: DB, review_id: int, title: str, why: str | None, snapshot_id=None) -> dict:
    """A full copy to try something on. The review it came from is untouched. With a snapshot, the copy starts there,
    which is also how an earlier state is brought back."""
    p = _pack_at(db, review_id, snapshot_id)
    new = unpack(db, p, title)
    if snapshot_id not in (None, "now"):
        s = db.one("SELECT id FROM snapshots WHERE review_id=? AND (id=? OR name=?) ORDER BY id DESC LIMIT 1", (review_id, snapshot_id if str(snapshot_id).isdigit() else -1, str(snapshot_id)))
        snapshot_id = s["id"]
    else:
        snapshot_id = None
    db.insert("branches", {"review_id": new, "parent_id": review_id, "snapshot_id": snapshot_id, "why": why, "created_at": now()})
    return {"review_id": new, "parent": review_id, "title": title}


def family(db: DB, review_id: int) -> list[dict]:
    """The branches around a review: where it came from and what was made from it."""
    return db.q("SELECT b.*, r.title FROM branches b JOIN reviews r ON r.id=b.review_id WHERE b.review_id=? OR b.parent_id=?", (review_id, review_id))


def compare_branch(db: DB, branch_id: int) -> dict:
    """A branch against the review it came from, matched by what rows say because their ids differ."""
    b = db.one("SELECT * FROM branches WHERE review_id=?", (branch_id,))
    if not b:
        raise ValueError("this review is not a branch")
    old, new = digest(pack(db, b["parent_id"])), digest(pack(db, branch_id))
    out = {"parent": b["parent_id"], "branch": branch_id, "why": b["why"]}
    inc = lambda d: {d["reports"][i] for i in d["included"]}
    out["included_only_in_parent"], out["included_only_in_branch"] = sorted(inc(old) - inc(new)), sorted(inc(new) - inc(old))
    from .pooling import headline
    out["analyses"] = [{"name": n, "parent": headline(old["analyses"][n]["result"]) if n in old["analyses"] and old["analyses"][n]["result"].get("kind") != "script" else None,
                        "branch": headline(new["analyses"][n]["result"]) if n in new["analyses"] and new["analyses"][n]["result"].get("kind") != "script" else None}
                       for n in dict.fromkeys([*old["analyses"], *new["analyses"]])]
    tx = lambda d: {c["text"]: c["certainty"] for c in d["claims"].values() if c["status"] not in ("rejected", "retired")}
    x, y = tx(old), tx(new)
    out["claims"] = [{"text": t, "parent": x.get(t, "not there"), "branch": y.get(t, "not there")} for t in dict.fromkeys([*x, *y]) if x.get(t, 0) != y.get(t, 0)]
    n = lambda k, one, many: [f"{len(k)} {one if len(k) == 1 else many}"] if k else []
    out["summary"] = n(out["included_only_in_parent"], "paper left out here", "papers left out here") + n(out["included_only_in_branch"], "paper only included here", "papers only included here") + \
        n([a for a in out["analyses"] if a["parent"] != a["branch"]], "analysis gives another answer", "analyses give another answer") + n(out["claims"], "claim differs", "claims differ") or ["No conclusion differs so far"]
    return out


# ------------------------------------------------------------------------------------------- the .evidence file
OPEN_LICENCE = re.compile(r"\bcc[- ]?(by|0)|creative ?commons|public domain", re.I)
PEOPLE = {"actor", "verified_by", "decided_by", "created_by", "author", "replied_by", "who"}


def _hide_people(p: dict) -> dict:
    names: dict[str, str] = {}

    def alias(v):
        if not v or str(v).startswith(("agent", "system", "EvidenceDesk")):
            return v
        return names.setdefault(v, f"Person {len(names) + 1}")
    for rows in p.values():
        for r in rows:
            for k in PEOPLE & set(r):
                r[k] = alias(r[k])
    return p


def export_project(db: DB, review_id: int, out: Path, password: str | None = None, texts="open", anonymous=False) -> dict:
    """Write one .evidence file: a zip with every table of the review, its ledger, its documents and, by default, only the
    full texts whose licence allows passing them on (texts: none | open | all). With a password the whole file is encrypted."""
    if texts not in ("none", "open", "all"):
        raise ValueError("texts must be none | open | all")
    p = pack(db, review_id)
    head = p["reviews"][0]
    events = db.q("SELECT id, seq, at, op, summary, actor, actor_kind, channel, status, undo_of, undone_by, hash FROM events WHERE review_id=? ORDER BY id", (review_id,))
    if anonymous:
        p = _hide_people({**p, "events": events})
        events = p.pop("events")
        for e in events:
            e.pop("hash", None)
    buf, sums, kept, left = io.BytesIO(), {}, 0, 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        def put(name, data):
            data = data if isinstance(data, bytes) else data.encode()
            z.writestr(name, data)
            sums[name] = hashlib.sha256(data).hexdigest()
        places = {}
        ex = {}
        for t in p["text_extractions"]:
            ex.setdefault(t["file_id"], t)
        for f in p["files"]:
            ok = texts == "all" or (texts == "open" and OPEN_LICENCE.search(f["license"] or ""))
            src = Path(f["path"])
            f["path"] = src.name
            if not ok or not src.exists():
                left += 1
                continue
            kept += 1
            places[f["id"]] = {"path": f"texts/{f['id']}/{src.name}"}
            put(places[f["id"]]["path"], src.read_bytes())
            t = ex.get(f["id"])
            for k, col in (("segments", "segments_path"), ("text", "text_path")):
                if t and t[col] and Path(t[col]).exists():
                    places[f["id"]][k] = f"texts/{f['id']}/{k}{Path(t[col]).suffix}"
                    put(places[f["id"]][k], Path(t[col]).read_bytes())
        for t in p["text_extractions"]:
            t["segments_path"] = t["text_path"] = None
        put("data.json", json.dumps(p, ensure_ascii=False, indent=0))
        put("ledger.json", json.dumps(events, ensure_ascii=False, indent=0))
        for d in p["documents"]:
            put(f"documents/{d['id']}-{re.sub(r'[^A-Za-z0-9]+', '-', d['title'])[:60]}.md", d["body"])
        put("README.txt", f"{head['title']}\n\nAn EvidenceDesk project. Open it with: evidencedesk open <this file>\nIt is a zip file: data.json holds every table, ledger.json what happened "
                          f"and when, texts/ the papers that may be passed on.\n{left} file(s) were left out because their licence does not allow it or was not known.\n")
        z.writestr("manifest.json", json.dumps({"format": FORMAT, "title": head["title"], "written": now(), "anonymous": anonymous, "places": places, "sha256": sums}, indent=1))
    data = buf.getvalue()
    if password:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
        data = b"EVIDENCE1" + salt + nonce + AESGCM(_key(password, salt)).encrypt(nonce, data, b"EVIDENCE1")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part")
    tmp.write_bytes(data)
    os.replace(tmp, out)
    return {"file": str(out), "bytes": len(data), "texts": kept, "texts_left_out": left, "encrypted": bool(password), "anonymous": anonymous}


def _key(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 15, r=8, p=1, maxmem=2 ** 26, dklen=32)


def import_project(db: DB, data: bytes, password: str | None = None, title: str | None = None) -> dict:
    """Open a .evidence file as a new review. Checksums are verified first. Nothing in the file is executed."""
    if data[:9] == b"EVIDENCE1":
        if not password:
            raise ValueError("this file is encrypted; give its password")
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        try:
            data = AESGCM(_key(password, data[9:25])).decrypt(data[25:37], data[37:], b"EVIDENCE1")
        except InvalidTag:
            raise ValueError("wrong password, or the file was changed") from None
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        man = json.loads(z.read("manifest.json"))
    except (zipfile.BadZipFile, KeyError, ValueError):
        raise ValueError("this is not an .evidence file") from None
    if man.get("format", 0) > FORMAT:
        raise ValueError("this file was written by a newer EvidenceDesk")
    if sum(i.file_size for i in z.infolist()) > 4 * 2 ** 30:
        raise ValueError("this file is too large to open")
    for name, sha in man["sha256"].items():
        if hashlib.sha256(z.read(name)).hexdigest() != sha:
            raise ValueError(f"{name} does not match its checksum")
    p = json.loads(z.read("data.json"))
    from .db import data_dir
    root = data_dir() / "projects" / f"{re.sub(r'[^A-Za-z0-9]+', '-', man['title'])[:40]}-{secrets.token_hex(4)}"
    places = {}
    for fid, pl in man.get("places", {}).items():
        there = {}
        for k, name in pl.items():
            if name not in man["sha256"]:
                raise ValueError("the file list and the checksums do not match")
            dst = root / str(int(fid)) / Path(name).name
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(z.read(name))
            there[k] = str(dst)
        places[int(fid)] = there
    rid = unpack(db, p, title, files=places)
    return {"review_id": rid, "title": title or man["title"], "texts": len(places), "events_in_file": len(json.loads(z.read("ledger.json")))}


def b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode()
