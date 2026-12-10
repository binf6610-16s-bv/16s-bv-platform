"""SCRUM-19 and SCRUM-22: the New run form records the run and submits it to Batch.

A stand-in Batch client records each request, so these tests never reach AWS.

    python3 -m unittest discover -s platform/tests -v
"""
import importlib.util
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

PLATFORM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLATFORM))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import submit  # noqa: E402
from test_schema import add_16s_versions, connect  # noqa: E402

HAS_DASH = all(importlib.util.find_spec(m) for m in ("dash", "plotly", "pandas"))


class FakeBatch:
    def __init__(self, fail=None):
        self.requests, self.fail = [], fail

    def submit_job(self, **request):
        if self.fail:
            raise RuntimeError(self.fail)
        self.requests.append(request)
        return {"jobId": f"job-{len(self.requests)}"}


def env(request):
    return {e["name"]: e["value"] for e in request["containerOverrides"]["environment"]}


def add_variant_call(db):
    db.execute("INSERT INTO pipelines (pipeline_id, name, title, ecr_repository) "
               "VALUES (2, 'variant-call', 'Germline variant calling', 'variant-call')")
    db.execute("INSERT INTO pipeline_versions (version_id, pipeline_id, version, git_tag, image_tag, job_definition) "
               "VALUES (3, 2, '1.0.1', 'variant-call-v1.0.1', '1.0.1', 'variant-call:2')")


SMOKE = "s3://s3-16s-bv-platform/input/smoke/"


class SubmitTest(unittest.TestCase):
    def setUp(self):
        self.db = connect()
        self.addCleanup(self.db.close)
        add_16s_versions(self.db)         # 1 = 1.0.0 (no settings), 2 = 1.1.0 (depth 1,000-20,000 by 1,000)
        add_variant_call(self.db)
        self.batch = FakeBatch()

    def run_row(self, run_id):
        return self.db.execute("SELECT status, batch_job_id, output_uri, input_uri, samplesheet_uri, label, "
                               "status_reason, rerun_of FROM runs WHERE run_id = ?", (run_id,)).fetchone()

    def settings(self, run_id):
        return dict(self.db.execute("SELECT name, value FROM run_settings WHERE run_id = ?", (run_id,)).fetchall())

    def test_1_1_0_passes_the_chosen_depth(self):
        run_id = submit.submit_run(self.db, 2, SMOKE, "samplesheet.csv", "deep", {"rarefaction_depth": 13000},
                                   batch=self.batch)
        request = self.batch.requests[0]
        self.assertEqual(request["jobDefinition"], "jobdef:2")
        self.assertEqual(request["jobQueue"], "16s-bv-queue")
        self.assertEqual(env(request), {"S3_INPUT_PREFIX": "input/smoke/", "SAMPLESHEET_RELATIVE_PATH": "samplesheet.csv",
                                        "S3_OUTPUT_PREFIX": "results/platform/v1.1.0/", "RAREFACTION_DEPTH": "13000"})
        self.assertEqual(self.settings(run_id), {"rarefaction_depth": "13000"})
        status, job, output, *_ = self.run_row(run_id)
        self.assertEqual((status, job), ("SUBMITTED", "job-1"))
        self.assertEqual(output, "s3://s3-16s-bv-platform/results/platform/v1.1.0/job-1/")

    def test_kept_default_is_recorded(self):
        run_id = submit.submit_run(self.db, 2, SMOKE, values={}, batch=self.batch)
        self.assertEqual(self.settings(run_id), {"rarefaction_depth": "10000"})
        self.assertEqual(env(self.batch.requests[0])["RAREFACTION_DEPTH"], "10000")

    def test_1_0_0_has_no_depth(self):
        run_id = submit.submit_run(self.db, 1, SMOKE, batch=self.batch)
        self.assertNotIn("RAREFACTION_DEPTH", env(self.batch.requests[0]))
        self.assertEqual(self.settings(run_id), {})
        with self.assertRaisesRegex(submit.SubmitError, "no setting rarefaction_depth"):
            submit.submit_run(self.db, 1, SMOKE, values={"rarefaction_depth": 13000}, batch=self.batch)

    def test_depth_outside_the_range_or_step_is_refused(self):
        for depth, message in [(25000, "between 1,000 and 20,000"), (500, "between"),
                               (10500, "steps of 1,000"), (13000.5, "whole number"), ("deep", "a number")]:
            with self.subTest(depth=depth), self.assertRaisesRegex(submit.SubmitError, message):
                submit.submit_run(self.db, 2, SMOKE, values={"rarefaction_depth": depth}, batch=self.batch)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 0)
        self.assertEqual(self.batch.requests, [])

    def test_input_must_be_in_the_buckets_input_folder(self):
        for uri in ["s3://other-bucket/input/smoke/", "s3://s3-16s-bv-platform/results/smoke/",
                    "s3://s3-16s-bv-platform/input/../results/", "input/smoke/"]:
            with self.subTest(uri=uri), self.assertRaisesRegex(submit.SubmitError, "input folder"):
                submit.submit_run(self.db, 2, uri, batch=self.batch)
        with self.assertRaisesRegex(submit.SubmitError, "samplesheet"):
            submit.submit_run(self.db, 2, SMOKE, samplesheet="../secrets.txt", batch=self.batch)

    def test_trailing_slash_is_added(self):
        run_id = submit.submit_run(self.db, 2, SMOKE.rstrip("/"), batch=self.batch)
        self.assertEqual(self.run_row(run_id)[3], SMOKE)
        self.assertEqual(self.run_row(run_id)[4], SMOKE + "samplesheet.csv")

    def test_batch_refusal_keeps_the_run_as_failed(self):
        run_id = submit.submit_run(self.db, 2, SMOKE, batch=FakeBatch(fail="AccessDenied"))
        status, job, _, _, _, _, reason, _ = self.run_row(run_id)
        self.assertEqual((status, job), ("FAILED", None))
        self.assertIn("AccessDenied", reason)

    def test_variant_call_gets_its_data_and_results_folders(self):
        submit.submit_run(self.db, 3, "s3://s3-16s-bv-platform/input/variant-call-smoke/", batch=self.batch)
        request = self.batch.requests[0]
        self.assertEqual(request["jobDefinition"], "variant-call:2")
        self.assertEqual(env(request), {"DATA": "s3://s3-16s-bv-platform/input/variant-call-smoke",
                                        "RESULTS": "s3://s3-16s-bv-platform/results/variant-call"})

    def test_variant_call_only_takes_samplesheet_csv(self):
        # batch_run.sh always runs samplesheet.csv, so another name would be recorded but not used
        with self.assertRaisesRegex(submit.SubmitError, "always reads samplesheet.csv"):
            submit.submit_run(self.db, 3, "s3://s3-16s-bv-platform/input/variant-call-smoke/",
                              "other.csv", batch=self.batch)
        self.assertEqual(self.batch.requests, [])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 0)
        run_id = submit.submit_run(self.db, 3, "s3://s3-16s-bv-platform/input/variant-call-smoke/",
                                   "samplesheet.csv", batch=self.batch)
        self.assertEqual(self.db.execute("SELECT samplesheet_uri FROM runs WHERE run_id = ?", (run_id,)).fetchone()[0],
                         "s3://s3-16s-bv-platform/input/variant-call-smoke/samplesheet.csv")

    def test_run_again_fills_the_form_from_an_earlier_run(self):
        first = submit.submit_run(self.db, 2, SMOKE, label="deep", values={"rarefaction_depth": 15000}, batch=self.batch)
        again = submit.rerun_values(self.db, first)
        self.assertEqual(again, {"version_id": 2, "input_uri": SMOKE, "samplesheet": "samplesheet.csv",
                                 "label": "deep (again)", "settings": {"rarefaction_depth": "15000"}})
        second = submit.submit_run(self.db, again["version_id"], again["input_uri"], again["samplesheet"],
                                   again["label"], again["settings"], batch=self.batch, rerun_of=first)
        self.assertEqual(self.run_row(second)[7], first)
        self.assertIsNone(submit.rerun_values(self.db, 99))


