"""SCRUM-17: the app starts, and each page shows what it should.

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

HAS_DASH = all(importlib.util.find_spec(m) for m in ("dash", "plotly", "pandas"))


def text(component):
    """All the text inside a Dash component tree, and the data of its tables."""
    if component is None:
        return ""
    if isinstance(component, (str, int, float)):
        return str(component)
    if isinstance(component, (list, tuple)):
        return " ".join(text(c) for c in component)
    parts = [text(getattr(component, "children", None))]
    data = getattr(component, "data", None)
    if isinstance(data, list):
        parts.extend(str(row) for row in data)
    return " ".join(parts)


def find(component, component_id):
    """The component with this id inside a Dash component tree, or None."""
    if getattr(component, "id", None) == component_id:
        return component
    children = getattr(component, "children", None)
    for child in children if isinstance(children, (list, tuple)) else [children]:
        if child is not None and not isinstance(child, (str, int, float)):
            hit = find(child, component_id)
            if hit is not None:
                return hit
    return None


@unittest.skipUnless(HAS_DASH, "needs dash, plotly and pandas (platform/requirements.txt)")
class AppTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        os.environ["PLATFORM_DB"] = os.path.join(self.tmp.name, "platform.db")
        self.addCleanup(os.environ.pop, "PLATFORM_DB", None)
        import app
        import db
        self.app, self.db = app, db

    def database(self):
        con = self.db.connect()
        self.addCleanup(con.close)
        return con

    def add_run(self, con, status="SUBMITTED", loaded=0):
        from test_schema import add_16s_versions, add_run
        add_16s_versions(con)
        add_run(con, run_id=1, version_id=2, depth="13000")
        con.execute("UPDATE runs SET status = ?, results_loaded = ?, label = 'smoke test' WHERE run_id = 1",
                    (status, loaded))
        con.commit()

    def test_new_database_is_built_from_the_schema(self):
        con = self.database()
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertTrue({"pipelines", "runs", "samples", "sample_qc"} <= tables)
        self.assertEqual(con.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_app_serves_its_layout(self):
        with self.app.server.test_client() as client:
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/_dash-layout").status_code, 200)

    def test_navigation_links_every_page(self):
        nav = text(self.app.navigation())
        for label in ("Run history", "New run", "S3 data"):
            self.assertIn(label, nav)

    def test_empty_run_history(self):
        self.database()
        self.assertIn("No runs yet", text(self.app.render("/")))

    def test_run_history_lists_runs_with_their_depth(self):
        self.add_run(self.database())
        page = text(self.app.render("/"))
        self.assertIn("/runs/1", page)
        self.assertIn("16s-bv", page)
        self.assertIn("1.1.0", page)
        self.assertIn("13000", page)

    def test_new_run_lists_registered_versions(self):
        self.add_run(self.database())
        page = self.app.render("/new")
        labels = [o["label"] for o in find(page, "nr-version").options]
        self.assertEqual(labels, ["16S amplicons, BV vs no BV 1.0.0", "16S amplicons, BV vs no BV 1.1.0"])

    def test_results_wait_for_a_successful_run(self):
        self.add_run(self.database(), status="RUNNING")
        self.assertIn("only available for successful runs", text(self.app.render("/runs/1")))

    def test_results_page_shows_merged_panels(self):
        con = self.database()
        self.add_run(con, status="SUCCEEDED", loaded=1)
        con.execute("INSERT INTO rarefaction_excluded VALUES (1, 's124_1', 12442)")
        con.commit()
        page = text(self.app.render("/runs/1"))
        self.assertIn("16S results", page)
        self.assertIn("Swabs left out of the diversity tests", page)   # panels.left_out (SCRUM-53)
        self.assertIn("s124_1", page)

    def test_unknown_run_and_page(self):
        self.database()
        self.assertIn("Run not found", text(self.app.render("/runs/99")))
        self.assertIn("Page not found", text(self.app.render("/nowhere")))
        self.assertIn("Page not found", text(self.app.render("/runs/abc")))

    def test_missing_panel_module_is_skipped(self):
        con = self.database()
        self.add_run(con, status="SUCCEEDED", loaded=1)
        built = self.app.load_panels(con, 1, {"excluded": "panels.left_out", "later": "panels.not_merged_yet"})
        self.assertEqual(set(built), {"excluded"})


if __name__ == "__main__":
    unittest.main()
