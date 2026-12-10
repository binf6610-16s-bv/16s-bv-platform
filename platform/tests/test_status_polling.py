"""Integration tests for SCRUM-20 Dash status polling."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from dash import no_update

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app
from db import connect


class TestStatusPolling(unittest.TestCase):

    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.db_path = Path(self.temp_dir.name) / "test.db"

        self.env_patch = patch.dict(
            "os.environ",
            {"PLATFORM_DB": str(self.db_path)},
        )
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

        self.batch = Mock()

        con = connect()

        try:
            with con:
                con.execute(
                    """
                    INSERT INTO pipelines (
                        pipeline_id, name, title, ecr_repository
                    )
                    VALUES (1, '16s-bv', '16S BV Pipeline',
                            '16s-bv-pipeline')
                    """
                )

                con.execute(
                    """
                    INSERT INTO pipeline_versions (
                        version_id, pipeline_id, version,
                        git_tag, image_tag, job_definition
                    )
                    VALUES (1, 1, '1.1.0', 'v1.1.0',
                            '1.1.0', '16s-bv-pipeline:1')
                    """
                )
        finally:
            con.close()

    def add_run(self, status="SUBMITTED", job_id="job-1"):
        con = connect()

        try:
            with con:
                cursor = con.execute(
                    """
                    INSERT INTO runs (
                        version_id, input_uri, samplesheet_uri,
                        batch_job_id, status
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        1,
                        "s3://test/input/smoke/",
                        "s3://test/input/smoke/samplesheet.csv",
                        job_id,
                        status,
                    ),
                )

                return cursor.lastrowid
        finally:
            con.close()

    def set_batch_response(self, *jobs):
        self.batch.describe_jobs.return_value = {
            "jobs": list(jobs)
        }

    def render_poll(self, pathname, snapshot, previous):
        """Simulate a callback triggered by a polling update."""

        context = SimpleNamespace(
            triggered_prop_ids={
                "status-poll-snapshot.data": "status-poll-snapshot"
            }
        )

        with patch("app.ctx", context):
            return app.render_with_polling(
                pathname,
                None,
                snapshot,
                previous,
            )

    def test_initial_snapshot(self):
        run_id = self.add_run()

        self.set_batch_response({
            "jobId": "job-1",
            "status": "SUBMITTED",
        })

        snapshot = app.poll_run_statuses(
            0, None, batch=self.batch
        )

        self.assertIn(str(run_id), snapshot)
        self.assertEqual(
            snapshot[str(run_id)]["status"],
            "SUBMITTED",
        )

    def test_unchanged_snapshot_returns_no_update(self):
        self.add_run(status="RUNNING")

        self.set_batch_response({
            "jobId": "job-1",
            "status": "RUNNING",
        })

        snapshot = app.poll_run_statuses(
            0, None, batch=self.batch
        )

        result = app.poll_run_statuses(
            1, snapshot, batch=self.batch
        )

        self.assertIs(result, no_update)

    def test_complete_job_lifecycle(self):
        run_id = str(self.add_run())

        self.set_batch_response({
            "jobId": "job-1",
            "status": "SUBMITTED",
        })

        submitted = app.poll_run_statuses(
            0, None, batch=self.batch
        )

        self.assertEqual(
            submitted[run_id]["status"], "SUBMITTED"
        )

        self.set_batch_response({
            "jobId": "job-1",
            "status": "RUNNING",
            "startedAt": 1767225600000,
        })

        running = app.poll_run_statuses(
            1, submitted, batch=self.batch
        )

        self.assertEqual(
            running[run_id]["status"], "RUNNING"
        )

        self.set_batch_response({
            "jobId": "job-1",
            "status": "SUCCEEDED",
            "startedAt": 1767225600000,
            "stoppedAt": 1767229200000,
        })

        succeeded = app.poll_run_statuses(
            2, running, batch=self.batch
        )

        self.assertEqual(
            succeeded[run_id]["status"], "SUCCEEDED"
        )

        self.assertEqual(
            succeeded[run_id]["finished_at"],
            "2026-01-01T01:00:00Z",
        )

        # Confirm the completed job is no longer polled.
        self.batch.describe_jobs.reset_mock()

        result = app.poll_run_statuses(
            3, succeeded, batch=self.batch
        )

        self.assertIs(result, no_update)
        self.batch.describe_jobs.assert_not_called()


    def test_failed_job_snapshot(self):
        run_id = str(self.add_run(status="RUNNING"))

        self.set_batch_response({
            "jobId": "job-1",
            "status": "FAILED",
            "statusReason": "Container exited with code 1",
            "stoppedAt": 1767229200000,
        })

        snapshot = app.poll_run_statuses(
            1, None, batch=self.batch
        )

        self.assertEqual(
            snapshot[run_id]["status"], "FAILED"
        )

        self.assertEqual(
            snapshot[run_id]["status_reason"],
            "Container exited with code 1",
        )

        self.assertEqual(
            snapshot[run_id]["finished_at"],
            "2026-01-01T01:00:00Z",
        )


    def test_results_loaded_change(self):
        run_id = self.add_run(status="SUCCEEDED")

        previous = app.poll_run_statuses(
            0, None, batch=self.batch
        )

        self.assertEqual(
            previous[str(run_id)]["results_loaded"], 0
        )

        con = connect()

        try:
            with con:
                con.execute(
                    """
                    UPDATE runs
                    SET results_loaded = 1
                    WHERE run_id = ?
                    """,
                    (run_id,),
                )
        finally:
            con.close()

        snapshot = app.poll_run_statuses(
            1, previous, batch=self.batch
        )

        self.assertEqual(
            snapshot[str(run_id)]["results_loaded"], 1
        )

        self.batch.describe_jobs.assert_not_called()


    def test_new_run_form_is_not_refreshed(self):
        previous = {"1": {"status": "RUNNING"}}
        current = {"1": {"status": "SUCCEEDED"}}

        with patch("app.render") as render:
            page, snapshot = self.render_poll(
                "/new", current, previous
            )

        self.assertIs(page, no_update)
        self.assertIs(snapshot, no_update)
        render.assert_not_called()

    def test_s3_page_is_not_refreshed(self):
        previous = {"1": {"status": "RUNNING"}}
        current = {"1": {"status": "SUCCEEDED"}}

        with patch("app.render") as render:
            page, snapshot = self.render_poll(
                "/s3", current, previous
            )

        self.assertIs(page, no_update)
        self.assertIs(snapshot, no_update)
        render.assert_not_called()


    def test_run_history_refreshes_on_status_change(self):
        previous = {"1": {"status": "RUNNING"}}
        current = {"1": {"status": "SUCCEEDED"}}

        with patch("app.render") as render:
            render.return_value = "updated history"

            page, snapshot = self.render_poll(
                "/", current, previous
            )

        self.assertEqual(page, "updated history")
        self.assertEqual(snapshot, current)
        render.assert_called_once_with("/", None)

    def test_run_history_unchanged(self):
        current = {"1": {"status": "RUNNING"}}

        with patch("app.render") as render:
            page, snapshot = self.render_poll(
                "/", current, current
            )

        self.assertIs(page, no_update)
        self.assertIs(snapshot, no_update)
        render.assert_not_called()


    def test_individual_run_refreshes(self):
        previous = {"1": {"status": "RUNNING"}}
        current = {"1": {"status": "SUCCEEDED"}}

        with patch("app.render") as render:
            render.return_value = "updated results"

            page, snapshot = self.render_poll(
                "/runs/1", current, previous
            )

        self.assertEqual(page, "updated results")
        self.assertEqual(snapshot, current)
        render.assert_called_once_with("/runs/1", None)

    def test_unrelated_run_does_not_refresh_page(self):
        previous = {
            "1": {"status": "SUCCEEDED"},
            "2": {"status": "RUNNING"},
        }

        current = {
            "1": {"status": "SUCCEEDED"},
            "2": {"status": "FAILED"},
        }

        with patch("app.render") as render:
            page, snapshot = self.render_poll(
                "/runs/1", current, previous
            )

        self.assertIs(page, no_update)
        self.assertIs(snapshot, no_update)
        render.assert_not_called()


    def test_navigation_always_renders_page(self):
        current = {"1": {"status": "RUNNING"}}

        context = SimpleNamespace(
            triggered_prop_ids={
                "url.pathname": "url"
            }
        )

        with patch("app.ctx", context):
            with patch("app.render") as render:
                render.return_value = "new run form"

                page, snapshot = app.render_with_polling(
                    "/new",
                    None,
                    current,
                    current,
                )

        self.assertEqual(page, "new run form")
        self.assertEqual(snapshot, current)
        render.assert_called_once_with("/new", None)

    def test_polling_cooldown(self):
        con = connect()
        self.addCleanup(con.close)

        with patch("app._last_status_poll", None):
            with patch(
                "app.batch_status.sync_run_statuses",
                return_value=1,
            ) as sync:

                with patch(
                    "app.time.monotonic",
                    return_value=100.0,
                ):
                    first = app.sync_statuses_if_due(con)

                with patch(
                    "app.time.monotonic",
                    return_value=105.0,
                ):
                    second = app.sync_statuses_if_due(con)

                self.assertEqual(first, 1)
                self.assertEqual(second, 0)

                sync.assert_called_once_with(con)

    def test_polling_resumes_after_cooldown(self):
        con = connect()
        self.addCleanup(con.close)

        with patch("app._last_status_poll", None):
            with patch(
                "app.batch_status.sync_run_statuses",
                return_value=1,
            ) as sync:

                with patch(
                    "app.time.monotonic",
                    return_value=100.0,
                ):
                    first = app.sync_statuses_if_due(con)

                with patch(
                    "app.time.monotonic",
                    return_value=116.0,
                ):
                    second = app.sync_statuses_if_due(con)

                self.assertEqual(first, 1)
                self.assertEqual(second, 1)
                self.assertEqual(sync.call_count, 2)


    def test_overlapping_poll_is_skipped(self):
        con = connect()
        self.addCleanup(con.close)

        with patch(
            "app.batch_status.sync_run_statuses"
        ) as sync:

            with app.STATUS_POLL_LOCK:
                result = app.sync_statuses_if_due(con)

            self.assertEqual(result, 0)
            sync.assert_not_called()

    def test_polling_lock_released_after_exception(self):
        con = connect()
        self.addCleanup(con.close)

        with patch("app._last_status_poll", None):
            with patch(
                "app.batch_status.sync_run_statuses",
                side_effect=RuntimeError("Unexpected error"),
            ):
                with self.assertRaises(RuntimeError):
                    app.sync_statuses_if_due(con)

            self.assertFalse(app.STATUS_POLL_LOCK.locked())


    def test_skipped_poll_still_reads_database(self):
        run_id = str(self.add_run(status="RUNNING"))

        previous = app.poll_run_statuses(
            0, None, batch=self.batch
        ) if False else {
            run_id: {
                "status": "SUBMITTED",
                "status_reason": None,
                "started_at": None,
                "finished_at": None,
                "results_loaded": 0,
            }
        }

        with patch(
            "app.sync_statuses_if_due",
            return_value=0,
        ):
            snapshot = app.poll_run_statuses(
                1, previous
            )

        self.assertEqual(
            snapshot[run_id]["status"],
            "RUNNING",
        )


if __name__ == "__main__":
    unittest.main()