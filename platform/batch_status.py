"""SCRUM-20: synchronize unfinished platform runs with AWS Batch.

Poll AWS Batch for runs that have a job ID and have not reached a
terminal status. Update their status, reason and execution timestamps.

Temporary AWS errors leave the existing run status unchanged so that
the next polling interval can retry.

AWS access uses the same client configuration as run submission.
"""

import logging
from datetime import datetime, timezone

from botocore.exceptions import BotoCoreError, ClientError

from submit import batch_client


LOGGER = logging.getLogger(__name__)

TERMINAL_STATUSES = {"SUCCEEDED", "FAILED"}

VALID_STATUSES = {
    "SUBMITTED",
    "PENDING",
    "RUNNABLE",
    "STARTING",
    "RUNNING",
    "SUCCEEDED",
    "FAILED",
}

MAX_JOBS_PER_REQUEST = 100


def batch_timestamp(value):
    """Convert an AWS Batch timestamp in milliseconds to UTC text."""
    if not value or value <= 0:
        return None

    return datetime.fromtimestamp(
        value / 1000,
        tz=timezone.utc,
    ).strftime("%Y-%m-%dT%H:%M:%SZ")


def unfinished_runs(con):
    """Return unfinished runs that have an AWS Batch job ID."""
    return con.execute(
        """
        SELECT run_id, batch_job_id, status
        FROM runs
        WHERE status NOT IN ('SUCCEEDED', 'FAILED')
          AND batch_job_id IS NOT NULL
          AND batch_job_id != ''
        ORDER BY run_id
        """
    ).fetchall()


def update_run_status(con, run_id, job):
    """Update a run using its latest AWS Batch job description."""
    status = job.get("status")

    if status not in VALID_STATUSES:
        LOGGER.warning(
            "Ignoring unknown Batch status for run %s: %s",
            run_id,
            status,
        )
        return False

    reason = job.get("statusReason")
    started_at = batch_timestamp(job.get("startedAt"))

    finished_at = (
        batch_timestamp(job.get("stoppedAt"))
        if status in TERMINAL_STATUSES
        else None
    )

    cursor = con.execute(
        """
        UPDATE runs
        SET status = ?,
            status_reason = ?,
            started_at = COALESCE(?, started_at),
            finished_at = ?
        WHERE run_id = ?
          AND batch_job_id = ?
          AND status NOT IN ('SUCCEEDED', 'FAILED')
        """,
        (
            status,
            reason,
            started_at,
            finished_at,
            run_id,
            job["jobId"],
        ),
    )

    return cursor.rowcount > 0


def sync_run_statuses(con, batch=None):
    """Synchronize unfinished runs and return the number updated."""
    runs = unfinished_runs(con)

    if not runs:
        return 0

    try:
        if batch is None:
            batch = batch_client()
    except (BotoCoreError, ClientError) as error:
        LOGGER.warning(
            "Could not initialize AWS Batch client: %s",
            error,
        )
        return 0

    updated = 0

    for offset in range(0, len(runs), MAX_JOBS_PER_REQUEST):
        chunk = runs[offset:offset + MAX_JOBS_PER_REQUEST]

        job_ids = [row[1] for row in chunk]

        try:
            response = batch.describe_jobs(jobs=job_ids)
        except (BotoCoreError, ClientError) as error:
            LOGGER.warning(
                "Could not retrieve AWS Batch statuses: %s",
                error,
            )
            continue

        jobs = {
            job["jobId"]: job
            for job in response.get("jobs", [])
        }

        with con:
            for run_id, job_id, previous_status in chunk:
                job = jobs.get(job_id)

                if job is None:
                    LOGGER.warning(
                        "AWS Batch did not return job %s for run %s",
                        job_id,
                        run_id,
                    )
                    continue

                if update_run_status(con, run_id, job):
                    updated += 1

                    if previous_status != job["status"]:
                        LOGGER.info(
                            "Run %s changed from %s to %s",
                            run_id,
                            previous_status,
                            job["status"],
                        )

    return updated