"""Per-person attempt distributions and best-of-k simulation (shared by
ranking and Worlds simulation)."""
import datetime as dt
import math
import statistics

import numpy as np

import config

INF = math.inf


def _days(a, b):
    return (dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days


def profiles(data, asof, window=None, half_life=None):
    """Collect weighted attempts per person from competitions ending in
    (asof - window, asof]. DNS and 'no result' (0) are ignored."""
    window = window or config.WINDOW_DAYS
    half_life = half_life or config.HALF_LIFE_DAYS
    comps = data["competitions"]
    out = {}
    for r in data["results"]:
        end = comps[r["competition_id"]]["end_date"]
        age = _days(asof, end)
        if age < 0 or age >= window:
            continue
        w = 0.5 ** (age / half_life)
        p = out.setdefault(r["person_id"], {"raw": [], "w": [], "last": end})
        if end > p["last"]:
            p["last"] = end
        for k in ("a1", "a2", "a3", "a4", "a5"):
            v = r[k]
            if v is None or v == 0 or v == -2:
                continue
            p["raw"].append(v)
            p["w"].append(w)
    for pid, p in out.items():
        raw = p["raw"]
        ok = sorted(v for v in raw if v > 0)
        p["n"] = len(raw)
        p["success_rate"] = len(ok) / len(raw) if raw else 0.0
        p["best"] = ok[0] if ok else None
        p["mean_best5"] = round(sum(ok[:5]) / 5) if len(ok) >= 5 else None
        p["median_success"] = round(statistics.median(ok)) if ok else None
        vals = np.array([v if v > 0 else INF for v in raw], dtype=float)  # limit applied in sampling
        w = np.array(p["w"], dtype=float)
        p["vals"], p["prob"] = vals, (w / w.sum() if len(w) else w)
    return out


def sample_best(p, rng, n_sims, k, time_limit=None, jitter=None):
    """Best of k attempts, n_sims times. DNF = inf."""
    time_limit = time_limit or config.TIME_LIMIT
    jitter = config.JITTER if jitter is None else jitter
    idx = rng.choice(len(p["vals"]), size=(n_sims, k), p=p["prob"])
    t = p["vals"][idx]
    t = t * np.exp(rng.normal(0.0, jitter, size=t.shape))
    t[t > time_limit] = INF
    return t.min(axis=1)


def rank(data, asof, min_attempts=None):
    """Form ranking: median simulated best-of-5 single (with time limit)."""
    min_attempts = min_attempts or config.MIN_ATTEMPTS
    rng = np.random.default_rng(config.SEED)
    profs = profiles(data, asof)
    rows = []
    for pid in sorted(profs):
        p = profs[pid]
        if p["n"] < min_attempts or p["best"] is None:
            continue
        best = sample_best(p, rng, config.SIMS_PER_PERSON, config.ROUND_ATTEMPTS)
        med = float(np.median(best))
        rows.append({"person_id": pid, "metric": None if med == INF else round(med),
                     "p_dnf": round(float(np.mean(best == INF)), 4),
                     "n_attempts": p["n"], "success_rate": round(p["success_rate"], 4),
                     "best": p["best"], "mean_best5": p["mean_best5"],
                     "median_success": p["median_success"], "last_date": p["last"]})
    rows.sort(key=lambda r: (r["metric"] is None, r["metric"] or 0, r["p_dnf"], r["person_id"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows, profs
