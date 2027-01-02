"""Screen numerical supplements as ordered observations. Never evaluate workbook formulas."""

import csv
import math
import posixpath
import random
import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, localcontext
from io import BytesIO, StringIO
from zipfile import ZipFile

import numpy as np
from lxml import etree

MAX_CELLS = 250000
MAX_BYTES = 64 * 1024**2
SEEDS = sorted({0, 1, 42, 123, 1234, *range(20, 30), *range(2020, 2027)})
NUM = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?")
ADDRESS = re.compile(r"([A-Z]{1,3})([1-9]\d{0,6})")


def _column(n):
    name = ""
    while n:
        n, i = divmod(n - 1, 26)
        name = chr(65 + i) + name
    return name


def _xlsx(raw, stats):
    """Use workbook relationships, including hidden sheets. Ignore links and cached formulas."""
    with ZipFile(BytesIO(raw)) as z:
        names = z.namelist()
        if (
            len(names) > 4096
            or len(names) != len(set(names))
            or sum(m.file_size for m in z.infolist()) > MAX_BYTES
        ):
            raise ValueError("workbook outside unpacked limits")

        def xml(path):
            tree = etree.fromstring(
                z.read(path), etree.XMLParser(load_dtd=False, no_network=True, resolve_entities=False)
            )
            if tree.getroottree().docinfo.doctype:
                raise ValueError("workbook DTD unsupported")
            return tree

        paths = {}
        for rel in xml("xl/_rels/workbook.xml.rels"):
            if rel.get("TargetMode") == "External" or not rel.get("Type", "").endswith("/worksheet"):
                continue
            path = posixpath.normpath(posixpath.join("xl", rel.get("Target", ""))).lstrip("/")
            if path.startswith("xl/worksheets/"):
                paths[rel.get("Id")] = path
        ss = []
        if "xl/sharedStrings.xml" in names:
            ss = ["".join(n.itertext())[:100] for n in xml("xl/sharedStrings.xml").iter("{*}si")]
        seen = 0
        for sheet in xml("xl/workbook.xml").iter("{*}sheet"):
            key = next((v for k, v in sheet.attrib.items() if k.endswith("}id")), None)
            if key not in paths:
                stats["skipped_sheets"] += 1
                continue
            cols = defaultdict(dict)
            for cell in xml(paths[key]).iter("{*}c"):
                addr = ADDRESS.fullmatch(cell.get("r", ""))
                if not addr:
                    continue
                if cell.find("{*}f") is not None:
                    stats["excluded_formulas"] += 1
                    continue
                value = cell.findtext("{*}v", "")
                kind = cell.get("t", "n")
                if kind == "s":
                    value = ss[int(value)]
                elif kind == "inlineStr":
                    value = "".join(cell.itertext())
                elif kind not in {"n", "str"}:
                    continue
                if not value:
                    continue
                seen += 1
                if seen > MAX_CELLS:
                    raise ValueError("workbook cell limit")
                cols[addr[1]][int(addr[2])] = (value[:100], kind == "n")
            yield sheet.get("name"), cols


@dataclass
class Series:
    file: str
    sheet: str
    column: str
    start: int
    label: str
    values: tuple

    def trace(self, indices):
        cells = [self.column + str(self.start + i) for i in indices]
        result = {
            "file": self.file,
            "sheet": self.sheet,
            "label": self.label,
            "range": cells[0] + ":" + cells[-1],
            "count": len(cells),
        }
        if len(cells) <= 32:
            result["cells"] = cells
        else:
            used = set(indices)
            result["skipped"] = [
                self.column + str(self.start + i) for i in range(indices[0], indices[-1]) if i not in used
            ]
        return result


def extract(name, raw, stats):
    if len(raw) > MAX_BYTES:
        raise ValueError("data file exceeds size limit")
    if name.lower().endswith(".xlsx"):
        sheets = _xlsx(raw, stats)
    else:
        cols = defaultdict(dict)
        count = 0
        for i, row in enumerate(
            csv.reader(
                StringIO(raw.decode("utf-8-sig")), delimiter="\t" if name.lower().endswith(".tsv") else ","
            ),
            1,
        ):
            count += len(row)
            if count > MAX_CELLS:
                raise ValueError("delimited cell limit")
            for j, text in enumerate(row, 1):
                if text.strip():
                    cols[_column(j)][i] = (text.strip(), True)
        sheets = [("data", cols)]
    for title, cols in sheets:
        stats["sheets"] += 1
        for key, rows in cols.items():
            label = ""
            numbers = []
            last = 0
            for i, (text, numeric) in [*sorted(rows.items()), (0, ("", False))]:
                valid = numeric and len(text) <= 64 and NUM.fullmatch(text)
                x = float(text) if valid else None
                if x is None or not math.isfinite(x) or abs(x) > 1e50 or i != last + 1:
                    if len(numbers) >= 3:
                        yield Series(name, title, key, last - len(numbers) + 1, label, tuple(numbers))
                    numbers = []
                if x is not None and math.isfinite(x) and abs(x) <= 1e50:
                    numbers.append(x)
                    stats["numeric_cells"] += 1
                else:
                    label = text[:80]
                last = i


