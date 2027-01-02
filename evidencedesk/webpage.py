"""Operator-enabled, single-page article intake. Never give an agent a generic HTTP client."""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import socket
from urllib.parse import urlsplit

import httpx
from lxml import html

from . import credentials, engine, fulltext, integrity, ledger
from .adapters.base import empty_record, norm_doi
from .dedup import Deduper
from .http import USER_AGENT, RateLimiter

_limiter = RateLimiter()
MAX_BYTES = 4_000_000


def _allowed(url):
    u = urlsplit(url)
    hosts = {s.strip().lower() for s in os.getenv("EVIDENCEDESK_WEB_HOSTS", "").split(",")}
    if (len(url) > 1600 or u.scheme != "https" or not u.hostname or u.netloc.lower() != u.hostname
            or u.hostname not in hosts or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", u.hostname)
            or re.search(r"[\s\\?#\x00-\x1f]", url) or u.path.lower().endswith(".pdf")):
        raise ValueError("use an allowed public HTTPS article URL without credentials, port, query or fragment")
    return u.hostname


def _fetch(url, host, provider):
    headers = {"User-Agent": USER_AGENT}
    target, method, body = url, "GET", None
    if provider == "firecrawl":
        key = credentials.get("firecrawl", "api_key")
        if not key:
            raise ValueError("configure a Firecrawl key first")
        headers["Authorization"] = "Bearer " + key
        target, method = "https://api.firecrawl.dev/v2/scrape", "POST"
        body = {"url": url, "formats": ["markdown"], "onlyMainContent": True, "proxy": "basic",
                "storeInCache": False, "maxAge": 0, "parsers": []}
    elif provider != "direct":
        raise ValueError("unknown web provider")
    _limiter.wait(host, 1)
    try:
        # The allowlist must contain trusted publisher domains only. Do not follow redirects
        # with a browser cookie jar or forward service credentials to the requested host.
        answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        if not answers or any(not ipaddress.ip_address(a[4][0]).is_global for a in answers):
            raise ValueError("not a public article host")
        with httpx.stream(method, target, headers=headers, json=body, timeout=30, follow_redirects=False) as r:
            if r.status_code != 200:
                raise ValueError(f"{provider} returned HTTP {r.status_code}. Check access or use the canonical URL.")
            if provider == "direct" and "text/html" not in r.headers.get("content-type", ""):
                raise ValueError("expected an HTML article")
            data = bytearray()
            for chunk in r.iter_bytes(65536):
                if len(data) + len(chunk) > MAX_BYTES:
                    raise ValueError("page too large")
                data.extend(chunk)
            return bytes(data)
    except (OSError, httpx.HTTPError):
        raise ValueError("article provider unavailable") from None


def _article(data, provider, host):
    if provider == "firecrawl":
        obj = json.loads(data)
        item = obj.get("data") or {}
        meta = item.get("metadata") or {}
        if not obj.get("success") or meta.get("statusCode") != 200:
            raise ValueError("provider could not read this article")
        if meta.get("url") and _allowed(meta["url"]) != host:
            raise ValueError("unexpected article host")
        return meta.get("title"), norm_doi(meta.get("citation_doi")), item.get("markdown")
    doc = html.fromstring(data, parser=html.HTMLParser(no_network=True, encoding="utf-8"))
    for unwanted in doc.xpath("//script|//style|//nav|//footer|//aside|//form|//noscript|//*[@hidden]"):
        unwanted.drop_tree()

    def first(xpath):
        return next((s.strip() for s in doc.xpath(xpath) if s.strip()), None)

    title = first('//meta[@name="citation_title"]/@content') or first("//title/text()") or first("//h1/text()")
    doi = norm_doi(first('//meta[@name="citation_doi"]/@content'))
    roots = doc.xpath("//article") or doc.xpath("//main") or doc.xpath('//*[@role="main"]')
    if not roots:
        raise ValueError("no main article element found")
    root = max(roots, key=lambda x: len(x.text_content()))
    parts = root.xpath(".//p|.//h2|.//h3|.//figcaption|.//tr|.//blockquote[not(.//p)]")
    return title, doi, "\n\n".join(" ".join(el.text_content().split()) for el in parts)


def capture(db, review, url):
    if not db.one("SELECT 1 FROM reviews WHERE id=?", (review,)):
        raise ValueError("review not found")
    host = _allowed(url)
    uid = hashlib.sha256(url.encode()).hexdigest()
    prior = db.one("""SELECT rr.report_id FROM records r JOIN record_report rr ON rr.record_id=r.id
                      JOIN files f ON f.report_id=rr.report_id JOIN text_extractions t ON t.file_id=f.id
                      WHERE r.review_id=? AND r.source='web' AND r.source_record_id=? AND f.origin_url=?
                      AND t.status='ok'""", (review, uid, url))
    if prior:
        return f"RPT-{prior['report_id']} cached web extract. May be incomplete."
    if os.getenv("EVIDENCEDESK_OFFLINE") == "1":
        raise ValueError("web intake disabled offline")
    provider = os.getenv("EVIDENCEDESK_WEB_PROVIDER", "direct")
    title, doi, text = _article(_fetch(url, host, provider), provider, host)
    if not title or not text or len(text.strip()) < 120:
        raise ValueError("too little article text. Try the publisher API or import a permitted copy.")
    record = empty_record("web", uid)
    record.update(title=title[:1000], doi=doi, url=url, report_kind="other", raw={"provider": provider})
    with ledger.event(db, "capture_page", review, {"url": url, "provider": provider}), db.conn():
        rec, _ = engine.store_record(db, review, record)
        rep = Deduper(db, review).attach(rec)["report_id"]
        # A page may be a preview. Do not advance full-text screening status.
        name = f"web-{host}-{uid[:8]}.txt"
        fid = fulltext.save_file(db, review, rep, ("Web extract\n\n" + text).encode(), name, "web",
                                 "text/plain", provider, url, original_name=name)
        if fulltext.extract(db, review, rep, fid)["status"] != "ok":
            raise ValueError("unreadable article")
    row = db.one("SELECT * FROM reports WHERE id=?", (rep,))
    check = integrity.inspect_report(db, row)
    return f"RPT-{rep} web extract, may be incomplete. {integrity.label(check)}. Use paper({review}, report_id={rep})."
