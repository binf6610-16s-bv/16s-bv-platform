#!/usr/bin/env python3
"""The QC panel on a small database.  python3 platform/tests/test_panel_sample_qc.py"""
import os
import sqlite3
import sys
import unittest

PLATFORM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, PLATFORM)
from panels import sample_qc  # noqa: E402

with open(os.path.join(PLATFORM, "schema.sql")) as fh:
    SCHEMA = fh.read()
OPEN = []


def database(depth="10000"):
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    OPEN.append(con)
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("INSERT INTO pipelines VALUES (1, '16s-bv', '16S BV', NULL, '16s-bv-pipeline')")
    con.execute("INSERT INTO pipeline_versions (version_id, pipeline_id, version, git_tag, image_tag, job_definition) "
                "VALUES (1, 1, '1.1.0', 'v1.1.0', '1.1.0', '16s-bv:2')")
    con.execute("INSERT INTO runs (run_id, version_id, input_uri, samplesheet_uri, status) "
                "VALUES (1, 1, 's3://b/input/smoke/', 's3://b/input/smoke/samplesheet.csv', 'SUCCEEDED')")
    if depth is not None:
        con.execute("INSERT INTO run_settings VALUES (1, 'rarefaction_depth', ?)", (depth,))
    rows = [("neg_1", "negative_control", 2239, 1365, 662, 400),
            ("s2", "no_bv", 30000, 20000, 13000, 9000),          # below the depth of 10,000
            ("mock_1", "mock_even", 30000, 26680, 16684, 16000),
            ("s1", "bv", 30000, 24000, 16000, 15000)]
    for sid, grp, *counts in rows:
        con.execute("INSERT INTO samples VALUES (1, ?, ?, NULL)", (sid, grp))
        con.execute("INSERT INTO sample_qc VALUES (1, ?, ?, ?, ?, ?)", (sid, *counts))
    return con


class SampleQcPanel(unittest.TestCase):
    def tearDown(self):
        while OPEN:
            OPEN.pop().close()

    def test_one_row_per_sample_swabs_first(self):
        frame = sample_qc.data(database(), 1)
        self.assertEqual(list(frame["sample_id"]), ["s1", "s2", "mock_1", "neg_1"])
        self.assertEqual(list(frame["group"]), ["BV", "No BV", "Mock (even)", "Blank"])

    def test_shares_of_reads_in(self):
        s1 = sample_qc.data(database(), 1).set_index("sample_id").loc["s1"]
        self.assertEqual((s1.pct_kept, s1.pct_merged, s1.pct_assigned), (80.0, 53.3, 50.0))

    def test_swabs_below_the_depth_are_marked_controls_are_not(self):
        frame = sample_qc.data(database(), 1).set_index("sample_id")
        self.assertEqual(frame.loc["s1", "reaches_depth"], "yes")
        self.assertEqual(frame.loc["s2", "reaches_depth"], "no: left out")
        self.assertEqual(frame.loc["neg_1", "reaches_depth"], "")
        self.assertIn("1 swab had fewer than 10,000 assigned reads", sample_qc.summary(frame.reset_index(), 10000))

    def test_a_deeper_depth_changes_the_marks(self):
        frame = sample_qc.data(database(depth="16000"), 1).set_index("sample_id")
        self.assertEqual(frame.loc["s1", "reaches_depth"], "no: left out")

    def test_no_depth_recorded(self):
        frame = sample_qc.data(database(depth=None), 1)
        self.assertTrue((frame["reaches_depth"] == "").all())
        self.assertNotIn("depth", sample_qc.summary(frame, None))

    def test_empty_run(self):
        con = database()
        con.execute("DELETE FROM sample_qc")
        self.assertEqual(sample_qc.summary(sample_qc.data(con, 1), 10000), "This run has no QC results loaded.")

    def test_panel_draws(self):
        try:
            import dash  # noqa: F401
        except ImportError:
            self.skipTest("dash not installed")
        div = sample_qc.panel(database(), 1)
        self.assertEqual(div.children[0].children, "Did each sample give enough good reads?")
        self.assertEqual(len(div.children[2].data), 4)

    def test_one_missing_assigned_count_is_not_available(self):
        con = database()
        con.execute("UPDATE sample_qc SET assigned = NULL WHERE sample_id = 's1'")
        frame = sample_qc.data(con, 1).set_index("sample_id")
        self.assertIsNone(frame.loc["s1", "assigned"])
        self.assertIsNone(frame.loc["s1", "pct_assigned"])
        self.assertEqual(frame.loc["s1", "reaches_depth"], "Not available")   # not "left out": we can't tell
        self.assertEqual(frame.loc["s1", "pct_kept"], 80.0)                    # the other counts still show
        self.assertEqual(frame.loc["s2", "reaches_depth"], "no: left out")
        text = sample_qc.summary(frame.reset_index(), 10000)
        self.assertIn("1 swab had fewer than 10,000", text)
        self.assertIn("The assigned reads of s1 are not available", text)

    def test_every_count_missing_does_not_crash(self):
        con = database()
        con.execute("UPDATE sample_qc SET reads_in = NULL, pairs_kept = NULL, merged = NULL, assigned = NULL")
        frame = sample_qc.data(con, 1)
        self.assertTrue(frame["pct_assigned"].isna().all())
        self.assertEqual(list(frame["reaches_depth"]), ["Not available", "Not available", "", ""])
        text = sample_qc.summary(frame, 10000)
        self.assertNotIn("nan", text)
        self.assertNotIn("Every swab reached", text)

    def test_panel_shows_not_available(self):
        try:
            import dash  # noqa: F401
        except ImportError:
            self.skipTest("dash not installed")
        import json
        con = database()
        con.execute("UPDATE sample_qc SET assigned = NULL WHERE sample_id = 's1'")
        table = sample_qc.panel(con, 1).children[2]
        s1 = next(r for r in table.data if r["sample_id"] == "s1")
        self.assertIsNone(s1["assigned"])                        # sent as null, not NaN
        self.assertEqual(s1["reaches_depth"], "Not available")
        json.dumps(table.data, allow_nan=False)                   # valid JSON for the browser
        assigned = next(c for c in table.columns if c["id"] == "assigned")
        self.assertEqual(assigned["format"]["nully"], "Not available")


if __name__ == "__main__":
    unittest.main(verbosity=1)
