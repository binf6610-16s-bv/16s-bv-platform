"""SCRUM-17: the platform's Dash app, its pages and navigation.

Run it from the repository root:

    pip install -r platform/requirements.txt
    PLATFORM_DB=platform.db python3 platform/app.py      # then open http://127.0.0.1:8050

Pages:
    /               Run history: every run, newest first, with its pipeline, version, depth and status
    /new            New run form: pipeline version, input, settings (the depth for 16S 1.1.0); submits to Batch
    /new?rerun=<id> The same form filled in from an earlier run ("Run again with these settings")
    /runs/<run_id>  The run's results: the 16S results page with its panels, or the variant-call page
    /s3             What is in the host project's S3 bucket (to be filled in)

Each page opens its own database connection, so the app is safe with Dash's threads.
Teammates' result panels plug in through panel(con, run_id) in platform/panels/; a panel
whose module is not merged yet is simply left out.
"""
import importlib
import sys
from pathlib import Path

import threading
import time

from urllib.parse import parse_qs

from dash import ALL, Dash, Input, Output, State, dash_table, dcc, html, no_update, ctx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import batch_status  # noqa: E402
import submit  # noqa: E402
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

# SCRUM-20: AWS Batch status polling interval in milliseconds.
STATUS_POLL_INTERVAL = 15_000

# Prevent overlapping and redundant AWS Batch polling requests.
STATUS_POLL_LOCK = threading.Lock()
STATUS_POLL_COOLDOWN = STATUS_POLL_INTERVAL / 1000

_last_status_poll = None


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


# --- New run (SCRUM-19, SCRUM-22) -----------------------------------------------------------

FIELD = {"display": "block", "marginBottom": "16px"}
INPUT = {"width": "100%", "maxWidth": "560px", "padding": "6px"}


def version_options(con):
    rows = con.execute(
        "SELECT v.version_id, p.name, p.title, v.version FROM pipeline_versions v "
        "JOIN pipelines p USING (pipeline_id) ORDER BY p.name, v.version").fetchall()
    return [{"label": f"{title} {version}", "value": version_id, "pipeline": name}
            for version_id, name, title, version in rows]


def pipeline_of(con, version_id):
    row = con.execute("SELECT p.name FROM pipeline_versions v JOIN pipelines p USING (pipeline_id) "
                      "WHERE v.version_id = ?", (version_id,)).fetchone()
    return row[0] if row else None


def setting_inputs(con, version_id, prefill=None):
    """One labelled box per setting the version declares; none for versions without settings."""
    settings = submit.version_settings(con, version_id) if version_id else []
    if not settings:
        return _note("This version has no settings to choose.")
    boxes = []
    for s in settings:
        value = (prefill or {}).get(s["name"], s["default_value"])
        number = s["value_type"] in ("integer", "number")
        hint = (f"Default {float(s['default_value']):,.0f}; from {s['min_value']:,.0f} to {s['max_value']:,.0f} "
                f"in steps of {s['step']:,.0f}." if number and s["min_value"] is not None else
                f"Default {s['default_value']}.")
        boxes.append(html.Label([
            html.Strong(s["label"]), html.Br(),
            dcc.Input(id={"type": "nr-setting", "name": s["name"]}, type="number" if number else "text",
                      value=float(value) if number else value, min=s["min_value"], max=s["max_value"],
                      step=s["step"], debounce=True, style=INPUT),
            html.Div(s["help_text"] or hint, style={"color": "#5b6577", "fontSize": "0.9em"}),
        ], style=FIELD))
    return html.Div(boxes)


