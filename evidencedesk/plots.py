"""Figures as plain SVG: forest, accuracy plane, funnel, Baujat, leave-one-out, what-if, risk of bias, evidence map, overlap
and timeline. One drawing serves the screen and the printed page. Marks that stand for something carry data-ref, so the
page can open the finding, paper or claim behind them."""
from __future__ import annotations

import math
from html import escape

from . import claims as C
from . import findings as F
from . import pooling as P
from .db import DB, loads

THEMES = {
    "paper": {"ink": "#26323E", "soft": "#6B7785", "line": "#C9D0D6", "band": "#F3F5F6", "a": "#2F7F88", "b": "#C9683F", "gold": "#C08A1E", "low": "#4E9A7B",
              "mid": "#D9A93C", "high": "#C4573C", "none": "#D9DEE2", "bg": "#FFFFFF", "on": "#FFFFFF"},
    "night": {"ink": "#F4EDE1", "soft": "#B9C2C9", "line": "#56687A", "band": "#26374A", "a": "#8FD3D6", "b": "#F2A477", "gold": "#F5CE85", "low": "#8CCFAE",
              "mid": "#F2CE7E", "high": "#EF8E78", "none": "#4A5B6C", "bg": "none", "on": "#17222E"},
}
FONT = "Manrope, 'Helvetica Neue', Helvetica, Arial, sans-serif"
CERT = {"high": "low", "moderate": "a", "low": "mid", "very low": "high"}


class Pen:
    def __init__(self, w, h, theme="paper", title=""):
        self.w, self.h, self.c, self.title, self.o = w, h, THEMES[theme], title, []
        if self.c["bg"] != "none":
            self.o.append(f'<rect x="0" y="0" width="{w}" height="{h}" fill="{self.c["bg"]}"/>')

    def col(self, k):
        return self.c.get(k, k)

    def line(self, x1, y1, x2, y2, c="line", w=1.0, dash=None, op=1):
        self.o.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{self.col(c)}" stroke-width="{w}" stroke-linecap="round"'
                      + (f' stroke-dasharray="{dash}"' if dash else "") + (f' opacity="{op}"' if op != 1 else "") + "/>")

    def text(self, x, y, s, size=13, c="ink", anchor="start", weight=500, ref=None, op=1):
        self.o.append(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" fill="{self.col(c)}" text-anchor="{anchor}"'
                      + (f' data-ref="{ref}"' if ref else "") + (f' opacity="{op}"' if op != 1 else "") + f'>{escape(str(s))}</text>')

    def rect(self, x, y, w, h, c, r=0, ref=None, op=1, tip=None):
        self.o.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(0, w):.1f}" height="{max(0, h):.1f}" rx="{r}" fill="{self.col(c)}"' + (f' data-ref="{ref}"' if ref else "")
                      + (f' opacity="{op}"' if op != 1 else "") + (f"><title>{escape(tip)}</title></rect>" if tip else "/>"))

    def dot(self, x, y, r, c, ref=None, op=1, stroke=None, tip=None):
        self.o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{self.col(c)}"' + (f' stroke="{self.col(stroke)}" stroke-width="1.4"' if stroke else "")
                      + (f' data-ref="{ref}"' if ref else "") + (f' opacity="{op}"' if op != 1 else "") + (f"><title>{escape(tip)}</title></circle>" if tip else "/>"))

    def path(self, pts, c="a", w=1.6, fill="none", close=False, dash=None, op=1, fop=1):
        d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + (" Z" if close else "")
        self.o.append(f'<path d="{d}" fill="{self.col(fill)}" fill-opacity="{fop}" stroke="{self.col(c)}" stroke-width="{w}" stroke-linejoin="round"' + (f' stroke-dasharray="{dash}"' if dash else "")
                      + (f' opacity="{op}"' if op != 1 else "") + "/>")

    def diamond(self, lo, mid, hi, y, c="b", h=7, ref=None):
        self.o.append(f'<path d="M{lo:.1f} {y} L{mid:.1f} {y - h} L{hi:.1f} {y} L{mid:.1f} {y + h} Z" fill="{self.col(c)}"' + (f' data-ref="{ref}"' if ref else "") + "/>")

    def svg(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" role="img" aria-label="{escape(self.title)}">'
                f'<title>{escape(self.title)}</title>{"".join(self.o)}</svg>')


