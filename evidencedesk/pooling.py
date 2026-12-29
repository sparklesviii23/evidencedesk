"""Pooled analyses built from findings, and the what-if questions asked of them.

A run stores its question (spec), the exact rows that went in, a hash of those rows and the result, so it can be
repeated, compared and told apart from what the data say today. What-if runs never change the run they start from."""
from __future__ import annotations

import textwrap
import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import claims as C
from . import findings as F
from . import stats as S
from .db import DB, loads, now

KINDS = ("accuracy", "proportion", "estimate", "arms")
FILTERS = {
    "without_bias": "leave out studies judged at this risk of bias, e.g. ['high']",
    "without_maker": "true: leave out studies in which the maker was involved",
    "design_has": "keep only studies whose design contains one of these words, e.g. ['random']",
    "drop": "leave out these reports, e.g. ['RPT-12']",
    "only": "keep only these reports",
    "years": "[from, to]",
    "confirmed": "true: only findings a person has confirmed",
    "reported_only": "true: only numbers printed in the paper, none worked out or read off a figure",
    "journal_only": "true: leave out preprints and conference abstracts",
}


def _n(x) -> int:
    return int(re.search(r"(\d+)$", str(x)).group(1))


PARTICLES = {"van", "von", "de", "den", "der", "du", "di", "da", "dos", "del", "la", "le", "el", "al", "ten", "ter"}


def label_of(rep: dict) -> str:
    from .dedup import surname
    au = loads(rep["authors_json"], []) or []
    words = str(au[0]).split(",")[0].split() if au else []
    if len(words) > 1 and words[0].lower() in PARTICLES:  # "van Coller R" is van Coller, not Van
        name = " ".join(w for n, w in enumerate(words) if n < 2 or not w.isupper())
    else:
        name = (surname(au[:1]) or " ".join((rep.get("title") or "Unknown").split()[:3])).title() if au else textwrap.shorten(rep.get("title") or "Unknown", 26, placeholder="…")
    return f"{name} {rep['year'] or ''}".strip()


def check_spec(spec: dict) -> dict:
    s = {k: v for k, v in (spec or {}).items() if v is not None}
    if s.get("kind") not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    if s["kind"] == "arms":
        if s.get("measure") not in ("SMD", "MD", "ROM"):
            raise ValueError("kind=arms needs measure SMD, MD or ROM, and outcome")
        if not s.get("outcome"):
            raise ValueError("kind=arms needs an outcome")
    unknown = set(s.get("filters") or {}) - set(FILTERS)
    if unknown:
        raise ValueError(f"unknown filter {sorted(unknown)}; known: {', '.join(FILTERS)}")
    if not s.get("name"):
        raise ValueError("an analysis needs a name")
    return s


