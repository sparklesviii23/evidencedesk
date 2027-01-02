"""Cheap bibliographic checks. Cache registry evidence, never a verdict on a study."""
from __future__ import annotations

import html
import json
import os
import re
import time
import unicodedata
from urllib.parse import quote

import httpx
from rapidfuzz.fuzz import ratio

from . import claims, ledger
from .adapters.europepmc import BASE
from .http import RetryPolicy, SourceError, request

BY = "EvidenceDesk citation check"
DAY = 86400
NOTICE = {"retraction": "retraction", "withdrawal": "withdrawal",
          "expression-of-concern": "concern", "correction": "correction",
          "erratum": "correction", "corrigendum": "correction", "reinstatement": "reinstatement",
          "partial-retraction": "partial-retraction", "removal": "removal"}


def _title(s):
    s = html.unescape(re.sub(r"<[^>]*>", "", s or ""))
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", s).casefold()))


def _lookup(key):
    source, ident = key.split(":", 1)
    options = dict(expect_json=True, policy=RetryPolicy(attempts=1), deadline=3, follow_redirects=False)
    if source == "pmid":
        r = request("GET", BASE + "search", source="europepmc", per_sec=5, **options,
                    params={"query": f"EXT_ID:{ident} AND SRC:MED", "format": "json", "pageSize": 1})
        data = r.json()
        if data.get("hitCount") == 0:
            return {"state": "not-found"}
        item = data["resultList"]["result"][0]
        if str(item["id"]) != ident or item["source"] != "MED":
            raise ValueError("unexpected PMID")
        return {"state": "found", "title": item.get("title"), "doi": item.get("doi")}
    r = request("GET", "https://api.crossref.org/works/" + quote(ident, safe="/"),
                source="crossref", per_sec=3, **options)
    m = r.json()["message"]
    if m["DOI"].lower() != ident:
        raise ValueError("unexpected DOI")
    notices = []
    # update-to points at the *original* from a notice. Only updated-by applies here.
    for u in m.get("updated-by") or []:
        kind = re.sub(r"[ _]+", "-", u.get("type", "").lower())
        if kind in NOTICE:
            notices.append([NOTICE[kind], u.get("DOI") or u.get("URL") or "", u.get("source") or "Crossref"])
    return {"state": "found", "title": (m.get("title") or [""])[0], "notices": notices}


def _cached(db, key, refresh=False):
    row = db.one("SELECT * FROM citation_cache WHERE identifier=?", (key,))
    old = json.loads(row["payload"]) if row else {}
    now = int(time.time())
    offline = os.getenv("EVIDENCEDESK_OFFLINE") == "1"
    if row and (offline or (not refresh and now < row["checked"] + old["ttl"])):
        return {**old, "stale": now >= row["checked"] + old["ttl"]}
    if offline:
        return {"state": "offline"}
    try:
        data = _lookup(key)
    except (SourceError, httpx.HTTPError, ValueError, IndexError, KeyError, TypeError, AttributeError) as e:
        if isinstance(e, SourceError) and e.kind == "not_found" and key.startswith("doi:"):
            data = {"state": "not-found"}
        else:
            data = {"state": "unavailable"}
    data.update(checked=now, ttl={"found": 7 * DAY, "not-found": DAY, "unavailable": 300}[data["state"]])
    # A failed refresh cannot clear a previously observed publisher notice.
    if data["state"] != "found":
        data["notices"] = old.get("notices", [])
    db.x("INSERT OR REPLACE INTO citation_cache VALUES (?,?,?)", (key, now, json.dumps(data)))
    return data


def _doi(s):
    s = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", (s or "").strip().lower())
    if (re.fullmatch(r"10\.[0-9]{4,9}/[^\s?#\\]{1,400}", s)
            and not set(s.split("/")) & {".", ".."}):
        return s


def _metadata(db, report, refresh):
    doi, pmid = _doi(report["doi"]), str(report["pmid"] or "")
    detail = {}
    if not doi and re.fullmatch(r"[1-9][0-9]{0,8}", pmid):
        detail = _cached(db, "pmid:" + pmid, refresh)
        doi = _doi(detail.get("doi"))
    if doi:
        detail = _cached(db, "doi:" + doi, refresh)
    return doi, pmid, detail


def inspect_many(db, reports, refresh=False):
    """Overlap cold network requests under the shared per-source rate limits. Log changes in order."""
    from concurrent.futures import ThreadPoolExecutor
    reports = list(reports)
    if len(reports) <= 1 or os.getenv("EVIDENCEDESK_OFFLINE") == "1":
        return {r["id"]: inspect_report(db, r, refresh) for r in reports}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = pool.map(lambda r: _metadata(db, r, refresh), reports)
        return {r["id"]: _evaluate(db, r, *meta) for r, meta in zip(reports, results)}