def _cut(s, n):
    s = str(s or "")
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def _ticks(lo, hi, n=5):
    span = hi - lo or 1
    step = 10 ** math.floor(math.log10(span / n))
    step = next(s * step for s in (1, 2, 5, 10, 20) if span / (s * step) <= n)
    t = math.ceil(lo / step - 1e-9) * step
    out = []
    while t <= hi + 1e-9:
        out.append(round(t, 10))
        t += step
    return out


def _g(x):
    return f"{x:.3g}"


# --------------------------------------------------------------------------------------------------- forest
def forest(a: dict, theme="paper") -> str:
    res, aid = a["result"], f"ANL-{a['id']}"
    return _forest_accuracy(res, a["name"], aid, theme) if res["kind"] == "accuracy" else _forest_one(res, a["name"], aid, theme)


def _forest_accuracy(res, name, aid, theme):
    n, top, row = len(res["studies"]), 62, 26
    W, H = 900, top + row * (n + 1) + 58
    p = Pen(W, H, theme, f"Forest plot: {name}")
    cols = [(330, 150, "Sensitivity", "sens", "sensitivity", "a"), (620, 150, "Specificity", "spec", "specificity", "b")]
    for x, w, title, *_ in cols:
        p.text(x, 28, title, 13, "ink", weight=700)
        for t in (0, .25, .5, .75, 1):
            p.line(x + w * t, top - 14, x + w * t, top + row * (n + 1), "line", 0.7, op=0.6)
            p.text(x + w * t, H - 26, f"{int(t * 100)}", 10.5, "soft", "middle")
        p.text(x + w / 2, H - 9, "%", 10.5, "soft", "middle")
    for i, s in enumerate(res["studies"]):
        y = top + row * i + 6
        if i % 2 == 0:
            p.rect(12, y - row / 2 - 1, W - 24, row, "band", 6)
        ref = f"FND-{s['finding']}"
        p.text(24, y + 4.5, _cut(s["label"], 38), 13, ref=f"RPT-{s['report']}")
        for x, w, _, k, _, c in cols:
            p.line(x + w * s[k + "_low"], y, x + w * s[k + "_high"], y, c, 1.8)
            p.dot(x + w * s[k], y, 4.6, c, ref)
            p.text(x + w + 14, y + 4.5, f"{100 * s[k]:.0f} ({100 * s[k + '_low']:.0f} to {100 * s[k + '_high']:.0f})", 12, "soft", ref=ref)
    y = top + row * n + 10
    if res.get("sensitivity"):
        p.text(24, y + 4.5, "Together" if res["k"] > 1 else "One study", 13, weight=700, ref=aid)
        for x, w, _, _, k, c in cols:
            d = res[k]
            p.diamond(x + w * d["low"], x + w * d["est"], x + w * d["high"], y, c, ref=aid)
            p.text(x + w + 14, y + 4.5, f"{100 * d['est']:.1f} ({100 * d['low']:.1f} to {100 * d['high']:.1f})", 12, weight=700, ref=aid)
    return p.svg()


def _scale(res, vals):
    if res["measure"] == "PLO":
        return (lambda v: v), 0.0, 1.0, [0, .25, .5, .75, 1], lambda t: f"{int(t * 100)}%"
    if res["ratio"]:
        v = [x for x in vals if x and x > 0]
        lo, hi = min(v + [0.8]), max(v + [1.25])
        lo, hi = max(lo, hi / 1e4), min(hi, lo * 1e4)
        cand = [m * 10 ** e for e in range(-5, 6) for m in (1, 2, 5)]
        t = [c for c in cand if lo <= c <= hi]
        while len(t) > 6:
            t = t[::2]
        return math.log, math.log(lo) - .05, math.log(hi) + .05, t, _g
    lo, hi = min(vals + ([0] if res["null"] == 0 else [])), max(vals + ([0] if res["null"] == 0 else []))
    pad = 0.06 * (hi - lo or 1)
    return (lambda v: v), lo - pad, hi + pad, _ticks(lo - pad, hi + pad), _g


