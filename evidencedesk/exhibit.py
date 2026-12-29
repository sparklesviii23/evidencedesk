"""A recording of one investigation that opens in any browser: the same pages, the same painted places, nothing to install
and nothing that can be changed. Texts and abstracts of papers stay out; the short passages that claims rest on stay in."""
from __future__ import annotations

import itertools
import json
import re
from pathlib import Path

from . import research as R

STATIC = Path(__file__).parent / "static"
DROP = {"abstract", "path", "file", "files", "pdf_path", "ft_path", "args", "args_json", "raw", "text_path", "sha256", "content", "local_path", "authors_json"}
WHAT_IF = [("without_bias", ["high"]), ("without_maker", True), ("reported_only", True), ("confirmed", True)]
FIGURES = ["bias", "gaps", "timeline", "adoption", "prisma"]


def _clean(x):
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items() if k not in DROP}
    return [_clean(v) for v in x] if isinstance(x, (list, tuple)) else x


def _key(name, args):
    return name + json.dumps(args, separators=(",", ":"), ensure_ascii=False)


def record(review_id, names=False) -> dict:
    """Every answer the page may ask for, keyed the way the page asks."""
    from . import service
    d, rid = R._db(), R._review(review_id)
    data: dict = {}

    def put(name, res, **args):
        data[_key(name, args)] = _clean(res)

    def maybe(name, fn, **args):
        try:
            put(name, fn(), **args)
        except (ValueError, KeyError, TypeError, ZeroDivisionError):
            pass  # a view without data shows its own empty page
    home = R.overview()
    put("overview", {**home, "reviews": [r for r in home["reviews"] if r["review_id"] == rid], "agents": []})
    for n in ("scene", "sky", "graph", "get_protocol", "list_tasks", "recall", "list_snapshots", "branches", "list_runs", "list_watches", "saturation", "landmarks", "frontiers", "list_claims",
              "gap_map", "adoption_matrix", "independence", "list_analyses", "evaluate_agents", "list_documents", "list_manuscripts", "list_findings"):
        maybe(n, lambda n=n: getattr(service, n)(rid))
    data["scene{}"]["agents"] = []
    data["branches{}"] = data["list_watches{}"] = data["dedup_candidates{}"] = []
    for st in ("open", "accepted", "dismissed", "all"):
        put("list_flags", R.list_flags(rid, st), status=st)
    data["list_flags{}"] = data['list_flags{"status":"open"}']
    put("list_recipes", R.list_recipes())
    for r in data["list_runs{}"][:6]:
        maybe("run_dashboard", lambda: service.run_dashboard(r["run_id"]), run_id=r["run_id"])
    lib = R.library(rid, limit=5000)
    data["library"] = _clean(lib)
    keep = {p["id"] for p in data["graph{}"]["papers"]} | {r["id"] for r in lib["rows"][:400]}
    for i in sorted(keep):
        maybe("paper", lambda: R.paper(i), report_id=i)
    for c in data["graph{}"]["claims"]:
        maybe("get_claim", lambda: R.get_claim(rid, c["id"]), claim_id=c["id"])
        maybe("lineage", lambda: R.lineage(rid, f"CLM-{c['id']}"), ref=f"CLM-{c['id']}")
        put("list_comments", R.list_comments(rid, f"CLM-{c['id']}"), ref=f"CLM-{c['id']}")
    figs = {}

    def draw(key, kind, a=None):
        for th in ("paper", "night"):
            try:
                figs[f"{key}|{th}"] = service.figure(rid, kind, a, th)
            except (ValueError, KeyError, ZeroDivisionError):
                return
    for k in FIGURES:
        draw(k, k)
    for a in data["list_analyses{}"]:
        ref = f"ANL-{a['id']}"
        put("get_analysis", R.get_analysis(rid, a["id"]), analysis_id=a["id"])
        put("what_if", R.what_if(rid, a["id"]), analysis_id=a["id"])
        maybe("lineage", lambda: R.lineage(rid, ref), ref=ref)
        tries = [dict(c) for n in range(1, 5) for c in itertools.combinations(WHAT_IF, n)]
        whole = data[_key("what_if", {"analysis_id": a["id"]})]
        for s in whole["each_study"]:  # leaving out one study was worked out already
            put("what_if", {**whole, "scenarios": [s], "each_study": []}, analysis_id=a["id"], filters={"drop": [s["report"]]})
        for f in tries:
            f = dict(sorted(f.items()))
            maybe("what_if", lambda: R.what_if(rid, a["id"], f), analysis_id=a["id"], filters=f)
        for k in ("forest", "sroc", "funnel", "baujat", "whatif"):
            draw(f"{k}-{ref}", k, ref)
    for x in data["list_documents{}"]:
        put("get_document", R.get_document(rid, x["id"], rendered=True), document_id=x["id"], rendered=True)
        maybe("lineage", lambda: R.lineage(rid, f"DOC-{x['id']}"), ref=f"DOC-{x['id']}")
    for m in data["list_manuscripts{}"]:
        maybe("manuscript_report", lambda: R.manuscript_report(rid, m["id"]), manuscript_id=m["id"])
    evs, at = [], 0
    while True:
        part = R.events(rid, at, 2000)
        evs += part
        if len(part) < 2000:
            break
        at = part[-1]["id"]
    data["events"] = _clean(evs)
    size = 0
    for e in reversed(evs):  # the newest first; long histories keep only their summaries further back
        x = json.dumps(_clean(R.event_detail(e["id"])), ensure_ascii=False, default=str)
        if len(x) < 40_000 and size < 6_000_000:
            size += len(x)
            data[_key("event_detail", {"event_id": e["id"]})] = json.loads(x)
    out = json.dumps({"data": data, "figures": figs, "rid": rid}, ensure_ascii=False, default=str, separators=(",", ":"))
    if not names:
        people = {r["actor"] for r in d.q("SELECT DISTINCT actor FROM events WHERE review_id=? AND actor_kind<>'agent'", (rid,))} | {r["r"] for r in d.q("SELECT DISTINCT actor r FROM screening_decisions WHERE review_id=? AND actor_type<>'agent'", (rid,))}
        for i, n in enumerate(sorted((p for p in people if p and len(p) > 2 and p not in ("user", "agent", "system")), key=len, reverse=True)):
            j = json.dumps(n, ensure_ascii=False)[1:-1]
            out = re.sub(r"(?<!\w)" + re.escape(j) + r"(?!\w)", f"Reviewer {i + 1}", out)
    return {"json": out}