def new_run_page(con, rerun=None):
    options = version_options(con)
    if not options:
        return _page("New run", _note("No pipeline versions are registered yet, so no run can start."))
    again = submit.rerun_values(con, int(rerun)) if rerun and str(rerun).isdigit() else None
    if again:
        version_id = again["version_id"]
    else:
        newest_16s = [o["value"] for o in options if o["pipeline"] == "16s-bv"]
        version_id = (newest_16s or [options[0]["value"]])[-1]
    pipeline = pipeline_of(con, version_id)
    intro = (_note(f"Run again with the settings of run {rerun}. Change anything before you submit.")
             if again else _note("Choose a pipeline version and its input, then submit: the run starts on AWS Batch."))
    return _page("New run", intro, html.Div([
        dcc.Store(id="nr-prefill", data=(again or {}).get("settings")),
        dcc.Store(id="nr-rerun", data=int(rerun) if again else None),
        html.Label([html.Strong("Pipeline and version"), html.Br(),
                    dcc.Dropdown(id="nr-version", value=version_id, clearable=False,
                                 options=[{"label": o["label"], "value": o["value"]} for o in options],
                                 style={"maxWidth": "560px"})], style=FIELD),
        html.Label([html.Strong("Input folder in S3"), html.Br(),
                    dcc.Input(id="nr-input", type="text", style=INPUT,
                              value=(again or {}).get("input_uri") or submit.DEFAULT_INPUT.get(pipeline, ""))],
                   style=FIELD),
        html.Label([html.Strong("Samplesheet (in the input folder)"), html.Br(),
                    dcc.Input(id="nr-samplesheet", type="text", style=INPUT,
                              value=submit.FIXED_SAMPLESHEET.get(pipeline)
                              or (again or {}).get("samplesheet", "samplesheet.csv"),
                              disabled=pipeline in submit.FIXED_SAMPLESHEET)], style=FIELD),
        html.Div(id="nr-settings", children=setting_inputs(con, version_id, (again or {}).get("settings"))),
        html.Label([html.Strong("Label (optional)"), html.Br(),
                    dcc.Input(id="nr-label", type="text", style=INPUT, value=(again or {}).get("label", ""),
                              placeholder="e.g. smoke set at depth 13,000")], style=FIELD),
        html.Button("Submit run", id="nr-submit", n_clicks=0,
                    style={"padding": "8px 18px", "background": "#4a1f33", "color": "#fff",
                           "border": "none", "borderRadius": "6px", "cursor": "pointer"}),
        html.Div(id="nr-message", style={"marginTop": "16px"}),
    ]))


def on_version_change(version_id, prefill):
    """When the version changes: its settings boxes, its pipeline's usual input folder, and the
    samplesheet box (fixed to samplesheet.csv and locked for variant-call)."""
    con = connect()
    try:
        pipeline = pipeline_of(con, version_id)
        fixed = submit.FIXED_SAMPLESHEET.get(pipeline)
        return (setting_inputs(con, version_id, prefill), submit.DEFAULT_INPUT.get(pipeline, ""),
                fixed or "samplesheet.csv", bool(fixed))
    finally:
        con.close()


def on_submit(n_clicks, version_id, input_uri, samplesheet, label, setting_values, setting_ids, rerun_of,
              batch=None):
    """Submit the form; return the message to show under it."""
    if not n_clicks:
        return ""
    values = {i["name"]: v for i, v in zip(setting_ids or [], setting_values or [])}
    con = connect()
    try:
        run_id = submit.submit_run(con, version_id, input_uri, samplesheet, label, values,
                                   batch=batch, rerun_of=rerun_of)
        status, reason = con.execute("SELECT status, status_reason FROM runs WHERE run_id = ?",
                                     (run_id,)).fetchone()
    except submit.SubmitError as error:
        return html.P(str(error), style={"color": "#b42318"}, role="alert")
    finally:
        con.close()
    if status == "FAILED":
        return html.P([f"Run {run_id} was recorded, but {reason} ",
                       dcc.Link("See it in the run history.", href="/")], style={"color": "#b42318"}, role="alert")
    return html.P([f"Run {run_id} was submitted to AWS Batch. ",
                   dcc.Link("Follow it in the run history", href="/"), " or ",
                   dcc.Link("open its page", href=f"/runs/{run_id}"), "."], style={"color": "#1b7f3b"})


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



def sync_statuses_if_due(con, batch=None):
    """Synchronize AWS Batch statuses if no recent poll has occurred."""

    global _last_status_poll

    # Allow explicitly injected clients for deterministic testing.
    if batch is not None:
        return batch_status.sync_run_statuses(con, batch=batch)

    # Do not block another browser while polling is in progress.
    if not STATUS_POLL_LOCK.acquire(blocking=False):
        return 0

    try:
        now = time.monotonic()

        if (
            _last_status_poll is not None
            and now - _last_status_poll < STATUS_POLL_COOLDOWN
        ):
            return 0

        try:
            return batch_status.sync_run_statuses(con)
        finally:
            _last_status_poll = time.monotonic()

    finally:
        STATUS_POLL_LOCK.release()


# --- AWS Batch status polling (SCRUM-20) --------------------------


def poll_run_statuses(n_intervals, previous_snapshot, batch=None):
    """Synchronize unfinished runs and publish changed run metadata."""

    con = connect()

    try:
        sync_statuses_if_due(con, batch=batch)

        rows = con.execute(
            """
            SELECT run_id,
                   status,
                   status_reason,
                   started_at,
                   finished_at,
                   results_loaded
            FROM runs
            ORDER BY run_id
            """
        ).fetchall()

        snapshot = {
            str(row[0]): {
                "status": row[1],
                "status_reason": row[2],
                "started_at": row[3],
                "finished_at": row[4],
                "results_loaded": row[5],
            }
            for row in rows
        }

        if snapshot == previous_snapshot:
            return no_update

        return snapshot

    finally:
        con.close()