def _forest_one(res, name, aid, theme):
    n, top, row = len(res["studies"]), 50, 26
    W, H = 860, top + row * (n + 1) + 58
    p = Pen(W, H, theme, f"Forest plot: {name}")
    vals = [s[k] for s in res["studies"] for k in ("low", "high")]
    f, lo, hi, ticks, fmt = _scale(res, vals)
    x0, w = 300, 330
    X = lambda v: x0 + w * min(1, max(0, (f(v) - lo) / (hi - lo))) if not (res["ratio"] and v <= 0) else x0
    for t in ticks:
        p.line(X(t), top - 14, X(t), top + row * (n + 1), "line", 0.7, op=0.6)
        p.text(X(t), H - 24, fmt(t), 10.5, "soft", "middle")
    if res["null"] is not None:
        p.line(X(res["null"]), top - 18, X(res["null"]), top + row * (n + 1), "soft", 1.2)
    pc = (lambda v: f"{100 * v:.1f}") if res["measure"] == "PLO" else _g
    top_w = max((s.get("weight") or 1 for s in res["studies"]), default=1)
    for i, s in enumerate(res["studies"]):
        y = top + row * i + 6
        if i % 2 == 0:
            p.rect(12, y - row / 2 - 1, W - 24, row, "band", 6)
        ref = f"FND-{s['finding']}" if s.get("finding") else f"RPT-{s['report']}"
        p.text(24, y + 4.5, _cut(s["label"], 36), 13, ref=f"RPT-{s['report']}")
        p.line(X(s["low"]), y, X(s["high"]), y, "a", 1.8)
        r = 3.4 + 3.6 * math.sqrt((s.get("weight") or top_w) / top_w)
        p.rect(X(s["est"]) - r, y - r, 2 * r, 2 * r, "a", 1.5, ref)
        p.text(x0 + w + 20, y + 4.5, f"{pc(s['est'])} ({pc(s['low'])} to {pc(s['high'])})", 12, "soft", ref=ref)
    y = top + row * n + 10
    if res.get("pooled"):
        d = res["pooled"]
        p.text(24, y + 4.5, "Together" if res["k"] > 1 else "One study", 13, weight=700, ref=aid)
        if res.get("prediction") and res["k"] > 2:
            p.line(X(res["prediction"]["low"]), y, X(res["prediction"]["high"]), y, "b", 1.2, "3 3")
        p.diamond(X(d["low"]), X(d["est"]), X(d["high"]), y, "b", ref=aid)
        p.text(x0 + w + 20, y + 4.5, f"{pc(d['est'])} ({pc(d['low'])} to {pc(d['high'])})", 12, weight=700, ref=aid)
    return p.svg()


# ------------------------------------------------------------------------------------- the accuracy plane (SROC)
def sroc(a: dict, theme="paper") -> str:
    res = a["result"]
    if res["kind"] != "accuracy":
        raise ValueError("this figure needs an accuracy analysis")
    W, H, x0, y0, s = 620, 560, 84, 40, 440
    p = Pen(W, H, theme, f"Sensitivity against false alarms: {a['name']}")
    X, Y = lambda v: x0 + s * v, lambda v: y0 + s * (1 - v)
    for t in (0, .2, .4, .6, .8, 1):
        p.line(X(t), y0, X(t), y0 + s, "line", 0.7, op=0.6)
        p.line(x0, Y(t), x0 + s, Y(t), "line", 0.7, op=0.6)
        p.text(X(t), y0 + s + 20, f"{int(100 * t)}", 11, "soft", "middle")
        p.text(x0 - 12, Y(t) + 4, f"{int(100 * t)}", 11, "soft", "end")
    p.text(x0 + s / 2, H - 16, "False alarms among people without the condition, %", 12, "soft", "middle")
    p.text(x0, 24, "Found among people with the condition, %", 12, "soft")
    p.line(X(0), Y(0), X(1), Y(1), "line", 1, "4 5")
    if res.get("prediction_region"):
        p.path([(X(x), Y(y)) for x, y in res["prediction_region"]], "gold", 1.1, "gold", True, "4 4", fop=0.07)
        p.path([(X(x), Y(y)) for x, y in res["confidence_region"]], "b", 1.3, "b", True, fop=0.18)
    if res.get("sroc"):
        p.path([(X(x), Y(y)) for x, y in res["sroc"]], "a", 2)
    big = max((r["tp"] + r["fp"] + r["fn"] + r["tn"] for r in a["rows"]), default=1)
    for r, st in zip(a["rows"], res["studies"]):
        n = r["tp"] + r["fp"] + r["fn"] + r["tn"]
        p.dot(X(1 - st["spec"]), Y(st["sens"]), 4 + 9 * math.sqrt(n / big), "a", f"FND-{st['finding']}", 0.62, "bg" if theme == "paper" else "a", f"{st['label']}: {n} counted")
    if res.get("sensitivity"):
        x, y = X(1 - res["specificity"]["est"]), Y(res["sensitivity"]["est"])
        p.diamond(x - 7, x, x + 7, y, "b", 7, f"ANL-{a['id']}")
    return p.svg()