def dataset(db: DB, review_id: int, spec: dict) -> dict:
    """The rows an analysis would use now, what is left out and why, and warnings."""
    spec = check_spec(spec)
    reps = {r["id"]: r for r in db.q("SELECT id, title, year, authors_json, report_kind, merged_into FROM reports WHERE review_id=?", (review_id,))}
    facts, bias = F.facts_of(db, review_id), F.bias_by_report(db, review_id)
    group = C.independence(db, review_id)["group"]
    rows, left, warn = [], [], []
    if spec["kind"] == "arms":
        from .analysis import build_dataset
        res = build_dataset(db, review_id, {"analyses": [{"id": "A", "outcome": spec["outcome"], "outcome_aliases": spec.get("aliases", []),
                                                          "timepoint": spec.get("timepoint"), "effect_measure": spec["measure"],
                                                          "min_studies": 1}]})["analyses"][0]
        warn += [f["message"] for f in res["flags"]]
        left += [{"study": str(x["study"]), "why": x["reason"]} for x in res["excluded"]]
        for d in res["data"]:
            rid = _n(d["report_ids"].split(";")[0])
            rows.append({"report": rid, "finding": None, "comparison": d["comparison"], "m1": d["m1i"], "sd1": d["sd1i"], "n1": d["n1i"],
                         "m2": d["m2i"], "sd2": d["sd2i"], "n2": d["n2i"], "origin": d["value_origin"], "confirmed": True,
                         "where": d["source_locations"], "extraction_rows": d["row_ids"], "size": d["n1i"] + d["n2i"]})
    else:
        kinds = {"accuracy": ("accuracy",), "proportion": ("proportion",), "estimate": ("measure", "time", "cost")}[spec["kind"]]
        want = {_n(x) for x in spec.get("findings") or []}
        where = spec.get("where") or {}
        if not want and not where:
            raise ValueError("say which findings: findings=['FND-1', ...] or where={target|label|method|topic: 'text to look for'}")
        for f in F.findings_of(db, review_id):
            if f["kind"] not in kinds or (want and f["id"] not in want):
                continue
            if any(not re.search(str(rx), f.get(k) or "", re.I) for k, rx in where.items() if k in ("target", "label", "method", "reference", "counted")):
                continue
            r = {"report": f["report_id"], "finding": f["id"], "label_of_finding": f["label"], "origin": f["value_origin"],
                 "confirmed": f["status"] == "confirmed", "where": f["location"], "counted": f["counted"], "reference": f["reference"]}
            if spec["kind"] == "accuracy":
                r |= {k: f[k] for k in ("tp", "fp", "fn", "tn")}
                r["size"] = f["tp"] + f["fp"] + f["fn"] + f["tn"]
                if not (f["tp"] + f["fn"]) or not (f["tn"] + f["fp"]):
                    left.append({"finding": f"FND-{f['id']}", "report": f"RPT-{f['report_id']}", "why": "nobody with, or nobody without, the condition"})
                    continue
            elif spec["kind"] == "proportion":
                r |= {"events": f["events"], "total": f["total"], "size": f["total"]}
                if not f["total"]:
                    continue
            else:
                if f["low"] is None or f["high"] is None or f["high"] <= f["low"]:
                    left.append({"finding": f"FND-{f['id']}", "report": f"RPT-{f['report_id']}", "why": "no usable interval, so it cannot be weighted"})
                    continue
                import math
                tr = math.log if spec.get("log") else float
                if spec.get("log") and min(f["low"], f["value"]) <= 0:
                    left.append({"finding": f"FND-{f['id']}", "report": f"RPT-{f['report_id']}", "why": "zero or below, so it has no logarithm"})
                    continue
                r |= {"y": tr(f["value"]), "low": tr(f["low"]), "high": tr(f["high"]), "size": 1 / (f["high"] - f["low"]), "unit": f["value_unit"]}
            rows.append(r)
    fact = lambda rid, k: ((facts.get(rid, {}).get(k) or {}).get("value") or "")
    keep = []
    fl = spec.get("filters") or {}
    drop, only = {_n(x) for x in fl.get("drop") or []}, {_n(x) for x in fl.get("only") or []}
    for r in rows:
        rep = reps[r["report"]]
        r |= {"label": label_of(rep), "year": rep["year"], "bias": bias.get(r["report"]), "maker": fact(r["report"], "industry").lower().startswith("yes"),
              "design": fact(r["report"], "design"), "kind": rep["report_kind"], "group": group.get(r["report"], r["report"])}
        y = rep["year"] or 0
        why = ("risk of bias" if r["bias"] in (fl.get("without_bias") or []) else
               "the maker was involved" if fl.get("without_maker") and r["maker"] else
               "design" if fl.get("design_has") and not any(w.lower() in r["design"].lower() for w in fl["design_has"]) else
               "left out by hand" if r["report"] in drop or (only and r["report"] not in only) else
               "year" if fl.get("years") and not fl["years"][0] <= y <= fl["years"][1] else
               "not confirmed by a person" if fl.get("confirmed") and not r["confirmed"] else
               "number not printed in the paper" if fl.get("reported_only") and r["origin"] != "reported" else
               "not a journal article" if fl.get("journal_only") and r["kind"] != "journal_article" else None)
        if why:
            left.append({"finding": r["finding"] and f"FND-{r['finding']}", "report": f"RPT-{r['report']}", "why": why})
        else:
            keep.append(r)
    # the same patients count once: the largest table of each independent investigation stays
    best: dict[int, dict] = {}
    if spec["kind"] != "arms":
        for r in sorted(keep, key=lambda r: (-r["size"], r["finding"])):
            if r["group"] in best:
                other = best[r["group"]]
                left.append({"finding": f"FND-{r['finding']}", "report": f"RPT-{r['report']}",
                             "why": f"same investigation as RPT-{other['report']}, FND-{other['finding']}; the same patients count once"})
            else:
                best[r["group"]] = r
        keep = sorted(best.values(), key=lambda r: (r["year"] or 0, r["label"], r["report"]))
    seen: dict[str, int] = {}
    for r in keep:
        seen[r["label"]] = seen.get(r["label"], 0) + 1
        if seen[r["label"]] > 1:
            r["label"] += "abcdefghij"[min(9, seen[r["label"]] - 1)]
        for k in ("size", "group"):
            r.pop(k, None)
    counted = {(r.get("counted") or "").strip().lower() for r in keep} - {""}
    if len(counted) > 1:
        warn.append(f"different things were counted: {', '.join(sorted(counted))}")
    units = {(r.get("unit") or "").strip() for r in keep if "unit" in r}
    if len(units) > 1 and not spec.get("log"):
        raise ValueError(f"the values are in different units ({', '.join(sorted(units))}); pick findings that share one")
    unconfirmed = sum(not r["confirmed"] for r in keep)
    if unconfirmed:
        warn.append(f"{unconfirmed} of {len(keep)} numbers have not been confirmed by a person")
    return {"rows": keep, "left_out": left, "warnings": warn}


