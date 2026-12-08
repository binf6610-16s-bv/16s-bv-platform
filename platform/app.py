"""SCRUM-17: the platform's Dash app, its pages and navigation.

Run it from the repository root:

    pip install -r platform/requirements.txt
    PLATFORM_DB=platform.db python3 platform/app.py      # then open http://127.0.0.1:8050

Pages:
    /               Run history: every run, newest first, with its pipeline, version, depth and status
    /new            New run form (SCRUM-19 fills this page in)
    /runs/<run_id>  The run's results: the 16S results page with its panels, or the variant-call page
    /s3             What is in the host project's S3 bucket (to be filled in)

Each page opens its own database connection, so the app is safe with Dash's threads.
Teammates' result panels plug in through panel(con, run_id) in platform/panels/; a panel
whose module is not merged yet is simply left out.
"""
import importlib
import sys
from pathlib import Path

from dash import Dash, Input, Output, dash_table, dcc, html

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import connect  # noqa: E402
from results_16s import render_results_16s  # noqa: E402

TITLE = "16S BV platform"
NAV = [("/", "Run history"), ("/new", "New run"), ("/s3", "S3 data")]

# Results page slot -> module in platform/panels/ that provides panel(con, run_id).
PANELS_16S = {
    "sample_qc": "panels.sample_qc",        # SCRUM-70 (Aashi)
    "composition": "panels.swab_genera",    # SCRUM-52 (Aarohi)
    "excluded": "panels.left_out",          # SCRUM-53 (Aarohi)
    "controls": "panels.controls",          # SCRUM-54 (Aarohi)
}
PIPELINE_16S = "16s-bv"
PIPELINE_VARIANT_CALL = "variant-call"

STATUS_COLOURS = {"SUCCEEDED": "#1b7f3b", "FAILED": "#b42318"}


def _page(title, *children):
    return html.Div([html.H1(title), *children])


def _note(text):
    return html.P(text, style={"color": "#5b6577"})


# --- Run history ----------------------------------------------------------------------------

def run_history_rows(con):
    cursor = con.execute(
        "SELECT run_id, pipeline, version, label, status, rarefaction_depth, submitted_at, finished_at "
        "FROM run_history ORDER BY submitted_at DESC, run_id DESC")
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row)) for row in cursor]


def run_history_page(con):
    rows = run_history_rows(con)
    if not rows:
        return _page("Run history", _note("No runs yet. Start one from New run."),
                     dcc.Link("New run", href="/new"))
    for row in rows:
        row["run"] = f"[{row['label'] or 'Run ' + str(row['run_id'])}](/runs/{row['run_id']})"
        row["rarefaction_depth"] = row["rarefaction_depth"] or ""
    columns = [("run", "Run"), ("pipeline", "Pipeline"), ("version", "Version"),
               ("rarefaction_depth", "Depth"), ("status", "Status"),
               ("submitted_at", "Submitted (UTC)"), ("finished_at", "Finished (UTC)")]
    table = dash_table.DataTable(
        id="run-history",
        data=rows,
        columns=[{"name": label, "id": key, "presentation": "markdown" if key == "run" else "input"}
                 for key, label in columns],
        sort_action="native",
        filter_action="native",
        markdown_options={"link_target": "_self"},
        style_table={"overflowX": "auto"},
        style_cell={"textAlign": "left", "padding": "6px"},
        style_data_conditional=[
            {"if": {"filter_query": f"{{status}} = {status}", "column_id": "status"},
             "color": colour, "fontWeight": "600"}
            for status, colour in STATUS_COLOURS.items()],
    )
    return _page("Run history", _note("Click a run to open its results. Filter any column by typing in its header."), table)


# --- New run (SCRUM-19) ---------------------------------------------------------------------

def new_run_page(con):
    versions = con.execute(
        "SELECT p.title, v.version FROM pipeline_versions v JOIN pipelines p USING (pipeline_id) "
        "ORDER BY p.name, v.version").fetchall()
    listed = html.Ul([html.Li(f"{title} {version}") for title, version in versions]) if versions \
        else _note("No pipeline versions are registered yet.")
    return _page("New run", _note("The form to start a run on AWS Batch comes with SCRUM-19."),
                 html.H3("Registered pipeline versions"), listed)


# --- Results --------------------------------------------------------------------------------

def load_panels(con, run_id, slots=PANELS_16S):
    """Build each merged teammate panel for this run; skip modules that are not merged yet."""
    built = {}
    for slot, module_name in slots.items():
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        try:
            built[slot] = module.panel(con, run_id)
        except Exception as error:  # one broken panel must not take the whole page down
            built[slot] = _note(f"This panel could not be shown: {error}")
    return built


def run_pipeline(con, run_id):
    row = con.execute(
        "SELECT p.name, r.status, r.results_loaded FROM runs r "
        "JOIN pipeline_versions v USING (version_id) JOIN pipelines p USING (pipeline_id) "
        "WHERE r.run_id = ?", (run_id,)).fetchone()
    return row


def results_page(con, run_id):
    found = run_pipeline(con, run_id)
    if found is None:
        return _page("Run not found", _note(f"There is no run {run_id}."), dcc.Link("Run history", href="/"))
    pipeline, status, loaded = found
    if pipeline == PIPELINE_16S:
        panels = load_panels(con, run_id) if status == "SUCCEEDED" and loaded else {}
        return render_results_16s(con, run_id, panels=panels)
    if pipeline == PIPELINE_VARIANT_CALL:
        if status != "SUCCEEDED":
            return _page(f"variant-call · Run {run_id}", _note(f"Results appear when the run succeeds (now {status})."))
        from panels import variant_call
        return _page(f"variant-call · Run {run_id}", variant_call.panel(con, run_id))
    return _page(f"Run {run_id}", _note(f"No results page for the pipeline {pipeline!r} yet."))


# --- S3 -------------------------------------------------------------------------------------

def s3_page(con):
    return _page("S3 data", _note("The input and results folders in s3://s3-16s-bv-platform/ will be listed here."))


# --- Routing --------------------------------------------------------------------------------

def render(pathname):
    """Return the page for a URL path. Kept separate from the callback so tests can call it."""
    path = (pathname or "/").rstrip("/") or "/"
    con = connect()
    try:
        if path == "/":
            return run_history_page(con)
        if path == "/new":
            return new_run_page(con)
        if path == "/s3":
            return s3_page(con)
        if path.startswith("/runs/"):
            run_id = path.split("/")[2]
            if run_id.isdigit():
                return results_page(con, int(run_id))
        return _page("Page not found", _note(f"Nothing at {path}."), dcc.Link("Run history", href="/"))
    finally:
        con.close()


def navigation():
    links = [dcc.Link(label, href=href, style={"marginRight": "18px", "color": "#fff"}) for href, label in NAV]
    return html.Header([html.Strong(TITLE, style={"marginRight": "28px"}), *links],
                       style={"background": "#4a1f33", "color": "#fff", "padding": "14px 24px"})


def create_app():
    app = Dash(__name__, title=TITLE, suppress_callback_exceptions=True)
    app.layout = html.Div([
        dcc.Location(id="url"),
        navigation(),
        html.Main(id="page", style={"maxWidth": "1150px", "margin": "0 auto", "padding": "24px",
                                    "fontFamily": "system-ui, sans-serif"}),
    ])
    app.callback(Output("page", "children"), Input("url", "pathname"))(render)
    return app


app = create_app()
server = app.server

if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=8050)