def _precise(seq):
    return len(set(seq)) == len(seq) and all(1e-10 <= abs(x) < 1e10 and round(x, 4) != x for x in seq)


def _scaled(a, b, i, j):
    """Extend an ordered match. Allow one skipped observation, retaining the exact alignment."""
    ratio = b[j] / a[i]
    if ratio <= 0 or abs(ratio - 1) < 1e-5 or not 1e-6 < ratio < 1e6:
        return

    def similar(x, y):
        return abs(a[x] * ratio - b[y]) <= 2e-6 * abs(b[y]) and b[y] != 0

    if not all(similar(i + k, j + k) for k in (1, 2)):
        return
    left, right = [], []
    skip = False
    while i < len(a) and j < len(b) and len(left) < 1024:
        if not similar(i, j):
            if skip:
                break
            if i + 1 < len(a) and similar(i + 1, j):
                i += 1
            elif j + 1 < len(b) and similar(i, j + 1):
                j += 1
            else:
                break
            skip = True
        left.append(i)
        right.append(j)
        i += 1
        j += 1
    if len(left) < 6 or len({a[k] for k in left}) < 6:
        return
    x = np.array([a[k] for k in left])
    y = np.array([b[k] for k in right])
    factor = float(x @ y / (x @ x))
    error = float(np.max(np.abs(factor * x - y)))
    return left, right, {"factor": factor, "max_abs_error": error, "ratio_span": float(np.ptp(y / x))}


ENGINES = {"numpy.RandomState": np.random.RandomState, "numpy.default_rng": np.random.default_rng}


def _templates(seeds):
    for seed in seeds:
        for engine, draw in ENGINES.items():
            for distribution in ("uniform", "normal"):
                yield seed, engine, distribution, getattr(draw(seed), distribution)(size=10)
        state = random.Random(seed)
        yield seed, "python.Random", "uniform", np.array([state.random() for _ in range(10)])


def _seed_index(seeds):
    out = defaultdict(list)
    for seed, engine, distribution, x in _templates(seeds):
        # Compare shape after a fitted mean and scale. No hidden state is inferred.
        z = (x - x.mean()) / x.std()
        out[round(float(z[0]) * 100)].append((seed, engine, distribution, x, z))
    return out


def _seed_matches(series, templates, stats):
    for begin in range(len(series.values) - 9):
        x = np.asarray(series.values[begin : begin + 10])
        if len(set(x)) < 9 or np.ptp(x) < 1e-10:
            continue
        stats["seed_windows"] += 1
        z = (x - x.mean()) / x.std()
        slot = round(float(z[0]) * 100)
        for key in (slot - 1, slot, slot + 1):
            for seed, engine, distribution, u, shape in templates.get(key, ()):
                if np.max(abs(z - shape)) > 5e-4:
                    continue
                scale = float((x - x.mean()) @ (u - u.mean()) / ((u - u.mean()) @ (u - u.mean())))
                shift = float(x.mean() - scale * u.mean())
                diff = float(max(abs(x - (shift + scale * u))))
                if diff > np.ptp(x) * 5e-5:
                    continue
                yield {
                    "rule": "simulation-prefix",
                    "source": series.trace(range(begin, begin + 10)),
                    "seed": seed,
                    "engine": engine,
                    "distribution": distribution,
                    "scale": scale,
                    "offset": shift,
                    "max_abs_error": diff,
                }


def _anchors(seeds):
    for engine, draw in ENGINES.items():
        for seed in seeds:
            x = draw(seed).normal(size=32)
            x -= x.mean()
            yield engine, seed, x / np.linalg.norm(x)


def _rounded_candidates(series, anchors, stats):
    """Select variable integer runs with a matching first 32 observations."""
    a = np.asarray(series.values)
    integers = (np.rint(a) == a) & (abs(a) < 2**52)
    ends = np.flatnonzero(np.diff(np.r_[False, integers, False]))
    for start, stop in ends.reshape(-1, 2).tolist():
        if stop - start < 60:
            continue
        windows = np.lib.stride_tricks.sliding_window_view(a[start : stop - 28], 32)
        stats["rounded_windows"] += len(windows)
        for offset in range(0, len(windows), 4096):
            w = windows[offset : offset + 4096]
            centered = w - w.mean(axis=1, keepdims=True)
            norm = np.linalg.norm(centered, axis=1)
            for engine, seed, anchor in anchors:
                scores = np.einsum("ij,j->i", centered, anchor)
                for pos in np.flatnonzero((norm > 0) & (scores >= 0.92 * norm)):
                    begin = start + offset + int(pos)
                    n = min(stop - begin, 2048)
                    yield series, begin, n, engine, seed