def _measure(spec):
    return {"proportion": "PLO", "estimate": "GEN"}.get(spec["kind"]) or spec.get("measure")


def compute(rows: list[dict], spec: dict, brief=False) -> dict:
    """Pure function of the rows and the question."""
    k = len(rows)
    if spec["kind"] == "accuracy":
        res: dict = {"kind": "accuracy", "k": k, "people": sum(r["tp"] + r["fp"] + r["fn"] + r["tn"] for r in rows), "studies": []}
        for r in rows:
            sl, sh = S.wilson(r["tp"], r["tp"] + r["fn"])
            cl, ch = S.wilson(r["tn"], r["tn"] + r["fp"])
            res["studies"].append({"label": r["label"], "report": r["report"], "finding": r["finding"],
                                   "sens": r["tp"] / (r["tp"] + r["fn"]), "sens_low": sl, "sens_high": sh,
                                   "spec": r["tn"] / (r["tn"] + r["fp"]), "spec_low": cl, "spec_high": ch})
        if k >= 4:
            res |= {"model": "bivariate random effects, REML", **S.bivariate(rows)}
            if k < 10 or res["at_edge"]:
                res["note"] = f"Only {k} studies: the spread between them is hard to estimate." if k < 10 else "The spread between studies is on the edge of what can be estimated."
        elif k >= 2:
            Y, V = S.accuracy_rows(rows)
            res |= {"model": "sensitivity and specificity pooled separately, REML with Hartung-Knapp", "added_half": bool((V == 0).any())}
            for j, name in ((0, "sensitivity"), (1, "specificity")):
                u = S.rma(Y[:, j], V[:, j])
                res[name] = {"est": S.expit(u["est"]), "low": S.expit(u["low"]), "high": S.expit(u["high"])}
            res["note"] = "Fewer than four studies: too few to model sensitivity and specificity together."
        elif k == 1:
            s = res["studies"][0]
            res |= {"model": "one study, nothing pooled", "note": "One study only.",
                    "sensitivity": {"est": s["sens"], "low": s["sens_low"], "high": s["sens_high"]},
                    "specificity": {"est": s["spec"], "low": s["spec_low"], "high": s["spec_high"]}}
        else:
            return res | {"model": None, "note": "Nothing left to pool."}
        if not brief:
            res["per_1000"] = [S.predictive(res["sensitivity"]["est"], res["specificity"]["est"], p)
                               for p in spec.get("prevalences") or (0.05, 0.2, 0.5)]
            if k > 2:
                for i, s in enumerate(res["studies"]):
                    sub = compute(rows[:i] + rows[i + 1:], spec, brief=True)
                    s["without"] = {x: sub[x] for x in ("sensitivity", "specificity")}
        return res
    m = _measure(spec)
    ratio = m in S.RATIO or bool(spec.get("log"))
    tr = (lambda x: S.back("RR", x)) if ratio else (lambda x: S.back(m, x))
    yv = [S.effect(m, r) for r in rows]
    y, v = [a for a, _ in yv], [b for _, b in yv]
    res = {"kind": spec["kind"], "measure": m, "ratio": ratio, "k": k, "null": 1 if ratio else None if m == "PLO" or spec["kind"] == "estimate" else 0,
           "studies": []}
    for r, a, b in zip(rows, y, v):
        lo, hi = S.wilson(r["events"], r["total"]) if m == "PLO" else (tr(a - S.Z * b ** .5), tr(a + S.Z * b ** .5))
        est = r["events"] / r["total"] if m == "PLO" else tr(a)
        res["studies"].append({"label": r["label"], "report": r["report"], "finding": r["finding"], "est": est, "low": lo, "high": hi, "yi": a, "vi": b})
    if k == 0:
        return res | {"model": None, "note": "Nothing left to pool."}
    if k == 1:
        return res | {"model": "one study, nothing pooled", "note": "One study only.", "pooled": {x: res["studies"][0][x] for x in ("est", "low", "high")}}
    u = S.rma(y, v)
    res |= {"model": "random effects, REML with Hartung-Knapp", "raw": u, "pooled": {x: tr(u[x]) for x in ("est", "low", "high")},
            "prediction": {"low": tr(u["pi_low"]), "high": tr(u["pi_high"])}, "tau2": u["tau2"], "i2": u["i2"], "p": u["p"] if res["null"] is not None else None}
    for s, w in zip(res["studies"], u["weights"]):
        s["weight"] = w
    if not brief:
        for s, i in zip(res["studies"], S.influence(y, v)):
            s |= {"without": i["loo"] and {"est": tr(i["loo"]["est"]), "low": tr(i["loo"]["low"]), "high": tr(i["loo"]["high"])},
                  "baujat_x": i["baujat_x"], "baujat_y": i["baujat_y"]}
        res["egger"] = S.egger(y, v)
    if k < 5:
        res["note"] = f"Only {k} studies: the interval is wide because the spread between studies is hard to estimate."
    return res


