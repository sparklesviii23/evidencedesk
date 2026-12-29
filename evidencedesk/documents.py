"""Documents whose sentences stay tied to the evidence. The text is Markdown with a few marks:

  [@RPT-12] or [@RPT-12; RPT-14]   cite papers; numbered and listed under ![[references]]
  [@CLM-3] [@FND-7] [@ANL-2]       say which claim, finding or analysis a sentence rests on; cites the papers behind it
  {{ANL-2.sensitivity}}            a live number (also .specificity .pooled .k .people .i2, and each with .est .low .high)
  {{count.included}}               a live count (records, screened, included, studies, claims, approved)
  ![[forest ANL-2]] ![[prisma]] ![[bias]] ![[gaps]] ![[grade]] ![[studies]] ![[claims]] ![[references]]

Numbers, figures and tables are drawn from the database when the document is opened or exported, so they cannot drift.
check() compares every sentence with the evidence it points at."""
from __future__ import annotations

import html
import io
import json
import math
import re
import zipfile

from . import claims as C
from . import findings as F
from . import office, plots
from . import pooling as P
from .db import DB, loads, now
from .versions import paragraphs

KINDS = {"manuscript": "Manuscript", "white_paper": "White paper", "clinical_brief": "Clinical evidence brief", "abstract": "Abstract", "poster": "Poster",
         "slides": "Slides", "plain_summary": "Plain-language summary", "response": "Response to reviewers"}
TODO = re.compile(r"\[to write[^\]]*\]", re.I)
CITE = re.compile(r"\[@([^\]]+)\]")
REF = re.compile(r"\b(RPT|FND|CLM|ANL)-(\d+)\b")
LIVE = re.compile(r"\{\{\s*([A-Za-z]+(?:-\d+)?(?:\.\w+){1,2})\s*\}\}")
FIG = re.compile(r"^!\[\[\s*([a-z]+)(?:\s+(ANL-\d+))?\s*(?:\|\s*(.+?))?\s*\]\]$")


def get(db: DB, review_id: int, doc_id) -> dict:
    n = int(re.search(r"(\d+)$", str(doc_id)).group(1))
    d = db.one("SELECT * FROM documents WHERE id=? AND review_id=?", (n, review_id))
    if not d:
        raise ValueError(f"DOC-{n} is not in this review")
    return d


def write(db: DB, review_id: int, actor: str, actor_type="agent", document=None, kind=None, title=None, body=None, note=None, base_version: int | None = None) -> dict:
    """Create or change a document. Every version is kept. base_version guards against writing over somebody else's edit."""
    if document is None:
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}")
        body = body if body is not None else skeleton(db, review_id, kind)
        did = db.insert("documents", {"review_id": review_id, "kind": kind, "title": title or KINDS[kind], "body": body, "status": "draft", "actor_type": actor_type,
                                      "actor": actor, "created_at": now(), "updated_at": now()})
        db.insert("document_versions", {"document_id": did, "version": 1, "title": title or KINDS[kind], "body": body, "actor": actor, "note": note, "created_at": now()})
        return {"document": f"DOC-{did}", "version": 1}
    d = get(db, review_id, document)
    if base_version is not None and int(base_version) != d["version"]:
        raise ValueError(f"DOC-{d['id']} is at version {d['version']} now, not {base_version}; read it again before changing it")
    if (body is None or body == d["body"]) and (title is None or title == d["title"]):
        return {"document": f"DOC-{d['id']}", "version": d["version"], "changed": False}
    v = d["version"] + 1
    db.update("documents", d["id"], {"body": body if body is not None else d["body"], "title": title or d["title"], "version": v, "status": "draft", "decided_by": None, "decided_at": None,
                                     "actor": actor, "actor_type": actor_type, "updated_at": now()})
    db.insert("document_versions", {"document_id": d["id"], "version": v, "title": title or d["title"], "body": body if body is not None else d["body"], "actor": actor, "note": note, "created_at": now()})
    return {"document": f"DOC-{d['id']}", "version": v, "changed": True}


# ------------------------------------------------------------------------------------------------ first drafts
def _lines(db, rid, topic=None):
    cs = [c for c in db.q("SELECT * FROM claims WHERE review_id=? AND status NOT IN ('rejected','retired') ORDER BY topic, id", (rid,)) if topic is None or c["topic"] == topic]
    out = []
    for c in cs:
        g = C.grade_of(db, c["id"])
        out.append(f"- {c['text'].rstrip('.')}. Certainty: {g['certainty'] if g else 'not graded'}. [@CLM-{c['id']}]")
    return out


def _numbers_sentence(a) -> str:
    n = f"ANL-{a['id']}"
    r = a["result"]
    if r["kind"] == "accuracy":
        return f"{a['name']}: sensitivity {{{{{n}.sensitivity}}}} and specificity {{{{{n}.specificity}}}}, from {{{{{n}.k}}}} studies. [@{n}]"
    return f"{a['name']}: {{{{{n}.pooled}}}}, from {{{{{n}.k}}}} studies. [@{n}]"


def _analyses(db, rid):
    rows = {}
    for a in db.q("SELECT id, name, spec_json, result_json FROM analysis_runs WHERE review_id=? ORDER BY id", (rid,)):
        a["result"] = loads(a.pop("result_json"), {})
        if a["result"].get("kind") != "script" and a["result"].get("model"):
            rows[a["name"]] = a
    return list(rows.values())


