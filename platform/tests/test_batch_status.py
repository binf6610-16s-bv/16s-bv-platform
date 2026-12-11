"""Tests for SCRUM-20 AWS Batch status synchronization."""

import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from botocore.exceptions import ClientError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from db import connect
from batch_status import (
    batch_timestamp,
    unfinished_runs,
    update_run_status,
    sync_run_statuses,
)


STARTED_AT = 1767225600000
STOPPED_AT = 1767229200000


class TestBatchStatus(unittest.TestCase):

    def setUp(self):
        self.con = connect(":memory:")
        self.batch = Mock()

        # Register a synthetic pipeline and version for testing.
        with self.con:
            self.con.execute(
                """
                INSERT INTO pipelines (
                    pipeline_id,
                    name,
                    title,
                    ecr_repository
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    1,
                    "16s-bv",
                    "16S BV Pipeline",
                    "16s-bv-pipeline",
                ),
            )

            self.con.execute(
                """
                INSERT INTO pipeline_versions (
                    version_id,
                    pipeline_id,
                    version,
                    git_tag,
                    image_tag,
                    job_definition
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    1,
                    1,
                    "1.1.0",
                    "v1.1.0",
                    "1.1.0",
                    "16s-bv-pipeline:1",
                ),
            )

    def tearDown(self):
        self.con.close()

    def add_run(self, status="SUBMITTED", job_id="job-1"):
        """Insert a test run using an existing pipeline version."""

        version = self.con.execute(
            "SELECT version_id FROM pipeline_versions LIMIT 1"
        ).fetchone()

        if version is None:
            self.fail("A registered pipeline version is required.")

        with self.con:
            cursor = self.con.execute(
                """
                INSERT INTO runs (
                    version_id,
                    input_uri,
                    samplesheet_uri,
                    batch_job_id,
                    status
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    version[0],
                    "s3://test/input/smoke/",
                    "s3://test/input/smoke/samplesheet.csv",
                    job_id,
                    status,
                ),
            )

        return cursor.lastrowid

    def get_run(self, run_id):
        """Retrieve a run as a dictionary."""

        cursor = self.con.execute(
            "SELECT * FROM runs WHERE run_id = ?",
            (run_id,),
        )

        names = [column[0] for column in cursor.description]

        return dict(zip(names, cursor.fetchone()))

    def set_batch_response(self, *jobs):
        self.batch.describe_jobs.return_value = {
            "jobs": list(jobs)
        }

    def test_timestamp_conversion(self):
        self.assertEqual(
            batch_timestamp(STARTED_AT),
            "2026-01-01T00:00:00Z",
        )

        self.assertEqual(
            batch_timestamp(STOPPED_AT),
            "2026-01-01T01:00:00Z",
        )

        self.assertIsNone(batch_timestamp(None))
        self.assertIsNone(batch_timestamp(0))

    def test_no_unfinished_runs(self):
        with patch("batch_status.batch_client") as client:
            self.assertEqual(sync_run_statuses(self.con), 0)

        client.assert_not_called()

    def test_run_without_batch_job_id(self):
        self.add_run(job_id=None)

        self.assertEqual(unfinished_runs(self.con), [])

        self.assertEqual(
            sync_run_statuses(self.con, self.batch),
            0,
        )

        self.batch.describe_jobs.assert_not_called()

    def test_submitted_to_running(self):
        run_id = self.add_run()

        self.set_batch_response({
            "jobId": "job-1",
            "status": "RUNNING",
            "startedAt": STARTED_AT,
        })

        updated = sync_run_statuses(self.con, self.batch)

        run = self.get_run(run_id)

        self.assertEqual(updated, 1)
        self.assertEqual(run["status"], "RUNNING")
        self.assertEqual(
            run["started_at"],
            "2026-01-01T00:00:00Z",
        )
        self.assertIsNone(run["finished_at"])

    def test_running_to_succeeded(self):
        run_id = self.add_run(status="RUNNING")

        self.set_batch_response({
            "jobId": "job-1",
            "status": "SUCCEEDED",
            "startedAt": STARTED_AT,
            "stoppedAt": STOPPED_AT,
        })

        updated = sync_run_statuses(self.con, self.batch)

        run = self.get_run(run_id)

        self.assertEqual(updated, 1)
        self.assertEqual(run["status"], "SUCCEEDED")
        self.assertEqual(
            run["finished_at"],
            "2026-01-01T01:00:00Z",
        )
        self.assertEqual(run["results_loaded"], 0)

    def test_running_to_failed(self):
        run_id = self.add_run(status="RUNNING")

        self.set_batch_response({
            "jobId": "job-1",
            "status": "FAILED",
            "statusReason": "Essential container exited",
            "startedAt": STARTED_AT,
            "stoppedAt": STOPPED_AT,
        })

        sync_run_statuses(self.con, self.batch)

        run = self.get_run(run_id)

        self.assertEqual(run["status"], "FAILED")
        self.assertEqual(
            run["status_reason"],
            "Essential container exited",
        )
        self.assertEqual(
            run["finished_at"],
            "2026-01-01T01:00:00Z",
        )

    def test_multiple_unfinished_runs(self):
        first = self.add_run(job_id="job-1")
        second = self.add_run(job_id="job-2")
        third = self.add_run(job_id="job-3")

        self.set_batch_response(
            {"jobId": "job-1", "status": "RUNNING"},
            {"jobId": "job-2", "status": "PENDING"},
            {"jobId": "job-3", "status": "RUNNABLE"},
        )

        updated = sync_run_statuses(self.con, self.batch)

        self.assertEqual(updated, 3)
        self.assertEqual(self.get_run(first)["status"], "RUNNING")
        self.assertEqual(self.get_run(second)["status"], "PENDING")
        self.assertEqual(self.get_run(third)["status"], "RUNNABLE")

        self.batch.describe_jobs.assert_called_once_with(
            jobs=["job-1", "job-2", "job-3"]
        )

    def test_terminal_runs_are_not_polled(self):
        self.add_run(status="SUCCEEDED", job_id="job-1")
        self.add_run(status="FAILED", job_id="job-2")

        updated = sync_run_statuses(self.con, self.batch)

        self.assertEqual(updated, 0)
        self.batch.describe_jobs.assert_not_called()

    def test_aws_api_error_preserves_status(self):
        run_id = self.add_run(status="RUNNING")

        self.batch.describe_jobs.side_effect = ClientError(
            {
                "Error": {
                    "Code": "ServiceUnavailableException",
                    "Message": "AWS temporarily unavailable",
                }
            },
            "DescribeJobs",
        )

        with self.assertLogs("batch_status", level="WARNING"):
            updated = sync_run_statuses(self.con, self.batch)

        self.assertEqual(updated, 0)
        self.assertEqual(self.get_run(run_id)["status"], "RUNNING")

    def test_missing_job_preserves_status(self):
        run_id = self.add_run(status="RUNNING")

        self.set_batch_response()

        with self.assertLogs("batch_status", level="WARNING"):
            updated = sync_run_statuses(self.con, self.batch)

        self.assertEqual(updated, 0)
        self.assertEqual(self.get_run(run_id)["status"], "RUNNING")

    def test_unknown_status_preserves_status(self):
        run_id = self.add_run(status="RUNNING")

        self.set_batch_response({
            "jobId": "job-1",
            "status": "UNKNOWN",
        })

        with self.assertLogs("batch_status", level="WARNING"):
            updated = sync_run_statuses(self.con, self.batch)

        self.assertEqual(updated, 0)
        self.assertEqual(self.get_run(run_id)["status"], "RUNNING")

    def test_more_than_100_jobs(self):
        for index in range(101):
            self.add_run(job_id=f"job-{index}")

        def describe_jobs(jobs):
            return {
                "jobs": [
                    {"jobId": job_id, "status": "RUNNING"}
                    for job_id in jobs
                ]
            }

        self.batch.describe_jobs.side_effect = describe_jobs

        updated = sync_run_statuses(self.con, self.batch)

        self.assertEqual(updated, 101)
        self.assertEqual(self.batch.describe_jobs.call_count, 2)

        calls = self.batch.describe_jobs.call_args_list

        self.assertEqual(len(calls[0].kwargs["jobs"]), 100)
        self.assertEqual(len(calls[1].kwargs["jobs"]), 1)

    def test_terminal_status_cannot_be_overwritten(self):
        run_id = self.add_run(status="SUCCEEDED")

        with self.con:
            updated = update_run_status(
                self.con,
                run_id,
                {
                    "jobId": "job-1",
                    "status": "RUNNING",
                },
            )

        self.assertFalse(updated)
        self.assertEqual(
            self.get_run(run_id)["status"],
            "SUCCEEDED",
        )

    def test_results_metadata_is_preserved(self):
        run_id = self.add_run(status="RUNNING")

        output_uri = "s3://test/results/job-1/"

        with self.con:
            self.con.execute(
                "UPDATE runs SET output_uri = ? WHERE run_id = ?",
                (output_uri, run_id),
            )

        original = self.get_run(run_id)

        self.set_batch_response({
            "jobId": "job-1",
            "status": "SUCCEEDED",
            "stoppedAt": STOPPED_AT,
        })

        sync_run_statuses(self.con, self.batch)

        run = self.get_run(run_id)

        self.assertEqual(run["output_uri"], output_uri)
        self.assertEqual(run["results_loaded"], 0)
        self.assertEqual(
            run["submitted_at"],
            original["submitted_at"],
        )
        self.assertEqual(
            run["version_id"],
            original["version_id"],
        )


if __name__ == "__main__":
    unittest.main()