def funnel(a: dict, theme="paper") -> str:
    res = a["result"]
    if res["kind"] == "accuracy" or res["k"] < 3:
        raise ValueError("a funnel plot needs three or more studies with one effect each")
    W, H, x0, y0, w, h = 620, 480, 76, 34, 500, 370
    p = Pen(W, H, theme, f"Funnel plot: {a['name']}")
    ys, se = [s["yi"] for s in res["studies"]], [math.sqrt(s["vi"]) for s in res["studies"]]
    mu, top = res["raw"]["est"], max(se) * 1.08
    half = max(max(abs(y - mu) for y in ys) * 1.15, 1.96 * top)
    X, Y = lambda v: x0 + w * (v - mu + half) / (2 * half), lambda s: y0 + h * s / top
    p.path([(X(mu), Y(0)), (X(mu - 1.96 * top), Y(top)), (X(mu + 1.96 * top), Y(top))], "line", 1, "band", True)
    p.line(X(mu), y0, X(mu), y0 + h, "b", 1.4, "4 4")
    for t in _ticks(mu - half, mu + half):
        v = math.exp(t) if res["ratio"] else 100 / (1 + math.exp(-t)) if res["measure"] == "PLO" else t
        p.text(X(t), y0 + h + 20, _g(v), 11, "soft", "middle")
    for t in _ticks(0, top, 4):
        p.text(x0 - 12, Y(t) + 4, _g(t), 11, "soft", "end")
        p.line(x0, Y(t), x0 + w, Y(t), "line", 0.6, op=0.5)
    p.text(x0 + w / 2, H - 18, "Result" + (", %" if res["measure"] == "PLO" else ""), 12, "soft", "middle")
    p.text(x0 - 50, 20, "Standard error (precise studies at the top)", 12, "soft")
    for y, s, st in zip(ys, se, res["studies"]):
        p.dot(X(y), Y(s), 5.5, "a", f"FND-{st['finding']}" if st.get("finding") else f"RPT-{st['report']}", 0.85, tip=st["label"])
    return p.svg()


def baujat(a: dict, theme="paper") -> str:
    res = a["result"]
    if res["kind"] == "accuracy" or res["k"] < 3:
        raise ValueError("a Baujat plot needs three or more studies with one effect each")
    W, H, x0, y0, w, h = 620, 440, 70, 34, 510, 330
    p = Pen(W, H, theme, f"Which studies pull: {a['name']}")
    xs, ys = [s["baujat_x"] for s in res["studies"]], [s["baujat_y"] for s in res["studies"]]
    mx, my = max(xs) * 1.12 or 1, max(ys) * 1.12 or 1
    X, Y = lambda v: x0 + w * v / mx, lambda v: y0 + h * (1 - v / my)
    for t in _ticks(0, mx):
        p.text(X(t), y0 + h + 20, _g(t), 11, "soft", "middle")
        p.line(X(t), y0, X(t), y0 + h, "line", 0.6, op=0.5)
    for t in _ticks(0, my):
        p.text(x0 - 10, Y(t) + 4, _g(t), 11, "soft", "end")
        p.line(x0, Y(t), x0 + w, Y(t), "line", 0.6, op=0.5)
    p.text(x0 + w / 2, H - 16, "How much it disagrees with the others", 12, "soft", "middle")
    p.text(x0 - 40, 20, "How much it moves the result", 12, "soft")
    far = sorted(range(len(xs)), key=lambda i: -(xs[i] / mx + ys[i] / my))[:4]
    for i, s in enumerate(res["studies"]):
        p.dot(X(xs[i]), Y(ys[i]), 5.5, "b" if i in far[:1] else "a", f"RPT-{s['report']}", 0.9, tip=s["label"])
        if i in far:
            right = X(xs[i]) > x0 + w * .7
            p.text(X(xs[i]) + (-10 if right else 10), Y(ys[i]) + 4, s["label"], 11.5, "ink", "end" if right else "start")
    return p.svg()


