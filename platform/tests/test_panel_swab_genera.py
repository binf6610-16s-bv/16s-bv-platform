"""SCRUM-52: the "What does each swab hold?" panel, on a small database built from schema.sql.

    python3 -m unittest discover -s platform/tests -v
"""
import importlib.util
import sqlite3
import sys
import unittest
from pathlib import Path

PLATFORM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLATFORM))
from panels import swab_genera  # noqa: E402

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
                   [("bv_1", "bv"), ("nobv_1", "no_bv"), ("nobv_2", "no_bv"), ("mock_1", "mock_even")])
    db.executemany("INSERT INTO genus_counts (run_id, sample_id, genus, reads, share) VALUES (1, ?, ?, ?, ?)", [
        ("bv_1", "Gardnerella", 500, 0.5), ("bv_1", "Prevotella", 300, 0.3), ("bv_1", "Sneathia", 100, 0.1),
        ("nobv_1", "Lactobacillus", 900, 0.9), ("nobv_1", "Gardnerella", 50, 0.05),
        ("mock_1", "Staphylococcus", 100, 1.0)])
    return db


class SwabGeneraPanel(unittest.TestCase):
    def setUp(self):
        self.db = database()

    def test_bars_add_up_and_swabs_are_grouped(self):
        frame = swab_genera.data(self.db, 1, top=2)
        self.assertEqual(list(frame.columns), ["sample_id", "grp", "genus", "share"])
        self.assertNotIn("mock_1", set(frame["sample_id"]), "only swabs, not the controls")
        self.assertEqual(list(dict.fromkeys(frame["sample_id"])), ["bv_1", "nobv_1"], "bv before no_bv")
        for _, bar in frame.groupby("sample_id"):
            self.assertAlmostEqual(bar["share"].sum(), 1.0)

    def test_top_genera_named_and_the_rest_summed(self):
        frame = swab_genera.data(self.db, 1, top=2).set_index(["sample_id", "genus"])["share"]
        self.assertAlmostEqual(frame[("bv_1", "Gardnerella")], 0.5)
        self.assertAlmostEqual(frame[("bv_1", swab_genera.OTHER)], 0.4, msg="Prevotella and Sneathia")
        self.assertAlmostEqual(frame[("bv_1", swab_genera.UNASSIGNED)], 0.1)
        self.assertAlmostEqual(frame[("nobv_1", swab_genera.UNASSIGNED)], 0.05)

    def test_a_swabs_largest_genus_is_named_even_if_rare_elsewhere(self):
        self.db.execute("INSERT INTO samples (run_id, sample_id, grp) VALUES (1, 'nobv_3', 'no_bv')")
        self.db.executemany("INSERT INTO genus_counts (run_id, sample_id, genus, reads, share) VALUES (1, 'nobv_3', ?, ?, ?)",
                            [("Leptotrichia", 175, 0.175), ("Lactobacillus", 10, 0.01)])
        frame = swab_genera.data(self.db, 1, top=2)
        self.assertIn("Leptotrichia", set(frame["genus"]), "the largest genus of nobv_3 is named, not hidden in Other")
        self.assertEqual(frame.attrs["order"][:2], ["Lactobacillus", "Gardnerella"])
        self.assertEqual(frame.attrs["order"][-2:], [swab_genera.OTHER, swab_genera.UNASSIGNED])

    def many_swabs(self, dominant, common=10):
        """A run of `dominant` swabs, each with its own largest genus (rare elsewhere), plus `common`
        genera at 4 % in every swab, which together outweigh any one swab's largest genus."""
        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript((PLATFORM / "schema.sql").read_text())
        db.execute("INSERT INTO pipelines (pipeline_id, name, title, ecr_repository) VALUES (1, '16s-bv', '16S', 'r')")
        db.execute("INSERT INTO pipeline_versions (version_id, pipeline_id, version, git_tag, image_tag, job_definition) "
                   "VALUES (1, 1, '1.1.0', 'v1.1.0', '1.1.0', 'j:1')")
        db.execute("INSERT INTO runs (run_id, version_id, input_uri, samplesheet_uri) VALUES (1, 1, 's3://b/i/', 's3://b/i/s.csv')")
        for i in range(dominant):
            swab = f"s{i:02d}"
            db.execute("INSERT INTO samples (run_id, sample_id, grp) VALUES (1, ?, ?)", (swab, "bv" if i % 2 else "no_bv"))
            rows = [(swab, f"Dominant{i:02d}", 0.40 - i * 0.001)] + [(swab, f"Common{j}", 0.04) for j in range(common)]
            db.executemany("INSERT INTO genus_counts (run_id, sample_id, genus, reads, share) VALUES (1, ?, ?, 1, ?)", rows)
        return db

    def test_each_swabs_largest_genus_comes_before_the_common_genera(self):
        # 15 swabs, each with its own largest genus, plus 10 genera common to all: 25 candidates for 20 colours.
        frame = swab_genera.data(self.many_swabs(15), 1)
        named = [g for g in frame.attrs["order"] if g not in swab_genera.REST_COLORS]
        self.assertEqual(len(named), swab_genera.MAX_NAMED)
        self.assertTrue(all(f"Dominant{i:02d}" in named for i in range(15)), "every swab's largest genus is named")
        self.assertEqual(sum(g.startswith("Common") for g in named), 5, "the common genera fill the 5 places left")
        self.assertEqual(frame.attrs["largest_not_named"], [])

    def test_more_largest_genera_than_colours_names_the_swabs_left_in_other(self):
        frame = swab_genera.data(self.many_swabs(22), 1)
        named = [g for g in frame.attrs["order"] if g not in swab_genera.REST_COLORS]
        self.assertEqual(len(named), swab_genera.MAX_NAMED)
        self.assertTrue(all(g.startswith("Dominant") for g in named), "the swabs' largest genera take every place")
        self.assertEqual(frame.attrs["largest_not_named"], ["s20", "s21"], "the two with the smallest shares")
        for swab in ("s20", "s21"):
            self.assertNotIn(f"Dominant{swab[1:]}", set(frame[frame.sample_id == swab]["genus"]))

    @unittest.skipUnless(HAS_DASH, "needs dash and plotly")
    def test_the_panel_says_which_swabs_largest_genus_is_in_other(self):
        text = str(swab_genera.panel(self.many_swabs(22), 1))
        self.assertIn("Up to 20 genera are named", text)
        self.assertIn("s20, s21", text)

    def test_every_named_genus_gets_its_own_colour(self):
        order = [f"g{i}" for i in range(20)] + [swab_genera.OTHER, swab_genera.UNASSIGNED]
        colours = swab_genera.colors(order)
        named = [colours[g] for g in order[:20]]
        self.assertEqual(len(set(named)), 20, "no two named genera share a colour")
        self.assertNotIn(colours[swab_genera.UNASSIGNED], named)
        self.assertNotIn(colours[swab_genera.OTHER], named)

    def test_a_swab_without_reads_is_named(self):
        self.assertEqual(swab_genera.no_reads(self.db, 1), ["nobv_2"])

    def test_an_empty_run(self):
        self.assertTrue(swab_genera.data(self.db, 99).empty)

    @unittest.skipUnless(HAS_DASH, "needs dash and plotly")
    def test_the_panel_draws(self):
        swab_genera.panel(self.db, 1)
        self.assertEqual(len(swab_genera.figure(swab_genera.data(self.db, 1, top=2)).data), 4)


if __name__ == "__main__":
    unittest.main()