def skeleton(db: DB, review_id: int, kind: str) -> str:
    """A first draft laid out from what is already in the review. Words that need judgement are left as [to write: ...]."""
    rv = db.one("SELECT title FROM reviews WHERE id=?", (review_id,))
    pr = db.one("SELECT picos_json FROM protocols WHERE review_id=? ORDER BY version DESC LIMIT 1", (review_id,))
    q = (loads(pr["picos_json"], {}) if pr else {}).get("question") or rv["title"]
    ans, topics = _analyses(db, review_id), [t["topic"] for t in db.q("SELECT DISTINCT topic FROM claims WHERE review_id=? AND topic IS NOT NULL AND status NOT IN ('rejected','retired')", (review_id,))]
    gap = [f"- {g['question']}" for g in db.q("SELECT question FROM gaps WHERE review_id=? AND status<>'rejected' ORDER BY id", (review_id,))]
    num = [_numbers_sentence(a) for a in ans]
    figs = [f"![[{'sroc' if a['result']['kind'] == 'accuracy' and a['result']['k'] > 3 else 'forest'} ANL-{a['id']}]]" for a in ans]
    allfig = [x for a in ans for x in ([f"![[forest ANL-{a['id']}]]"] + ([f"![[sroc ANL-{a['id']}]]"] if a["result"]["kind"] == "accuracy" and a["result"]["k"] > 3 else []))]
    has_bias, has_ad = bool(F.appraisal_of(db, review_id)), bool(db.one("SELECT 1 FROM adoption WHERE review_id=?", (review_id,)))
    methods = "Databases were searched, records were screened against the criteria set beforehand, and numbers were taken out with the sentence they came from. [to write: databases, dates and who checked what]"
    if ans:
        methods += " Results were pooled with random-effects models fitted by restricted maximum likelihood; sensitivity and specificity were modelled together where four or more studies allowed it."
    parts = {
        "manuscript": ["## Abstract", "[to write: background, methods, results and conclusion in 250 words]", "## Introduction", f"[to write: why this matters]\n\nThis review asks: {q}", "## Methods", methods,
                       "## Results", "{{count.screened}} records were screened and {{count.included}} reports were included.", "![[prisma]]", "![[studies]]", *(["![[bias]]"] if has_bias else []), *num, *allfig,
                       *sum(([f"### {t}", "\n".join(_lines(db, review_id, t))] for t in topics), []), "![[grade]]", "## Discussion", "[to write: what this means, how it compares, and its limits]", *(["### What is still not known", "\n".join(gap)] if gap else []),
                       "## Conclusion", "[to write: no more than the evidence above can carry]", "## Declarations", "[to write: funding, interests, data availability, and which AI tools were used for what and how their output was checked]", "## References", "![[references]]"],
        "white_paper": ["## In short", "\n".join(_lines(db, review_id)[:5]) or "[to write: the main points]", "## The question", f"{q}\n\n[to write: who faces this question and when]", "## What the evidence shows", *num, *figs, *sum(([f"### {t}", "\n".join(_lines(db, review_id, t))] for t in topics), []),
                        "## How sure can we be?", "![[grade]]", "## What is missing", "\n".join(gap) or "[to write]", "## How this was done", methods, "## References", "![[references]]"],
        "clinical_brief": ["## The decision", f"[to write: what a hospital would be deciding]\n\n{q}", "## What the evidence shows", "\n".join(_lines(db, review_id)) or "[to write]", *num, *figs[:2], *(["## Ready for use?", "![[adoption]]"] if has_ad else []),
                           "## What to ask for before deciding", "\n".join(gap) or "[to write]", "## References", "![[references]]"],
        "abstract": ["**Background.** [to write: one or two sentences]", "**Methods.** " + methods, "**Results.** " + (" ".join(num) or "[to write]"), "**Conclusion.** [to write]"],
        "poster": ["## Why", "[to write: two sentences]", "## Question", q, "## How", "{{count.screened}} records screened, {{count.included}} reports included.", "## Found", "\n".join(num) or "\n".join(_lines(db, review_id)[:4]), *figs[:2], "## Still missing", "\n".join(gap[:4]) or "[to write]", "## References", "![[references]]"],
        "slides": ["## The question", q, "## How it was done", "- {{count.screened}} records screened\n- {{count.included}} reports included", *sum(([f"## {a['name']}", _numbers_sentence(a), f] for a, f in zip(ans, figs)), []),
                   *sum(([f"## {t}", "\n".join(_lines(db, review_id, t)[:4])] for t in topics), []), "## How sure can we be?", "![[grade]]", *(["## What is still missing", "\n".join(gap[:5])] if gap else []), "## References", "![[references]]"],
        "plain_summary": ["## What was asked", q, "## What was found", "[to write: short sentences, everyday words]\n\n" + "\n".join(_lines(db, review_id)), "## How sure can we be?", "[to write]", "## What is not known yet", "\n".join(gap) or "[to write]"],
        "response": ["Thank you for the careful reading. Each comment is answered below.", *[f"### Comment {i}\n\n> {c['text']}\n\n{c['reply'] or '[to write: answer]'}" for i, c in enumerate(db.q("SELECT * FROM comments WHERE review_id=? ORDER BY id", (review_id,)), 1)]],
    }
    return "\n\n".join(x for x in parts[kind] if x)


# -------------------------------------------------------------------------------------------------- live values
def _counts(db, rid) -> dict:
    from . import prisma
    L = prisma.ledger(db, rid)
    n = lambda s: db.one(f"SELECT COUNT(*) c FROM claims WHERE review_id=? AND {s}", (rid,))["c"]
    return {"records": L["identification"]["records_total"], "screened": L["screening"]["records_screened"], "included": L["included"]["reports"], "studies": L["included"]["studies"],
            "claims": n("status NOT IN ('rejected','retired')"), "approved": n("status='approved'")}


def value(db: DB, review_id: int, path: str, cache: dict) -> str:
    head, *rest = path.split(".")
    if head == "count":
        c = cache.setdefault("count", None) or _counts(db, review_id)
        cache["count"] = c
        if rest[0] not in c:
            raise ValueError(f"unknown count '{rest[0]}'")
        return str(c[rest[0]])
    a = cache.get(head)
    if a is None:
        a = cache[head] = P.get(db, review_id, head)
    r = a["result"]
    v = r.get(rest[0])
    if v is None:
        raise ValueError(f"{head} has no {rest[0]}")
    pct = r["kind"] == "accuracy" or r.get("measure") == "PLO"
    f = (lambda x: f"{100 * x:.1f}%") if pct else (lambda x: f"{x:.3g}")
    if isinstance(v, dict):
        return f(v[rest[1]]) if len(rest) > 1 else f"{f(v['est'])} (95% interval {f(v['low']).rstrip('%')} to {f(v['high'])})"
    return f"{v:.0f}%" if rest[0] == "i2" else str(v)