def headline(res: dict) -> str:
    pc = lambda d: f"{100 * d['est']:.1f}% ({100 * d['low']:.1f} to {100 * d['high']:.1f})"
    if not res.get("model"):
        return "nothing to pool"
    if res["kind"] == "accuracy":
        return f"sensitivity {pc(res['sensitivity'])}, specificity {pc(res['specificity'])}, {res['k']} studies"
    d = res["pooled"]
    return f"{pc(d) if res['measure'] == 'PLO' else '%.3g (%.3g to %.3g)' % (d['est'], d['low'], d['high'])}, {res['k']} studies"


def verdict(res: dict, line: dict | None) -> dict[str, str]:
    """Which side of a line the interval lies on. The line is a target ({sensitivity: 0.9}) or, for effects, no effect."""
    if not res.get("model"):
        return {}
    if res["kind"] == "accuracy":
        out = {}
        for k in ("sensitivity", "specificity"):
            t = (line or {}).get(k)
            if t is not None:
                out[k] = "above" if res[k]["low"] >= t else "below" if res[k]["high"] < t else "not settled"
        return out
    t = (line or {}).get("value", res["null"])
    d = res["pooled"]
    return {} if t is None else {"value": "above" if d["low"] > t else "below" if d["high"] < t else "not settled"}


def _hash(rows) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def run(db: DB, review_id: int, spec: dict, actor: str) -> dict:
    spec = check_spec(spec)
    ds = dataset(db, review_id, spec)
    if not ds["rows"]:
        raise ValueError("no findings match. " + "; ".join(f"{x.get('report') or x.get('study')}: {x['why']}" for x in ds["left_out"][:6]))
    res = compute(ds["rows"], spec) | {"left_out": ds["left_out"], "warnings": ds["warnings"]}
    res["verdict"] = verdict(res, spec.get("line"))
    aid = db.insert("analysis_runs", {"review_id": review_id, "name": spec["name"], "spec_json": json.dumps(spec), "input_json": json.dumps(ds["rows"]),
                                      "input_hash": _hash(ds["rows"]), "result_json": json.dumps(res), "confirmed_only": int(all(r["confirmed"] for r in ds["rows"])),
                                      "actor": actor, "created_at": now()})
    return {"analysis": f"ANL-{aid}", "headline": headline(res), "result": res}