def _fit_rounded(series, begin, n, engine, seed, stats):
    """Predict the last third from two successive Gaussian blocks."""
    split = n * 2 // 3
    y = np.asarray(series.values[begin : begin + n])
    if min(len(set(y[:split])), len(set(y[split:]))) < 8:
        return
    stats["rounded_fits"] += 1
    z = ENGINES[engine](seed).normal(size=2 * n)
    design = np.column_stack((z[:n], z[n:], np.ones(n)))
    coef = np.linalg.lstsq(design[:split], y[:split], rcond=None)[0]
    predicted = design @ coef
    err = abs(np.rint(predicted[split:]) - y[split:])
    within = int((err <= 1).sum())
    if within < 0.75 * len(err):
        return
    train = float(np.corrcoef(predicted[:split], y[:split])[0, 1])
    check = float(np.corrcoef(predicted[split:], y[split:])[0, 1])
    if train >= 0.97 and check >= 0.97:
        return {
            "rule": "rounded-simulation",
            "source": series.trace(range(begin, begin + n)),
            "engine": engine,
            "seed": seed,
            "distribution": "normal",
            "coefficients": coef.tolist(),
            "fit_rows": split,
            "check_rows": n - split,
            "exact": int((err == 0).sum()),
            "within_one": within,
            "correlation": check,
            "fit_correlation": train,
        }


def _rounded_matches(series, anchors, stats):
    # A peer's successful block length can identify an endpoint before trailing data.
    # Do this in two passes so the order of the files never affects the result.
    sizes = defaultdict(set)
    pending = []
    for current in series:
        if len(current.values) < 60:
            continue
        for seq, begin, n, engine, seed in _rounded_candidates(current, anchors, stats):
            key = (seq.file, seq.sheet, engine, seed)
            hit = _fit_rounded(seq, begin, n, engine, seed, stats)
            if hit:
                sizes[key].add(n)
                yield dict(hit, length_source="integer-run-or-cap")
            else:
                pending.append((seq, begin, n, key))
    for seq, begin, n, key in pending:
        for length in sorted(sizes[key], reverse=True):
            if length < n:
                hit = _fit_rounded(seq, begin, length, key[2], key[3], stats)
                if hit:
                    yield dict(hit, length_source="matching-block-in-sheet")
                    break


def _round_match(source, target, factor, unit):
    with localcontext() as ctx:
        ctx.prec = 100
        return (source * Decimal(factor)).quantize(unit, rounding=ROUND_HALF_UP) == target


def compare(series, stats, seeds=SEEDS, factor=None, places=6):
    exact = defaultdict(list)
    ratios = defaultdict(list)
    found = []
    covered = {}
    templates = _seed_index(seeds)
    anchors = list(_anchors(seeds))
    stats["rounded_templates"] = len(anchors)
    stats["seed_templates"] = sum(map(len, templates.values()))
    stats["series"] = len(series)
    found.extend(_rounded_matches(series, anchors, stats))
    for idx, current in enumerate(series):
        b = current.values
        if len(b) >= 10:
            found.extend(_seed_matches(current, templates, stats))
        for j in range(len(b) - 2):
            three = b[j : j + 3]
            if not _precise(three):
                continue
            for prev, i in exact[three]:
                src = series[prev]
                if (src.file, src.sheet) == (current.file, current.sheet) or covered.get(
                    (prev, idx, "exact"), -1
                ) >= j:
                    continue
                a = src.values
                n = 3
                while n < 1024 and i + n < len(a) and j + n < len(b) and a[i + n] == b[j + n]:
                    n += 1
                covered[prev, idx, "exact"] = j + n - 1
                found.append(
                    {
                        "rule": "equal-run",
                        "length": n,
                        "left": src.trace(range(i, i + n)),
                        "right": current.trace(range(j, j + n)),
                    }
                )
            if len(exact[three]) < 8:
                exact[three].append((idx, j))
            if j + 6 > len(b) or min(three) <= 0:
                continue
            key = round(math.log(three[1] / three[0]) * 10000)
            for bucket in (key - 1, key, key + 1):
                for prev, i in ratios.get(bucket, ()):
                    if prev == idx or covered.get((prev, idx, "scale"), -1) >= j:
                        continue
                    src = series[prev]
                    stats["scale_candidates"] += 1
                    m = _scaled(src.values, b, i, j)
                    if m is None:
                        continue
                    ix, jx, details = m
                    covered[prev, idx, "scale"] = jx[-1]
                    delta = np.diff([b[k] for k in jx])
                    if np.all(delta >= 0) or np.all(delta <= 0):
                        stats["monotone_scale_runs"] += 1
                        continue
                    hit = dict(
                        rule="scaled-run",
                        length=len(ix),
                        left=src.trace(ix),
                        right=current.trace(jx),
                        **details,
                    )
                    if factor is not None:
                        unit = Decimal(1).scaleb(-places)
                        result = []
                        for u, v in zip(ix, jx):
                            source = Decimal(str(src.values[u]))
                            target = Decimal(str(b[v]))
                            result.append(_round_match(source, target, factor, unit))
                        hit["hypothesis"] = {"factor": factor, "decimals": places, "matched": sum(result)}
                    found.append(hit)
            if len(ratios[key]) < 40:
                ratios[key].append((idx, j))
            if len(found) > 1500:
                stats["match_limit"] = 1
                return found
    return sorted(
        found,
        key=lambda v: (v["rule"] not in {"simulation-prefix", "rounded-simulation"}, -v.get("length", 0)),
    )
