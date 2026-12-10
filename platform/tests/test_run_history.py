"""The run history page: its rows, depth column, filters, results and "Run again" links.

    python3 -m unittest discover -s platform/tests -v
"""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

PLATFORM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLATFORM))
sys.path.insert(0, str(Path(__file__).resolve().parent))

HAS_DASH = all(importlib.util.find_spec(m) for m in ("dash", "plotly", "pandas"))


@unittest.skipUnless(HAS_DASH, "needs dash, plotly and pandas (platform/requirements.txt)")
class RunHistoryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        os.environ["PLATFORM_DB"] = os.path.join(tmp.name, "platform.db")
        self.addCleanup(os.environ.pop, "PLATFORM_DB", None)
        import db
        import run_history
        from test_schema import add_16s_versions
        self.rh = run_history
        self.con = db.connect()
        self.addCleanup(self.con.close)
        add_16s_versions(self.con)
        self.con.execute("INSERT INTO pipelines (pipeline_id, name, title, ecr_repository) "
                         "VALUES (2, 'variant-call', 'Variant call', 'variant-call')")
        self.con.execute("INSERT INTO pipeline_versions (version_id, pipeline_id, version, git_tag, image_tag, "
                         "job_definition) VALUES (3, 2, '1.0.0', 'variant-call-v1.0.0', '1.0.0', 'vc:1')")
        # run 1: 16S 1.1.0 at 13,000, succeeded and loaded; run 2: 16S 1.0.0, failed;
        # run 3: variant-call, running; run 4: 16S 1.1.0, succeeded but not loaded yet
        runs = [(1, 2, "SUCCEEDED", 1, "2026-12-07T10:00:00Z", "2026-12-07T10:20:00Z", None, "depth 13k"),
                (2, 1, "FAILED", 0, "2026-12-08T10:00:00Z", "2026-12-08T10:05:00Z", "Essential container exited", None),
                (3, 3, "RUNNING", 0, "2026-12-09T10:00:00Z", None, None, None),
                (4, 2, "SUCCEEDED", 0, "2026-12-09T11:00:00Z", "2026-12-09T11:20:00Z", None, None)]
        for run_id, version_id, status, loaded, submitted, finished, reason, label in runs:
            self.con.execute(
                "INSERT INTO runs (run_id, version_id, label, input_uri, samplesheet_uri, status, results_loaded, "
                "submitted_at, finished_at, status_reason) VALUES (?, ?, ?, 's3://b/input/smoke/', "
                "'s3://b/input/smoke/samplesheet.csv', ?, ?, ?, ?, ?)",
                (run_id, version_id, label, status, loaded, submitted, finished, reason))
        self.con.executemany("INSERT INTO run_settings VALUES (?, ?, ?)",
                             [(1, "rarefaction_depth", "13000"), (1, "seed", "6610"),
                              (4, "rarefaction_depth", "10000")])
        self.con.commit()

    def by_id(self):
        return {row["run_id"]: row for row in self.rh.rows(self.con)}

    def test_newest_first_with_every_column(self):
        rows = self.rh.rows(self.con)
        self.assertEqual([r["run_id"] for r in rows], [4, 3, 2, 1])
        keys = {key for key, _ in self.rh.COLUMNS}
        self.assertTrue(keys <= set(rows[0]))

    def test_depth_column(self):
        rows = self.by_id()
        self.assertEqual(rows[1]["depth"], "13000")   # chosen on the form (1.1.0)
        self.assertEqual(rows[2]["depth"], "10000")   # 1.0.0 always used 10,000
        self.assertEqual(rows[3]["depth"], "—")       # variant-call has no depth

    def test_other_settings_and_input(self):
        rows = self.by_id()
        self.assertEqual(rows[1]["settings"], "seed=6610")
        self.assertEqual(rows[1]["input_uri"], "s3://b/input/smoke/")

    def test_results_button_only_for_loaded_successful_runs(self):
        rows = self.by_id()
        self.assertEqual(rows[1]["results"], "[Open results](/runs/1)")
        self.assertEqual(rows[4]["results"], "Loading…")
        self.assertEqual(rows[2]["results"], "")
        self.assertEqual(rows[3]["results"], "")

    def test_run_again_only_for_finished_runs(self):
        rows = self.by_id()
        self.assertEqual(rows[1]["again"], "[Run again](/new?rerun=1)")
        self.assertEqual(rows[2]["again"], "[Run again](/new?rerun=2)")
        self.assertEqual(rows[3]["again"], "")

    def test_label_names_the_run(self):
        rows = self.by_id()
        self.assertEqual(rows[1]["run"], "[depth 13k](/runs/1)")
        self.assertEqual(rows[2]["run"], "[Run 2](/runs/2)")

    def test_filters_narrow_the_table(self):
        rows = self.rh.rows(self.con)
        ids = lambda shown: sorted(r["run_id"] for r in shown)  # noqa: E731
        self.assertEqual(ids(self.rh.filter_rows(rows)), [1, 2, 3, 4])
        self.assertEqual(ids(self.rh.filter_rows(rows, pipelines=["variant-call"])), [3])
        self.assertEqual(ids(self.rh.filter_rows(rows, versions=["16s-bv 1.1.0"])), [1, 4])
        self.assertEqual(ids(self.rh.filter_rows(rows, statuses=["FAILED"])), [2])
        self.assertEqual(ids(self.rh.filter_rows(rows, pipelines=["16s-bv"], statuses=["SUCCEEDED"])), [1, 4])

    def test_filter_callback_reads_the_database(self):
        data, tooltips = self.rh.on_filter(None, None, ["FAILED"])
        self.assertEqual([r["run_id"] for r in data], [2])
        self.assertEqual(tooltips, [{"status": "Essential container exited"}])

    def test_page_has_filters_and_table(self):
        page = self.rh.page(self.con, lambda title, *c: (title, c), lambda t: t)
        title, children = page
        self.assertEqual(title, "Run history")
        ids = {getattr(c, "id", None) for c in children[1].children for c in c.children if hasattr(c, "id")}
        self.assertEqual(ids, {"rh-pipeline", "rh-version", "rh-status"})
        self.assertEqual(children[2].id, "run-history")
        self.assertEqual(len(children[2].data), 4)


if __name__ == "__main__":
    unittest.main()
