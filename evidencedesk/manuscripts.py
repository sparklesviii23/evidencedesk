"""Manuscript audit: take a finished paper apart into sentences, tie each one to the papers it cites, and let an agent or a
person say whether those papers bear it out. The program does the splitting, the matching and the quote checks."""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile

from . import claims as C
from . import findings as F
from .db import DB, loads, now
from .documents import statistics_check

VERDICTS = ("supported", "partly", "not supported", "contradicted", "cannot tell", "not a claim")
ABBR = r"(?:et al|e\.g|i\.e|vs|cf|Fig|Figs|Tab|No|Dr|Prof|approx|ca|resp|Ref|Refs|spp|sp|[A-Z])"


# ---------------------------------------------------------------------------------------------- reading the file
def read_file(name: str, data: bytes) -> list[str]:
    """Paragraphs of a .docx, .pdf, .tex, .md or .txt file. Superscript numbers in Word become [n]."""
    ext = name.lower().rsplit(".", 1)[-1]
    if ext == "docx":
        from lxml import etree
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            root = etree.fromstring(z.read("word/document.xml"), etree.XMLParser(resolve_entities=False, no_network=True))
        w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        out = []
        for p in root.iter(w + "p"):
            s = ""
            for r in p.iter(w + "r"):
                t = "".join((x.text or "") if x.tag == w + "t" else " " for x in r if x.tag in (w + "t", w + "tab", w + "br"))
                va = r.find(f"{w}rPr/{w}vertAlign")
                s += f"[{t.strip()}]" if va is not None and va.get(w + "val") == "superscript" and re.fullmatch(r"\s*\d+(\s*[,–-]\s*\d+)*\s*", t) else t
            if s.strip():
                out.append(re.sub(r"\]\[", ",", s.strip()))
        return out
    if ext == "pdf":
        import pymupdf
        with pymupdf.open(stream=data, filetype="pdf") as d:
            text = "\n\n".join(b[4] for page in d for b in page.get_text("blocks") if b[6] == 0)
        text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    else:
        text = data.decode("utf-8", "replace")
        if ext == "tex":
            text = text.split("\\begin{document}")[-1]
            text = re.sub(r"(?<!\\)%.*", "", text)
            text = re.sub(r"\\(?:sub)*section\*?\{([^}]*)\}", r"\n\n# \1\n\n", text)
            text = re.sub(r"~?\\cite[a-z]*\*?(?:\[[^\]]*\])*\{([^}]*)\}", r" [\1]", text)
            text = re.sub(r"\\(?:textbf|emph|textit)\{([^}]*)\}", r"\1", text)
    return [re.sub(r"\s*\n\s*", " ", p).strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def sentences(p: str) -> list[str]:
    p = re.sub(rf"\b({ABBR})\.(?=\s)", "\\1\x00", p)
    return [s.replace("\x00", ".").strip() for s in re.split(r"(?<=[.!?])(?:(?=\s*\[\d)|\s+)(?=[A-Z0-9“\"(])", p) if s.strip()]


HEADS = re.compile(r"^(?:#+\s*)?(?:\d+(?:\.\d+)*\.?\s+)?(abstract|summary|background|introduction|methods?|materials and methods|patients and methods|results|findings|discussion|conclusions?|limitations|references|bibliography|"
                   r"acknowledg\w+|funding|declarations?|competing interests?|data availability|supplementary\b.*)\s*:?$", re.I)
NUM = re.compile(r"\[(\d+(?:\s*[,;–-]\s*\d+)*)\]")
ROUND = re.compile(r"\((\d{1,3}(?:\s*[,;–-]\s*\d{1,3})*)\)")
NAMEYEAR = re.compile(r"([A-Z][\w'’-]+)(?:\s+(?:et al\.?|and|&)\s*(?:[A-Z][\w'’-]+)?)?,?\s*\(?((?:19|20)\d\d)[a-z]?\)?")
FACTY = re.compile(r"\d|\b(is|are|was|were|shows?|showed|found|reported|demonstrated|associated|higher|lower|increase[sd]?|reduce[sd]?|improve[sd]?|effective|sensitiv|specific|cause[sd]?)\b", re.I)


def _expand(s: str) -> list[str]:
    out = []
    for part in re.split(r"[,;]", s):
        a, _, b = re.sub(r"\s", "", part).replace("–", "-").partition("-")
        out += [str(i) for i in range(int(a), min(int(b), int(a) + 200) + 1)] if b else [a]
    return out


def split(paras: list[str]) -> tuple[list[dict], list[dict]]:
    """(sentences, references). A sentence: {section, text, cites: [reference key]}."""
    sect, body, refs, in_refs = "Start", [], [], False
    for p in paras:
        h = HEADS.match(p) or (re.match(r"^#+\s*(.+)$", p))
        if h and len(p) < 90:
            sect = h.group(1).strip().capitalize()
            in_refs = bool(re.match(r"references|bibliography", sect, re.I))
            continue
        if in_refs:
            for item in re.split(r"(?:^|\s)(?=\[?\d{1,3}[\].]\s+[A-Z])", p):
                item = item.strip()
                m = re.match(r"^\[?(\d{1,3})[\].]\s+(.+)$", item, re.S)
                t = m.group(2) if m else item
                if len(t) < 20:
                    continue
                doi = re.search(r"10\.\d{4,9}/[^\s\"<>]+", t)
                pm = re.search(r"PMID:?\s*(\d{5,9})", t, re.I)
                y = re.search(r"\b((?:19|20)\d\d)\b", t)
                refs.append({"key": m.group(1) if m else str(len(refs) + 1), "text": t, "doi": doi and doi.group(0).rstrip(".,;)").lower(), "pmid": pm and pm.group(1), "year": y and int(y.group(1))})
            continue
        for s in sentences(p):
            cites = [k for m in NUM.finditer(s) for k in _expand(m.group(1))]
            names = [f"{a} {y}" for a, y in NAMEYEAR.findall(s)] if not cites else []
            body.append({"section": sect, "text": s, "cites": cites, "names": names})
    keys = {r["key"] for r in refs}
    if not any(s["cites"] for s in body):  # some journals number their references in round brackets
        for s in body:
            s["cites"] = [k for m in ROUND.finditer(s["text"]) for k in _expand(m.group(1)) if k in keys]
    for s in body:  # author-year papers: find the reference by its first words and year
        for n in s.pop("names"):
            a, y = n.rsplit(" ", 1)
            s["cites"] += [r["key"] for r in refs if r["text"].lower().startswith(a.lower()) and str(r["year"]) == y][:2]
        s["cites"] = list(dict.fromkeys(s["cites"]))
    return body, refs


def _match(db: DB, review_id: int, ref: dict) -> int | None:
    for col in ("doi", "pmid"):
        if ref.get(col):
            r = db.one(f"SELECT COALESCE(merged_into, id) id FROM reports WHERE review_id=? AND {col}=?", (review_id, ref[col]))
            if r:
                return r["id"]
    from rapidfuzz import fuzz
    best = None
    for r in db.q("SELECT id, title, year FROM reports WHERE review_id=? AND merged_into IS NULL", (review_id,)):
        if r["title"] and len(r["title"]) > 25 and (not ref["year"] or not r["year"] or abs(ref["year"] - r["year"]) <= 1):
            s = fuzz.partial_ratio(F.plain(r["title"]).rstrip("."), F.plain(ref["text"]))
            if s >= 92 and (best is None or s > best[0]):
                best = (s, r["id"])
    return best and best[1]


def add(db: DB, review_id: int, file_name: str, data: bytes, title: str | None = None) -> dict:
    paras = read_file(file_name, data)
    body, refs = split(paras)
    if not body:
        raise ValueError("no text could be read from this file")
    for r in refs:
        r["report"] = _match(db, review_id, r)
    sha = hashlib.sha256(data).hexdigest()
    old = db.one("SELECT id FROM manuscripts WHERE review_id=? AND sha256=?", (review_id, sha))
    if old:
        return {"manuscript": f"MAN-{old['id']}", "note": "this exact file is already here"}
    mid = db.insert("manuscripts", {"review_id": review_id, "title": title or paras[0].lstrip("# ")[:200], "file_name": file_name, "sha256": sha, "refs_json": json.dumps(refs), "created_at": now()})
    by = {r["key"]: r for r in refs}
    n = 0
    for i, s in enumerate(body, 1):
        rep = next((by[k]["report"] for k in s["cites"] if k in by and by[k]["report"]), None)
        fact = bool(s["cites"]) or bool(FACTY.search(s["text"])) and len(s["text"]) > (14 if re.search(r"\d", s["text"]) else 40)
        n += fact
        db.insert("assertions", {"review_id": review_id, "manuscript_id": mid, "n": i, "section": s["section"], "text": s["text"], "cites_json": json.dumps(s["cites"]), "factual": int(fact),
                                 "report_id": rep, "status": "open"})
    found = sum(bool(r["report"]) for r in refs)
    return {"manuscript": f"MAN-{mid}", "sentences": len(body), "to_check": n, "references": len(refs), "references_in_library": found,
            "missing_references": [{k: r[k] for k in ("key", "text", "doi", "pmid")} for r in refs if not r["report"]][:60]}


def rematch(db: DB, review_id: int, manuscript_id: int) -> int:
    """Look again for the cited papers, after more of them were added to the library."""
    m = _get(db, review_id, manuscript_id)
    refs = loads(m["refs_json"], [])
    for r in refs:
        r["report"] = r.get("report") or _match(db, review_id, r)
    db.update("manuscripts", manuscript_id, {"refs_json": json.dumps(refs)})
    by = {r["key"]: r["report"] for r in refs}
    for a in db.q("SELECT id, cites_json FROM assertions WHERE manuscript_id=? AND report_id IS NULL", (manuscript_id,)):
        rep = next((by.get(k) for k in loads(a["cites_json"], []) if by.get(k)), None)
        if rep:
            db.update("assertions", a["id"], {"report_id": rep})
    return sum(bool(x) for x in by.values())


def _get(db, review_id, mid):
    m = db.one("SELECT * FROM manuscripts WHERE id=? AND review_id=?", (mid, review_id))
    if not m:
        raise ValueError(f"MAN-{mid} is not in this review")
    return m


def todo(db: DB, review_id: int, manuscript_id: int, n=20) -> list[dict]:
    _get(db, review_id, manuscript_id)
    rows = db.q("SELECT id, n, section, text, cites_json, report_id FROM assertions WHERE manuscript_id=? AND factual=1 AND verdict IS NULL ORDER BY n LIMIT ?", (manuscript_id, n))
    for r in rows:
        r["cites"] = loads(r.pop("cites_json"), [])
    return rows


def judge(db: DB, review_id: int, items: list[dict], actor: str, actor_type="agent") -> dict:
    """items: [{id, verdict, report?, passage?, location?, note?}]. A verdict of support needs a passage found in the paper."""
    num = lambda x: int(re.search(r"(\d+)$", str(x)).group(1))
    rows, lost = [], []
    for it in items:
        a = db.one("SELECT * FROM assertions WHERE id=? AND review_id=?", (num(it["id"]), review_id))
        if not a:
            raise ValueError(f"no sentence {it['id']} in this review")
        if it.get("verdict") not in VERDICTS:
            raise ValueError(f"verdict must be one of {', '.join(VERDICTS)}")
        rep = num(it["report"]) if it.get("report") else a["report_id"]
        if it["verdict"] in ("supported", "partly", "contradicted") and not (rep and it.get("passage")):
            raise ValueError(f"sentence {a['n']}: '{it['verdict']}' needs the paper and a word-for-word passage from it")
        rows.append((a, it, rep))
    for a, it, rep in rows:
        at = F.locate(db, rep, it.get("passage")) if rep else {"verified": None, "location": None}
        if at["verified"] is False:
            lost.append(a["n"])
        db.update("assertions", a["id"], {"verdict": it["verdict"], "report_id": rep, "passage": it.get("passage"), "location": it.get("location") or at["location"], "note": it.get("note"),
                                          "passage_verified": None if at["verified"] is None else int(at["verified"]), "actor": actor, "actor_type": actor_type,
                                          "status": "proposed" if actor_type == "agent" else "confirmed", "decided_by": None if actor_type == "agent" else actor})
    return {"judged": len(rows), "passages_not_found": lost}


def report(db: DB, review_id: int, manuscript_id: int) -> dict:
    m = _get(db, review_id, manuscript_id)
    rows = db.q("SELECT * FROM assertions WHERE manuscript_id=? ORDER BY n", (manuscript_id,))
    refs = loads(m["refs_json"], [])
    used = {k for r in rows for k in loads(r["cites_json"], [])}
    keys = {r["key"] for r in refs}
    retracted = {int(re.search(r"\d+", x).group()) for f in C.open_flags(db, review_id) if f["kind"] == "retraction" for x in f["refs"]}
    out = {"manuscript": f"MAN-{manuscript_id}", "title": m["title"], "file": m["file_name"], "counts": {}, "sentences": [],
           "references": [{**r, "cited": r["key"] in used} for r in refs], "cited_but_not_listed": sorted(used - keys, key=lambda x: (len(x), x)), "listed_but_not_cited": [r["key"] for r in refs if r["key"] not in used]}
    from rapidfuzz import fuzz
    never = [(c["id"], F.plain(p)) for c in db.q("SELECT id, avoid FROM claims WHERE review_id=? AND avoid IS NOT NULL AND status!='rejected'", (review_id,)) for p in re.split(r"(?<=[.!?])\s+", c["avoid"]) if len(p) > 20]
    for r in rows:
        r["cites"] = loads(r.pop("cites_json"), [])
        notes = statistics_check(r["text"])
        if r["factual"] and not r["cites"] and r["section"].lower().startswith(("intro", "back", "disc")) and F._numbers(r["text"]):
            notes.append("states numbers without citing anything")
        if r["report_id"] in retracted:
            notes.append("cites a paper that has been retracted")
        said = F.plain(r["text"])
        near = next((i for i, a in never if len(said) > 20 and fuzz.token_sort_ratio(said, a) >= 85), None)
        if near:
            notes.append(f"CLM-{near} says not to write this")
        r["notes"] = notes
        out["sentences"].append(r)
    for v in (*VERDICTS, None):
        c = sum(r["verdict"] == v for r in rows if r["factual"])
        if c:
            out["counts"][v or "not checked yet"] = c
    return out
