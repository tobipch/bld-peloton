"""Weekly run: sync -> ranking snapshot -> weekly comparison -> Worlds
simulation -> backtest -> site/data/*.json."""
import datetime as dt
import json
import os

import config
import db as dbm
import model
import sync
import worlds

SITE_DATA = os.environ.get("SITE_DATA", os.path.join(os.path.dirname(__file__), "..", "site", "data"))
SNAP_COLS = ["snapshot_date", "person_id", "rank", "metric", "p_dnf", "n_attempts", "success_rate",
             "best", "mean_best5", "median_success", "last_date"]
BACKFILL_WEEKS = 8


def write_snapshot(db, date, rows):
    dbm.insert_rows(db, "ranking_snapshots", SNAP_COLS,
                    [[date] + [r[c] for c in SNAP_COLS[1:]] for r in rows],
                    conflict=["snapshot_date", "person_id"])


def write_chance(db, date, sim):
    rows = [[date, pid, round(v[0], 4), round(v[-1], 4), None] for pid, v in sim["p"].items()]
    dbm.insert_rows(db, "final_chance", ["snapshot_date", "person_id", "p_r2", "p_final", "seed"],
                    rows, conflict=["snapshot_date", "person_id"])
    c1, c2 = sim["cuts"][0], sim["cuts"][1]
    dbm.insert_rows(db, "sim_runs",
                    ["snapshot_date", "competition_id", "field_size", "n_sims", "r1_advance", "r2_advance",
                     "cut_r1_p10", "cut_r1_p50", "cut_r1_p90", "cut_r2_p10", "cut_r2_p50", "cut_r2_p90", "note"],
                    [[date, config.WORLDS_ID, sim["field"], sim["n_sims"], sim["advance_levels"][0],
                      sim["advance_levels"][1], *c1, *c2, f"fallback={len(sim['fallback'])}"]],
                    conflict=["snapshot_date"])


def compare(cur, prev, persons):
    """Movers, new entries in the top N, me with neighbours."""
    prev_rank = {r["person_id"]: r["rank"] for r in prev}

    def info(r):
        p = persons.get(r["person_id"], {})
        return {"person_id": r["person_id"], "name": p.get("name"), "country": p.get("country_id"),
                "rank": r["rank"], "prev_rank": prev_rank.get(r["person_id"]),
                "metric": r["metric"], "p_dnf": r["p_dnf"], "n_attempts": r["n_attempts"],
                "success_rate": r["success_rate"], "best": r["best"], "mean_best5": r["mean_best5"],
                "median_success": r["median_success"], "last_date": r["last_date"]}

    rows = [info(r) for r in cur]
    both = [r for r in rows if r["prev_rank"] and min(r["rank"], r["prev_rank"]) <= 200]
    for r in both:
        r["delta"] = r["prev_rank"] - r["rank"]
    up = sorted((r for r in both if r["delta"] > 0), key=lambda r: -r["delta"])[:10]
    down = sorted((r for r in both if r["delta"] < 0), key=lambda r: r["delta"])[:10]
    new = [r for r in rows if r["rank"] <= config.TOP_NEW and prev
           and (r["prev_rank"] is None or r["prev_rank"] > config.TOP_NEW)]
    me = next((r for r in rows if r["person_id"] == config.ME), None)
    hood = []
    if me:
        i = me["rank"] - 1
        hood = rows[max(0, i - config.NEIGHBOURS): i + config.NEIGHBOURS + 1]
    return {"top": rows[:200], "up": up, "down": down, "new_top": new, "me": me, "neighbours": hood}


def backfill_dates(today, min_date):
    """Weekly dates today - w weeks (w = BACKFILL_WEEKS..1) older than the oldest snapshot."""
    dates = [(dt.date.fromisoformat(today) - dt.timedelta(weeks=w)).isoformat()
             for w in range(BACKFILL_WEEKS, 0, -1)]
    return [d for d in dates if min_date is None or d < min_date]


def previous_snapshot(db, date):
    cutoff = (dt.date.fromisoformat(date) - dt.timedelta(days=6)).isoformat()
    d = db.query("SELECT MAX(snapshot_date) AS d FROM ranking_snapshots WHERE snapshot_date <= ?", [cutoff])
    if not d or not d[0]["d"]:
        return None, []
    rows = db.query("SELECT person_id, rank FROM ranking_snapshots WHERE snapshot_date = ?", [d[0]["d"]])
    return d[0]["d"], rows