# --- Routing --------------------------------------------------------------------------------

def render(pathname, search=None):
    """Return the page for a URL path. Kept separate from the callback so tests can call it."""
    path = (pathname or "/").rstrip("/") or "/"
    query = parse_qs((search or "").lstrip("?"))
    con = connect()
    try:
        if path == "/":
            return run_history_page(con)
        if path == "/new":
            return new_run_page(con, rerun=(query.get("rerun") or [None])[0])
        if path == "/s3":
            return s3_page(con)
        if path.startswith("/runs/"):
            run_id = path.split("/")[2]
            if run_id.isdigit():
                return results_page(con, int(run_id))
        return _page("Page not found", _note(f"Nothing at {path}."), dcc.Link("Run history", href="/"))
    finally:
        con.close()

def render_with_polling(
    pathname,
    search,
    snapshot,
    rendered_snapshot,
):
    """Render navigation changes and relevant run status updates."""

    path = (pathname or "/").rstrip("/") or "/"

    triggered = ctx.triggered_prop_ids

    navigation_changed = (
        not triggered
        or "url.pathname" in triggered
        or "url.search" in triggered
    )

    if navigation_changed:
        return render(pathname, search), snapshot

    # Polling must not reset the New run form or S3 page.
    if path != "/" and not path.startswith("/runs/"):
        return no_update, no_update

    current = snapshot or {}
    previous = rendered_snapshot or {}

    # Refresh run history only when run metadata changes.
    if path == "/":
        if current == previous:
            return no_update, no_update

        return render(pathname, search), snapshot

    # Refresh an individual run only when that run changes.
    run_id = path.split("/")[2]

    if not run_id.isdigit():
        return no_update, no_update

    if current.get(run_id) == previous.get(run_id):
        return no_update, no_update

    return render(pathname, search), snapshot


def navigation():
    links = [dcc.Link(label, href=href, style={"marginRight": "18px", "color": "#fff"}) for href, label in NAV]
    return html.Header([html.Strong(TITLE, style={"marginRight": "28px"}), *links],
                       style={"background": "#4a1f33", "color": "#fff", "padding": "14px 24px"})


def create_app():
    app = Dash(__name__, title=TITLE, suppress_callback_exceptions=True)
    app.layout = html.Div([
        dcc.Location(id="url"),

        # SCRUM-20: periodically synchronize AWS Batch run statuses.
        dcc.Interval(
            id="status-poll-interval",
            interval=STATUS_POLL_INTERVAL,
            n_intervals=0,
        ),

        dcc.Store(
            id="status-poll-snapshot",
            data=None,
            storage_type="memory",
        ),

        dcc.Store(
            id="rendered-run-snapshot",
            data=None,
            storage_type="memory",
        ),

        navigation(),
        html.Main(id="page", style={"maxWidth": "1150px", "margin": "0 auto", "padding": "24px",
                                    "fontFamily": "system-ui, sans-serif"}),
    ])

    # SCRUM-20: periodically synchronize run statuses.
    app.callback(
        Output("status-poll-snapshot", "data"),
        Input("status-poll-interval", "n_intervals"),
        State("status-poll-snapshot", "data"),
    )(poll_run_statuses)

    # Render navigation and relevant run status changes.
    app.callback(
        Output("page", "children"),
        Output("rendered-run-snapshot", "data"),
        Input("url", "pathname"),
        Input("url", "search"),
        Input("status-poll-snapshot", "data"),
        State("rendered-run-snapshot", "data"),
    )(render_with_polling)

    app.callback(Output("nr-settings", "children"), Output("nr-input", "value"),
                 Output("nr-samplesheet", "value"), Output("nr-samplesheet", "disabled"),
                 Input("nr-version", "value"), State("nr-prefill", "data"),
                 prevent_initial_call=True)(on_version_change)
    app.callback(Output("nr-message", "children"),
                 Input("nr-submit", "n_clicks"),
                 State("nr-version", "value"), State("nr-input", "value"), State("nr-samplesheet", "value"),
                 State("nr-label", "value"),
                 State({"type": "nr-setting", "name": ALL}, "value"),
                 State({"type": "nr-setting", "name": ALL}, "id"),
                 State("nr-rerun", "data"),
                 prevent_initial_call=True)(on_submit)
    return app


app = create_app()
server = app.server

if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=8050)
