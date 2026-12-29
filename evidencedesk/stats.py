"""Statistics used by the pooled analyses: random-effects meta-analysis, the bivariate model for test accuracy, and the
small-sample intervals around them. Only numpy is needed. Every pooled result can be checked against metafor in R."""
from __future__ import annotations

import math

import numpy as np

Z = 1.959963984540054


# ------------------------------------------------------------------------------------------ distributions
def _betacf(a, b, x):
    c, d = 1.0, 1 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > 1e-300 else 1e-300)
    h = d
    for m in range(1, 400):
        for num in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1 + num * d
            d = 1 / (d if abs(d) > 1e-300 else 1e-300)
            c = 1 + num / c
            c = c if abs(c) > 1e-300 else 1e-300
            h *= d * c
        if abs(d * c - 1) < 1e-15:
            break
    return h


def betainc(a, b, x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    return front * _betacf(a, b, x) / a if x < (a + 1) / (a + b + 2) else 1 - front * _betacf(b, a, 1 - x) / b


def t_two_sided(t, df):
    return betainc(df / 2, 0.5, df / (df + t * t)) if df > 0 else float("nan")


def f_upper(f, d1, d2):
    return betainc(d2 / 2, d1 / 2, d2 / (d2 + d1 * f))


def norm_two_sided(z):
    return math.erfc(abs(z) / math.sqrt(2))


def _bisect(fn, lo, hi, n=200):
    for _ in range(n):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if fn(mid) > 0 else (lo, mid)
    return (lo + hi) / 2


def t_quantile(df, level=0.95):
    """Two-sided critical value."""
    return _bisect(lambda t: t_two_sided(t, df) - (1 - level), 0, 1e4) if df > 0 else float("nan")


def f_quantile(d1, d2, level=0.95):
    return _bisect(lambda f: f_upper(f, d1, d2) - (1 - level), 0, 1e6)


def chi2_upper(x, df):
    """Upper tail of the chi-square distribution."""
    a, x = df / 2, x / 2
    if x <= 0:
        return 1.0
    lead = math.exp(-x + a * math.log(x) - math.lgamma(a))
    if x < a + 1:
        s = t = 1 / a
        n = a
        for _ in range(2000):
            n += 1
            t *= x / n
            s += t
            if t < s * 1e-16:
                break
        return 1 - s * lead
    b, c = x + 1 - a, 1e300
    d = h = 1 / b
    for i in range(1, 2000):
        an = -i * (i - a)
        b += 2
        d = 1 / (an * d + b)
        c = b + an / c
        h *= d * c
        if abs(d * c - 1) < 1e-16:
            break
    return lead * h


def wilson(events, total):
    """Wilson interval for a proportion, as (low, high) between 0 and 1. (None, None) when nothing was counted."""
    if not total:
        return None, None
    p, z2 = events / total, Z * Z
    mid = (p + z2 / (2 * total)) / (1 + z2 / total)
    half = Z / (1 + z2 / total) * math.sqrt(p * (1 - p) / total + z2 / (4 * total * total))
    return max(0.0, mid - half), min(1.0, mid + half)


def expit(x):
    return 1 / (1 + math.exp(-x)) if x >= 0 else math.exp(x) / (1 + math.exp(x))


def logit(p):
    return math.log(p / (1 - p))


# -------------------------------------------------------------------------------------------- effect sizes
MEASURES = {"PLO": "Proportion", "RR": "Risk ratio", "OR": "Odds ratio", "RD": "Risk difference", "MD": "Mean difference",
            "SMD": "Standardised mean difference", "ROM": "Ratio of means", "GEN": "Estimate"}
RATIO = {"RR", "OR", "ROM"}


def effect(measure, r):
    """(yi, vi) for one study, with metafor's conventions: 1/2 is added to every cell only when a cell is zero."""
    if measure == "PLO":
        x, n = r["events"], r["total"]
        if x in (0, n):
            x, n = x + 0.5, n + 1
        return math.log(x / (n - x)), 1 / x + 1 / (n - x)
    if measure in ("RR", "OR", "RD"):
        a, n1, c, n2 = r["a"], r["n1"], r["c"], r["n2"]
        b, d = n1 - a, n2 - c
        if min(a, b, c, d) == 0:
            a, b, c, d = a + .5, b + .5, c + .5, d + .5
        n1, n2 = a + b, c + d
        if measure == "OR":
            return math.log(a * d / (b * c)), 1 / a + 1 / b + 1 / c + 1 / d
        if measure == "RR":
            return math.log((a / n1) / (c / n2)), 1 / a - 1 / n1 + 1 / c - 1 / n2
        return a / n1 - c / n2, a * b / n1 ** 3 + c * d / n2 ** 3
    if measure in ("MD", "SMD", "ROM"):
        m1, s1, n1, m2, s2, n2 = (r[k] for k in ("m1", "sd1", "n1", "m2", "sd2", "n2"))
        if measure == "MD":
            return m1 - m2, s1 * s1 / n1 + s2 * s2 / n2
        if measure == "ROM":
            return math.log(m1 / m2), s1 ** 2 / (n1 * m1 ** 2) + s2 ** 2 / (n2 * m2 ** 2)
        m = n1 + n2 - 2
        sp = math.sqrt(((n1 - 1) * s1 ** 2 + (n2 - 1) * s2 ** 2) / m)
        j = math.exp(math.lgamma(m / 2) - 0.5 * math.log(m / 2) - math.lgamma((m - 1) / 2))
        g = j * (m1 - m2) / sp
        return g, 1 / n1 + 1 / n2 + g * g / (2 * (n1 + n2))
    if measure == "GEN":
        return r["y"], ((r["high"] - r["low"]) / (2 * Z)) ** 2
    raise ValueError(f"measure must be one of {', '.join(MEASURES)}")


def back(measure, x):
    return expit(x) if measure == "PLO" else math.exp(x) if measure in RATIO else x


# ----------------------------------------------------------------------------------- random effects, one outcome
def rma(y, v, knha=True) -> dict:
    """REML random-effects model with the Hartung-Knapp interval (metafor: rma(yi, vi, method="REML", test="knha"))."""
    y, v = np.asarray(y, float), np.asarray(v, float)
    k = len(y)
    if k < 2:
        raise ValueError("pooling needs at least two studies")

    def negll(t2):
        w = 1 / (v + t2)
        mu = (w * y).sum() / w.sum()
        return 0.5 * (np.log(v + t2).sum() + math.log(w.sum()) + (w * (y - mu) ** 2).sum())
    top = max(10 * np.var(y, ddof=1), 10 * v.max(), 1e-8)
    grid = np.concatenate([[0], np.geomspace(1e-10 * top, top, 160)])
    i = int(np.argmin([negll(g) for g in grid]))
    a, b = grid[max(0, i - 1)], grid[min(len(grid) - 1, i + 1)]
    gr = (math.sqrt(5) - 1) / 2
    for _ in range(200):
        c, d = b - gr * (b - a), a + gr * (b - a)
        a, b = (a, d) if negll(c) < negll(d) else (c, b)
    t2 = (a + b) / 2
    if negll(0) <= negll(t2) + 1e-12:
        t2 = 0.0
    w = 1 / (v + t2)
    mu = float((w * y).sum() / w.sum())
    se = math.sqrt(1 / w.sum())
    if knha:
        se *= math.sqrt(float((w * (y - mu) ** 2).sum() / (k - 1)))
    crit = t_quantile(k - 1) if knha else Z
    w0 = 1 / v
    mu0 = (w0 * y).sum() / w0.sum()
    q = float((w0 * (y - mu0) ** 2).sum())
    typical = (k - 1) * w0.sum() / (w0.sum() ** 2 - (w0 ** 2).sum())
    p = t_two_sided(mu / se, k - 1) if knha and se else norm_two_sided(mu / se) if se else 0.0
    pi = crit * math.sqrt(se * se + t2)
    return {"k": k, "est": mu, "se": se, "low": mu - crit * se, "high": mu + crit * se, "p": p, "tau2": float(t2),
            "i2": float(100 * t2 / (t2 + typical)), "q": q, "q_df": k - 1, "q_p": chi2_upper(q, k - 1),
            "pi_low": mu - pi, "pi_high": mu + pi, "weights": [float(x) for x in 100 * w / w.sum()]}


def influence(y, v) -> list[dict]:
    """Leave-one-out estimate, and the two axes of a Baujat plot, for each study."""
    y, v = np.asarray(y, float), np.asarray(v, float)
    k, out = len(y), []
    w0 = 1 / v
    mu = (w0 * y).sum() / w0.sum()
    for i in range(k):
        keep = np.arange(k) != i
        r = rma(y[keep], v[keep]) if k > 2 else None
        wi = 1 / v[keep]
        mu_i = (wi * y[keep]).sum() / wi.sum()
        out.append({"loo": r and {x: r[x] for x in ("est", "low", "high", "tau2", "i2")},
                    "baujat_x": float((y[i] - mu) ** 2 / v[i]), "baujat_y": float((mu_i - mu) ** 2 * wi.sum())})
    return out


def egger(y, v) -> dict | None:
    """Regression test for funnel plot asymmetry; not reported below ten studies, where it cannot tell."""
    k = len(y)
    if k < 10:
        return None
    y, s = np.asarray(y, float), np.sqrt(np.asarray(v, float))
    X = np.column_stack([np.ones(k), 1 / s])
    z = y / s
    XtX = np.linalg.inv(X.T @ X)
    b = XtX @ X.T @ z
    s2 = float(((z - X @ b) ** 2).sum() / (k - 2))
    t = float(b[0] / math.sqrt(s2 * XtX[0, 0]))
    return {"intercept": float(b[0]), "t": t, "df": k - 2, "p": t_two_sided(t, k - 2)}


# ----------------------------------------------------------------------------------- test accuracy, two outcomes
def _minimise(fn, x0, step=0.5, tol=1e-12, most=6000):
    """Nelder-Mead, restarted from its own answer until that stops helping."""
    best = np.asarray(x0, float)
    fbest = fn(best)
    for _ in range(12):
        n = len(best)
        pts = [best] + [best + step * np.eye(n)[i] for i in range(n)]
        val = [fbest] + [fn(p) for p in pts[1:]]
        for _ in range(most):
            order = np.argsort(val)
            pts, val = [pts[i] for i in order], [val[i] for i in order]
            if abs(val[-1] - val[0]) < tol and max(np.abs(p - pts[0]).max() for p in pts) < 1e-9:
                break
            c = np.mean(pts[:-1], axis=0)
            r = c + (c - pts[-1])
            fr = fn(r)
            if fr < val[0]:
                e = c + 2 * (c - pts[-1])
                fe = fn(e)
                pts[-1], val[-1] = (e, fe) if fe < fr else (r, fr)
            elif fr < val[-2]:
                pts[-1], val[-1] = r, fr
            else:
                k = c + 0.5 * ((r if fr < val[-1] else pts[-1]) - c)
                fk = fn(k)
                if fk < min(fr, val[-1]):
                    pts[-1], val[-1] = k, fk
                else:
                    pts = [pts[0]] + [pts[0] + 0.5 * (p - pts[0]) for p in pts[1:]]
                    val = [val[0]] + [fn(p) for p in pts[1:]]
        new, fnew = pts[int(np.argmin(val))], min(val)
        done = fbest - fnew < 1e-10
        best, fbest = new, fnew
        if done:
            break
    return best, fbest


def accuracy_rows(tables: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    """Logit sensitivity and logit specificity with their variances. 1/2 is added to every cell of every study when any
    study has a zero cell, as the R package mada does by default."""
    t = np.array([[r["tp"], r["fn"], r["fp"], r["tn"]] for r in tables], float)
    if (t == 0).any():
        t = t + 0.5
    tp, fn, fp, tn = t.T
    return np.column_stack([np.log(tp / fn), np.log(tn / fp)]), np.column_stack([1 / tp + 1 / fn, 1 / tn + 1 / fp])


def bivariate(tables: list[dict]) -> dict:
    """Bivariate random-effects model for sensitivity and specificity (Reitsma 2005), fitted by REML on the logit scale."""
    k = len(tables)
    if k < 4:
        raise ValueError("the joint accuracy model needs at least four studies")
    Y, V = accuracy_rows(tables)

    def parts(p):
        s1, s2, rho = math.exp(p[0]), math.exp(p[1]), math.tanh(p[2])
        G = np.array([[s1 * s1, rho * s1 * s2], [rho * s1 * s2, s2 * s2]])
        S = G + np.array([np.diag(v) for v in V])
        W = np.linalg.inv(S)
        info = W.sum(0)
        mu = np.linalg.solve(info, np.einsum("kij,kj->i", W, Y))
        return G, S, W, info, mu

    def negll(p):
        if abs(p[2]) > 8 or max(p[0], p[1]) > 5 or min(p[0], p[1]) < -9:
            return 1e10 + float(np.abs(p).sum())
        G, S, W, info, mu = parts(p)
        r = Y - mu
        return 0.5 * float(np.log(np.linalg.det(S)).sum() + math.log(np.linalg.det(info)) + np.einsum("ki,kij,kj->", r, W, r))
    sd = [max(0.1, float(np.sqrt(max(1e-3, Y[:, j].var(ddof=1) - V[:, j].mean())))) for j in (0, 1)]
    fits = [_minimise(negll, [math.log(sd[0]), math.log(sd[1]), r]) for r in (0.0, 1.0, -1.0)]
    p, f = min(fits, key=lambda x: x[1])
    G, S, W, info, mu = parts(p)
    C = np.linalg.inv(info)
    se = np.sqrt(np.diag(C))
    out = {"k": k, "loglik": -f, "mu": mu.tolist(), "vcov": C.tolist(), "tau2": [float(G[0, 0]), float(G[1, 1])],
           "rho": float(math.tanh(p[2])), "added_half": bool(any(0 in (r["tp"], r["fn"], r["fp"], r["tn"]) for r in tables))}
    for j, name in ((0, "sensitivity"), (1, "specificity")):
        out[name] = {"est": expit(mu[j]), "low": expit(mu[j] - Z * se[j]), "high": expit(mu[j] + Z * se[j])}
    s, c = out["sensitivity"]["est"], out["specificity"]["est"]
    # delta method on the log scale, with the covariance of the two logits
    def ratio(g, est):
        sd_ = math.sqrt(float(g @ C @ g))
        return {"est": est, "low": est * math.exp(-Z * sd_), "high": est * math.exp(Z * sd_)}
    out["lr_pos"] = ratio(np.array([1 - s, c]), s / (1 - c))
    out["lr_neg"] = ratio(np.array([-s, -(1 - c)]), (1 - s) / c)
    out["dor"] = ratio(np.array([1.0, 1.0]), math.exp(float(mu.sum())))
    out["at_edge"] = bool(abs(out["rho"]) > 0.999 or min(out["tau2"]) < 1e-6)
    out["confidence_region"] = _ellipse(mu, C, f_quantile(2, k - 2) * 2)
    out["prediction_region"] = _ellipse(mu, C + G, f_quantile(2, k - 2) * 2)
    lo, hi = float(Y[:, 1].min()), float(Y[:, 1].max())
    b = math.sqrt(G[0, 0] / G[1, 1]) if G[1, 1] > 1e-9 else 0.0
    if out["at_edge"] or b == 0:
        out["sroc"] = None  # a curve drawn from variances on the edge of the parameter space would be made up
    else:
        out["sroc"] = [[1 - expit(x), expit(float(mu[0]) - b * (x - float(mu[1])))] for x in np.linspace(lo, hi, 60)]
    return out


def _ellipse(mu, S, q, n=72):
    L = np.linalg.cholesky(S + 1e-12 * np.eye(2)) * math.sqrt(q)
    pts = []
    for a in np.linspace(0, 2 * math.pi, n, endpoint=False):
        x = mu + L @ np.array([math.cos(a), math.sin(a)])
        pts.append([1 - expit(float(x[1])), expit(float(x[0]))])
    return pts


def predictive(sens, spec, prevalence) -> dict:
    """Out of 1000 people tested at a given prevalence."""
    d = 1000 * prevalence
    tp, tn = sens * d, spec * (1000 - d)
    fn, fp = d - tp, 1000 - d - tn
    return {"prevalence": prevalence, "tp": tp, "fn": fn, "fp": fp, "tn": tn, "ppv": tp / (tp + fp) if tp + fp else None,
            "npv": tn / (tn + fn) if tn + fn else None}


# --------------------------------------------------------------------------------------------- agreement
def kappa(pairs: list[tuple]) -> dict:
    """Cohen's kappa for paired judgements."""
    n = len(pairs)
    if not n:
        return {"n": 0, "agree": None, "kappa": None}
    po = sum(a == b for a, b in pairs) / n
    cats = {x for p in pairs for x in p}
    pe = sum((sum(a == c for a, _ in pairs) / n) * (sum(b == c for _, b in pairs) / n) for c in cats)
    return {"n": n, "agree": po, "kappa": (po - pe) / (1 - pe) if pe < 1 else None}
