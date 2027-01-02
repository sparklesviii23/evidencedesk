"""Offline English measurement queries. Only emit plans that the fact evaluator can check."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from . import compiler, fact_query, facts

# Normalize the same way on both sides. Retain digits, decimal points, and short labels.
ALIASES = {
    "weigh": "weight",
    "weighed": "weight",
    "heavier": "weight",
    "lighter": "weight",
    "accurate": "accuracy",
    "average": "mean",
    "averaged": "mean",
    "means": "mean",
    "min": "minimum",
    "max": "maximum",
    "ages": "age",
    "items": "item",
    "days": "day",
    "observations": "count",
    "counted": "count",
    "anomalies": "anomaly",
    "detecting": "detection",
    "detector": "detection",
    "threatened": "threat",
    "chinese": "china",
    "emissions": "emission",
    "predicting": "prediction",
}
PHRASES = {
    r"u\.s": "us",
    r"greenhouse gas(?:es)?": "emission",
    r"standard deviations?": "sd",
    r"standard errors?": "se",
    r"confidence intervals?": "ci",
    r"p[\s-]*values?": "pvalue",
    r"sample size": "count",
    r"number of observations": "count",
    r"per year": "annual",
    r"percentage points?": "points",
}
FILLER = set(
    """
a an the and or as at by between for from in of on to with through under using after next that its it
is are has had have be do does did was were what's what how give show get find much many reported report
reports shown listed list recorded printed presented table study paper article analysis data dataset
database survey comparison model measure measured value values result reading observations available
score point points percentage sign number alone low high achieve reach covered method algorithm
content concentration group sample compared compare respectively than goes observed follow
""".split()  # noqa: SIM905
)
GLUE = set("a an as by in on at for of to with from is was were the and".split())  # noqa: SIM905
OPERATORS = set(
    """