def reports_behind(db: DB, review_id: int, ref: str) -> list[int]:
    k, n = ref.split("-")
    n = int(n)
    if k == "RPT":
        r = db.one("SELECT id, merged_into FROM reports WHERE id=? AND review_id=?", (n, review_id))
        return [r["merged_into"] or r["id"]] if r else []
    if k == "FND":
        r = db.one("SELECT report_id FROM findings WHERE id=? AND review_id=?", (n, review_id))
        return [r["report_id"]] if r else []
    if k == "CLM":
        return list(dict.fromkeys(r["report_id"] for r in db.q("SELECT report_id FROM claim_links WHERE claim_id=? AND review_id=? AND report_id IS NOT NULL AND how<>'context' ORDER BY id", (n, review_id))))
    r = db.one("SELECT input_json FROM analysis_runs WHERE id=? AND review_id=?", (n, review_id))
    rows = loads(r["input_json"], []) if r else []
    return list(dict.fromkeys(x["report"] for x in rows)) if isinstance(rows, list) else []


def exists(db: DB, review_id: int, ref: str) -> bool:
    k, n = ref.split("-")
    t = {"RPT": "reports", "FND": "findings", "CLM": "claims", "ANL": "analysis_runs"}[k]
    return bool(db.one(f"SELECT 1 FROM {t} WHERE id=? AND review_id=?", (int(n), review_id)))


# --------------------------------------------------------------------------------------------------- reference list
def reference(r: dict, style="numbered") -> str:
    au = loads(r["authors_json"], []) or []
    names = ", ".join(au[:6]) + (", et al" if len(au) > 6 else "")
    return " ".join(x for x in (names and names.rstrip(".") + ".", (r["title"] or "").rstrip(".") + ".", (r["journal"] or "") and f"{r['journal']}.", f"{r['year']}." if r["year"] else "",
                                f"doi:{r['doi']}" if r["doi"] else f"PMID {r['pmid']}" if r["pmid"] else "") if x)


def _key(r: dict) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", P.label_of(r).split(" ")[0]) + str(r["year"] or "") + f"r{r['id']}"


def bibtex(reps: list[dict]) -> str:
    esc = lambda s: re.sub(r"([&%$#_{}])", r"\\\1", str(s or ""))
    out = []
    for r in reps:
        kind = "article" if r["journal"] else "misc"
        f = {"title": "{" + esc(r["title"]) + "}", "author": " and ".join(esc(a) for a in loads(r["authors_json"], []) or []), "journal": esc(r["journal"]), "year": r["year"], "doi": r["doi"], "pmid": r["pmid"]}
        out.append(f"@{kind}{{{_key(r)},\n" + ",\n".join(f"  {k} = {{{v}}}" for k, v in f.items() if v) + "\n}")
    return "\n\n".join(out) + "\n"


def ris(reps: list[dict]) -> str:
    """Zotero, EndNote and Mendeley open this."""
    out = []
    for r in reps:
        ln = ["TY  - " + ("JOUR" if r["journal"] else "GEN")] + [f"AU  - {a}" for a in loads(r["authors_json"], []) or []]
        ln += [f"{k}  - {v}" for k, v in (("TI", r["title"]), ("JO", r["journal"]), ("PY", r["year"]), ("DO", r["doi"]), ("AN", r["pmid"]), ("ID", f"RPT-{r['id']}")) if v]
        out.append("\n".join(" ".join(x.split("\n")) for x in ln) + "\nER  - \n")
    return "\n".join(out)


# --------------------------------------------------------------------------------------------------- rendering
def _runs(s: str) -> list[dict]:
    out = []
    for m in re.finditer(r"\*\*(.+?)\*\*|(?<!\*)\*([^*\s][^*]*?)\*(?!\*)|\[([^\]@]+)\]\((https?://[^)\s]+)\)|([^*\[]+|.)", s, re.S):
        b, i, lt, lu, t = m.groups()
        out.append({"t": b, "b": True} if b else {"t": i, "i": True} if i else {"t": lt, "url": lu} if lt else {"t": t})
    merged: list[dict] = []
    for r in out:
        if merged and {k: v for k, v in r.items() if k != "t"} == {k: v for k, v in merged[-1].items() if k != "t"} and not r.get("url"):
            merged[-1]["t"] += r["t"]
        else:
            merged.append(r)
    return merged


def _tables(db, rid, which):
    if which == "grade":
        rows = []
        for c in db.q("SELECT * FROM claims WHERE review_id=? AND status NOT IN ('rejected','retired') ORDER BY topic, id", (rid,)):
            g = C.grade_of(db, c["id"])
            if not g:
                continue
            s = C.support(db, rid, c["id"])
            why = "; ".join(f"{k.replace('_', ' ')}: {v['why']}" for k, v in g["ratings"].items() if v.get("down") or v.get("up"))
            rows.append([c["text"], f"{s['studies']} ({s['independent']} independent)", g["certainty"] + ("" if g["status"] == "confirmed" else " (proposed)"), why or "nothing lowered it"])
        return {"type": "table", "caption": "How certain each claim is (GRADE)", "head": ["Claim", "Studies", "Certainty", "Why"], "rows": rows}
    if which == "claims":
        return {"type": "table", "caption": "Claims", "head": ["Claim", "Field", "Kind of evidence", "Status"], "rows": [[c["text"], c["topic"], c["stage"], c["status"]] for c in db.q(
            "SELECT * FROM claims WHERE review_id=? AND status NOT IN ('rejected','retired') ORDER BY topic, id", (rid,))]}
    facts, bias = F.facts_of(db, rid), F.bias_by_report(db, rid)
    fv = lambda r, k: (facts.get(r, {}).get(k) or {}).get("value") or ""
    reps = [r for r in db.q("SELECT * FROM reports WHERE review_id=? AND merged_into IS NULL ORDER BY year, id", (rid,)) if r["id"] in facts]
    return {"type": "table", "caption": "The studies", "head": ["Study", "Design", "Who", "Number", "Test", "Compared with", "Risk of bias"],
            "rows": [[P.label_of(r), fv(r["id"], "design"), fv(r["id"], "people"), fv(r["id"], "n"), fv(r["id"], "test") or fv(r["id"], "device"), fv(r["id"], "reference"), bias.get(r["id"]) or "not judged"] for r in reps]}


CAPTIONS = {"forest": "Study by study, and together", "sroc": "Sensitivity against false alarms", "funnel": "Funnel plot", "baujat": "Which studies pull on the result", "whatif": "What if some studies were left out",
            "bias": "Risk of bias", "gaps": "What is known, and where nothing is", "overlap": "Which papers carry which claims", "timeline": "Papers by year", "adoption": "Ready for a hospital?", "prisma": "How papers were found and chosen (PRISMA)"}


