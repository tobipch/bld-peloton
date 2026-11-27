"""Part 1: incremental sync of the WCA export (one event) into D1.

Each competition carries a fingerprint (fp) of its results. Only new or changed
competitions are (re)written, oldest first, until WRITE_BUDGET is reached; the
remainder is picked up by the next run.
"""
import hashlib
import json
import os
import sys

import config
import db as dbm
import wca

WORK = os.environ.get("WORK_DIR", "work")


def fingerprint(comp, results):
    h = hashlib.sha1(json.dumps(comp, sort_keys=True).encode())
    for r in sorted(results, key=lambda r: r["id"]):
        h.update(json.dumps([r[c] for c in wca.RESULT_COLS]).encode())
    return h.hexdigest()[:16]


def apply_schema(db):
    sql = open(os.path.join(os.path.dirname(__file__), "schema.sql")).read()
    for stmt in sql.split(";\n"):
        if stmt.strip():
            db.query(stmt)


def get_export():
    info = wca.export_info(config.EXPORT_API)
    version = info["export_version"].lstrip("v")
    if version.split(".")[0] != config.EXPORT_MAJOR:
        sys.exit(f"Export major version changed: {info['export_version']} - review the code")
    os.makedirs(WORK, exist_ok=True)
    stamp = info["export_date"][:10]
    path = wca.download(info["tsv_url"], os.path.join(WORK, f"wca_export_{stamp}.tsv.zip"))
    return info, path


def sync(db, data, export_date):
    apply_schema(db)
    w0 = db.rows_written

    # small lookup tables: upsert only when the row count differs
    for table, rows, key in [("countries", data["countries"], "id"),
                             ("round_types", data["round_types"], "id"),
                             ("formats", data["formats"], "id")]:
        n = db.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
        if n != len(rows):
            cols = list(rows[0])
            dbm.insert_rows(db, table, cols, [[r[c] for c in cols] for r in rows], conflict=[key])

    # persons: new or changed only
    have = {r["wca_id"]: (r["name"], r["country_id"], r["gender"])
            for r in db.query("SELECT wca_id, name, country_id, gender FROM persons")}
    cols = ["wca_id", "name", "country_id", "gender"]
    todo = [[p[c] for c in cols] for pid, p in data["persons"].items()
            if have.get(pid) != (p["name"], p["country_id"], p["gender"])]
    dbm.insert_rows(db, "persons", cols, todo, conflict=["wca_id"])
    persons_written = len(todo)

    # competitions: compare fingerprints
    by_comp = {}
    for r in data["results"]:
        by_comp.setdefault(r["competition_id"], []).append(r)
    stored = {r["id"]: r["fp"] for r in db.query("SELECT id, fp FROM competitions")}
    fps = {cid: fingerprint(c, by_comp.get(cid, [])) for cid, c in data["competitions"].items()}
    changed = sorted((cid for cid in fps if stored.get(cid) != fps[cid]),
                     key=lambda cid: (data["competitions"][cid]["end_date"], cid))
    gone = [cid for cid in stored if cid not in fps]

    # competitions that disappeared from the export (or moved before START_DATE)
    for i in range(0, len(gone), 200):
        part = ",".join(dbm.lit(c) for c in gone[i:i + 200])
        db.query(f"DELETE FROM results WHERE competition_id IN ({part})")
        db.query(f"DELETE FROM competitions WHERE id IN ({part})")

    # results that vanished from already stored, changed competitions
    old = [cid for cid in changed if cid in stored]
    for i in range(0, len(old), 200):
        part = old[i:i + 200]
        keep = {r["id"] for cid in part for r in by_comp.get(cid, [])}
        ids = [r["id"] for r in db.query(
            "SELECT id FROM results WHERE competition_id IN (" + ",".join(dbm.lit(c) for c in part) + ")")]
        drop = [x for x in ids if x not in keep]
        for j in range(0, len(drop), 500):
            db.query("DELETE FROM results WHERE id IN (" + ",".join(map(str, drop[j:j + 500])) + ")")

    done = 0
    ccols = ["id", "name", "country_id", "start_date", "end_date", "fp"]
    batch = []
    for cid in changed:
        # results + person index ~ 2 writes per result, competition + its pk ~ 2
        est = 2 * len(by_comp.get(cid, [])) + 2
        if db.rows_written - w0 + est + sum(2 * len(by_comp[c]) + 2 for c in batch) > config.WRITE_BUDGET:
            break
        batch.append(cid)
        if sum(len(by_comp[c]) for c in batch) >= 300:
            _write_batch(db, data, by_comp, fps, batch, ccols)
            done += len(batch)
            batch = []
    if batch:
        _write_batch(db, data, by_comp, fps, batch, ccols)
        done += len(batch)

    pending = len(changed) - done
    for k, v in [("export_date", export_date), ("start_date", config.START_DATE),
                 ("pending_competitions", str(pending))]:
        db.query("INSERT INTO meta (key, value) VALUES (?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", [k, v])
    return {"persons_written": persons_written, "competitions_changed": len(changed),
            "competitions_written": done, "competitions_removed": len(gone),
            "pending": pending, "rows_written": db.rows_written - w0}


def _write_batch(db, data, by_comp, fps, batch, ccols):
    rows = [[r[c] for c in wca.RESULT_COLS] for cid in batch for r in by_comp[cid]]
    dbm.insert_rows(db, "results", wca.RESULT_COLS, rows, conflict=["id"])
    # competition row (with fp) last: a crash before this simply retries next run
    comps = [[data["competitions"][cid][c] for c in ccols[:-1]] + [fps[cid]] for cid in batch]
    dbm.insert_rows(db, "competitions", ccols, comps, conflict=["id"])


def pending_in_db():
    db = dbm.connect(config.DB_NAME, config.ACCOUNT_ID)
    try:
        rows = db.query("SELECT value FROM meta WHERE key='pending_competitions'")
    except Exception:
        return True  # no schema yet -> bootstrap
    return not rows or rows[0]["value"] != "0"


def main():
    if os.environ.get("CATCHUP_ONLY") == "1" and not pending_in_db():
        print("nothing pending, catch-up run skipped")
        return None
    info, path = get_export()
    print(f"export {info['export_version']} from {info['export_date']}")
    data = wca.load(path, config.EVENT, config.START_DATE)
    print(f"parsed: {len(data['results'])} results, {len(data['competitions'])} competitions, "
          f"{len(data['persons'])} persons since {config.START_DATE}")
    db = dbm.connect(config.DB_NAME, config.ACCOUNT_ID)
    stats = sync(db, data, info["export_date"])
    print(json.dumps(stats))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write(f"### Sync\nExport {info['export_date']}\n\n```\n{json.dumps(stats, indent=1)}\n```\n")
            if stats["pending"]:
                f.write(f"\n**{stats['pending']} competitions pending** (daily write budget). "
                        "Run the workflow again tomorrow.\n")
    return data, db, info


if __name__ == "__main__":
    main()