# ---------------------------------------------------------------------------------------------------- what if
def whatif(name: str, w: dict, theme="paper") -> str:
    rows = [("As it stands", w["base"], None)] + [(s["name"], s, s) for s in w["scenarios"]] + [(f"Without {s['name']}", s, s) for s in w["each_study"]]
    keys = [k for k in ("sensitivity", "specificity", "pooled") if w["base"].get(k)]
    if not keys:
        raise ValueError("nothing to compare")
    row, top = 27, 56
    W, H = 900, top + row * len(rows) + 46
    p = Pen(W, H, theme, f"What if: {name}")
    wid = 190 if len(keys) == 2 else 420
    for j, k in enumerate(keys):
        x = 360 + j * 275
        vals = [r[k][e] for _, r, _ in rows if r.get(k) for e in ("low", "high")]
        pct = all(0 <= v <= 1 for v in vals)
        lo, hi = min(vals), max(vals)
        pad = .05 * (hi - lo or 1)
        lo, hi = (max(0, lo - pad), min(1, hi + pad)) if pct else (lo - pad, hi + pad)
        X = lambda v: x + wid * (v - lo) / (hi - lo)
        p.text(x, 26, {"pooled": "Result"}.get(k, k.capitalize()), 13, weight=700)
        for t in _ticks(lo, hi, 4):
            p.text(X(t), H - 14, f"{100 * t:.0f}%" if pct else _g(t), 10.5, "soft", "middle")
            p.line(X(t), top - 14, X(t), H - 32, "line", 0.6, op=0.5)
        b = w["base"][k]
        p.rect(X(b["low"]), top - 14, X(b["high"]) - X(b["low"]), H - 32 - top + 14, "gold", 0, op=0.13)
        p.line(X(b["est"]), top - 14, X(b["est"]), H - 32, "gold", 1.2, "3 4")
        for i, (_, r, s) in enumerate(rows):
            y = top + row * i + 6
            if r.get(k):
                c = "gold" if s is None else "high" if s["turns"] else "a"
                p.line(X(r[k]["low"]), y, X(r[k]["high"]), y, c, 2)
                p.dot(X(r[k]["est"]), y, 4.6, c, tip=f"{100 * r[k]['est']:.1f}%" if pct else _g(r[k]["est"]))
    for i, (t, r, s) in enumerate(rows):
        y = top + row * i + 6
        p.text(24, y + 4.5, _cut(t, 44), 13, "high" if s and s["turns"] else "ink", weight=700 if s is None else 500, ref=s and s.get("report"))
        p.text(338, y + 4.5, r["k"], 11.5, "soft", "end")
    return p.svg()


# ----------------------------------------------------------------------------------------------- risk of bias
SIGN = {"low": ("low", "+"), "yes": ("low", "+"), "high": ("high", "−"), "no": ("high", "−"), "serious": ("high", "−"), "critical": ("high", "−"),
        "unclear": ("mid", "?"), "some concerns": ("mid", "?"), "moderate": ("mid", "?"), "partly": ("mid", "?"), "no information": ("none", "?"), "not applicable": ("none", "·")}