def files(review_id, names=False) -> dict[str, bytes]:
    """The whole recording as {path: bytes}, ready to be written to a folder or a ZIP file."""
    rec = record(review_id, names)["json"].replace("</", "<\\/")
    page = (STATIC / "index.html").read_text().replace("__TOKEN__", "").replace('"/static/', '"').replace(
        '<script src="js/core.js"></script>', '<script src="recording.js"></script>\n<script src="js/exhibit.js"></script>\n<script src="js/core.js"></script>')
    out = {"index.html": page.encode(), "recording.js": ("window.EXHIBIT=" + rec + ";").encode()}
    for sub in ("js", "css", "fonts", "art"):
        for f in sorted((STATIC / sub).iterdir()):
            if f.is_file() and not f.name.startswith("."):
                out[f"{sub}/{f.name}"] = f.read_bytes()
    return out


def write(review_id, out_dir, names=False) -> dict:
    out, fs = Path(out_dir), files(review_id, names)
    if out.exists() and any(out.iterdir()) and not (out / "recording.js").exists():
        raise ValueError(f"{out} holds other files; choose an empty folder")
    for p, b in fs.items():
        (out / p).parent.mkdir(parents=True, exist_ok=True)
        (out / p).write_bytes(b)
    return {"folder": str(out), "files": len(fs), "bytes": sum(map(len, fs.values()))}