absolute gap difference far apart higher greater larger lower smaller more less fewer exceed exceeded
beat lose lost going minus subtract add combined sum total ratio divide divided fraction times plus
width wide range upper limit bound interval spread
""".split()  # noqa: SIM905
)
UNSUPPORTED = re.compile(
    r"\b(?:why|explain|predict|prove|cause\w*|causal\w*|significan\w*|convert\w*|"
    r"adjusted for|percent(?:age)? (?!points?\b)|by what percent|change in percent|"
    r"not|except|excluding|without|or)\b",
    re.IGNORECASE,
)


def words(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    text = re.sub(r"'s\b", "", text)
    for pattern, sub in PHRASES.items():
        text = re.sub(r"\b" + pattern + r"\b", sub, text)
    terms = re.findall(r"\d+(?:\.\d+)?|[^\W_]+", text)
    return [
        ALIASES.get(
            w, w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith(("ss", "is", "us", "ies")) else w
        )
        for w in terms
    ]


def operation(q):
    """Use ordered contrasts for explicit direction and absolute gaps otherwise."""
    if (
        UNSUPPORTED.search(q)
        or q.count("?") > 1
        or re.search(r"\b(?:percent|percentage)\b(?!\s+points?)|(?:what|how much)\s*%", q, re.IGNORECASE)
    ):
        raise ValueError("ask for one descriptive measurement or contrast")

    def has(pattern):
        return re.search(r"\b(?:" + pattern + r")\b", q, re.IGNORECASE)

    # "Sum of squares", "ratio" and "range" can be measurement names.
    # An explicit subtraction takes precedence over those nouns.
    if has("minus"):
        if has("plus|divided by|subtract|added to") or len(re.findall(r"\bminus\b", q, re.IGNORECASE)) != 1:
            raise ValueError("use one operation per question")
        return "difference"
    if has("range|width|wide") and has("ci|confidence interval|interval"):
        return "interval"
    if has("range"):
        return "range"
    if has("ratio|divid(?:e|ed)|fraction|how many times"):
        return "ratio"
    if has("combined|add|sum|plus|in total"):
        return "sum"
    if has("subtract|lower|smaller|lighter|less|fewer") and has("from|than"):
        return "reverse"
    if has("beat|exceed(?:ed)?|lose|lost|heavier|higher|more|greater|larger"):
        return "difference"
    if has("gap|apart|absolute difference|difference between"):
        return "gap"
    return "lookup"


# Break only at operand boundaries. Repeated mentions of a shared measure collapse to one.
BOUNDARY = re.compile(r"\b(?:than|minus|from|beat|exceed(?:ed)?|and|to|by|plus)\b", re.IGNORECASE)


def segments(q, topic):
    # A study name can contain a row label, e.g. "income" in a paper about income.
    def strip_topic(m):
        phrase = set(words(m[0]))
        return " " if len(phrase & topic) >= 2 and not phrase - topic - FILLER else m[0]

    q = re.sub(
        r"\bin (?:the )?(?:(?!\bin\b)[^,?]){1,94}?\b(?:study|paper|article|survey|analysis|comparison|database|dataset|table|data|model)\b",
        strip_topic,
        q,
        flags=re.IGNORECASE,
    )
    return [set(words(chunk)) for chunk in BOUNDARY.split(q)]


def select(labels, chunks, title):
    """Resolve labels by their distinguishing words. Reject incompatible or tied mentions."""
    vocab = set().union(*labels.values())
    common = set.intersection(*labels.values()) if len(labels) > 1 else set()
    selected = []
    ambiguous = []
    for chunk in chunks:
        hits = (chunk & vocab) - common - GLUE
        if not hits:
            continue
        options = [i for i, terms in labels.items() if hits <= terms]
        if not options and hits & title and hits - title:
            options = [i for i, terms in labels.items() if hits - title <= terms]
            if options:
                # Preserve distinguishing words even if they also appear in the title.
                best = max(len(hits & labels[i]) for i in options)
                options = [i for i in options if len(hits & labels[i]) == best]
        if len(options) > 1:
            exact = [i for i in options if labels[i] - FILLER <= chunk]
            if len(exact) == 1:
                options = exact
            elif "alone" in chunk:
                options = [i for i in options if not any(labels[j] < labels[i] for j in options)]
        if not options:
            raise ValueError("conflicting labels")
        if len(options) > 1:
            ambiguous.append(set(options))
        if len(options) == 1 and options[0] not in selected:
            selected.append(options[0])
    if not selected or any(not group.intersection(selected) for group in ambiguous):
        raise ValueError("missing or ambiguous label")
    return selected


def parts(q, header, chunks, op):
    if op == "interval":
        return ["hi", "lo"]
    if re.search(r"±|\bspread\b", q, re.IGNORECASE):
        return ["spread"]
    if re.search(r"\b(?:CI|confidence interval)\b", q, re.IGNORECASE):
        if re.search(r"\b(lower|upper)\b", q, re.IGNORECASE):
            return ["lo" if "lower" in q.lower() else "hi"]
        raise ValueError("specify an interval bound or width")
    # Header like 'Nominal (usable) capacity' with two numbers per cell.
    inner = re.search(r"\(([^()]+)\)", header)
    if inner:
        alt = set(words(inner[1])) - FILLER
        outer = set(words(header[: inner.start()])) - FILLER
        if alt and not any(w.isdigit() or len(w) < 3 for w in alt):
            found = []
            for chunk in chunks:
                if alt <= chunk:
                    if outer and outer <= chunk and "fraction of" in q.casefold():
                        found.append("main")
                    found.append("second")
                elif outer and outer <= chunk:
                    found.append("main")
            if "second" in found:
                return list(dict.fromkeys(found))
    return ["main"]


def expression(r, c, p, op, q):
    if len(r) * len(c) * len(p) != (1 if op == "lookup" else 2):
        raise ValueError("specify one cell or two comparable measurements")
    addresses = [f"A{i}C{j}" + ("" if part == "main" else "." + part) for i in r for j in c for part in p]
    if op == "reverse" or (op == "ratio" and "fraction of" in q.casefold()):
        addresses.reverse()
    symbol = {"ratio": "/", "sum": "+"}.get(op, "-")
    return symbol.join(addresses), set(r)


QUOTED = re.compile(r'["“]([^"“”]+)["”]')
TITLE = re.compile(r'^\s*in (?:the (?:paper|study) titled )?["“]([^"“”]+)["”]\s*,\s*', re.IGNORECASE)


def exact_labels(t, labels, q, op):
    """Quoted labels must identify unique rows and headers literally, including signs and units."""
    if re.search(r"±|\b(?:spread|interval|bound|upper|lower)\b", q, re.IGNORECASE):
        raise ValueError("use unquoted wording for component selection")
    if set(words(q)) - FILLER - OPERATORS or op not in {
        "lookup",
        "difference",
        "reverse",
        "gap",
        "sum",
        "ratio",
    }:
        raise ValueError("use quoted labels for simple lookups and two-cell calculations")
    axes = [[row[0][0] for row in t["body"]], t["headers"]]
    chosen = [[], []]
    for label in labels:
        hits = [(a, i) for a, axis in enumerate(axes) for i, s in enumerate(axis, 1) if s == label]
        if len(hits) != 1:
            raise ValueError("quoted label missing or ambiguous")
        axis, i = hits[0]
        if i not in chosen[axis]:
            chosen[axis].append(i)
    if not all(chosen) or 1 in chosen[1]:
        raise ValueError("quote the row and measurement header separately")
    return expression(*chosen, ["main"], op, q)


def literal_plan(t, q, op):
    """Prefer complete labels to partial matches when the question supplies them.

    Only recognize non-overlapping whole phrases. Leave qualifiers and any
    unbound words to the ordinary parser. Never interpret a label as code.
    """
    labels = set(t["headers"][1:]) | {row[0][0] for row in t["body"]}
    spans = []
    for label in labels:
        if not label or label not in q or label.casefold() in GLUE:
            continue
        for match in re.finditer(r"(?<!\w)" + re.escape(label) + r"(?!\w)", q):
            spans.append((*match.span(), label))
    rest, selected, offset = [], [], 0
    for start, stop, label in sorted(spans, key=lambda span: (span[0], -span[1])):
        if start < offset:
            continue
        rest.append(q[offset:start])
        selected.append(label)
        offset = stop
    remainder = " ".join([*rest, q[offset:]])
    if not selected or operation(remainder) != op or set(words(remainder)) - FILLER - OPERATORS:
        raise ValueError("incomplete literal match")
    return exact_labels(t, selected, remainder, op)


def plan(t, q, op, topic):
    chunks = segments(q, topic)
    schema = facts.layout(t)
    rows = {i: set(words(s)) for i, s in schema["rows"].items()}
    columns = {j: set(words(h)) for j, h in schema["columns"].items() if j > 1}
    if not rows or not columns:
        raise ValueError("table has no selectable labels")
    terms = set(words(q))
    row_vocab, col_vocab = set().union(*rows.values()), set().union(*columns.values())
    unknown = terms - topic - row_vocab - col_vocab - set(words(t["headers"][0])) - FILLER - OPERATORS
    if unknown:
        raise ValueError("unmatched terms: " + ", ".join(sorted(unknown)))
    # Keep shared labels (e.g. 'effect') on the more specific axis.
    title = set(words(t["title"]))
    rchunks = [chunk - col_vocab if "through" in chunk else chunk for chunk in chunks]
    r = select(rows, rchunks, title)
    if len(r) == 3 and rows[r[0]] < rows[r[1]] and rows[r[0]] < rows[r[2]]:
        r = r[1:]
    covered = set.union(*(rows[i] for i in r))
    cchunks = [chunk - covered for chunk in chunks]
    if op == "range":
        cchunks = [{"maximum"}, {"minimum"}]
    c = select(columns, cchunks, title)
    p = parts(q, schema["columns"][c[0]], chunks, op)
    if "second" in p and not any("(" in row[c[0] - 1][0] for row in t["body"]):
        p = ["main"]
    if ("ci" in terms or op == "interval") and "ci" not in columns[c[0]]:
        raise ValueError("the measurement label does not identify a confidence interval")
    if op == "range" and len(c) != 2:
        raise ValueError("need both minimum and maximum")
    if any(w.isdecimal() for w in terms - covered - set.union(*(columns[j] for j in c)) - title):
        raise ValueError("unmatched numeric condition")
    return expression(r, c, p, op, q)


class Parser:
    """Reuse the snapshot's title and caption vocabulary for independent questions."""

    def __init__(self, db):
        self.db = db
        self.postings = defaultdict(list)
        self.topics = {}
        self.titles = defaultdict(list)
        for source, title, caption in db.execute(
            "SELECT source,title,caption FROM grids JOIN papers ON paper=id WHERE warning='' ORDER BY source"
        ):
            topic = set(words(title + " " + caption)) - FILLER
            self.topics[source] = topic
            self.titles[title.casefold()].append(source)
            for w in topic:
                self.postings[w].append(source)

    def candidates(self, q):
        scores = Counter()
        for term in sorted(set(words(q)) - FILLER - OPERATORS):
            sources = self.postings.get(term, [])
            weight = math.log1p(len(self.topics) / (1 + len(sources)))
            for source in sources:
                scores[source] += weight
        return scores.most_common(24)

    def answer(self, q):
        if not isinstance(q, str) or not q.strip() or len(q) > 1000:
            raise ValueError("use a non-empty English question up to 1000 characters")
        result = {"question": q, "value": None}
        try:
            title = TITLE.match(q)
            if title:
                candidates = [(s, 1) for s in self.titles.get(title[1].casefold(), ())]
                q = q[title.end() :]
            else:
                candidates = self.candidates(q)
            quoted = QUOTED.findall(q)
            request = QUOTED.sub(" ", q)
            op = operation(request)
            matches = []
            reason = "name the study topic and both measurement labels"
            for source, score in candidates:
                if score < candidates[0][1] * 0.4:
                    break
                t = facts.table(self.db, source)
                literal = False
                try:
                    if quoted:
                        expr, rows = exact_labels(t, quoted, request, op)
                    else:
                        try:
                            expr, rows = literal_plan(t, q, op)
                            literal = True
                        except ValueError:
                            expr, rows = plan(t, q, op, self.topics[source])
                except ValueError as e:
                    if source == candidates[0][0]:
                        reason = str(e)
                    continue
                labels = set().union(*(set(words(t["body"][i - 1][0][0])) for i in rows))
                specificity = len(labels & set(words(q)) - GLUE)
                rank = score if title or quoted else score + 2 * specificity
                matches.append((rank * (1.25 if literal else 1), t, expr, rows))
            if not matches:
                raise ValueError(reason)
            matches.sort(key=lambda hit: -hit[0])
            score, t, expr, rows = matches[0]
            if len(matches) > 1 and matches[1][0] >= 0.9 * score:
                raise ValueError("multiple plausible tables, specify the study and table topic")
            tables = {"A": t}
            answer = fact_query.calculate(self.db, tables, expr)
            if op == "gap" and answer["value"].startswith("-"):
                answer = fact_query.calculate(self.db, tables, "-".join(reversed(expr.split("-"))))
            ctx = fact_query.context(self.db, t, rows, all_qualifications=True)
            ctx["title"] = t["title"]
            ctx["headers"] = t["headers"]
            ctx["checks"][0] = (
                "Rounded cells can yield residuals. Descriptive contrasts cannot establish causation or statistical significance. Check the methods and population."
            )
            if not answer["unit"] or any(not x["unit"] for x in answer["evidence"]):
                ctx["checks"].append(
                    "A unit was not resolved. Check the printed labels and footnotes before interpreting the result."
                )
            return {**result, **answer, "operation": op, "context": ctx}
        except ValueError as e:
            return {**result, "unresolved": str(e)}


def ask(path, question, batch, out):
    questions = json.loads(Path(batch).read_text(encoding="utf-8")) if batch else [question]
    if not isinstance(questions, list) or not 1 <= len(questions) <= 10000:
        raise ValueError("use a JSON array of 1–10,000 questions")
    with facts.connect(path) as db:
        parser = Parser(db)
        answers = [parser.answer(q) for q in questions]
    summary = {
        "total_tokens": 0,
        "model_calls": 0,
        "questions": len(questions),
        "answered": sum(a["value"] is not None for a in answers),
    }
    payload = {**summary, "answers": answers}
    if not out:
        return payload
    with compiler._create(out) as f:
        f.write(compiler.compact(payload).encode())
    return summary
