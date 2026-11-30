"""Statistics used throughout the paper.

* Wilson score interval for every proportion (TPR, FPR, precision, ...)
* percentile bootstrap (2,000 resamples, fixed seed) for F1, MCC, means, medians
* exact two-sided McNemar test for paired detector comparisons
* Cohen's kappa / Krippendorff's alpha (ordinal) for rater agreement
"""
from __future__ import annotations

import math
import random
from statistics import mean, median

Z = 1.959963984540054


def wilson(k: int, n: int, z: float = Z):
    if n == 0:
        return (float("nan"), float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (p, max(0.0, c - h), min(1.0, c + h))


def confusion(y, yhat):
    tp = sum(1 for a, b in zip(y, yhat) if a == 1 and b == 1)
    fn = sum(1 for a, b in zip(y, yhat) if a == 1 and b == 0)
    tn = sum(1 for a, b in zip(y, yhat) if a == 0 and b == 0)
    fp = sum(1 for a, b in zip(y, yhat) if a == 0 and b == 1)
    return tp, fn, tn, fp


def f1_of(tp, fn, tn, fp):
    return 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 0.0


def mcc_of(tp, fn, tn, fp):
    d = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    return (tp * tn - fp * fn) / d if d else 0.0


def bootstrap(fn, data, B=2000, seed=7, alpha=0.05):
    rnd = random.Random(seed)
    n = len(data)
    vals = []
    for _ in range(B):
        s = [data[rnd.randrange(n)] for _ in range(n)]
        try:
            vals.append(fn(s))
        except ZeroDivisionError:
            continue
    vals.sort()
    lo = vals[int(alpha / 2 * len(vals))]
    hi = vals[int((1 - alpha / 2) * len(vals)) - 1]
    return lo, hi


def binary_report(y, yhat, boot=True):
    tp, fn, tn, fp = confusion(y, yhat)
    n_pos, n_neg = tp + fn, tn + fp
    r = {
        "n": len(y), "n_pos": n_pos, "n_neg": n_neg, "tp": tp, "fn": fn, "tn": tn, "fp": fp,
        "accuracy": wilson(tp + tn, len(y)),
        "tpr": wilson(tp, n_pos), "fpr": wilson(fp, n_neg), "tnr": wilson(tn, n_neg),
        "precision": wilson(tp, tp + fp) if (tp + fp) else (float("nan"),) * 3,
    }
    f1 = f1_of(tp, fn, tn, fp)
    mcc = mcc_of(tp, fn, tn, fp)
    if boot and len(y) > 1:
        pairs = list(zip(y, yhat))
        f1_ci = bootstrap(lambda s: f1_of(*confusion([a for a, _ in s], [b for _, b in s])), pairs)
        mcc_ci = bootstrap(lambda s: mcc_of(*confusion([a for a, _ in s], [b for _, b in s])), pairs)
    else:
        f1_ci = mcc_ci = (float("nan"), float("nan"))
    r["f1"] = (f1, *f1_ci)
    r["mcc"] = (mcc, *mcc_ci)
    return r


def mcnemar_exact(y, a_pred, b_pred):
    """Exact McNemar on correctness of two paired classifiers."""
    b = sum(1 for t, p, q in zip(y, a_pred, b_pred) if (p == t) and (q != t))
    c = sum(1 for t, p, q in zip(y, a_pred, b_pred) if (p != t) and (q == t))
    n = b + c
    if n == 0:
        return b, c, 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return b, c, min(1.0, 2 * p)


def mean_ci(xs, B=2000, seed=7):
    xs = list(xs)
    if not xs:
        return (float("nan"),) * 3
    lo, hi = bootstrap(mean, xs, B, seed)
    return (mean(xs), lo, hi)


def median_ci(xs, B=2000, seed=7):
    xs = list(xs)
    if not xs:
        return (float("nan"),) * 3
    lo, hi = bootstrap(median, xs, B, seed)
    return (median(xs), lo, hi)


def cohen_kappa(a, b):
    labels = sorted(set(a) | set(b))
    n = len(a)
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    pe = sum((a.count(l) / n) * (b.count(l) / n) for l in labels)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def krippendorff_alpha_ordinal(ratings):
    """ratings: list of units, each a list of numeric ratings (None = missing)."""
    units = [[r for r in u if r is not None] for u in ratings]
    units = [u for u in units if len(u) >= 2]
    vals = sorted({v for u in units for v in u})
    if len(vals) < 2:
        return float("nan")
    # coincidence matrix
    idx = {v: i for i, v in enumerate(vals)}
    k = len(vals)
    o = [[0.0] * k for _ in range(k)]
    for u in units:
        m = len(u)
        for i, a in enumerate(u):
            for j, b in enumerate(u):
                if i != j:
                    o[idx[a]][idx[b]] += 1.0 / (m - 1)
    nc = [sum(o[c]) for c in range(k)]
    n = sum(nc)

    def delta(c, kk):
        if c == kk:
            return 0.0
        lo, hi = min(c, kk), max(c, kk)
        s = sum(nc[g] for g in range(lo, hi + 1)) - (nc[lo] + nc[hi]) / 2
        return s * s
    do = sum(o[c][kk] * delta(c, kk) for c in range(k) for kk in range(k))
    de = sum(nc[c] * nc[kk] * delta(c, kk) for c in range(k) for kk in range(k)) / (n - 1)
    return 1 - do / de if de else float("nan")


def fmt_ci(t, pct=True, d=1):
    v, lo, hi = t
    if any(isinstance(x, float) and math.isnan(x) for x in (v, lo, hi)):
        return "n/a"
    if pct:
        return f"{100 * v:.{d}f} [{100 * lo:.{d}f}, {100 * hi:.{d}f}]"
    return f"{v:.{d + 2}f} [{lo:.{d + 2}f}, {hi:.{d + 2}f}]"
