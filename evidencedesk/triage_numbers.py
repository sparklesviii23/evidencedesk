"""Printed summary statistics, simulation signatures and within-paper sequences."""

import json
import re
from collections import Counter
from decimal import Decimal

from . import compiler, data_checks, study

PAIR = re.compile(r"^\s*([-+]?\d{1,8}\.\d{1,8})\s*(?:±|\+/-|\()\s*(\d{1,8}\.\d{1,8})\s*\)?\s*[*†‡]*\s*$")


def summaries(doc):
    values = {}
    for n in doc.nodes():
        if n._tree[0].split("}")[-1] != "td":
            continue
        text = "".join(compiler._content(n._tree)).strip().replace("−", "-")
        m = PAIR.fullmatch(text)
        if not m:
            continue
        x, y = map(Decimal, m.groups())
        if x == 0 or y <= 0 or (x == x.to_integral_value() and y == y.to_integral_value()):
            continue
        if sum(len(s.split(".")[1]) for s in m.groups()) < 3:
            continue
        word = compiler.digest(f"{x.normalize()}|{y.normalize()}".encode())
        values.setdefault(word, n.ref)
    return values


def inspect(db, doc, counts):
    disclosed = bool(
        study.DISCLOSURE.search(" ".join("".join(compiler._content(n._tree)) for n in doc.nodes("paragraph")))
    )
    runs = []
    found = []
    refs = {}
    for sid, loc, nums in db.execute("SELECT id,loc,numbers FROM series ORDER BY id"):
        cells = json.loads(loc)
        values = tuple(json.loads(nums))
        if len(set(cells["refs"])) != len(values):
            continue
        if len(runs) >= 3000:
            counts["run_limit"] += 1
            break
        label = f"run-{sid}"
        refs[label] = cells
        runs.append(data_checks.Series(label, str(cells["table"]), "A", 1, cells["axis"], values))
        # Digit concentration is descriptive. Rounding and the measurement scale can cause it.
        decimals = [str(x) for x in values if 1e-4 <= abs(x) < 1e7 and x != int(x)]
        for precision in range(2, 7):
            digits = [s[-1] for s in decimals if len(s.partition(".")[2]) == precision]
            if len(digits) < 40:
                continue
            counts["distribution_checks"] += 1
            digit, n = Counter(digits).most_common(1)[0]
            if n >= 0.5 * len(digits) and len(set(decimals)) >= 20:
                found.append(
                    {
                        "rule": "digit-concentration",
                        "points": 1,
                        "digit": digit,
                        "occurrences": n,
                        "precision": precision,
                        "tested": len(digits),
                        "location": cells,
                        "reason": "inspect-rounding",
                    }
                )
    if runs:
        details = Counter()
        hits = data_checks.compare(runs, details)
        counts.update(details)
        for hit in hits:
            if hit["rule"] in ("rounded-simulation", "simulation-prefix"):
                points = 0 if disclosed else 3
                reason = "simulation-mentioned" if disclosed else "simulation-pattern"
            else:
                points = 3 if hit.get("length", 0) >= 6 else 1
                reason = "matching-measurements"
                a, b = (refs[hit[side]["file"]] for side in ("left", "right"))
                if a["axis"] != b["axis"] or set(a["refs"]) & set(b["refs"]):
                    continue
            for field in ("left", "right", "source"):
                if field in hit:
                    trace = hit[field]
                    loc = refs[trace["file"]]
                    hit[field] = {
                        "table": loc["table"],
                        "axis": loc["axis"],
                        "line": loc["line"],
                        "start": loc["start"],
                        "refs": loc["refs"],
                        "relative_range": trace["range"],
                    }
            found.append({**hit, "points": points, "reason": reason})
    return found, summaries(doc)
