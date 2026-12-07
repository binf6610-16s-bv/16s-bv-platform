"""SCRUM-15: checks that platform/schema.sql builds and keeps the data consistent.

    python3 -m unittest discover -s platform/tests -v
"""
import math
import sqlite3
import unittest
from pathlib import Path

SCHEMA = Path(__file__).resolve().parents[1] / "schema.sql"


def connect():
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA.read_text())
    return db


def add_16s_versions(db):
    db.execute("INSERT INTO pipelines (pipeline_id, name, title, ecr_repository) "
               "VALUES (1, '16s-bv', '16S amplicons, BV vs no BV', '16s-bv-pipeline')")
    db.execute("INSERT INTO pipeline_versions (version_id, pipeline_id, version, git_tag, image_tag, job_definition) "
               "VALUES (1, 1, '1.0.0', 'v1.0.0', '1.0.0', 'jobdef:1'), (2, 1, '1.1.0', 'v1.1.0', '1.1.0', 'jobdef:2')")
    db.execute("INSERT INTO version_settings (version_id, name, label, value_type, default_value, min_value, max_value, step) "
               "VALUES (2, 'rarefaction_depth', 'Rarefaction depth (assigned reads per swab)', 'integer', '10000', 1000, 20000, 1000)")


def add_run(db, run_id=1, version_id=2, depth="13000"):
    db.execute("INSERT INTO runs (run_id, version_id, input_uri, samplesheet_uri) VALUES (?, ?, 's3://b/input/smoke/', 's3://b/input/smoke/samplesheet.csv')",
               (run_id, version_id))
    db.execute("INSERT INTO run_settings VALUES (?, 'rarefaction_depth', ?)", (run_id, depth))
    db.executemany("INSERT INTO samples (run_id, sample_id, grp) VALUES (?, ?, ?)",
                   [(run_id, "s115_1", "bv"), (run_id, "s124_1", "no_bv"), (run_id, "mock_hm782d", "mock_even")])


class SchemaTest(unittest.TestCase):
    def setUp(self):
        self.db = connect()
        add_16s_versions(self.db)

    def test_builds_with_every_table(self):
        names = {r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}
        for table in ["pipelines", "pipeline_versions", "version_settings", "runs", "run_settings", "run_files",
                      "samples", "sample_qc", "genus_counts", "genus_counts_rarefied", "rarefaction_excluded",
                      "diversity", "pcoa_axes", "tests", "differential_genera", "controls",
                      "run_history", "rarefaction_excluded_named"]:
            self.assertIn(table, names)

    def test_only_1_1_0_has_the_depth_setting(self):
        rows = self.db.execute("SELECT v.version, s.name, s.default_value FROM pipeline_versions v "
                               "LEFT JOIN version_settings s ON s.version_id = v.version_id ORDER BY v.version").fetchall()
        self.assertEqual(rows, [("1.0.0", None, None), ("1.1.0", "rarefaction_depth", "10000")])

    def test_version_is_unique_per_pipeline(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO pipeline_versions (pipeline_id, version, git_tag, image_tag, job_definition) "
                            "VALUES (1, '1.0.0', 'v1.0.0', '1.0.0', 'x')")

    def test_run_needs_a_known_version(self):
        with self.assertRaises(sqlite3.IntegrityError):
            add_run(self.db, version_id=99)

    def test_status_must_be_a_batch_status(self):
        add_run(self.db)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE runs SET status = 'DONE' WHERE run_id = 1")

    def test_finished_only_when_succeeded_or_failed(self):
        add_run(self.db)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE runs SET finished_at = '2026-12-04T22:05:49Z' WHERE run_id = 1")
        self.db.execute("UPDATE runs SET status = 'SUCCEEDED', finished_at = '2026-12-04T22:05:49Z' WHERE run_id = 1")

    def test_results_must_match_a_sample_of_the_run(self):
        add_run(self.db)
        self.db.execute("INSERT INTO sample_qc VALUES (1, 's115_1', 30000, 22336, 14458, 13000)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO sample_qc VALUES (1, 'not_a_sample', 1, 1, 1, 1)")

    def test_unknown_group_is_refused(self):
        add_run(self.db)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO samples (run_id, sample_id, grp) VALUES (1, 'x', 'healthy')")

    def test_history_shows_the_depth(self):
        add_run(self.db, run_id=1, version_id=2, depth="13000")
        self.db.execute("INSERT INTO runs (run_id, version_id, input_uri, samplesheet_uri) VALUES (2, 1, 'a', 'b')")
        rows = self.db.execute("SELECT run_id, pipeline, version, rarefaction_depth FROM run_history ORDER BY run_id").fetchall()
        self.assertEqual(rows, [(1, "16s-bv", "1.1.0", "13000"), (2, "16s-bv", "1.0.0", None)])

    def test_left_out_swabs_are_named_with_their_group(self):
        add_run(self.db)
        self.db.execute("INSERT INTO rarefaction_excluded VALUES (1, 's124_1', 12442)")
        self.assertEqual(self.db.execute("SELECT sample_id, grp, assigned_reads FROM rarefaction_excluded_named").fetchall(),
                         [("s124_1", "no_bv", 12442)])

    def test_skipped_test_keeps_a_note(self):
        add_run(self.db)
        self.db.execute("INSERT INTO tests VALUES (1, 'permanova', NULL, NULL, 'no_bv kept fewer than two swabs')")
        self.assertEqual(self.db.execute("SELECT statistic, note FROM tests").fetchone(),
                         (None, "no_bv kept fewer than two swabs"))

    def test_infinite_fold_change_is_kept(self):
        add_run(self.db)
        self.db.execute("INSERT INTO differential_genera VALUES (1, 'Fannyhessea', 0.5, 0.02, 0.0, ?, 0.01, 0.04)", (math.inf,))
        self.assertEqual(self.db.execute("SELECT log2_fold_change FROM differential_genera").fetchone()[0], math.inf)

    def test_deleting_a_run_deletes_its_results(self):
        add_run(self.db)
        self.db.execute("INSERT INTO genus_counts VALUES (1, 's115_1', 'Gardnerella', 'Bacteria;...;Gardnerella', 500, 0.03)")
        self.db.execute("INSERT INTO tests VALUES (1, 'shannon_mannwhitney', 12.0, 0.2, NULL)")
        self.db.execute("DELETE FROM runs WHERE run_id = 1")
        for table in ["samples", "run_settings", "genus_counts", "tests"]:
            self.assertEqual(self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)

    def test_rerun_points_to_an_existing_run(self):
        add_run(self.db)
        self.db.execute("INSERT INTO runs (run_id, version_id, input_uri, samplesheet_uri, rerun_of) VALUES (2, 2, 'a', 'b', 1)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO runs (run_id, version_id, input_uri, samplesheet_uri, rerun_of) VALUES (3, 2, 'a', 'b', 42)")


if __name__ == "__main__":
    unittest.main()
