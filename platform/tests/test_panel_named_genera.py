"""SCRUM-61: the Lactobacillus, Gardnerella and Fannyhessea panel, on a small database built from schema.sql.

    python3 -m unittest discover -s platform/tests -v
"""
import importlib.util
import sqlite3
import sys
import unittest
from pathlib import Path

PLATFORM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLATFORM))
from panels import named_genera  # noqa: E402

HAS_DASH = all(importlib.util.find_spec(m) for m in ("dash", "plotly"))


def database():
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript((PLATFORM / "schema.sql").read_text())
    db.execute("INSERT INTO pipelines (pipeline_id, name, title, ecr_repository) VALUES (1, '16s-bv', '16S', '16s-bv-pipeline')")
    db.execute("INSERT INTO pipeline_versions (version_id, pipeline_id, version, git_tag, image_tag, job_definition) "
               "VALUES (1, 1, '1.1.0', 'v1.1.0', '1.1.0', 'jobdef:1')")
    db.execute("INSERT INTO runs (run_id, version_id, input_uri, samplesheet_uri) VALUES (1, 1, 's3://b/i/', 's3://b/i/s.csv')")
    db.executemany("INSERT INTO samples (run_id, sample_id, grp) VALUES (1, ?, ?)",
                   [("bv_1", "bv"), ("bv_2", "bv"), ("nobv_1", "no_bv"), ("mock_1", "mock_even")])
    db.executemany("INSERT INTO genus_counts (run_id, sample_id, genus, reads, share) VALUES (1, ?, ?, ?, ?)", [
        ("bv_1", "Gardnerella", 500, 0.5), ("bv_2", "Gardnerella", 300, 0.3),
        ("nobv_1", "Lactobacillus", 900, 0.9), ("mock_1", "Lactobacillus", 100, 1.0)])
    db.executemany("INSERT INTO differential_genera VALUES (1, ?, ?, ?, ?, ?, ?, ?)", [
        ("Lactobacillus", 1.0, 0.01, 0.80, -6.32, 0.001, 0.004),
        ("Gardnerella", 1.0, 0.40, 0.175, 1.19, 0.20, 0.30)])
    return db


class NamedGeneraPanel(unittest.TestCase):
    def setUp(self):
        self.db = database()

    def test_every_swab_and_genus_with_zero_when_absent(self):
        frame = named_genera.data(self.db, 1)
        self.assertEqual(len(frame), 3 * 3)                       # 3 swabs x 3 genera, no mock
        shares = frame.set_index(["sample_id", "genus"])["share"]
        self.assertEqual(shares[("nobv_1", "Lactobacillus")], 0.9)
        self.assertEqual(shares[("bv_1", "Lactobacillus")], 0.0)   # the swab has none

    def test_stats_from_step_11(self):
        tested = named_genera.stats(self.db, 1)
        self.assertEqual(tested["Lactobacillus"][4], 0.004)       # its FDR
        self.assertIsNone(tested["Fannyhessea"])                  # not tested

    @unittest.skipUnless(HAS_DASH, "needs dash and plotly")
    def test_panel_draws_plot_and_table(self):
        from dash import dash_table
        part = named_genera.panel(self.db, 1)
        table = next(c for c in part.children if isinstance(c, dash_table.DataTable))
        self.assertEqual([r["differs"] for r in table.data], ["yes", "no", ""])
        self.assertEqual(table.data[2]["bv"], "Not tested")

    @unittest.skipUnless(HAS_DASH, "needs dash and plotly")
    def test_blank_values_and_infinite_fold_change(self):
        from dash import dash_table
        self.db.execute("UPDATE differential_genera SET fdr = NULL, mean_share_bv = NULL WHERE genus = 'Gardnerella'")
        self.db.execute("UPDATE differential_genera SET log2_fold_change = -1e999 WHERE genus = 'Lactobacillus'")
        part = named_genera.panel(self.db, 1)
        table = next(c for c in part.children if isinstance(c, dash_table.DataTable))
        self.assertEqual(table.data[0]["fold"], "only in no BV")
        self.assertEqual(table.data[1]["fdr"], "Not available")
        self.assertEqual(table.data[1]["bv"], "Not available")
        self.assertEqual(table.data[1]["differs"], "Not available")

    @unittest.skipUnless(HAS_DASH, "needs dash and plotly")
    def test_empty_run_uses_the_question_as_heading(self):
        self.db.execute("DELETE FROM samples WHERE grp IN ('bv', 'no_bv')")
        self.assertEqual(named_genera.panel(self.db, 1).children[0].children, named_genera.QUESTION)


if __name__ == "__main__":
    unittest.main()