def render(db: DB, review_id: int, doc: dict, pictures: str | None = None) -> dict:
    """{blocks, references, problems}. pictures: None (figures as SVG text) or 'png'."""
    order: list[int] = []
    probs, cache, blocks = [], {}, []
    nfig = ntab = 0

    def cite(m):
        refs = REF.findall(m.group(1))
        ids = []
        for k, n in refs:
            ids += [r for r in reports_behind(db, review_id, f"{k}-{n}") if r not in ids]
        if not ids:
            return ""
        for r in ids:
            if r not in order:
                order.append(r)
        nums = sorted(order.index(r) + 1 for r in ids)
        spans, a = [], nums[0]
        for x, y in zip(nums, [*nums[1:], None]):
            if y != x + 1:
                spans.append(str(a) if a == x else f"{a}, {x}" if x == a + 1 else f"{a}-{x}")
                a = y
        return "\x01" + ",".join(refs and [f"{k}-{n}" for k, n in refs]) + "\x02" + "[" + ", ".join(spans) + "]\x03"

    def live(m):
        try:
            return value(db, review_id, m.group(1), cache)
        except (ValueError, KeyError, IndexError) as e:
            probs.append(f"{{{{{m.group(1)}}}}}: {e}")
            return "[missing]"

    def inline(s):
        s = CITE.sub(cite, LIVE.sub(live, s))
        out = []
        for piece in re.split(r"(\x01[^\x03]*\x03)", s):
            if piece.startswith("\x01"):
                refs, t = piece[1:-1].split("\x02")
                out.append({"t": t, "cite": refs.split(",")})
            elif piece:
                out += _runs(piece)
        return out
    for n, para in enumerate(paragraphs(doc["body"])):
        lines = para.split("\n")
        f = FIG.match(para)
        if f:
            k, an, cap = f.groups()
            try:
                if k in ("grade", "studies", "claims"):
                    t = _tables(db, review_id, k)
                    if t["rows"]:
                        ntab += 1
                        t["caption"] = f"Table {ntab}. {cap or t['caption']}"
                        blocks.append({**t, "para": n})
                elif k == "references":
                    blocks.append({"type": "references", "para": n})
                else:
                    svg = plots.draw(db, review_id, k, an)
                    nfig += 1
                    b = {"type": "fig", "kind": k, "analysis": an, "caption": f"Figure {nfig}. {cap or CAPTIONS[k]}" + (f": {cache.setdefault(an, P.get(db, review_id, an))['name']}" if an and not cap else ""), "para": n}
                    b["svg"] = svg
                    if pictures == "png":
                        b["png"] = plots.to_png(svg)
                    blocks.append(b)
            except ValueError as e:
                probs.append(f"![[{k}]]: {e}")
            continue
        h = re.match(r"^(#{1,4})\s+(.+)$", lines[0])
        if h:
            blocks.append({"type": "h", "level": max(1, len(h.group(1)) - 1), "runs": inline(h.group(2)), "para": n})
            lines = lines[1:]
        buf = []

        def flush():
            if buf:
                blocks.append({"type": "p", "runs": inline(" ".join(buf)), "para": n})
                buf.clear()
        for ln in lines:
            m = re.match(r"^\s*(?:[-*•]|\d+[.)])\s+(.+)$", ln)
            q = re.match(r"^>\s?(.*)$", ln)
            if m or q:
                flush()
                blocks.append({"type": "li" if m else "quote", "runs": inline((m or q).group(1)), "para": n})
            elif ln.strip():
                buf.append(ln.strip())
        flush()
    reps = {r["id"]: r for r in db.q("SELECT * FROM reports WHERE review_id=?", (review_id,))}
    refs = [reps[i] for i in order]
    out = []
    for b in blocks:
        if b["type"] == "references":
            out += [{"type": "ref", "n": i, "report": r["id"], "runs": [{"t": f"{i}. {reference(r)}"}], "para": b["para"]} for i, r in enumerate(refs, 1)]
        else:
            out.append(b)
    return {"blocks": out, "references": refs, "problems": probs}


# --------------------------------------------------------------------------------------------------- checking
def check(db: DB, review_id: int, doc: dict) -> list[dict]:
    """[{paragraph, level: problem|look, what}]. Nothing here is an opinion: each line can be traced to a rule."""
    out = []
    add = lambda n, lv, what: out.append({"paragraph": n + 1, "level": lv, "what": what})
    cache: dict = {}
    for p in render(db, review_id, doc)["problems"]:
        out.append({"paragraph": None, "level": "problem", "what": p})
    retracted = {int(re.search(r"\d+", r).group()) for f in C.open_flags(db, review_id) if f["kind"] == "retraction" for r in f["refs"]}
    for n, para in enumerate(paragraphs(doc["body"])):
        if FIG.match(para):
            an = FIG.match(para).group(2)
            if an and exists(db, review_id, an) and P.get(db, review_id, an)["stale"]:
                add(n, "problem", f"{an} was run on numbers that have changed since; run it again")
            continue
        for t in TODO.findall(para):
            add(n, "problem", f"still to write: {t[10:-1].strip(': ') or 'this part'}")
        refs = [f"{k}-{i}" for k, i in REF.findall(" ".join(CITE.findall(para)))]
        for r in refs:
            if not exists(db, review_id, r):
                add(n, "problem", f"{r} does not exist in this review")
                continue
            k, i = r.split("-")
            if k == "CLM":
                c = db.one("SELECT status FROM claims WHERE id=?", (int(i),))
                if c["status"] in ("rejected", "retired"):
                    add(n, "problem", f"{r} was withdrawn")
                elif c["status"] != "approved":
                    add(n, "look", f"{r} has not been approved by a person")
            if k == "FND":
                s = db.one("SELECT status, passage_verified v FROM findings WHERE id=?", (int(i),))
                if s["status"] != "confirmed":
                    add(n, "look", f"{r} has not been confirmed by a person")
                if s["v"] == 0:
                    add(n, "problem", f"the quotation behind {r} is not in the stored text")
            if k == "ANL" and P.get(db, review_id, r)["stale"]:
                add(n, "problem", f"{r} was run on numbers that have changed since; run it again")
            for x in reports_behind(db, review_id, r):
                if x in retracted:
                    add(n, "problem", f"RPT-{x} has been retracted")
        for m in LIVE.finditer(para):
            h = m.group(1).split(".")[0]
            if h != "count" and exists(db, review_id, h) and P.get(db, review_id, h)["stale"]:
                add(n, "problem", f"{h} was run on numbers that have changed since; run it again")
        text = LIVE.sub(" ", CITE.sub(" ", para))
        if text.startswith("#"):
            text = "\n".join(text.split("\n")[1:])
        out += [{"paragraph": n + 1, "level": "look", "what": w} for w in statistics_check(text)]
        nums = {x for x in F._numbers(re.sub(r"\b(19|20)\d\d\b|\b95 ?%|PRISMA 2020", " ", text)) if x > 10 or x != int(x)}
        if nums and not refs:
            add(n, "look", f"{', '.join(f'{x:g}' for x in sorted(nums)[:4])} stands here without a source")
        elif nums:
            have = _evidence_numbers(db, review_id, refs, cache)
            lost = [x for x in sorted(nums) if not any(math.isclose(x, h, rel_tol=5e-3) for h in have)]
            if lost:
                add(n, "problem", f"{', '.join(f'{x:g}' for x in lost[:4])} is not in the evidence cited here")
        for rx, why in C.STRONG:
            for m in re.finditer(rx, text, re.I):
                add(n, "look", f"“{m.group(0)}” {why}")
    cited = {r for r in re.findall(r"RPT-\d+", doc["body"])}
    if doc["kind"] in ("manuscript", "white_paper", "clinical_brief", "poster") and "![[references]]" not in doc["body"] and (cited or CITE.search(doc["body"])):
        out.append({"paragraph": None, "level": "problem", "what": "papers are cited but there is no ![[references]] list"})
    return out