def dump(name, obj):
    os.makedirs(SITE_DATA, exist_ok=True)
    with open(os.path.join(SITE_DATA, name), "w") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def main():
    out = sync.main()
    if out is None or os.environ.get("CATCHUP_ONLY") == "1":   # catch-up runs only sync
        return
    data, db, info = out
    w_sync = db.rows_written
    today = info["export_date"][:10]

    wcif = worlds.fetch_wcif(config.WORLDS_ID)
    rounds, field, start = worlds.rounds_and_field(wcif, config.EVENT)

    # backfill weekly history once (only when the sync left enough budget)
    if w_sync < 40_000:
        min_date = db.query("SELECT MIN(snapshot_date) AS d FROM ranking_snapshots")[0]["d"]
        for d in backfill_dates(today, min_date):
            rows, _ = model.rank(data, d)
            write_snapshot(db, d, rows)
            write_chance(db, d, worlds.simulate(data, d, rounds, field, n_sims=5000))
            print("backfilled", d)

    cur, _ = model.rank(data, today)
    write_snapshot(db, today, cur)
    prev_date, prev = previous_snapshot(db, today)
    cmp = compare(cur, prev, data["persons"])

    sim = worlds.simulate(data, today, rounds, field)
    write_chance(db, today, sim)
    bt = worlds.backtest(data, "WC2025")

    hist = db.query("SELECT s.snapshot_date, s.cut_r1_p50, s.cut_r2_p50, s.field_size, f.p_r2, f.p_final "
                    "FROM sim_runs s LEFT JOIN final_chance f ON f.snapshot_date = s.snapshot_date "
                    "AND f.person_id = ? ORDER BY s.snapshot_date", [config.ME])
    rank_hist = db.query("SELECT snapshot_date, rank, metric FROM ranking_snapshots "
                         "WHERE person_id = ? ORDER BY snapshot_date", [config.ME])
    names = data["persons"]
    chances = sorted(({"person_id": pid, "name": names.get(pid, {}).get("name"),
                       "country": names.get(pid, {}).get("country_id"),
                       "p_r2": round(v[0], 4), "p_final": round(v[-1], 4),
                       "fallback": pid in sim["fallback"]} for pid, v in sim["p"].items()),
                     key=lambda r: -r["p_final"])

    dump("meta.json", {"export_date": info["export_date"], "export_version": info["export_version"],
                       "snapshot_date": today, "prev_snapshot_date": prev_date, "me": config.ME,
                       "event": config.EVENT,
                       "settings": {k: getattr(config, k) for k in
                                    ["WINDOW_DAYS", "HALF_LIFE_DAYS", "MIN_ATTEMPTS", "ROUND_ATTEMPTS",
                                     "TIME_LIMIT", "START_DATE"]},
                       "generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")})
    dump("ranking.json", cmp)
    dump("history.json", {"chance": hist, "rank": rank_hist})
    dump("worlds.json", {"competition_id": config.WORLDS_ID, "start_date": start, "rounds": rounds,
                         "field": sim["field"], "fallback": len(sim["fallback"]), "n_sims": sim["n_sims"],
                         "cuts": sim["cuts"], "me": sim["p"].get(config.ME), "chances": chances,
                         "backtest": bt, "past": past_worlds(data)})
    print(json.dumps({"snapshot": today, "ranked": len(cur), "me": cmp["me"] and cmp["me"]["rank"],
                      "p_final": sim["p"].get(config.ME), "rows_written_total": db.rows_written}))


def past_worlds(data):
    """Finalists and worst qualifying single per round at past Worlds in the data."""
    out = []
    for cid in sorted({r["competition_id"] for r in data["worlds_results"]}):
        res = [r for r in data["worlds_results"] if r["competition_id"] == cid]
        by = {}
        for r in res:
            by.setdefault(r["round_type_id"], []).append(r)
        order = sorted(by, key=lambda k: {"0": 0, "h": 0, "1": 1, "d": 1, "2": 2, "e": 2, "3": 3, "g": 3}.get(k, 9))
        rounds = []
        for i, rt in enumerate(order):
            nxt = {r["person_id"] for r in by[order[i + 1]]} if i + 1 < len(order) else set()
            adv = [r["best"] for r in by[rt] if r["person_id"] in nxt and r["best"] > 0]
            rounds.append({"round": rt, "competitors": len(by[rt]), "advanced": len(adv),
                           "cut": max(adv) if adv else None})
        out.append({"competition_id": cid, "rounds": rounds})
    return out


if __name__ == "__main__":
    main()
