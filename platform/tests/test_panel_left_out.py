"""SCRUM-53: the panel naming the swabs left out of the diversity tests, and the depth.

    python3 -m unittest discover -s platform/tests -v
"""
import importlib.util
import sqlite3
import sys
import unittest
from pathlib import Path

PLATFORM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLATFORM))
from panels import left_out  # noqa: E402

HAS_DASH = all(importlib.util.find_spec(m) for m in ("dash", "plotly"))


def database():
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript((PLATFORM / "schema.sql").read_text())
    db.execute("INSERT INTO pipelines (pipeline_id, name, title, ecr_repository) VALUES (1, '16s-bv', '16S', '16s-bv-pipeline')")
    db.execute("INSERT INTO pipeline_versions (version_id, pipeline_id, version, git_tag, image_tag, job_definition) "
               "VALUES (1, 1, '1.1.0', 'v1.1.0', '1.1.0', 'jobdef:1')")
    for run_id, depth in [(1, "13000"), (2, "10000"), (3, None)]:
        db.execute("INSERT INTO runs (run_id, version_id, input_uri, samplesheet_uri) VALUES (?, 1, 's3://b/i/', 's3://b/i/s.csv')",
                   (run_id,))
        if depth:
            db.execute("INSERT INTO run_settings VALUES (?, 'rarefaction_depth', ?)", (run_id, depth))
        db.executemany("INSERT INTO samples (run_id, sample_id, grp) VALUES (?, ?, ?)",
                       [(run_id, "s1", "bv"), (run_id, "s2", "no_bv"), (run_id, "s3", "bv_unknown")])
    db.executemany("INSERT INTO rarefaction_excluded VALUES (1, ?, ?)", [("s2", 12000), ("s3", 0)])
    return db


class LeftOutPanel(unittest.TestCase):
    def setUp(self):
        self.db = database()

    def test_the_depth(self):
        self.assertEqual(left_out.depth(self.db, 1), 13000)
        self.assertIsNone(left_out.depth(self.db, 3))

    def test_the_swabs_left_out_are_named_with_their_group(self):
        frame = left_out.data(self.db, 1)
        self.assertEqual(frame.to_dict("records"), [{"sample_id": "s3", "group": "BV unknown", "assigned_reads": 0},
                                                    {"sample_id": "s2", "group": "No BV", "assigned_reads": 12000}])

    def test_the_sentence(self):
        self.assertIn("13,000", left_out.summary(13000, left_out.data(self.db, 1)))
        self.assertIn("2 swabs were left out", left_out.summary(13000, left_out.data(self.db, 1)))
        self.assertIn("none was left out", left_out.summary(10000, left_out.data(self.db, 2)))
        self.assertIn("not recorded", left_out.summary(None, left_out.data(self.db, 3)))

    @unittest.skipUnless(HAS_DASH, "needs dash and plotly")
    def test_the_panel_draws(self):
        left_out.panel(self.db, 1)
        left_out.panel(self.db, 2)


if __name__ == "__main__":
    unittest.main()
