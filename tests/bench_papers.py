"""Generate PDFs and measure returned text, not model billing. Run with tiktoken installed."""
import argparse
import json
import re
import os
import statistics
import tempfile
import time

import pymupdf
import tiktoken

from evidencedesk import agent, fulltext, papers, service
from evidencedesk.adapters.base import empty_record
from evidencedesk.dedup import Deduper
from evidencedesk.engine import store_record


def corpus(db, review):
    markers = ["amber", "indigo", "silver", "violet", "crimson", "turquoise"]
    cases = []
    for i, marker in enumerate(markers):
        record = empty_record("invented", str(i))
        record.update(title=f"{marker.capitalize()} bridge {i} inspection", year=2010+i)
        report = Deduper(db, review).attach(store_record(db, review, record)[0])["report_id"]
        target = f"{marker} gauge"
        answer = f"{target} recorded {13+i} mm"
        doc = pymupdf.open()
        for page in range(1, 9):
            paragraphs = []
            for j in range(10):
                paragraphs.append(f"Station {page}.{j} was inspected by the crew after sunrise. The loading conditions "
                                  "were comparable to those of the previous field visit. A standard gauge was used "
                                  "as a control for the duration of this calibration.")
                if page == 2+i and j == 4:
                    paragraphs.append(f"The {answer} of deflection after the second load was applied.")
            rest = doc.new_page().insert_textbox((42, 42, 545, 800), " ".join(paragraphs), fontsize=10)
            assert rest >= 0
        data = doc.tobytes()
        doc.close()
        fulltext.upload(db, review, report, "bridge.pdf", data, "upload", "fixture")
        cases.append((report, target, answer))
    return cases


def benchmark():
    enc = tiktoken.get_encoding("o200k_base")
    db = service.db()
    review = service.create_review("Simulated measurements")["review_id"]
    cases = corpus(db, review)
    print(papers.scan(db, review))
    methods = {
        "whole known PDF": lambda i, q: "\n".join(s["text"] for s in fulltext.segments(db, i)),
        "read known report, exact regex": lambda i, q: agent.read(i, find=q),
        "find across review, default": lambda i, q: agent.find(q, review),
        "find across review, limit=1": lambda i, q: agent.find(q, review, limit=1),
        "paper across review, default": lambda i, q: agent.paper(review, q),
        "paper across review, limit=1": lambda i, q: agent.paper(review, q, limit=1),
    }
    for method, run in methods.items():
        durations, counts, found = [], [], 0
        for report, target, answer in cases:
            start = time.perf_counter()
            result = run(report, target)
            durations.append((time.perf_counter() - start) * 1000)
            counts.append(len(enc.encode_ordinary(result)))
            found += answer in result
        print(json.dumps(dict(method=method, hits=found, tokens=sum(counts),
                              median_tokens=statistics.median(counts), median_ms=round(statistics.median(durations), 2))))


    # Hold the information request fixed. Vary batching and sentence selection.
    batch = {
        "six keyword calls": [{"query": q, "limit": 1} for _, q, _ in cases],
        "one keyword call": [{"query": "gauge recorded", "limit": 10, "budget": 8000}],
        "one literal template": [{"select": "gauge recorded {n} mm", "limit": 10}],
    }
    for method, calls in batch.items():
        args = [{"review_id": review, **call} for call in calls]
        times = []
        for _ in range(10):
            start = time.perf_counter()
            answers = [agent.paper(**request) for request in args]
            times.append((time.perf_counter() - start) * 1000)
        hits = sum(any(expected in answer for answer in answers) for _, _, expected in cases)
        inputs = sum(len(enc.encode_ordinary(json.dumps(a, separators=(",", ":")))) for a in args)
        outputs = sum(len(enc.encode_ordinary(a)) for a in answers)
        print(json.dumps(dict(method=method, hits=hits, calls=len(calls), argument_tokens=inputs,
                              reply_tokens=outputs, median_ms=round(statistics.median(times), 2))))
    with papers.library(review) as lib:
        rows = list(lib.matches("gauge recorded {n} mm"))
        assert len(rows) == len(cases)
        assert [x.number for x in rows] == list(range(13, 19))
        print("Local Python", len(rows), "numbers with references.", lib.count("gauge recorded"))


def web_benchmark():
    # Keep prompts, scoring and the expansion rule visible. Do not print or distribute the paper.
    enc = tiktoken.get_encoding("o200k_base")
    os.environ.update(EVIDENCEDESK_WEB_PROVIDER="direct", EVIDENCEDESK_WEB_HOSTS="arxiv.org", EVIDENCEDESK_OFFLINE="0")
    review = service.create_review("Public page test")["review_id"]
    agent.page(review, "https://arxiv.org/html/2307.03172v3")
    os.environ["EVIDENCEDESK_OFFLINE"] = "1"
    report = service.db().one("SELECT id FROM reports WHERE review_id=?", (review,))["id"]
    source = "\n".join(s["text"] for s in fulltext.segments(service.db(), report))
    print("Web extract tokens", len(enc.encode_ordinary(source)))
    cases = [("NaturalQuestions historical", "2655"),
             ("unique randomly generated", "UUIDs"),
             ("distractor fine tuned", "Contriever")]
    for method in ["read", "find", "paper"]:
        counts, found, extra = [], 0, 0
        for query, answer in cases:
            if method == "read":
                result = agent.read(report, find=query.split()[0])
            elif method == "find":
                result = agent.find(query, review)
            else:
                result = agent.paper(review, query)
            counts.append(len(enc.encode_ordinary(result)))
            # The known answer is a test oracle. A live agent has to decide whether it needs context.
            if method == "paper" and answer.lower() not in result.lower():
                match = re.search(r"\d+\.\d+\.[0-9a-f]{12}", result)
                if match:
                    extra += 1
                    result = agent.paper(review, ref=match[0])
                    counts.append(len(enc.encode_ordinary(result)))
            found += answer.lower() in result.lower()
        print(json.dumps(dict(method=method, hits=found, tokens=sum(counts), calls=len(counts), context_calls=extra)))

    # A separate, format-specific task. This string pattern assumes the paper calls them queries.
    specific = agent.paper(review, select="{n} queries", limit=1)
    print(json.dumps(dict(method="known wording, query count only", hit="2655" in specific,
                          tokens=len(enc.encode_ordinary(specific)))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--web", action="store_true", help="also fetch a public arXiv article over HTTPS")
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory() as d:
        os.environ.update(EVIDENCEDESK_HOME=d, EVIDENCEDESK_NO_KEYRING="1", EVIDENCEDESK_OFFLINE="1")
        benchmark()
        if opts.web:
            web_benchmark()