def bias(db: DB, review_id: int, tool: str | None = None, theme="paper") -> str:
    rows = F.appraisal_of(db, review_id)
    tools = [t for t in F.TOOLS if any(r["tool"] == t for r in rows)]
    if not tools:
        raise ValueError("nothing has been appraised yet")
    tool = tool or max(tools, key=lambda t: sum(r["tool"] == t for r in rows))
    doms = F.TOOLS[tool]["domains"]
    by: dict[int, dict] = {}
    for r in rows:
        if r["tool"] == tool:
            by.setdefault(r["report_id"], {})[r["domain"]] = r
    reps = {r["id"]: r for r in db.q("SELECT id, title, year, authors_json FROM reports WHERE review_id=?", (review_id,))}
    conc = [k for k, d in doms.items() if d.get("concern")]
    cell, top = 58 if len(doms) < 8 else 44, 150
    W, H = 290 + cell * (len(doms) + (len(conc) + 0.5 if conc else 0)) + (110 if conc else 60), top + 32 * len(by) + 26
    p = Pen(round(W), H, theme, f"{tool}, study by study")
    p.text(24, 28, F.TOOLS[tool]["name"], 14, weight=700)

    def head(x, s):
        p.o.append(f'<g transform="translate({x:.1f} {top - 22}) rotate(-38)"><text font-family="{FONT}" font-size="12" font-weight="500" fill="{p.col("ink")}">{escape(s)}</text></g>')
    for j, d in enumerate(doms.values()):
        head(290 + cell * j + cell / 2, d["label"])
    for j, k in enumerate(conc):
        head(290 + cell * (len(doms) + .5 + j) + cell / 2, "fits: " + doms[k]["label"].lower())
    for i, (rid, js) in enumerate(sorted(by.items(), key=lambda x: (reps[x[0]]["year"] or 0, x[0]))):
        y = top + 32 * i + 6
        if i % 2 == 0:
            p.rect(12, y - 16, W - 24, 32, "band", 8)
        p.text(24, y + 4.5, P.label_of(reps[rid]), 13, ref=f"RPT-{rid}")
        cells = [(290 + cell * j + cell / 2, js.get(k), "judgement") for j, k in enumerate(doms)] + \
                [(290 + cell * (len(doms) + .5 + j) + cell / 2, js.get(k), "concern") for j, k in enumerate(conc)]
        for x, r, key in cells:
            if not r or not r[key]:
                p.dot(x, y, 3, "none", ref=f"RPT-{rid}")
                continue
            c, sign = SIGN[r[key]]
            p.dot(x, y, 10.5, c, f"ROB-{r['id']}", 1 if r["status"] != "proposed" else 0.72, tip=f"{r[key]}: {r['support']}")
            p.text(x, y + 4.5, sign, 13, "on", "middle", 700, f"ROB-{r['id']}")
    return p.svg()


# -------------------------------------------------------------------------------------------- map of the evidence
def gaps(db: DB, review_id: int, theme="paper") -> str:
    g = C.gap_map(db, review_id)
    if not g["topics"]:
        raise ValueError("no claims or gaps with a topic yet")
    cw, ch, x0, y0 = 118, 62, 220, 92
    W, H = x0 + cw * len(g["stages"]) + 24, y0 + ch * len(g["topics"]) + 48
    p = Pen(W, H, theme, "What is known, and where nothing is")
    for j, s in enumerate(g["stages"]):
        w = s.split(" and ") if " and " in s else s.split(" ")
        for n, part in enumerate([w[0] + (" and" if " and " in s else ""), " ".join(w[1:])] if len(w) > 1 else w):
            p.text(x0 + cw * j + cw / 2, 46 + 16 * n, part, 12, "soft", "middle")
    for i, t in enumerate(g["topics"]):
        y = y0 + ch * i
        p.text(24, y + ch / 2 + 2, _cut(t, 26), 13, weight=600)
        for j, s in enumerate(g["stages"]):
            c, x = g["cells"][f"{t}|{s}"], x0 + cw * j
            ref = f"GRID-{i}-{j}"
            if c["studies"]:
                p.rect(x + 4, y + 4, cw - 8, ch - 8, CERT.get(c["certainty"], "none"), 12, ref, 0.3 + 0.13 * min(5, c["studies"]), f"{c['studies']} independent; certainty {c['certainty'] or 'not graded'}")
                p.text(x + cw / 2, y + ch / 2 + 2, c["studies"], 17, "ink", "middle", 700, ref)
                p.text(x + cw / 2, y + ch / 2 + 17, c["certainty"] or "not graded", 10, "ink", "middle", 500, ref)
            else:
                p.o.append(f'<rect x="{x + 4}" y="{y + 4}" width="{cw - 8}" height="{ch - 8}" rx="12" fill="none" stroke="{p.col("line")}" stroke-dasharray="3 5" data-ref="{ref}"/>')
                if c["claims"] or c["gaps"]:
                    p.text(x + cw / 2, y + ch / 2 + 5, "gap" if c["gaps"] else "no support", 11, "soft", "middle", ref=ref)
            if c["gaps"] and c["studies"]:
                p.dot(x + cw - 15, y + 15, 4, "b", ref, tip=f"{len(c['gaps'])} open question(s)")
    x = x0 + 4
    for k in ("high", "moderate", "low", "very low"):
        p.rect(x, H - 30, 14, 14, CERT[k], 4, op=0.8)
        p.text(x + 20, H - 18.5, k, 11, "soft")
        x += 44 + 7 * len(k)
    p.text(24, H - 18.5, "Certainty", 11, "soft")
    return p.svg()