@unittest.skipUnless(HAS_DASH, "needs dash, plotly and pandas (platform/requirements.txt)")
class FormTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        os.environ["PLATFORM_DB"] = os.path.join(self.tmp.name, "platform.db")
        self.addCleanup(os.environ.pop, "PLATFORM_DB", None)
        import app
        import db
        from test_app import find, text
        self.app, self.find, self.text = app, find, text
        con = db.connect()
        add_16s_versions(con)
        con.commit()
        con.close()

    def depth_box(self, component):
        return self.find(component, {"type": "nr-setting", "name": "rarefaction_depth"})

    def test_form_shows_the_depth_only_for_1_1_0(self):
        page = self.app.render("/new")
        self.assertEqual(self.find(page, "nr-version").value, 2)          # newest 16S version first
        box = self.depth_box(page)
        self.assertEqual((box.value, box.min, box.max, box.step), (10000, 1000, 20000, 1000))
        settings_for_1_0_0, input_value, sheet, locked = self.app.on_version_change(1, None)
        self.assertEqual((sheet, locked), ("samplesheet.csv", False))
        self.assertIsNone(self.depth_box(settings_for_1_0_0))
        self.assertIn("no settings", self.text(settings_for_1_0_0))
        self.assertEqual(input_value, "s3://s3-16s-bv-platform/input/smoke/")

    def test_variant_call_locks_the_samplesheet_box(self):
        import db
        con = db.connect()
        add_variant_call(con)
        con.commit()
        con.close()
        _, input_value, sheet, locked = self.app.on_version_change(3, None)
        self.assertEqual(input_value, "s3://s3-16s-bv-platform/input/variant-call-smoke/")
        self.assertEqual((sheet, locked), ("samplesheet.csv", True))

    def test_submit_shows_the_new_run_or_the_problem(self):
        ids = [{"type": "nr-setting", "name": "rarefaction_depth"}]
        ok = self.app.on_submit(1, 2, SMOKE, "samplesheet.csv", "deep", [13000], ids, None, batch=FakeBatch())
        self.assertIn("Run 1 was submitted to AWS Batch", self.text(ok))
        bad = self.app.on_submit(1, 2, SMOKE, "samplesheet.csv", "", [25000], ids, None, batch=FakeBatch())
        self.assertIn("between 1,000 and 20,000", self.text(bad))
        refused = self.app.on_submit(1, 2, SMOKE, "samplesheet.csv", "", [13000], ids, None,
                                     batch=FakeBatch(fail="AccessDenied"))
        self.assertIn("AccessDenied", self.text(refused))

    def test_run_again_link_prefills_the_form(self):
        self.app.on_submit(1, 2, SMOKE, "samplesheet.csv", "deep", [15000],
                           [{"type": "nr-setting", "name": "rarefaction_depth"}], None, batch=FakeBatch())
        page = self.app.render("/new", "?rerun=1")
        self.assertIn("Run again with the settings of run 1", self.text(page))
        self.assertEqual(self.depth_box(page).value, 15000)
        self.assertEqual(self.find(page, "nr-label").value, "deep (again)")
        self.assertEqual(self.find(page, "nr-rerun").data, 1)


if __name__ == "__main__":
    unittest.main()
