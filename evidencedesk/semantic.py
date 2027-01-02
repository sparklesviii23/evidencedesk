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
    "women": "female",
    "men": "male",
    "females": "female",
    "males": "male",
    "sensitive": "sensitivity",
    "yr": "year",
    "yrs": "year",
    "years": "year",
    "percentages": "percentage",
    "taller": "height",
    "older": "age",
    "younger": "age",
    "weighs": "weight",
    "kilograms": "kg",
    "kilogram": "kg",
    "centimeters": "cm",
    "centimetres": "cm",
    "millimeters": "mm",
    "millimetres": "mm",
    "highest": "maximum",
    "lowest": "minimum",
    "largest": "maximum",
    "smallest": "minimum",
    "batteries": "battery",
    "used": "use",
    "followed": "follow",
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
    r"(test|training|validation|holdout) (?:data ?set|set)": r"\1 dataset",
    r"body mass index": "bmi",
    r"area under the (?:roc )?curve": "auc",
    r"interquartile range": "iqr",
    r"true positive rate": "sensitivity",
    r"true negative rate": "specificity",
    r"how tall": "what height",
    r"how old": "what age",
    r"sample count": "count",
    r"pulses? per minute|beats per minute": "bpm",
}
FILLER = set(
    """
a an the and or as at by between for from in of on to with through under using after next that its it
is are has had have be do does did was were what's what how give show get find much many reported report
reports shown listed list recorded printed presented table study paper article analysis data dataset
database survey comparison model measure measured value values result reading observations available
score point points percentage sign number alone low high achieve reach covered method algorithm
content concentration group sample compared compare respectively than goes observed follow
calculate compute obtain tell me show find recorded measurement read indicate use given column row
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
    # Keep group names such as 2A intact. Splitting them loses A as an article.
    terms = re.findall(r"\d+\.\d+|[^\W_]+", text)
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
    if has("add|sum|plus|in total"):
        return "sum"
    if has("subtract|lower|smaller|lighter|less|fewer|younger") and has("from|than"):
        return "reverse"
    if has("beat|exceed(?:ed)?|lose|lost|heavier|higher|more|greater|larger|older|taller"):
        return "difference"
    if has("gap|apart|absolute difference|difference between"):
        return "gap"
    if (
        has("combined")
        and has("and")
        and not has(r"combined(?:\s+[\w-]+){0,6}\s+(?:trial|paper|study|analysis|survey|article)")
    ):
        return "sum"
    return "lookup"


# Break only at operand boundaries. Repeated mentions of a shared measure collapse to one.
BOUNDARY = re.compile(r"\b(?:than|minus|from|beat|exceed(?:ed)?|and|to|by|plus)\b", re.IGNORECASE)


def segments(q, topic):
    # A study name can contain a row label, e.g. "income" in a paper about income.
    def strip_topic(m):
        phrase = set(words(m[0]))
        return " " if len(phrase & topic) >= 2 and not phrase - topic - FILLER else m[0]

    q = re.sub(
        r"\bin the [^,?]{1,60}?\b(?:study|paper|article|survey|analysis) (?:on|of|about) [^,?]{1,70}(?=,|\?|$)",
        strip_topic,
        q,
        flags=re.IGNORECASE,
    )
    q = re.sub(
        r"\bin (?:the )?(?:(?!\bin\b)[^,?]){1,94}?\b(?:study|paper|article|survey|analysis|comparison|review|database|dataset|table|data|model)\b",
        strip_topic,
        q,
        flags=re.IGNORECASE,
    )
    return [set(words(chunk)) for chunk in BOUNDARY.split(q)]


def select(labels, chunks, title, *, pair=False, trace=None, names=None):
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
            exact = [i for i in options if labels[i] - GLUE <= chunk]
            if not exact and names:
                # The layout can append values from other columns to a row
                # name. Use the actual stub to break prefix ties, never a value.
                exact = [i for i in options if names[i] - GLUE == hits]
            if len(exact) == 1:
                options = exact
            elif "alone" in chunk:
                options = [i for i in options if not any(labels[j] < labels[i] for j in options)]
        if not options:
            raise ValueError("conflicting labels")
        if len(options) > 1 and pair:
            # "Women and men with pain" shares a qualifier across the two groups.
            # Require both parallel labels to exist with exactly that qualifier.
            for other in chunks:
                context = (other & vocab) - common - GLUE
                if not (context - hits and hits - context):
                    continue
                parallels = [label for label in labels.values() if context <= label]
                if len(parallels) != 1:
                    continue
                other_label = parallels[0]
                parallel = [
                    i
                    for i in options
                    if labels[i] - hits <= other_label
                    and context & (labels[i] - hits)
                    and other_label - labels[i] <= context
                ]
                if len(parallel) == 1:
                    options = parallel
                    if trace is not None:
                        trace.append(
                            "Shared group qualifier: " + " ".join(sorted(context & labels[parallel[0]]))
                        )
                    break
        if len(options) > 1:
            ambiguous.append(set(options))
        if len(options) == 1 and options[0] not in selected:
            selected.append(options[0])
    if not selected and len(ambiguous) > 1:
        common_options = set.intersection(*ambiguous)
        if len(common_options) == 1:
            selected = list(common_options)
            if trace is not None:
                trace.append("Matched the shared measurement and condition across both operands")
    if not selected and not ambiguous:
        # A complete short label ("Rank") may be shared by every longer
        # label ("Average rank"). Require a unique exact, non-generic name.
        mentioned = set.union(*chunks) & vocab - GLUE
        if mentioned - FILLER:
            exact = [i for i, label in labels.items() if label - GLUE == mentioned]
            if len(exact) == 1:
                selected = exact
                if trace is not None:
                    trace.append("Matched the complete short label")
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
    if re.search(r"±|\b(?:spread|interval|bound|upper|lower|after|low|high)\b", q, re.IGNORECASE):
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


def statistic(t, requested, trace):
    """A table-wide note may define a statistic omitted from the headers."""
    if not requested:
        return "main"
    note = re.sub(r"\s+", " ", t["notes"]).casefold()
    if not note or re.search(r"\b(?:except for|only for|instead of|not reported)\b", note):
        raise ValueError("no table-wide definition of the requested statistic")
    named = set(words(note))
    center = named & {"mean", "median"}
    if len(center) != 1 or not requested <= named:
        raise ValueError("conflicting or missing statistic in table notes")
    if not re.search(
        r"(?:presented|reported|expressed|shown|given|displayed|summari[sz]ed) (?:as|using)|(?:^|\b)(?:mean|median)s? *(?:±|\(|\[)",
        note,
    ):
        raise ValueError("missing statistical convention in table notes")
    spreads = requested & {"sd", "se"}
    if spreads and ("±" not in note or named & {"sd", "se"} != spreads or len(spreads) != 1):
        raise ValueError("table does not identify a unique spread")
    trace.append("Table footnote: " + ", ".join(sorted(requested)))
    return "spread" if spreads else "main"


def plan(t, q, op, topic, trace=None):
    trace = [] if trace is None else trace
    chunks = segments(q, topic)
    schema = facts.layout(t)
    terms = set(words(q))

    def label(s):
        if not any(w.isdecimal() for w in terms):
            s = re.sub(r"\(\s*n\s*=\s*[\d,]+\s*\)", "", s, flags=re.IGNORECASE)
        return set(words(s))

    rows = {i: label(s) for i, s in schema["rows"].items()}
    columns = {j: label(h) for j, h in schema["columns"].items() if j > 1}
    if not rows or not columns:
        raise ValueError("table has no selectable labels")
    row_vocab, col_vocab = set().union(*rows.values()), set().union(*columns.values())
    unknown = terms - topic - row_vocab - col_vocab - set(words(t["headers"][0])) - FILLER - OPERATORS
    if "count" in unknown and terms & row_vocab & {"tp", "tn", "fp", "fn"}:
        unknown.remove("count")
    unbound = (set.union(*chunks) & {"after", "before", "low", "high"}) - row_vocab - col_vocab
    if "±" in q:
        unbound.discard("after")
    if "minimum" in terms:
        unbound.discard("low")
    if "maximum" in terms:
        unbound.discard("high")
    if unbound:
        raise ValueError("unmatched measurement condition")
    requested = (set.union(*chunks) & {"mean", "median", "sd", "se"}) - row_vocab - col_vocab
    # "SE" can also be a model prefix. Never expand an explicit row or column label.
    unknown -= requested
    if unknown:
        raise ValueError("unmatched terms: " + ", ".join(sorted(unknown)))
    convention = statistic(t, requested, trace)
    # Keep shared labels (e.g. 'effect') on the more specific axis.
    title = set(words(t["title"]))
    rchunks = [chunk - col_vocab if "through" in chunk else chunk for chunk in chunks]
    pair = op in {"ratio", "sum", "difference", "reverse", "gap"}
    names = {i: label(row[0][0]) for i, row in enumerate(t["body"], 1)}
    r = select(rows, rchunks, title, pair=pair, trace=trace, names=names)
    if len(r) == 3 and rows[r[0]] < rows[r[1]] and rows[r[0]] < rows[r[2]]:
        r = r[1:]
    covered = set.union(*(rows[i] for i in r))
    cchunks = [chunk - covered for chunk in chunks]
    if op == "ratio" and re.search(r"\bratio of\b", q, re.IGNORECASE):
        cchunks = [chunk - {"ratio"} if chunk & (col_vocab - {"ratio"}) else chunk for chunk in cchunks]
    if op == "range":
        cchunks = [{"maximum"}, {"minimum"}]
    c = select(columns, cchunks, title, pair=pair, trace=trace)
    p = parts(q, schema["columns"][c[0]], chunks, op)
    if convention == "spread":
        if p != ["main"]:
            raise ValueError("conflicting component requests")
        p = ["spread"]
    if "second" in p and not any("(" in row[c[0] - 1][0] for row in t["body"]):
        p = ["main"]
    if ("ci" in terms or op == "interval") and "ci" not in columns[c[0]]:
        raise ValueError("the measurement label does not identify a confidence interval")
    if op == "range" and len(c) != 2:
        raise ValueError("need both minimum and maximum")
    if any(w.isdecimal() for w in terms - covered - set.union(*(columns[j] for j in c)) - title):
        raise ValueError("unmatched numeric condition")
    return expression(r, c, p, op, q)


SCOPE = re.compile(r'\b(?:in|using|from) the ((?:(?!\bin\b)[^,?"“]){2,85}?) table\b', re.IGNORECASE)
DESCRIPTOR = re.compile(
    r"^(?:type of |type$|group$|arm$|condition$|setting$|dataset$|configuration$|feature set$|treatment$)",
    re.IGNORECASE,
)
CONDITION = re.compile(
    r"\b(?:train(?:ing)?|test(?:ing)?|validation|holdout|baseline|before|after|follow.up|pre|post|adjusted|unadjusted)\b",
    re.IGNORECASE,
)


def scope_rows(t):
    """Some tables assign different cohorts or feature sets to each column."""
    for row in t["body"]:
        cells = [c[0] for c in row]
        if (
            DESCRIPTOR.match(cells[0])
            and len(set(cells[1:])) > 1
            and all(re.search(r"[^\W\d_]", s) for s in cells[1:])
        ):
            yield cells


def check_scope(t, q, expr):
    """An explicit table topic also constrains each requested column."""
    for match in SCOPE.finditer(q):
        requested = set(words(match[1])) - GLUE
        columns = [int(c) for c in re.findall(r"C(\d+)", expr)]
        for row in scope_rows(t):
            mask = [requested <= set(words(v)) for v in row[1:]]
            if any(mask) and not all(mask):
                if not all(mask[c - 2] for c in columns):
                    raise ValueError("the column describes a different condition")
                return True
    return False


def scoped_question(t, q, trace):
    """Check a named table against its own caption before binding cells."""

    def narrow(m):
        requested = set(words(m[1])) - GLUE
        if not requested:
            return m[0]
        caption = set(words(t["caption"]))
        if requested <= caption:
            trace.append("Caption: " + m[1])
            return " "
        # A phrase may describe the article, e.g. "the Northern China table".
        if requested <= caption | set(words(t["title"])):
            return m[0]
        raise ValueError("table topic does not match the caption")

    return SCOPE.sub(narrow, q)


class Parser:
    """Reuse the snapshot's title and caption vocabulary for independent questions."""

    def __init__(self, db):
        self.db = db
        self.postings = defaultdict(list)
        self.topics = {}
        self.titles = defaultdict(list)
        self.axes = None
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

    def label_candidates(self, q):
        """Recover distinctive row and header names absent from titles and captions."""
        terms = set(words(q)) - FILLER - OPERATORS
        if len(terms) < 2:
            return []
        if self.axes is None:
            self.axes = []
            for source, body, headers in self.db.execute(
                "SELECT source,body,headers FROM grids WHERE warning='' ORDER BY source"
            ):
                rows = set(words(" ".join(row[0][0] for row in json.loads(body))))
                cols = set(words(" ".join(json.loads(headers)[1:])))
                self.axes.append((source, rows, cols))
        matches = []
        for source, rows, cols in self.axes:
            if not (terms & (rows - cols) and terms & (cols - rows)):
                continue
            if terms - rows - cols - self.topics[source] - {"sd", "se", "mean", "median"}:
                continue
            matches.append((source, 1))
            if len(matches) > 24:
                return []
        return matches

    def resolve(self, q, candidates, op, *, fixed=False):
        matches = []
        reason = "name the study topic and both measurement labels"
        for source, score in candidates:
            if score < candidates[0][1] * 0.4:
                break
            t = facts.table(self.db, source)
            trace = []
            literal = False
            try:
                question = scoped_question(t, q, trace)
                quoted = QUOTED.findall(question)
                if quoted:
                    expr, rows = exact_labels(t, quoted, QUOTED.sub(" ", question), op)
                else:
                    try:
                        expr, rows = literal_plan(t, question, op)
                        literal = True
                    except ValueError:
                        expr, rows = plan(t, question, op, self.topics[source], trace)
                mixed = check_scope(t, q, expr)
                if mixed:
                    trace.append("Condition applies to selected columns only")
            except ValueError as e:
                if source == candidates[0][0]:
                    reason = str(e)
                continue
            labels = set().union(*(set(words(t["body"][i - 1][0][0])) for i in rows))
            specificity = len(labels & set(words(question)) - GLUE)
            rank = score if fixed or quoted else score + 2 * specificity
            matches.append((rank * (1.25 if literal else 1), t, expr, rows, trace))
        return matches, reason

    def evaluate(self, t, expr, rows, op):
        tables = {"A": t}
        answer = fact_query.calculate(self.db, tables, expr, allow_leading=True)
        if op == "gap" and answer["value"].startswith("-"):
            answer = fact_query.calculate(
                self.db, tables, "-".join(reversed(expr.split("-"))), allow_leading=True
            )
        ctx = fact_query.context(self.db, t, rows, all_qualifications=True)
        if ctx["integrity"]["state"] == "review":
            answer["needs_review"] = True
        ctx["title"] = t["title"]
        ctx["headers"] = t["headers"]
        ctx["column_conditions"] = list(scope_rows(t))
        # Study splits may be printed in sibling row names instead of headers.
        ctx["condition_labels"] = {
            i: row[0][0] for i, row in enumerate(t["body"], 1) if CONDITION.search(row[0][0])
        }
        split_terms = set(words(" ".join(ctx["condition_labels"].values())))
        if split_terms & {"train", "training"} and split_terms & {"test", "testing", "validation", "holdout"}:
            ctx["checks"].append(
                "Check which rows refer to training, testing or validation. A training score cannot establish performance on unseen data."
            )
        ctx["checks"][0] = (
            "Rounded cells can yield residuals. Descriptive contrasts cannot establish causation or statistical significance. Check the methods and population."
        )
        if not answer["unit"] or any(not x["unit"] for x in answer["evidence"]):
            ctx["checks"].append(
                "A unit was not resolved. Check the printed labels and footnotes before interpreting the result."
            )
        for cell in answer["evidence"]:
            if "warning" in cell:
                ctx["checks"].append(cell["address"] + " — " + cell["warning"])
                answer["needs_review"] = True
        return {**answer, "operation": op, "context": ctx}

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
            request = QUOTED.sub(" ", q)
            op = operation(request)
            matches, reason = self.resolve(q, candidates, op, fixed=bool(title))
            fallback = False
            if not matches and not title:
                fallback = True
                matches, _ = self.resolve(q, self.label_candidates(q), op, fixed=True)
            if not matches:
                raise ValueError(reason)
            matches.sort(key=lambda hit: -hit[0])
            score, t, expr, rows, trace = matches[0]
            # When the user explicitly names a table, prefer the dedicated
            # table over a mixed-condition summary. Keep competing values visible.
            if len(matches) > 1 and SCOPE.search(q):
                same = [x for x in matches if x[0] >= 0.9 * score]
                dedicated = [x for x in same if "Condition applies to selected columns only" not in x[4]]
                if (
                    len(same) > 1
                    and len(dedicated) == 1
                    and len({x[1]["paper"] for x in same}) == 1
                    and any(s.startswith("Caption: ") for s in dedicated[0][4])
                ):
                    score, t, expr, rows, trace = dedicated[0]
                    trace.append("Used the dedicated table for the requested condition")
                    result["related_tables"] = []
                    for _, other, formula, selected, _ in same:
                        if other is t:
                            continue
                        try:
                            result["related_tables"].append(self.evaluate(other, formula, selected, op))
                        except ValueError as exc:
                            result["related_tables"].append(
                                {"source": other["source"], "unresolved": str(exc)}
                            )
                    matches = dedicated
            if len(matches) > 1 and matches[1][0] >= 0.9 * score:
                tied = [item for item in matches if item[0] >= 0.9 * score]
                comparable = len(tied) <= 4 and len({item[1]["paper"] for item in tied}) == 1
                alternatives = []
                for _, candidate, formula, selected, explanation in tied[:4]:
                    item = {k: candidate[k] for k in ("source", "title", "label", "caption")}
                    if comparable:
                        try:
                            item["answer"] = self.evaluate(candidate, formula, selected, op)
                            if explanation:
                                item["answer"]["resolution"] = explanation
                        except ValueError as e:
                            item["unresolved"] = str(e)
                    alternatives.append(item)
                result["alternatives"] = alternatives
                result["candidate_count"] = len(tied)
                raise ValueError("multiple plausible tables, specify the study and table topic")
            if fallback:
                trace.append("Recovered the table from its row and column labels")
            if trace:
                result["resolution"] = trace
            return {**result, **self.evaluate(t, expr, rows, op)}
        except ValueError as e:
            return {**result, "unresolved": str(e)}


def check_expectation(answer, expression):
    """Compare the printed-scale result only. Never accept executable expressions."""
    import operator
    from decimal import Decimal

    m = re.fullmatch(r"\s*(<=|>=|=|<|>)\s*([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*", expression)
    if len(expression) > 100 or not m:
        raise ValueError("use one comparison operator and a number on the printed scale")
    compare = {"<": operator.lt, "<=": operator.le, "=": operator.eq, ">=": operator.ge, ">": operator.gt}
    value = answer["value"]
    result = "unresolved"
    if value is not None:
        result = "matches" if compare[m[1]](Decimal(value), Decimal(m[2])) else "differs"
    return {"operator": m[1], "expected": m[2], "printed_value": result}


def compact_answer(a):
    """A pointer to the full answer for triage. Never discard the review state."""
    if a["value"] is None:
        return {"value": None, "unresolved": a["unresolved"], "candidate_count": a.get("candidate_count", 0)}
    ctx = a["context"]
    return {
        "value": a["value"],
        "unit": a["unit"],
        "source": ctx["source"],
        "expression": a["expression"],
        "cells": [e["ref"] for e in a["evidence"]],
        "integrity": ctx["integrity"],
        "needs_review": bool(
            a.get("needs_review")
            or a.get("related_tables")
            or ctx["interval_flags"]
            or ctx["integrity"]["state"] == "not-indexed"
        ),
        "context_omitted": True,
    }


def ask(path, question, batch, out, *, brief=False, expect=None):
    if expect is not None and batch:
        raise ValueError("--expect requires one measurement question")
    questions = json.loads(Path(batch).read_text(encoding="utf-8")) if batch else [question]
    if not isinstance(questions, list) or not 1 <= len(questions) <= 10000:
        raise ValueError("use a JSON array of 1–10,000 questions")
    with facts.connect(path) as db:
        parser = Parser(db)
        answers = [parser.answer(q) for q in questions]
    if brief:
        answers = [compact_answer(a) for a in answers]
    if expect is not None:
        answers[0]["comparison"] = check_expectation(answers[0], expect)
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
