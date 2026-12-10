#!/usr/bin/env python3
"""Seed a local database with one finished 16S run, loaded through the results loader (SCRUM-69).

For testing the results pages before the New run form registers runs:

    python3 platform/seed_smoke_run.py platform.db
    python3 platform/seed_smoke_run.py platform.db RESULTS_FOLDER SAMPLESHEET

With no folders given it uses v1.0.0's smoke run of 4 December in the host project's S3
(needs that project's AWS credentials). Both can also be local folders/files, for example a
downloaded copy of the run's results folder:

    python3 platform/seed_smoke_run.py platform.db ~/smoke-v1.0.0/ ~/smoke-v1.0.0/samplesheet.csv

It builds platform.db from platform/schema.sql if the tables don't exist yet, registers the
16s-bv pipeline and the run's version (from its _SUCCESS), adds the run as SUCCEEDED, loads it,
and prints the run ID, all in one transaction: if the load fails, nothing is kept, so a corrected
retry starts clean. Running it again after a success reuses that run instead of adding a second one.
"""
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import loader  # noqa: E402

DEFAULT_RESULTS = "s3://s3-16s-bv-platform/results/smoke/v1.0.0/f50bbed0-6695-416d-bc35-2b4711fe1a2a/"
DEFAULT_SAMPLESHEET = "s3://s3-16s-bv-platform/input/smoke/samplesheet.csv"


def ensure_schema(con):
    if con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'runs'").fetchone() is None:
        with open(os.path.join(HERE, "schema.sql")) as fh:
            con.executescript(fh.read())
    con.execute("PRAGMA foreign_keys = ON")


def ensure_version(con, version, commit):
    con.execute("INSERT OR IGNORE INTO pipelines (name, title, description, ecr_repository) "
                "VALUES ('16s-bv', '16S BV', '16S V3-V4 amplicons, BV vs no BV', '16s-bv-pipeline')")
    pipeline_id = con.execute("SELECT pipeline_id FROM pipelines WHERE name = '16s-bv'").fetchone()[0]
    con.execute("INSERT OR IGNORE INTO pipeline_versions (pipeline_id, version, git_tag, git_commit, image_tag, "
                "job_definition) VALUES (?, ?, ?, ?, ?, ?)",
                (pipeline_id, version, f"v{version}", commit, f"v{version}", "seeded-for-testing"))
    return con.execute("SELECT version_id FROM pipeline_versions WHERE pipeline_id = ? AND version = ?",
                       (pipeline_id, version)).fetchone()[0]


def seed(db_path, results_uri=DEFAULT_RESULTS, samplesheet_uri=DEFAULT_SAMPLESHEET, store=None):
    """Return (run_id, message)."""
    store = store or loader.Store()
    results_uri = results_uri if results_uri.endswith("/") else results_uri + "/"
    marker = loader.read_success(store, results_uri)          # fails early if the folder isn't a finished run
    job_id = marker.get("job_id") or results_uri.rstrip("/").rsplit("/", 1)[-1]
    con = loader.connect(db_path)
    try:
        ensure_schema(con)
        # Adding the run and loading it are one transaction: if the load fails (a wrong samplesheet path,
        # a missing file), the run is rolled back too, so a corrected retry starts clean.
        try:
            version_id = ensure_version(con, marker.get("pipeline_version", "1.0.0"), marker.get("pipeline_commit"))
            row = con.execute("SELECT run_id, results_loaded FROM runs WHERE batch_job_id = ?", (job_id,)).fetchone()
            if row is None:
                run_id = con.execute(
                    "INSERT INTO runs (version_id, label, input_uri, samplesheet_uri, output_uri, batch_job_id, status) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'SUCCEEDED')",
                    (version_id, f"seeded: 16s-bv {marker.get('pipeline_version', '')} smoke run",
                     samplesheet_uri.rsplit("/", 1)[0] + "/", samplesheet_uri, results_uri, job_id)).lastrowid
            else:
                run_id, loaded = row
                if not loaded:
                    # an unloaded run left by an earlier attempt takes this attempt's paths
                    con.execute("UPDATE runs SET input_uri = ?, samplesheet_uri = ?, output_uri = ? WHERE run_id = ?",
                                (samplesheet_uri.rsplit("/", 1)[0] + "/", samplesheet_uri, results_uri, run_id))
            message = loader.load_run(con, run_id, store)       # commits on success, rolls back on failure
            con.commit()
        except BaseException:
            con.rollback()
            raise
        return run_id, message
    finally:
        con.close()


def main(argv):
    if len(argv) not in (1, 3):
        sys.exit(__doc__)
    try:
        run_id, message = seed(*argv)
    except (loader.LoadError, FileNotFoundError) as e:
        sys.exit(f"seed_smoke_run: {e}")
    print(message)
    print(f"run_id: {run_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