def inspect_report(db, report, refresh=False):
    """Never upload titles or text. Check the paper on read without calling a model."""
    return _evaluate(db, report, *_metadata(db, report, refresh))


def _evaluate(db, report, doi, pmid, detail):
    rid, rep = report["review_id"], report["id"]
    ref = f"RPT-{rep}"
    issues = {}
    if report["doi"] and not _doi(report["doi"]):
        issues["invalid-doi"] = ("Check DOI syntax", str(report["doi"])[:450])
    registry, identifier = ("Crossref", doi) if doi else ("Europe PMC", pmid)
    status = detail.get("state", "no-id")
    if status == "not-found":
        issues["unresolved"] = (f"Identifier not found in {registry}", identifier)
    title = detail.get("title") or ""
    if not isinstance(title, str):
        title = ""
    left, right = _title(report["title"]), _title(title)
    match = "unknown"
    if left and right:
        similarity = ratio(left, right)
        # A near-identical string can still name a different experiment or cohort.
        sensitive = r"\b(?:\d+|no|not|without)\b"
        same_details = re.findall(sensitive, left) == re.findall(sensitive, right)
        match = "match" if left == right else "similar" if similarity >= 90 and same_details else "different"
        if match == "different":
            issues["title-mismatch"] = (f"Title differs from {registry}", f"{identifier} | {title[:500]}")
    for kind, notice, source in detail.get("notices", []):
        text = f"{source} | {identifier} updated by {notice}"
        issues[kind] = (f"Crossref lists a {kind.replace('-', ' ')} notice",
                        (issues[kind][1] + "\n" if kind in issues else "") + text)
    if db.one("""SELECT 1 FROM records r JOIN record_report rr ON rr.record_id=r.id
                 WHERE rr.report_id=? AND r.pub_types_json LIKE '%"Retracted Publication"%'""", (rep,)):
        issues.setdefault("retraction", ("Imported record marked Retracted Publication", ref))
    if re.match(r"^\s*(?:\[retracted\]|retracted\s*:)", report["title"] or "", re.I):
        issues.setdefault("retracted-label", ("Title marked retracted", report["title"][:500]))
    # Preserve the distinction between an author's correction and a retraction.
    prefix = f"citation:{ref}:"
    with db.conn() as con:
        if not con.in_transaction:
            con.execute("BEGIN IMMEDIATE")
        existing = {x["key"][len(prefix):]: x for x in db.q(
            "SELECT * FROM flags WHERE review_id=? AND found_by=? AND key LIKE ?", (rid, BY, prefix + "%"))}
        # Offline restores and failed lookups must retain earlier warnings, including on the agent surface.
        gone, retained = [], []
        for k, x in existing.items():
            if k in issues or x["status"] != "open":
                continue
            can_clear = status == "found" and not detail.get("stale")
            if k == "title-mismatch":
                can_clear = can_clear and match != "unknown"
            if k in NOTICE.values():
                can_clear = can_clear and bool(doi)
            if can_clear:
                gone.append(x)
            else:
                retained.append(k)
        changed = {k: v for k, v in issues.items() if k not in existing or existing[k]["status"] == "gone"
                   or (existing[k]["status"] == "open" and existing[k]["detail"] != v[1])}
        if changed or gone:
            with ledger.event(db, "check_citation", rid, {"report": ref, "registry": registry}, actor="system"):
                for x in gone:
                    db.update("flags", x["id"], {"status": "gone"})
                for k, (label, why) in changed.items():
                    severity = "serious" if k in {"retraction", "withdrawal", "concern", "partial-retraction"} else "look"
                    claims.add_flag(db, rid, k, label, [ref], BY, detail=why, severity=severity, key=prefix + k)
    return dict(report=ref, registry=registry if detail else None, identifier=identifier or None, state=status,
                title=match, updates="checked" if doi and status == "found" else "unknown",
                checked=detail.get("checked"), stale=bool(detail.get("stale")), flags=list(issues) + retained)


def label(result):
    tags = list(result["flags"])
    if result["state"] != "found":
        tags.append(result["state"])
    else:
        tags.append(f"{result['registry']} title:{result['title']}")
        if result["updates"] == "unknown":
            tags.append("updates unknown")
    if result["stale"]:
        tags.append("stale")
    return ", ".join(tags)