def _evidence_numbers(db, rid, refs, cache) -> set[float]:
    out: set[float] = set()
    for r in refs:
        if r in cache:
            out |= cache[r]
            continue
        k, i = r.split("-")
        s: set[float] = set()
        if k == "CLM":
            c = db.one("SELECT text FROM claims WHERE id=?", (int(i),))
            s |= F._numbers(c["text"] if c else "")
            for x in db.q("SELECT passage, finding_id FROM claim_links WHERE claim_id=?", (int(i),)):
                s |= F._numbers(x["passage"] or "") | (_evidence_numbers(db, rid, [f"FND-{x['finding_id']}"], cache) if x["finding_id"] else set())
        elif k == "FND":
            f = db.one("SELECT * FROM findings WHERE id=?", (int(i),))
            if f:
                s |= F._numbers(f["passage"] or "") | {float(f[c]) for c in ("tp", "fp", "fn", "tn", "events", "total", "value", "low", "high") if f[c] is not None}
                if f["kind"] == "accuracy":
                    s |= {f["tp"] + f["fn"], f["tn"] + f["fp"], f["tp"] + f["fn"] + f["fp"] + f["tn"], 100 * f["tp"] / max(1, f["tp"] + f["fn"]), 100 * f["tn"] / max(1, f["tn"] + f["fp"])}
                if f["kind"] == "proportion" and f["total"]:
                    s.add(100 * f["events"] / f["total"])
        elif k == "ANL":
            a = db.one("SELECT result_json FROM analysis_runs WHERE id=?", (int(i),))
            s |= C._all_numbers(loads(a["result_json"], {}) if a else {})
        else:
            from .fulltext import segments
            rep = db.one("SELECT title, abstract FROM reports WHERE id=?", (int(i),)) or {}
            s |= F._numbers(" ".join([rep.get("title") or "", rep.get("abstract") or ""] + [x["text"] for x in segments(db, int(i))]))
        cache[r] = s
        out |= s
    return out


def statistics_check(text: str) -> list[str]:
    """Reported numbers that contradict each other in one sentence."""
    out, t = [], F.plain(text)
    for m in re.finditer(r"(-?\d+(?:\.\d+)?) ?%? ?[(\[]\s*(?:95 ?% ?(?:ci|confidence interval|interval)[:,]? ?)?(-?\d+(?:\.\d+)?) ?%? ?(?:-|to|,) ?(-?\d+(?:\.\d+)?) ?%?\s*[)\]]", t):
        v, lo, hi = map(float, m.groups())
        if lo > hi:
            out.append(f"the interval {lo:g} to {hi:g} runs backwards")
        elif not lo <= v <= hi:
            out.append(f"{v:g} lies outside its interval, {lo:g} to {hi:g}")
        tail = t[m.end():m.end() + 40]
        head = t[max(0, m.start() - 40):m.start()]
        p = re.search(r"\bp ?([<=>]) ?(0?\.\d+)", tail)
        if p and re.search(r"\b(or|rr|hr|odds ratio|risk ratio|hazard ratio)\b", head):
            sig = float(p.group(2)) < 0.05 if p.group(1) != ">" else False
            if sig == (lo <= 1 <= hi):
                out.append(f"the p value and the interval {lo:g} to {hi:g} disagree about whether there is an effect")
    for m in re.finditer(r"\b(\d+) ?(?:/|of|out of) ?(\d+) ?[(\[]?\s*(\d+(?:\.\d+)?) ?%", t):
        a, b, pc = int(m.group(1)), int(m.group(2)), float(m.group(3))
        if b and a <= b and abs(100 * a / b - pc) > 1.0:
            out.append(f"{a} of {b} is {100 * a / b:.1f}%, not {pc:g}%")
    return out