def get(db: DB, review_id: int, analysis_id) -> dict:
    a = db.one("SELECT * FROM analysis_runs WHERE id=? AND review_id=?", (_n(analysis_id), review_id))
    if not a:
        raise ValueError(f"ANL-{_n(analysis_id)} is not in this review")
    for k in ("spec", "input", "result", "r_check"):
        a[k] = loads(a.pop(k + "_json"))
    a["rows"] = a.pop("input")
    if a["spec"].get("kind") == "script":
        return a | {"stale": False, "headline": f"{a['spec']['language']} script, " + ("finished" if a["result"]["exit"] == 0 else "did not finish")}
    try:
        cur = dataset(db, review_id, a["spec"])["rows"]
        a["stale"] = _hash(cur) != a["input_hash"]
    except ValueError:
        a["stale"] = True
    a["headline"] = headline(a["result"])
    return a


# ------------------------------------------------------------------------------------------------- what if
def scenarios(rows: list[dict], spec: dict) -> list[tuple[str, dict]]:
    """The questions worth asking of these rows: only those that would leave something out."""
    out = []
    if any(r["bias"] == "high" for r in rows):
        out.append(("Without studies at high risk of bias", {"without_bias": ["high"]}))
    if any(r["bias"] in ("high", "unclear") for r in rows):
        out.append(("Only studies at low risk of bias", {"without_bias": ["high", "unclear"]}))
    if any(r["maker"] for r in rows):
        out.append(("Without studies the maker was involved in", {"without_maker": True}))
    if any("prospective" in (r["design"] or "").lower() for r in rows):
        out.append(("Only prospective studies", {"design_has": ["prospective"]}))
    if any("random" in (r["design"] or "").lower() for r in rows):
        out.append(("Only randomised trials", {"design_has": ["random"]}))
    if any(r["origin"] != "reported" for r in rows):
        out.append(("Only numbers printed in the papers", {"reported_only": True}))
    if any(r["kind"] != "journal_article" for r in rows):
        out.append(("Only journal articles", {"journal_only": True}))
    if any(not r["confirmed"] for r in rows) and any(r["confirmed"] for r in rows):
        out.append(("Only numbers a person has confirmed", {"confirmed": True}))
    ys = sorted({r["year"] for r in rows if r["year"]})
    if len(ys) > 2:
        mid = ys[len(ys) // 2]
        out.append((f"Only {mid} and later", {"years": [mid, 9999]}))
    return out


def what_if(db: DB, review_id: int, spec: dict, ask: dict | None = None) -> dict:
    """Answer one question (ask = filters) or, without one, every question that would change the set of studies, plus
    leaving out each study in turn. Nothing is stored and the original analysis stays as it is."""
    spec = check_spec(spec)
    base_ds = dataset(db, review_id, spec)
    base = compute(base_ds["rows"], spec, brief=ask is not None)
    v0 = verdict(base, spec.get("line"))
    keys = ("sensitivity", "specificity") if base["kind"] == "accuracy" else ("pooled",)

    def one(name, filters, res=None, left=None):
        if res is None:
            sp = {**spec, "filters": {**(spec.get("filters") or {}), **filters}}
            ds = dataset(db, review_id, sp)
            res, left = compute(ds["rows"], sp, brief=True), len(base_ds["rows"]) - len(ds["rows"])
        v = verdict(res, spec.get("line"))
        ok = bool(res.get("model"))
        return {"name": name, "filters": filters, "k": res["k"], "left_out": left, **{k: res.get(k) for k in keys}, "verdict": v,
                "turns": ok and v != v0, "moved": max((abs(res[k]["est"] - base[k]["est"]) for k in keys), default=0) if ok and base.get("model") else None}
    out = {"base": {"k": base["k"], **{k: base.get(k) for k in keys}, "verdict": v0, "headline": headline(base)}, "scenarios": [], "each_study": []}
    if ask is not None:
        out["scenarios"] = [one("Your question", ask)]
    else:
        out["scenarios"] = [s for s in (one(n, f) for n, f in scenarios(base_ds["rows"], spec)) if s["left_out"]]
        if base["k"] > 2:
            for r, s in zip(base_ds["rows"], base["studies"]):
                if s.get("without"):
                    res = {"model": 1, "kind": base["kind"], "k": base["k"] - 1, "null": base.get("null"),
                           **(s["without"] if base["kind"] == "accuracy" else {"pooled": s["without"]})}
                    out["each_study"].append(one(r["label"], {"drop": [f"RPT-{r['report']}"]}, res, 1) | {"report": f"RPT-{r['report']}"})
            if out["each_study"]:
                top = max(out["each_study"], key=lambda s: s["moved"])
                out["most_influential"] = {k: top[k] for k in ("name", "report", "moved", "turns")}
    tried = out["scenarios"] + out["each_study"]
    out["holds"] = None if not v0 else not any(s["turns"] for s in tried)
    return out


# ------------------------------------------------------------------------------------------- R and Python scripts
R_HEAD = """# {name}
# Written by EvidenceDesk. Needs R and the metafor package. Reads data.csv, writes r_result.csv.
suppressPackageStartupMessages(library(metafor))
d <- read.csv("data.csv", stringsAsFactors = FALSE)
"""
R_ACC = R_HEAD + """long <- function(tp, fn, fp, tn) data.frame(
  y = c(rbind(log(tp / fn), log(tn / fp))), v = c(rbind(1 / tp + 1 / fn, 1 / tn + 1 / fp)),
  study = rep(seq_along(tp), each = 2), what = rep(c("sensitivity", "specificity"), length(tp)))
add <- if (any(d[, c("tp", "fp", "fn", "tn")] == 0)) 0.5 else 0   # a half in every cell when any cell is empty
l <- with(d, long(tp + add, fn + add, fp + add, tn + add))
m <- rma.mv(y, v, mods = ~ what - 1, random = ~ what | study, struct = "UN", data = l, method = "REML")
print(m)
out <- data.frame(name = c("sensitivity", "sensitivity_low", "sensitivity_high", "specificity", "specificity_low", "specificity_high"),
                  value = plogis(c(m$b[1], m$ci.lb[1], m$ci.ub[1], m$b[2], m$ci.lb[2], m$ci.ub[2])))
write.csv(out, "r_result.csv", row.names = FALSE)
"""
R_ACC2 = R_HEAD + """add <- if (any(d[, c("tp", "fp", "fn", "tn")] == 0)) 0.5 else 0
d[, c("tp", "fp", "fn", "tn")] <- d[, c("tp", "fp", "fn", "tn")] + add
s <- rma(log(tp / fn), 1 / tp + 1 / fn, data = d, method = "REML", test = "knha")
c <- rma(log(tn / fp), 1 / tn + 1 / fp, data = d, method = "REML", test = "knha")
print(s); print(c)
out <- data.frame(name = c("sensitivity", "sensitivity_low", "sensitivity_high", "specificity", "specificity_low", "specificity_high"),
                  value = plogis(c(s$b[1], s$ci.lb, s$ci.ub, c$b[1], c$ci.lb, c$ci.ub)))
write.csv(out, "r_result.csv", row.names = FALSE)
"""
R_UNI = R_HEAD + """{escalc}
m <- rma(yi, vi, data = d, method = "REML", test = "knha", slab = d$label)
print(m); print(predict(m)); print(leave1out(m))
out <- data.frame(name = c("est", "low", "high", "tau2", "i2"), value = c({back}(c(m$b[1], m$ci.lb, m$ci.ub)), m$tau2, m$I2))
write.csv(out, "r_result.csv", row.names = FALSE)
pdf("forest.pdf", width = 9, height = 3 + 0.3 * nrow(d)); forest(m{trans}); invisible(dev.off())
"""
PY = '''"""{name}
Written by EvidenceDesk. Needs Python 3 and numpy. Reads data.csv; stats.py next to this file holds the methods."""
import csv, json
import stats as S

rows = list(csv.DictReader(open("data.csv")))
num = lambda r, *ks: {{k: float(r[k]) for k in ks}}
{body}
print(json.dumps(result, indent=1))
'''


def scripts(a: dict) -> dict[str, str]:
    """Everything needed to repeat a run somewhere else."""
    spec, rows, m = a["spec"], a["rows"], _measure(a["spec"])
    cols = ["label", "report", "finding"] + {"accuracy": ["tp", "fp", "fn", "tn"], "proportion": ["events", "total"], "estimate": ["y", "low", "high", "unit"],
                                             "arms": ["comparison", "m1", "sd1", "n1", "m2", "sd2", "n2"]}[spec["kind"]] + ["bias", "maker", "design", "year", "origin", "where"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, cols, extrasaction="ignore")
    w.writeheader()
    w.writerows([{**r, "report": f"RPT-{r['report']}", "finding": r["finding"] and f"FND-{r['finding']}"} for r in rows])
    name = re.sub(r"[^\w ,.;:()%-]+", " ", spec["name"])
    if spec["kind"] == "accuracy":
        r = (R_ACC if len(rows) >= 4 else R_ACC2).format(name=name)
        body = ('tables = [num(r, "tp", "fp", "fn", "tn") for r in rows]\nresult = S.bivariate(tables)\nresult = {k: result[k] for k in ("sensitivity", "specificity", "tau2", "rho")}'
                if len(rows) >= 4 else 'Y, V = S.accuracy_rows([num(r, "tp", "fp", "fn", "tn") for r in rows])\nresult = {n: S.rma(Y[:, j], V[:, j]) for j, n in ((0, "logit_sensitivity"), (1, "logit_specificity"))}')
    else:
        esc = {"PLO": 'd <- escalc(measure = "PLO", xi = events, ni = total, data = d)',
               "GEN": "d$yi <- d$y; d$vi <- ((d$high - d$low) / (2 * qnorm(0.975)))^2"}.get(
            m, f'd <- escalc(measure = "{m}", m1i = m1, sd1i = sd1, n1i = n1, m2i = m2, sd2i = sd2, n2i = n2, data = d)')
        ratio = m in S.RATIO or bool(spec.get("log"))
        b = "plogis" if m == "PLO" else "exp" if ratio else "identity"
        r = R_UNI.format(name=name, escalc=esc, back=b, trans="" if b == "identity" else f", atransf = {b}")
        ks = {"PLO": '"events", "total"', "GEN": '"y", "low", "high"'}.get(m, '"m1", "sd1", "n1", "m2", "sd2", "n2"')
        body = (f'yv = [S.effect("{m}", num(r, {ks})) for r in rows]\nfit = S.rma([y for y, _ in yv], [v for _, v in yv])\n'
                f'back = lambda x: S.back("{"RR" if ratio else m}", x)\nresult = {{"est": back(fit["est"]), "low": back(fit["low"]), "high": back(fit["high"]), "tau2": fit["tau2"], "i2": fit["i2"]}}')
    return {"data.csv": buf.getvalue(), "analysis.R": r, "analysis.py": PY.format(name=name, body=body),
            "stats.py": (Path(__file__).parent / "stats.py").read_text(), "result.json": json.dumps(a["result"], indent=1),
            "question.json": json.dumps(spec, indent=1)}


def check_with_r(db: DB, review_id: int, analysis_id) -> dict:
    """Repeat a stored run in R and compare. Says so plainly when R or metafor is missing."""
    a = get(db, review_id, analysis_id)
    res = a["result"]
    if res["k"] < 2:
        chk = {"ok": None, "note": "one study, nothing to repeat"}
    elif not shutil.which("Rscript"):
        chk = {"ok": None, "note": "R is not installed on this machine"}
    else:
        with tempfile.TemporaryDirectory(prefix="evidencedesk-r-") as tmp:
            for n, t in scripts(a).items():
                if n in ("data.csv", "analysis.R"):
                    (Path(tmp) / n).write_text(t)
            p = subprocess.run(["Rscript", "--vanilla", "analysis.R"], cwd=tmp, capture_output=True, text=True, timeout=180)
            f = Path(tmp) / "r_result.csv"
            if p.returncode or not f.exists():
                chk = {"ok": None, "note": "R could not run it: " + (p.stderr.strip().splitlines() or ["no message"])[-1][:200]}
            else:
                got = {r["name"]: float(r["value"]) for r in csv.DictReader(open(f))}
                if res["kind"] == "accuracy":
                    mine = {f"{k}{s}": res[k][e] for k in ("sensitivity", "specificity") for s, e in (("", "est"), ("_low", "low"), ("_high", "high"))}
                else:
                    mine = {**res["pooled"], "tau2": res["tau2"], "i2": res["i2"]}
                diff = {k: abs(mine[k] - got[k]) for k in mine if k in got}
                big = max(diff.values())
                tol = {k: 0.05 if k == "i2" else 1e-3 * max(1, abs(got[k])) for k in diff}
                chk = {"ok": all(diff[k] <= tol[k] for k in diff), "largest_difference": big, "r": got}
    chk["at"] = now()
    db.update("analysis_runs", a["id"], {"r_check_json": json.dumps(chk)})
    return chk


# ---------------------------------------------------------------------------------------- agents' own scripts
SANDBOX = '(version 1)(allow default)(deny network*)(deny file-write*)(allow file-write* (subpath "{dir}") (literal "/dev/null") (subpath "/dev/fd"))(deny file-read* (subpath "{home}/.ssh") (subpath "{home}/.evidencedesk") (subpath "{home}/Library/Keychains"))'


def run_script(db: DB, review_id: int, name: str, language: str, code: str, actor: str, out_root: Path, seconds=120) -> dict:
    """Run an R or Python script on this review's findings, without network, able to write only into its own folder.
    The script, its inputs and everything it wrote are kept as an analysis. findings.csv and studies.csv are provided."""
    exe = {"r": "Rscript", "python": "python3"}.get(language.lower())
    if not exe:
        raise ValueError("language must be r or python")
    if not shutil.which(exe):
        raise ValueError(f"{exe} is not installed on this machine")
    if not shutil.which("sandbox-exec"):
        raise ValueError("scripts are only run where macOS sandbox-exec is available, because nothing else here would hold them in")
    d = Path(tempfile.mkdtemp(prefix="script-", dir=out_root)).resolve()
    fs = F.findings_of(db, review_id)
    facts, bias = F.facts_of(db, review_id), F.bias_by_report(db, review_id)
    from .evidence import write_csv
    write_csv(d / "findings.csv", [{k: f[k] for k in ("id", "report_id", "kind", *F.FIELDS, "status")} for f in fs] or [{"id": None}])
    reps = db.q("SELECT id, title, year, doi, pmid FROM reports WHERE review_id=? AND merged_into IS NULL", (review_id,))
    write_csv(d / "studies.csv", [{**r, "bias": bias.get(r["id"]), **{k: (facts.get(r["id"], {}).get(k) or {}).get("value") for k in F.FACTS}} for r in reps if r["id"] in facts] or [{"id": None}])
    f = d / ("script.R" if exe == "Rscript" else "script.py")
    f.write_text(code)
    before = {p.name for p in d.iterdir()}
    prof = SANDBOX.format(dir=str(d).replace('"', ""), home=str(Path.home()).replace('"', ""))
    try:
        p = subprocess.run(["sandbox-exec", "-p", prof, exe, *(["--vanilla"] if exe == "Rscript" else ["-I"]), str(f)], cwd=d, capture_output=True, text=True,
                           timeout=min(int(seconds), 600), env={"PATH": "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin", "TMPDIR": str(d), "HOME": str(d), "LANG": "en_US.UTF-8"})
        res = {"kind": "script", "k": None, "model": f"{language} script", "exit": p.returncode, "out": p.stdout[-12000:], "err": p.stderr[-3000:]}
    except subprocess.TimeoutExpired:
        res = {"kind": "script", "k": None, "model": f"{language} script", "exit": None, "out": "", "err": f"stopped after {seconds} s"}
    res["files"] = sorted(p.name for p in d.iterdir() if p.name not in before)
    spec = {"name": name, "kind": "script", "language": language, "folder": d.name}
    aid = db.insert("analysis_runs", {"review_id": review_id, "name": name, "spec_json": json.dumps(spec), "input_json": json.dumps({"code": code}),
                                      "input_hash": _hash([code, [(x["id"], x["status"]) for x in fs]]), "result_json": json.dumps(res), "confirmed_only": 0,
                                      "actor": actor, "created_at": now()})
    return {"analysis": f"ANL-{aid}", "exit": res["exit"], "out": res["out"][-4000:], "err": res["err"][-1200:], "files": res["files"], "folder": str(d)}
