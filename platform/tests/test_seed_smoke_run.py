#!/usr/bin/env python3
"""The seed script on a small local results folder.  python3 platform/tests/test_seed_smoke_run.py"""
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

PLATFORM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SCRIPT = os.path.join(PLATFORM, "seed_smoke_run.py")


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def fake_run(d):
    out = os.path.join(d, "results", "smoke", "v1.0.0", "job-123")
    write(os.path.join(out, "_SUCCESS"), "status=SUCCEEDED\npipeline_version=1.0.0\npipeline_commit=a6c931c\n"
          "job_id=job-123\ncompleted_at=2026-12-04T22:05:27Z\nrarefaction_depth=10000\nseed=6610\nmin_prevalence=0.1\n")
    a = os.path.join(out, "analysis")
    write(os.path.join(a, "sample_qc.tsv"), "sample_id\tgroup\tsample_type\treads_in\tpairs_kept\tmerged\tassigned\n"
          "s1\tbv\tCervical swab\t30000\t24000\t16000\t15000\ns2\tno_bv\tCervical swab\t30000\t20000\t13000\t9000\n")
    write(os.path.join(a, "genus_counts.tsv"), "sample_id\tgenus\tlineage\treads\tshare\ns1\tGardnerella\tB;G\t9000\t0.56\n")
    write(os.path.join(a, "genus_counts_rarefied.tsv"), "sample_id\tgenus\treads\ns1\tGardnerella\t6000\n")
    write(os.path.join(a, "rarefaction_excluded.tsv"), "sample_id\tgroup\tassigned_reads\ns2\tno_bv\t9000\n")
    write(os.path.join(a, "diversity.tsv"), "sample_id\tgroup\tshannon\tpc1\tpc2\ns1\tbv\t1.2\t0.1\t0.0\n")
    write(os.path.join(a, "tests.tsv"), "test\tstatistic\tp_value\nshannon_mannwhitney\t1\t0.5\n")
    write(os.path.join(a, "differential_genera.tsv"),
          "genus\tprevalence\tmean_share_bv\tmean_share_no_bv\tlog2_fold_change\tp_value\tfdr\nGardnerella\t0.5\t0.56\t0\tinf\t0.3\t0.3\n")
    write(os.path.join(a, "controls.tsv"), "sample_id\tgenus\treads\texpected_in_mock\n")
    sheet = os.path.join(d, "input", "smoke", "samplesheet.csv")
    write(sheet, "sample_id,biosample,run,fastq_1,fastq_2,group,sample_type\n"
                 "s1,B,R,a,b,bv,Cervical swab\ns2,B,R,a,b,no_bv,Cervical swab\n")
    return out, sheet


class SeedSmokeRun(unittest.TestCase):
    def test_seeds_loads_and_prints_the_run_id_once(self):
        d = tempfile.mkdtemp()
        out, sheet = fake_run(d)
        db = os.path.join(d, "platform.db")
        first = subprocess.run([sys.executable, SCRIPT, db, out, sheet], capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("run_id: 1", first.stdout)
        again = subprocess.run([sys.executable, SCRIPT, db, out, sheet], capture_output=True, text=True)
        self.assertIn("run_id: 1", again.stdout)
        self.assertIn("already loaded", again.stdout)
        con = sqlite3.connect(db)
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 1)
            self.assertEqual(con.execute("SELECT status, results_loaded, batch_job_id FROM runs").fetchone(),
                             ("SUCCEEDED", 1, "job-123"))
            self.assertEqual(con.execute("SELECT version, git_commit FROM pipeline_versions").fetchone(),
                             ("1.0.0", "a6c931c"))
            self.assertEqual(con.execute("SELECT COUNT(*) FROM sample_qc WHERE run_id = 1").fetchone()[0], 2)
        finally:
            con.close()

    def test_a_failed_seed_leaves_nothing_and_a_corrected_retry_works(self):
        d = tempfile.mkdtemp()
        out, sheet = fake_run(d)
        db = os.path.join(d, "platform.db")
        wrong = subprocess.run([sys.executable, SCRIPT, db, out, os.path.join(d, "no_such_samplesheet.csv")],
                               capture_output=True, text=True)
        self.assertEqual(wrong.returncode, 1)
        con = sqlite3.connect(db)
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 0)     # nothing left behind
        finally:
            con.close()
        right = subprocess.run([sys.executable, SCRIPT, db, out, sheet], capture_output=True, text=True)
        self.assertEqual(right.returncode, 0, right.stderr)
        self.assertIn("run_id: 1", right.stdout)
        con = sqlite3.connect(db)
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 1)
            self.assertEqual(con.execute("SELECT samplesheet_uri, results_loaded FROM runs").fetchone(), (sheet, 1))
        finally:
            con.close()

    def test_an_unloaded_run_left_by_an_older_attempt_takes_the_new_paths(self):
        d = tempfile.mkdtemp()
        out, sheet = fake_run(d)
        db = os.path.join(d, "platform.db")
        con = sqlite3.connect(db)
        with open(os.path.join(PLATFORM, "schema.sql")) as fh:
            con.executescript(fh.read())
        con.execute("INSERT INTO pipelines (name, title, ecr_repository) VALUES ('16s-bv', '16S BV', '16s-bv-pipeline')")
        con.execute("INSERT INTO pipeline_versions (pipeline_id, version, git_tag, image_tag, job_definition) "
                    "VALUES (1, '1.0.0', 'v1.0.0', 'v1.0.0', 'x')")
        con.execute("INSERT INTO runs (version_id, input_uri, samplesheet_uri, output_uri, batch_job_id, status) "
                    "VALUES (1, '/old/', '/old/samplesheet.csv', '/old/results/', 'job-123', 'SUCCEEDED')")
        con.commit(); con.close()
        r = subprocess.run([sys.executable, SCRIPT, db, out, sheet], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        con = sqlite3.connect(db)
        try:
            self.assertEqual(con.execute("SELECT run_id, samplesheet_uri, results_loaded FROM runs").fetchall(),
                             [(1, sheet, 1)])
        finally:
            con.close()

    def test_a_folder_without_success_is_refused(self):
        d = tempfile.mkdtemp()
        r = subprocess.run([sys.executable, SCRIPT, os.path.join(d, "p.db"), d, os.path.join(d, "x.csv")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("seed_smoke_run:", r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=1)