# ------------------------------------------------------------------------------------------- reporting checklists
LISTS = {
    "PRISMA 2020": ["Title says it is a systematic review", "Structured abstract", "Why the review was needed", "The question", "Who and what could be included", "Where and when was searched", "Full search strategies", "How studies were chosen",
                    "How data were taken out", "Which data were sought", "How risk of bias was judged", "Which effect measures were used", "How results were combined", "How reporting bias was considered", "How certainty was judged",
                    "Flow of papers, with reasons for leaving out", "What each study was like", "Risk of bias in each study", "Results of each study", "Combined results", "Reporting bias found", "Certainty of each result",
                    "What it means, and limits", "Registration and protocol", "Funding", "Competing interests", "Where data and code can be found"],
    "PRISMA-DTA additions": ["The test, its use and where it sits in care", "Definitions of the target condition", "How two-by-two tables were made and thresholds handled", "How sensitivity and specificity were combined", "Whether the results apply to the intended patients"],
    # after PRISMA-ScR, STARD 2015 and STROBE, in plain words
    "PRISMA-ScR (scoping)": ["Title says it is a scoping review", "Structured abstract", "Why a scoping review fits the question", "Questions and aims", "Protocol, and where it can be read", "Who and what could be included", "Where and when was searched",
                             "Full strategy for one database", "How sources were chosen", "How data were charted", "Which data were sought, with definitions", "Whether and how sources were judged", "How results are brought together", "Flow of sources, with reasons for leaving out",
                             "What each source was like", "Judgement of sources, if made", "Results of each source", "Results brought together", "Summary against the questions", "Limits of the review", "What follows from it", "Funding"],
    "STARD (accuracy study)": ["Title or abstract says it measures accuracy", "Structured abstract", "Intended use and place of the test", "Aims", "Whether data were planned before or after testing", "Who could take part", "How people were found", "Where and when", "Whether everyone in a row was asked",
                               "The test, in enough detail to repeat", "The reference, in enough detail to repeat", "Why that reference", "Cut-offs, and whether they were set beforehand", "What readers of each test knew", "How accuracy was worked out", "How unclear results were handled",
                               "How missing results were handled", "Variation in accuracy", "How many people were needed", "Flow of people", "Who they were", "How ill they were, and what else they had", "Time and treatment between the tests", "Test against reference, as a table", "Accuracy with its uncertainty",
                               "Harm from the tests", "Limits", "What it means for practice", "Registration", "Protocol", "Funding"],
    "STROBE (observational study)": ["Title or abstract names the design", "Balanced abstract", "Why it was done", "Aims", "Design, early in the text", "Setting and dates", "Who could take part, and how they were found", "What was measured, with definitions", "Where data came from", "What was done against bias",
                                     "How the size was reached", "How numbers were grouped", "Statistical methods", "How many people at each stage", "Who they were", "How many had the outcome", "Main results with their uncertainty", "Other analyses", "Key results against the aims", "Limits", "Careful interpretation", "To whom it applies", "Funding"],
    "AI use": ["Which tools and versions", "What each was used for", "What a person checked, and how", "What was found wrong and corrected", "What data left the machine"],
}


def checklist(db: DB, review_id: int, document_id: int, which: str) -> list[dict]:
    if which not in LISTS:
        raise ValueError(f"list must be one of {', '.join(LISTS)}")
    have = {r["item"]: r for r in db.q("SELECT * FROM checklist WHERE document_id=? AND list=?", (document_id, which))}
    return [{"item": i, **({k: have[i][k] for k in ("answer", "place", "note", "actor", "status")} if i in have else {"answer": "open"})} for i in LISTS[which]]


def answer(db: DB, review_id: int, document_id: int, which: str, items: list[dict], actor: str, actor_type="agent") -> dict:
    """items: [{item: its words or its number from 1, answer: yes|partly|no|not applicable, place, note}]"""
    if which not in LISTS:
        raise ValueError(f"list must be one of {', '.join(LISTS)}")
    items = [{**it, "item": LISTS[which][int(it["item"]) - 1] if str(it.get("item")).isdigit() and 0 < int(it["item"]) <= len(LISTS[which]) else it.get("item")} for it in items]
    for it in items:
        if it.get("item") not in LISTS[which]:
            raise ValueError(f"'{it.get('item')}' is not in {which}")
        if it.get("answer") not in ("yes", "partly", "no", "not applicable"):
            raise ValueError("answer must be yes | partly | no | not applicable")
        if it["answer"] in ("yes", "partly") and not it.get("place"):
            raise ValueError(f"{it['item']}: say where in the document")
    for it in items:
        old = db.one("SELECT id FROM checklist WHERE document_id=? AND list=? AND item=?", (document_id, which, it["item"]))
        row = {"answer": it["answer"], "place": it.get("place"), "note": it.get("note"), "actor": actor, "actor_type": actor_type, "status": "proposed" if actor_type == "agent" else "confirmed", "decided_by": None}
        if old:
            db.update("checklist", old["id"], row)
        else:
            db.insert("checklist", {"review_id": review_id, "document_id": document_id, "list": which, "item": it["item"], **row, "created_at": now()})
    left = [x["item"] for x in checklist(db, review_id, document_id, which) if x["answer"] == "open"]
    return {"answered": len(LISTS[which]) - len(left), "of": len(LISTS[which]), "open": left}


# --------------------------------------------------------------------------------------------------- exporting
FORMATS = ("docx", "pptx", "html", "md", "tex", "bib", "ris")


def export(db: DB, review_id: int, doc: dict, fmt: str, anonymous=False) -> tuple[str, bytes]:
    """(file name, bytes). anonymous drops the names of the people who worked on it, for blinded peer review."""
    if fmt not in FORMATS:
        raise ValueError(f"format must be one of {', '.join(FORMATS)}")
    name = re.sub(r"[^A-Za-z0-9]+", "-", doc["title"]).strip("-")[:60] or "document"
    if anonymous:
        people = {r["n"] for r in db.q("SELECT decided_by n FROM claims WHERE review_id=? UNION SELECT verified_by FROM findings WHERE review_id=? UNION SELECT actor FROM document_versions WHERE document_id=?", (review_id, review_id, doc["id"])) if r["n"]}
        body = doc["body"]
        for p in sorted(people, key=len, reverse=True):
            if len(p) > 2 and p.lower() not in ("user", "reviewer", "agent"):
                body = re.sub(rf"\b{re.escape(p)}\b", "[name removed]", body)
        doc = {**doc, "body": body}
    r = render(db, review_id, doc, "png" if fmt in ("docx", "pptx") else None)
    if fmt == "bib":
        return f"{name}.bib", bibtex(r["references"]).encode()
    if fmt == "ris":
        return f"{name}.ris", ris(r["references"]).encode()
    if fmt == "docx":
        return f"{name}.docx", office.docx(r["blocks"], doc["title"])
    if fmt == "html":
        return f"{name}.html", to_html(r["blocks"], doc["title"]).encode()
    if fmt == "md":
        return f"{name}.md", to_md(r["blocks"], doc["title"]).encode()
    if fmt == "tex":
        return f"{name}-latex.zip", to_tex(r, doc["title"])
    return f"{name}.pptx", to_pptx(r["blocks"], doc["title"], doc["kind"] == "poster")


def _txt(rs) -> str:
    return "".join(r["t"] for r in rs)


def html_runs(rs, links=False) -> str:
    out = []
    for r in rs:
        t = html.escape(r["t"])
        t = f"<b>{t}</b>" if r.get("b") else f"<i>{t}</i>" if r.get("i") else t
        if r.get("url"):
            t = f'<a href="{html.escape(r["url"])}">{t}</a>'
        if r.get("cite") and links:
            t = f'<a class="cite" data-refs="{html.escape(",".join(r["cite"]))}">{t}</a>'
        out.append(t)
    return "".join(out)