def overlap(db: DB, review_id: int, theme="paper") -> str:
    """Claims down the side, papers across: shows at a glance how few papers may be holding everything up."""
    ls = db.q("SELECT l.claim_id, l.report_id, l.how FROM claim_links l JOIN claims c ON c.id=l.claim_id WHERE l.review_id=? AND l.report_id IS NOT NULL AND "
              "c.status NOT IN ('rejected','retired') AND l.how<>'context'", (review_id,))
    if not ls:
        raise ValueError("no claims are linked to papers yet")
    ind = C.independence(db, review_id)["group"]
    reps = {r["id"]: r for r in db.q("SELECT id, year, authors_json FROM reports WHERE review_id=?", (review_id,))}
    cs = {c["id"]: c for c in db.q("SELECT id, text FROM claims WHERE review_id=?", (review_id,))}
    cols = sorted({x["report_id"] for x in ls}, key=lambda r: (ind.get(r, r), r))
    rows = sorted({x["claim_id"] for x in ls})
    m = {(x["claim_id"], x["report_id"]): x["how"] for x in ls}
    x0, y0, c = 330, 132, 24
    W, H = max(620, x0 + c * len(cols) + 70), y0 + c * len(rows) + 26
    p = Pen(W, H, theme, "Which papers carry which claims")
    prev = None
    for j, r in enumerate(cols):
        x = x0 + c * j + c / 2
        p.o.append(f'<g transform="translate({x + 4:.1f} {y0 - 10}) rotate(-60)"><text font-family="{FONT}" font-size="11" fill="{p.col("soft")}" data-ref="RPT-{r}">{escape(P.label_of(reps[r]))}</text></g>')
        if prev is not None and ind.get(r, r) == ind.get(prev, prev):
            p.line(x - c, y0 - 4, x, y0 - 4, "b", 2.5)
        prev = r
    for i, k in enumerate(rows):
        y = y0 + c * i + c / 2
        if i % 2 == 0:
            p.rect(12, y - c / 2, W - 24, c, "band", 5)
        p.text(24, y + 4, _cut(cs[k]["text"], 46), 11.5, ref=f"CLM-{k}")
        for j, r in enumerate(cols):
            how = m.get((k, r))
            if how:
                p.dot(x0 + c * j + c / 2, y, 6.5, {"supports": "a", "partly": "mid", "against": "high"}[how], f"RPT-{r}")
    return p.svg()


