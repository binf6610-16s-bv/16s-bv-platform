"""SCRUM-54: the "Did the controls work?" panel, on a small database built from schema.sql.

    python3 -m unittest discover -s platform/tests -v
"""
import importlib.util
import sqlite3
import sys
import unittest
from pathlib import Path

PLATFORM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLATFORM))
from panels import controls  # noqa: E402

HAS_DASH = all(importlib.util.find_spec(m) for m in ("dash", "plotly"))


def database():
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript((PLATFORM / "schema.sql").read_text())
    db.execute("INSERT INTO pipelines (pipeline_id, name, title, ecr_repository) VALUES (1, '16s-bv', '16S', '16s-bv-pipeline')")
    db.execute("INSERT INTO pipeline_versions (version_id, pipeline_id, version, git_tag, image_tag, job_definition) "
               "VALUES (1, 1, '1.0.0', 'v1.0.0', '1.0.0', 'jobdef:1')")
    db.execute("INSERT INTO runs (run_id, version_id, input_uri, samplesheet_uri) VALUES (1, 1, 's3://b/i/', 's3://b/i/s.csv')")
    db.executemany("INSERT INTO samples (run_id, sample_id, grp) VALUES (1, ?, ?)",
                   [("mock_even_1", "mock_even"), ("neg_1", "negative_control"), ("neg_2", "negative_control"), ("s1", "bv")])
    db.executemany("INSERT INTO controls (run_id, sample_id, genus, reads, expected_in_mock) VALUES (1, ?, ?, ?, ?)", [
        ("mock_even_1", "Lactobacillus", 500, 1), ("mock_even_1", "Staphylococcus", 300, 1), ("mock_even_1", "Listeria", 0, 1),
        ("mock_even_1", "Ralstonia", 20, 0), ("mock_even_1", "unassigned", 40, None),
        ("neg_1", "Flavobacterium", 600, None), ("neg_1", "Pseudomonas", 200, None), ("neg_1", "Pedobacter", 50, None),
        ("neg_1", "Sphingomonas", 10, None), ("neg_1", "unassigned", 90, None),
        ("neg_2", "unassigned", 30, None)])
    return db


class ControlsPanel(unittest.TestCase):
    def setUp(self):
        self.db = database()
        self.frame = controls.data(self.db, 1)

    def test_each_mock_against_its_expected_genera(self):
        mock = controls.mock_summary(self.frame).iloc[0]
        self.assertEqual((mock["expected_found"], mock["expected_total"]), (2, 3))
        self.assertEqual(mock["missing"], "Listeria")
        self.assertEqual((mock["stray_genera"], mock["stray_reads"]), (1, 20))
        self.assertEqual(mock["mock"], "Even mock (HM-782D)")

    def test_each_blank_with_its_reads_and_main_genera(self):
        blanks = controls.blank_summary(self.frame).set_index("sample_id")
        self.assertEqual(blanks.loc["neg_1", "reads"], 950)
        self.assertEqual(blanks.loc["neg_1", "assigned_reads"], 860)
        self.assertEqual(blanks.loc["neg_1", "main_genera"], "Flavobacterium (600), Pseudomonas (200), Pedobacter (50)")
        self.assertEqual((blanks.loc["neg_2", "reads"], blanks.loc["neg_2", "main_genera"]), (30, "none"),
                         "a blank with only unassigned reads still appears")

    def test_swabs_are_not_controls(self):
        self.assertNotIn("s1", set(controls.mock_summary(self.frame)["sample_id"]) |
                         set(controls.blank_summary(self.frame)["sample_id"]))

    @unittest.skipUnless(HAS_DASH, "needs dash and plotly")
    def test_the_panel_draws(self):
        controls.panel(self.db, 1)
        self.assertEqual(len(controls.figure(self.frame, "mock_even_1").data), 2)


if __name__ == "__main__":
    unittest.main()