def html_blocks(blocks, links=False) -> str:
    out, li = [], False
    for b in blocks:
        k, at = b["type"], f' data-para="{b["para"]}"' if links else ""
        if k != "li" and li:
            out.append("</ul>")
            li = False
        if k == "h":
            out.append(f"<h{b['level'] + 1}{at}>{html_runs(b['runs'], links)}</h{b['level'] + 1}>")
        elif k == "p":
            out.append(f"<p{at}>{html_runs(b['runs'], links)}</p>")
        elif k == "quote":
            out.append(f"<blockquote{at}>{html_runs(b['runs'], links)}</blockquote>")
        elif k == "li":
            if not li:
                out.append("<ul>")
                li = True
            out.append(f"<li{at}>{html_runs(b['runs'], links)}</li>")
        elif k == "ref":
            out.append(f'<p class="ref"{at} data-ref="RPT-{b["report"]}">{html_runs(b["runs"])}</p>' if links else f'<p class="ref">{html_runs(b["runs"])}</p>')
        elif k == "fig":
            out.append(f"<figure{at}>{b['svg']}<figcaption>{html.escape(b['caption'])}</figcaption></figure>")
        elif k == "table":
            out.append(f"<figure{at}><figcaption>{html.escape(b['caption'])}</figcaption><table><thead><tr>" + "".join(f"<th>{html.escape(str(x))}</th>" for x in b["head"]) + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join(f"<td>{html.escape(str(x if x is not None else ''))}</td>" for x in r) + "</tr>" for r in b["rows"]) + "</tbody></table></figure>")
    return "".join(out) + ("</ul>" if li else "")


