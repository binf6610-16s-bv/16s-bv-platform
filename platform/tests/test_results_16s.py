"""Exercise the Dash results page against the real SQLite schema and fake runs."""

import math
from pathlib import Path
import sys
import unittest

from dash import Dash, html

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from results_16s import read_results, render_results_16s
from test_schema import add_16s_versions, add_run, connect


class Results16STests(unittest.TestCase):
    def setUp(self):
        self.db = connect()
        self.addCleanup(self.db.close)
        add_16s_versions(self.db)
        add_run(self.db)
        self.db.execute(
            "UPDATE runs SET status = 'SUCCEEDED', results_loaded = 1, label = 'Synthetic smoke' "
            "WHERE run_id = 1"
        )
        self.db.executemany("INSERT INTO diversity VALUES (1, ?, ?, ?, ?)",
                            [('s115_1', .61, .2, -.1), ('s124_1', .45, -.2, .1)])
        self.db.executemany("INSERT INTO pcoa_axes VALUES (1, ?, ?, ?)",
                            [('PC1', .6, .75), ('PC2', .2, .25)])
        self.db.executemany("INSERT INTO tests VALUES (1, ?, ?, ?, NULL)",
                            [('shannon_mannwhitney', 9, .1), ('permanova', 7.3, .03)])
        self.db.executemany("INSERT INTO differential_genera VALUES (1, ?, ?, ?, ?, ?, ?, ?)", [
            ("Example A", .5, .2, .1, 1.0, .02, .04),
            ("Example B", .5, .13, 0, math.inf, .03, .07),
            ("Example C", .5, 0, .10, -math.inf, .04, .08),
        ])
        self.db.execute("INSERT INTO samples VALUES (1, 'left-out', 'no_bv', NULL)")
        self.db.execute("INSERT INTO rarefaction_excluded VALUES (1, 'left-out', 12000)")

    def layout(self, run_id=1, **options):
        app = Dash(__name__)
        app.layout = render_results_16s(self.db, run_id, **options)
        with app.server.test_client() as client:
            self.assertEqual(client.get("/").status_code, 200)
            response = client.get("/_dash-layout")
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_finished_run_renders_stats_depth_exclusions_and_slots(self):
        out = self.layout(panels={"sample_qc": html.P("Teammate QC panel")})
        for expected in ("Synthetic smoke", "1.1.0", "13,000 assigned reads", "left-out",
                         "Shannon diversity", "Community comparison", "Differential genera",
                         "PERMANOVA: statistic 7.3, p = 0.03", "75.0% explained",
                         "Absent in no BV", "Absent in BV", "Teammate QC panel"):
            self.assertIn(expected, out)
        self.assertNotIn("Infinity", out)

    def test_skipped_tests_show_reasons_and_never_invent_coordinates(self):
        note = "Too few eligible swabs in no_bv (1 retained)."
        self.db.execute("UPDATE tests SET statistic = NULL, p_value = NULL, note = ? WHERE run_id = 1", (note,))
        self.db.execute("UPDATE diversity SET pc1 = NULL, pc2 = NULL WHERE run_id = 1")
        out = self.layout()
        self.assertIn("PERMANOVA not run", out)
        self.assertIn(note, out)
        self.assertIn("No two-axis PCoA coordinates", out)

    def test_old_run_uses_fixed_depth_without_reading_other_runs(self):
        self.db.execute("INSERT INTO runs (run_id, version_id, input_uri, samplesheet_uri, status, results_loaded) "
                        "VALUES (2, 1, 'in', 'sheet', 'SUCCEEDED', 1)")
        self.assertEqual(read_results(self.db, 2).diversity, [])
        out = self.layout(2)
        self.assertIn("10,000 assigned reads per swab (fixed in v1.0.0)", out)
        self.assertNotIn("left-out", out)
        self.assertNotIn("Example A", out)

    def test_waiting_and_failed_states_do_not_display_partial_statistics(self):
        self.db.execute("UPDATE runs SET results_loaded = 0 WHERE run_id = 1")
        out = self.layout()
        self.assertIn("results have not been loaded yet", out)
        self.assertNotIn("Differential genera", out)
        self.db.execute("UPDATE runs SET status = 'FAILED' WHERE run_id = 1")
        self.assertIn("only available for successful runs", self.layout())

    def test_non_16s_run_is_not_rendered_here(self):
        self.db.execute("INSERT INTO pipelines VALUES (2, 'variant-call', 'Variant call', NULL, 'variant')")
        self.db.execute("INSERT INTO pipeline_versions (version_id, pipeline_id, version, git_tag, image_tag, job_definition) "
                        "VALUES (3, 2, '1.0.0', 'v', 'img', 'definition')")
        self.db.execute("INSERT INTO runs (run_id, version_id, input_uri, samplesheet_uri) VALUES (3, 3, 'in', 'sheet')")
        self.assertIn("16S run not found", self.layout(3))
        self.assertIn("16S run not found", self.layout(99))


if __name__ == "__main__":
    unittest.main()
