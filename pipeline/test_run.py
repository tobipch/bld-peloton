"""Date logic tests for run.py, no Cloudflare needed: python pipeline/test_run.py"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
import db as dbm  # noqa: E402
import run  # noqa: E402


class BackfillDates(unittest.TestCase):
    def test_all_weeks_older_than_min(self):
        self.assertEqual(run.backfill_dates("2026-11-30", "2026-11-27"),
                         ["2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26",
                          "2026-11-02", "2026-11-09", "2026-11-16", "2026-11-23"])

    def test_only_missing_weeks(self):
        # oldest snapshot 2026-10-20 -> only weeks before it
        self.assertEqual(run.backfill_dates("2026-11-30", "2026-10-20"),
                         ["2026-10-05", "2026-10-12", "2026-10-19"])

    def test_done(self):
        self.assertEqual(run.backfill_dates("2026-11-30", "2026-10-05"), [])

    def test_no_snapshots(self):
        self.assertEqual(len(run.backfill_dates("2026-11-30", None)), 8)


class PreviousSnapshot(unittest.TestCase):
    def test_at_least_six_days_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = dbm.Local(os.path.join(tmp, "t.sqlite"))
            db.query("CREATE TABLE ranking_snapshots (snapshot_date TEXT, person_id TEXT, rank INTEGER)")
            for d in ["2026-11-23", "2026-11-24", "2026-11-27", "2026-11-28"]:
                db.query("INSERT INTO ranking_snapshots VALUES (?, 'X', 1)", [d])
            self.assertEqual(run.previous_snapshot(db, "2026-11-30")[0], "2026-11-24")
            self.assertEqual(run.previous_snapshot(db, "2026-11-29")[0], "2026-11-23")
            self.assertEqual(run.previous_snapshot(db, "2026-11-28")[0], None)


class CatchUp(unittest.TestCase):
    def test_catchup_only_syncs(self):
        with mock.patch.dict(os.environ, {"CATCHUP_ONLY": "1"}), \
             mock.patch.object(run.sync, "main", return_value=({}, None, {})), \
             mock.patch.object(run.worlds, "fetch_wcif") as wcif:
            run.main()
            wcif.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