def to_html(blocks, title) -> str:
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title><style>body{{font:17px/1.6 Georgia,serif;color:#26323e;max-width:46rem;margin:3rem auto;padding:0 1.2rem}}'
            'h1,h2,h3{font-family:Helvetica,Arial,sans-serif;line-height:1.25;color:#2f5f68}h1{color:#26323e}figure{margin:2rem 0}svg{max-width:100%;height:auto}figcaption{font:14px/1.5 Helvetica,Arial,sans-serif;color:#5f6b77}table{border-collapse:collapse;font:14px/1.45 Helvetica,Arial,sans-serif;width:100%}'
            'td,th{border-bottom:1px solid #d9dee2;padding:.45rem .5rem;text-align:left;vertical-align:top}.ref{font-size:15px;margin:.35rem 0}blockquote{border-left:3px solid #c9d0d6;margin-left:0;padding-left:1rem}</style>'
            f"<h1>{html.escape(title)}</h1>{html_blocks(blocks)}</html>")


def to_md(blocks, title) -> str:
    md = lambda rs: "".join(f"**{r['t']}**" if r.get("b") else f"*{r['t']}*" if r.get("i") else f"[{r['t']}]({r['url']})" if r.get("url") else r["t"] for r in rs)
    out = [f"# {title}"]
    for b in blocks:
        k = b["type"]
        if k == "table":
            cell = lambda x: str(x if x is not None else "").replace("|", "\\|").replace("\n", " ")
            out.append(b["caption"] + "\n\n| " + " | ".join(map(cell, b["head"])) + " |\n|" + "---|" * len(b["head"]) + "\n" + "\n".join("| " + " | ".join(map(cell, r)) + " |" for r in b["rows"]))
        elif k == "fig":
            out.append(f"*{b['caption']}*")
        else:
            out.append({"h": "#" * (b.get("level", 1) + 1) + " ", "li": "- ", "quote": "> "}.get(k, "") + md(b["runs"]))
    return re.sub(r"(\n- [^\n]+)\n(?=\n- )", r"\1", "\n\n".join(out)) + "\n"


def _tex(s) -> str:
    s = "".join({"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}.get(c, "\\" + c if c in "&%$#_" else c) for c in str(s if s is not None else ""))
    return s


def to_tex(r: dict, title: str) -> bytes:
    """A zip that Overleaf opens as it is: main.tex, references.bib and the figures as PDF."""
    keys = {x["id"]: _key(x) for x in r["references"]}
    order = [x["id"] for x in r["references"]]
    b_ = io.BytesIO()

    def runs(rs):
        out = []
        for x in rs:
            if x.get("cite"):
                nums = []
                for part in x["t"].strip("[]").split(","):
                    a, _, z = part.strip().partition("-")
                    nums += range(int(a), int(z or a) + 1)
                out.append("~\\cite{" + ",".join(keys[order[n - 1]] for n in nums) + "}")
            else:
                t = _tex(x["t"])
                out.append(f"\\textbf{{{t}}}" if x.get("b") else f"\\emph{{{t}}}" if x.get("i") else f"\\href{{{x['url']}}}{{{t}}}" if x.get("url") else t)
        return "".join(out)
    with zipfile.ZipFile(b_, "w", zipfile.ZIP_DEFLATED) as z:
        out, li, n, refs = [], False, 0, False
        for b in r["blocks"]:
            k = b["type"]
            if k != "li" and li:
                out.append("\\end{itemize}")
                li = False
            if k == "h":
                if _txt(b["runs"]).strip().lower() != "references":
                    out.append("\\" + ("section", "subsection", "subsubsection")[min(2, b["level"] - 1)] + f"{{{runs(b['runs'])}}}")
            elif k == "p":
                out.append(runs(b["runs"]) + "\n")
            elif k == "quote":
                out.append(f"\\begin{{quote}}{runs(b['runs'])}\\end{{quote}}")
            elif k == "li":
                if not li:
                    out.append("\\begin{itemize}")
                    li = True
                out.append("\\item " + runs(b["runs"]))
            elif k == "ref":
                if not refs:
                    out.append("\\bibliographystyle{unsrtnat}\n\\bibliography{references}")
                    refs = True
            elif k == "fig":
                n += 1
                z.writestr(f"figures/figure{n}.pdf", plots.to_pdf(b["svg"]))
                out.append(f"\\begin{{figure}}[htbp]\\centering\\includegraphics[width=\\linewidth,height=.8\\textheight,keepaspectratio]{{figures/figure{n}.pdf}}\\caption{{{_tex(re.sub(r'^Figure [0-9]+[.] ', '', b['caption']))}}}\\end{{figure}}")
            elif k == "table":
                nc = len(b["head"])
                out.append("\\begin{longtable}{" + f"p{{{0.92 / nc:.3f}\\linewidth}}" * nc + "}\\caption{" + _tex(re.sub(r"^Table \d+\. ", "", b["caption"])) + "}\\\\\\toprule " + " & ".join(f"\\textbf{{{_tex(x)}}}" for x in b["head"]) + "\\\\\\midrule\\endhead "
                           + "\\\\ ".join(" & ".join(_tex(x) for x in row) for row in b["rows"]) + "\\\\\\bottomrule\\end{longtable}")
        if li:
            out.append("\\end{itemize}")
        z.writestr("main.tex", "\\documentclass[11pt]{article}\n\\usepackage[utf8]{inputenc}\\usepackage[T1]{fontenc}\\usepackage[margin=2.5cm]{geometry}\n\\usepackage{graphicx,booktabs,longtable}\\usepackage[numbers,sort&compress]{natbib}\\usepackage[hidelinks]{hyperref}\n"
                   f"\\title{{{_tex(title)}}}\\date{{}}\n\\begin{{document}}\\maketitle\n" + "\n".join(out) + "\n\\end{document}\n")
        z.writestr("references.bib", bibtex(r["references"]))
    return b_.getvalue()


def to_pptx(blocks, title, poster=False) -> bytes:
    secs, cur = [], None
    for b in blocks:
        if b["type"] == "h" and b["level"] == 1:
            cur = {"title": _txt(b["runs"]), "blocks": []}
            secs.append(cur)
        elif cur is not None:
            cur["blocks"].append(b)
        else:
            cur = {"title": "", "blocks": [b]}
            secs.append(cur)
    ink, teal, soft = "26323E", "2F5F68", "5F6B77"

    def paras(bs, size):
        out = []
        for b in bs:
            if b["type"] in ("p", "li", "quote", "h"):
                out.append({"runs": b["runs"], "size": size + (1 if b["type"] == "h" else 0), "bullet": b["type"] == "li", "bold": b["type"] == "h", "color": ink})
            elif b["type"] == "ref":
                out.append({"runs": b["runs"], "size": max(7, size * .5), "color": soft, "after": 2})
            elif b["type"] == "table":
                for r in b["rows"][:8]:
                    out.append({"runs": [{"t": str(r[0] or ""), "b": True}, {"t": ". " + "; ".join(str(x) for x in r[1:] if x)}], "size": size * .72, "color": ink, "bullet": True})
        return out
    if poster:  # A0 upright, three columns; each section goes to the column with most room left
        W, H, M, G = 2384, 3370, 90, 60
        cw = (W - 2 * M - 2 * G) / 3
        items = [{"kind": "box", "x": 0, "y": 0, "w": W, "h": 330, "color": "E4EFEE"}, {"kind": "text", "x": M, "y": 70, "w": W - 2 * M, "h": 220, "paras": [{"runs": [{"t": title}], "size": 76, "bold": True, "color": ink}]}]
        y = [400.0] * 3
        for s in secs:
            c = min(range(3), key=lambda i: y[i])
            x = M + c * (cw + G)
            items.append({"kind": "text", "x": x, "y": y[c], "w": cw, "h": 50, "paras": [{"runs": [{"t": s["title"]}], "size": 40, "bold": True, "color": teal}]})
            y[c] += 64
            tx = paras(s["blocks"], 27)
            if tx:
                h = sum((1 + int(sum(len(r["t"]) for r in p["runs"]) * p["size"] * .5 / cw)) * p["size"] * 1.25 + p.get("after", 6) for p in tx) + 10
                items.append({"kind": "text", "x": x, "y": y[c], "w": cw, "h": h, "paras": tx})
                y[c] += h
            for b in s["blocks"]:
                if b["type"] == "fig":
                    w, h = office.png_size(b["png"])
                    ph = cw * h / w
                    items.append({"kind": "png", "x": x, "y": y[c], "w": cw, "h": ph, "data": b["png"], "alt": b["caption"]})
                    items.append({"kind": "text", "x": x, "y": y[c] + ph + 6, "w": cw, "h": 40, "paras": [{"runs": [{"t": b["caption"]}], "size": 19, "color": soft}]})
                    y[c] += ph + 60
            y[c] += 40
        return office.pptx([{"items": items}], (W, H))
    slides = [{"bg": "E4EFEE", "items": [{"kind": "text", "x": 70, "y": 170, "w": 820, "h": 200, "anchor": "ctr", "paras": [{"runs": [{"t": title}], "size": 38, "bold": True, "color": ink}]}]}]
    for s in secs:
        figs, tx = [b for b in s["blocks"] if b["type"] == "fig"], paras([b for b in s["blocks"] if b["type"] != "fig"], 20)
        n = 14 if any(b["type"] == "ref" for b in s["blocks"]) else 6
        chunks = [tx[i:i + n] for i in range(0, len(tx), n)] or [[]]
        for i, ch in enumerate(chunks):
            it = [{"kind": "text", "x": 50, "y": 34, "w": 860, "h": 50, "paras": [{"runs": [{"t": s["title"]}], "size": 28, "bold": True, "color": teal}]}]
            f = figs.pop(0) if figs and i == len(chunks) - 1 else None
            if f:
                w, h = office.png_size(f["png"])
                bw, bh = (520, 400) if ch else (860, 410)
                k = min(bw / w, bh / h)
                it.append({"kind": "png", "x": 910 - w * k if ch else 480 - w * k / 2, "y": 96 + (bh - h * k) / 2, "w": w * k, "h": h * k, "data": f["png"], "alt": f["caption"]})
            if ch:
                it.append({"kind": "text", "x": 50, "y": 100, "w": 310 if f else 860, "h": 400, "paras": ch})
            slides.append({"items": it})
        for f in figs:
            w, h = office.png_size(f["png"])
            k = min(860 / w, 420 / h)
            slides.append({"items": [{"kind": "png", "x": 480 - w * k / 2, "y": 50, "w": w * k, "h": h * k, "data": f["png"], "alt": f["caption"]}, {"kind": "text", "x": 50, "y": 490, "w": 860, "h": 30, "paras": [{"runs": [{"t": f["caption"]}], "size": 13, "color": soft}]}]})
    return office.pptx(slides)
