"""Part 3: Monte Carlo of the Worlds 333bf rounds from the public WCIF.

Field = accepted registrations for the event. Each round: best of k attempts
per competitor, time limit per attempt, advancement by ranking level, capped
at 75% of the round's competitors (Regulation 9p1) and successful results only.
"""
import datetime as dt
import json
import math
import urllib.request

import numpy as np

import config
import model

WCIF = "https://www.worldcubeassociation.org/api/v0/competitions/{}/wcif/public"
FMT_K = {"1": 1, "2": 2, "3": 3, "5": 5}
DNF = 1e17
OUT = 1e18
POOL_K = 10


def fetch_wcif(comp_id):
    with urllib.request.urlopen(WCIF.format(comp_id), timeout=120) as r:
        return json.load(r)


def rounds_and_field(wcif, event):
    ev = next(e for e in wcif["events"] if e["id"] == event)
    rounds = []
    for r in ev["rounds"]:
        adv = r.get("advancementCondition")
        if adv and adv["type"] != "ranking":
            raise SystemExit(f"unsupported advancement {adv}")
        rounds.append({"id": r["id"], "k": FMT_K[r["format"]],
                       "time_limit": r["timeLimit"]["centiseconds"] if r.get("timeLimit") else 10**9,
                       "level": adv["level"] if adv else None})
    field = sorted(p["wcaId"] for p in wcif["persons"]
                   if p.get("wcaId") and p.get("registration")
                   and p["registration"].get("status") == "accepted"
                   and event in (p["registration"].get("eventIds") or []))
    return rounds, field, wcif["schedule"]["startDate"]


def _with_fallback(pid, profs, data):
    """Competitors with few attempts get a profile blended with the attempts
    of the POOL_K ranked competitors whose best single is closest to theirs."""
    p = profs.get(pid)
    n = p["n"] if p else 0
    if n >= config.MIN_ATTEMPTS:
        return p, False
    best = (p or {}).get("best") or data["pb_single"].get(pid)
    if best is None:
        return None, True
    ref = [q for q in profs.values() if q["n"] >= config.MIN_ATTEMPTS and q["best"]]
    ref.sort(key=lambda q: abs(math.log(q["best"] / best)))
    pool_v = np.concatenate([q["vals"] for q in ref[:POOL_K]])
    pool_w = np.concatenate([q["prob"] for q in ref[:POOL_K]]) / POOL_K
    own = n / config.MIN_ATTEMPTS
    if n:
        vals = np.concatenate([p["vals"], pool_v])
        prob = np.concatenate([p["prob"] * own, pool_w * (1 - own)])
    else:
        vals, prob = pool_v, pool_w
    return {"vals": vals, "prob": prob / prob.sum(), "n": n}, True


def _advance(b, eligible, level, rng):
    """b: (P, S) best results (inf = DNF). Returns mask of advancing."""
    x = np.where(np.isinf(b), DNF, b)
    x = np.where(eligible, x, OUT) + rng.random(b.shape) * 1e-3   # random tie-break
    n_elig = eligible.sum(axis=0)
    lim = np.minimum(level, np.floor(0.75 * n_elig)).astype(int)
    ranks = np.argsort(np.argsort(x, axis=0), axis=0)
    return (ranks < lim[None, :]) & eligible & ~np.isinf(b)


def simulate(data, asof, rounds, field, n_sims=None, seed=None):
    n_sims = n_sims or config.WORLDS_SIMS
    rng = np.random.default_rng(config.SEED if seed is None else seed)
    profs = model.profiles(data, asof)
    used, fallback, missing = [], [], []
    plist = []
    for pid in field:
        p, fb = _with_fallback(pid, profs, data)
        if p is None:
            missing.append(pid)
            continue
        used.append(pid)
        plist.append(p)
        if fb:
            fallback.append(pid)
    eligible = np.ones((len(used), n_sims), dtype=bool)
    reach = []   # reach[i] = mask of competitors in round i+1
    cuts = []
    for rd in rounds:
        b = np.vstack([model.sample_best(p, rng, n_sims, rd["k"], rd["time_limit"]) for p in plist])
        if rd["level"] is None:
            break
        adv = _advance(b, eligible, rd["level"], rng)
        worst = np.where(adv, b, -1).max(axis=0)
        cuts.append(np.percentile(worst[worst > 0], [10, 50, 90]).round().astype(int).tolist())
        eligible = adv
        reach.append(adv.mean(axis=1))
    per = {pid: [float(r[i]) for r in reach] for i, pid in enumerate(used)}
    return {"asof": asof, "field": len(field), "simulated": len(used), "fallback": fallback,
            "missing": missing, "n_sims": n_sims, "cuts": cuts,
            "advance_levels": [r["level"] for r in rounds], "p": per}


def day_before(date):
    return (dt.date.fromisoformat(date) - dt.timedelta(days=1)).isoformat()


def backtest(data, comp_id, wcif=None):
    """Run the model as of the day before comp_id and compare with the
    actual finalists (from the export)."""
    wcif = wcif or fetch_wcif(comp_id)
    rounds, field, start = rounds_and_field(wcif, config.EVENT)
    sim = simulate(data, day_before(start), rounds, field)
    res = [r for r in data["results"] if r["competition_id"] == comp_id]
    final_rt = {"c", "f"}
    finalists = {r["person_id"] for r in res if r["round_type_id"] in final_rt}
    r1 = {r["person_id"] for r in res if r["round_type_id"] in ("1", "d")}
    p_final = {pid: v[-1] for pid, v in sim["p"].items()}
    brier = sum((p_final.get(pid, 0.0) - (pid in finalists)) ** 2 for pid in field) / len(field)
    n_final = len(finalists)
    top = sorted(p_final, key=p_final.get, reverse=True)[:n_final]
    bins = [(0, .1), (.1, .3), (.3, .6), (.6, 1.01)]
    calib = []
    for lo, hi in bins:
        ids = [pid for pid, p in p_final.items() if lo <= p < hi]
        if ids:
            calib.append({"bin": f"{lo:.0%}-{min(hi, 1):.0%}", "n": len(ids),
                          "predicted": round(sum(p_final[i] for i in ids) / len(ids), 3),
                          "actual": round(sum(i in finalists for i in ids) / len(ids), 3)})
    # actual cuts: worst advancing single per round
    cuts_actual = []
    for rt_this, rt_next in (({"1", "d"}, {"2", "e"}), ({"2", "e"}, final_rt)):
        nxt = {r["person_id"] for r in res if r["round_type_id"] in rt_next}
        vals = [r["best"] for r in res if r["round_type_id"] in rt_this and r["person_id"] in nxt and r["best"] > 0]
        cuts_actual.append(max(vals) if vals else None)
    return {"competition_id": comp_id, "asof": sim["asof"], "registered": len(field),
            "competed_r1": len(r1), "finalists": n_final,
            "hits_topN": len(set(top) & finalists), "brier": round(brier, 4),
            "baseline_brier": round(n_final / len(field) * (1 - n_final / len(field)), 4),
            "calibration": calib, "cuts_sim_p10_p50_p90": sim["cuts"], "cuts_actual": cuts_actual,
            "missed": sorted((p_final.get(pid, 0.0), data["persons"].get(pid, {}).get("name", pid))
                             for pid in finalists)[:5]}