def timeline(db: DB, review_id: int, theme="paper") -> str:
    """Papers by year; those carrying findings are filled."""
    reps = db.q("SELECT id, title, year, authors_json FROM reports WHERE review_id=? AND merged_into IS NULL AND year IS NOT NULL ORDER BY year, id", (review_id,))
    if not reps:
        raise ValueError("no dated papers yet")
    used = {f["report_id"] for f in F.findings_of(db, review_id)}
    lo, hi = reps[0]["year"], reps[-1]["year"]
    years = list(range(lo, hi + 1))
    W, step = 900, 840 / max(1, len(years))
    per: dict[int, list] = {}
    for r in reps:
        per.setdefault(r["year"], []).append(r)
    most = max(map(len, per.values()))
    r_ = min(6.5, step / 2.6, 260 / most / 2.2)
    H = int(90 + most * r_ * 2.2)
    p = Pen(W, max(150, H), theme, "Papers by year")
    H = p.h
    p.line(30, H - 40, 870, H - 40, "line")
    for i, y in enumerate(years):
        x = 30 + step * (i + .5)
        if len(years) <= 18 or y % 5 == 0:
            p.text(x, H - 20, y, 11, "soft", "middle")
        for n, r in enumerate(sorted(per.get(y, []), key=lambda r: r["id"] not in used)):
            p.dot(x, H - 40 - r_ * 1.4 - n * r_ * 2.2, r_, "b" if r["id"] in used else "a", f"RPT-{r['id']}", 0.95 if r["id"] in used else 0.42, tip=f"{P.label_of(r)}: {r['title']}")
    return p.svg()


ADOPT = {"in place": "low", "partial": "mid", "missing": "high", "not assessed": "none"}


def adoption(db: DB, review_id: int, theme="paper") -> str:
    rows = db.q("SELECT * FROM adoption WHERE review_id=?", (review_id,))
    if not rows:
        raise ValueError("no adoption assessment yet")
    uses = list(dict.fromkeys(r["use_case"] for r in rows))
    by = {(r["use_case"], r["part"]): r for r in rows}
    cw, x0, y0 = 150, 200, 74
    W, H = x0 + cw * len(uses) + 24, y0 + 38 * len(C.ADOPTION_PARTS) + 44
    p = Pen(W, H, theme, "Ready for a hospital?")
    for j, u in enumerate(uses):
        words, lines = u.split(), [""]
        for w in words:
            if len(lines[-1]) + len(w) > 20 and lines[-1]:
                lines.append("")
            lines[-1] = (lines[-1] + " " + w).strip()
        for n, t in enumerate(lines[:3]):
            p.text(x0 + cw * j + cw / 2, 26 + 15 * n, t, 12, "ink", "middle", 600)
    for i, part in enumerate(C.ADOPTION_PARTS):
        y = y0 + 38 * i
        p.text(24, y + 22, part, 13)
        for j, u in enumerate(uses):
            r = by.get((u, part))
            k = r["rating"] if r else "not assessed"
            p.rect(x0 + cw * j + 5, y + 3, cw - 10, 30, ADOPT[k], 10, f"ADO-{r['id']}" if r else None, 0.85 if k != "not assessed" else 0.35, (r or {}).get("summary"))
            p.text(x0 + cw * j + cw / 2, y + 22, k, 12, "on" if k != "not assessed" else "ink", "middle", 600, f"ADO-{r['id']}" if r else None)
    return p.svg()


# ------------------------------------------------------------------------------------------------ one front door
KINDS = {"forest": "analysis", "sroc": "analysis", "funnel": "analysis", "baujat": "analysis", "whatif": "analysis", "bias": "review", "gaps": "review",
         "overlap": "review", "timeline": "review", "adoption": "review", "prisma": "review"}


def draw(db: DB, review_id: int, kind: str, analysis=None, theme="paper") -> str:
    if kind not in KINDS:
        raise ValueError(f"figure must be one of {', '.join(KINDS)}")
    if theme not in THEMES:
        raise ValueError("theme must be paper or night")
    if kind == "prisma":
        from . import prisma
        return prisma.svg(prisma.ledger(db, review_id))
    if KINDS[kind] == "review":
        return globals()[kind](db, review_id, theme=theme)
    if not analysis:
        raise ValueError(f"{kind} needs an analysis, e.g. ANL-1")
    a = P.get(db, review_id, analysis)
    if a["spec"].get("kind") == "script":
        raise ValueError("scripts draw their own figures")
    if kind == "whatif":
        return whatif(a["name"], P.what_if(db, review_id, a["spec"]), theme)
    return globals()[kind](a, theme)


def to_pdf(svg: str) -> bytes:
    import pymupdf
    with pymupdf.open(stream=svg.encode(), filetype="svg") as d:
        return d.convert_to_pdf()


def to_png(svg: str, zoom=2.0) -> bytes:
    import pymupdf
    with pymupdf.open(stream=svg.encode(), filetype="svg") as d:
        return d[0].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")
