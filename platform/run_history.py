"""The run history page: every run, with filters, a button to its results and "Run again".

    rows(con)                                   one dict per run, newest first, ready for the table
    filter_rows(rows, pipelines, versions, statuses)   the rows that match the filters (empty = all)
    page(con, make_page, make_note)             the Dash page for "/"

Each row shows the run's pipeline, version, depth, other settings, input, status and times.
The depth (the 4 December change) comes from run_settings for 16S 1.1.0 runs; a 16S 1.0.0 run
always rarefied to 10,000, so it shows 10000; variant-call has no depth and shows a dash.

A run that SUCCEEDED and whose results are loaded gets "Open results". A finished run
(SUCCEEDED or FAILED) gets "Run again", which opens the New run form filled in from it
(/new?rerun=<run_id>, read by the form in SCRUM-19). A failed run shows Batch's reason when
the pointer rests on its status.
"""
from dash import Input, Output, callback, dash_table, dcc, html

from db import connect

FIXED_DEPTH = {("16s-bv", "1.0.0"): "10000"}     # v1.0.0's step 8 always used 10,000
NO_DEPTH = "—"
FINISHED = ("SUCCEEDED", "FAILED")
STATUSES = ("SUBMITTED", "PENDING", "RUNNABLE", "STARTING", "RUNNING", "SUCCEEDED", "FAILED")
STATUS_COLOURS = {"SUCCEEDED": "#1b7f3b", "FAILED": "#b42318"}

COLUMNS = [("run", "Run"), ("pipeline", "Pipeline"), ("version", "Version"), ("depth", "Depth"),
           ("settings", "Other settings"), ("input_uri", "Input"), ("status", "Status"),
           ("submitted_at", "Submitted (UTC)"), ("started_at", "Started (UTC)"),
           ("finished_at", "Finished (UTC)"), ("results", "Results"), ("again", "")]
LINK_COLUMNS = {"run", "results", "again"}


def _depth(pipeline, version, recorded):
    if recorded:
        return str(recorded)
    return FIXED_DEPTH.get((pipeline, version), NO_DEPTH if pipeline != "16s-bv" else "")


def rows(con):
    cursor = con.execute(
        "SELECT h.run_id, h.pipeline, h.version, h.label, h.status, h.rarefaction_depth, h.input_uri, "
        "       h.submitted_at, h.started_at, h.finished_at, r.results_loaded, r.status_reason "
        "FROM run_history h JOIN runs r ON r.run_id = h.run_id "
        "ORDER BY h.submitted_at DESC, h.run_id DESC")
    names = [c[0] for c in cursor.description]
    found = [dict(zip(names, row)) for row in cursor]

    other = {}
    for run_id, name, value in con.execute(
            "SELECT run_id, name, value FROM run_settings WHERE name != 'rarefaction_depth' "
            "ORDER BY run_id, name"):
        other.setdefault(run_id, []).append(f"{name}={value}")

    for row in found:
        run_id = row["run_id"]
        row["run"] = f"[{row['label'] or 'Run ' + str(run_id)}](/runs/{run_id})"
        row["depth"] = _depth(row["pipeline"], row["version"], row.pop("rarefaction_depth"))
        row["settings"] = "; ".join(other.get(run_id, []))
        if row["status"] == "SUCCEEDED":
            row["results"] = f"[Open results](/runs/{run_id})" if row["results_loaded"] else "Loading…"
        else:
            row["results"] = ""
        row["again"] = f"[Run again](/new?rerun={run_id})" if row["status"] in FINISHED else ""
        for key in ("started_at", "finished_at", "input_uri"):
            row[key] = row[key] or ""
    return found


def filter_rows(all_rows, pipelines=None, versions=None, statuses=None):
    """Keep the rows whose pipeline, "pipeline version" and status are among those chosen."""
    def keep(row):
        return ((not pipelines or row["pipeline"] in pipelines)
                and (not versions or f"{row['pipeline']} {row['version']}" in versions)
                and (not statuses or row["status"] in statuses))
    return [row for row in all_rows if keep(row)]


def _tooltips(shown):
    return [{"status": row["status_reason"]} if row["status"] == "FAILED" and row.get("status_reason") else {}
            for row in shown]


def _dropdown(id_, label, options):
    return html.Label([html.Strong(label),
                        dcc.Dropdown(id=id_, options=options, multi=True, placeholder="All",
                        persistence=True, persistence_type="session")],
                      style={"flex": "1", "minWidth": "200px"})


def page(con, make_page, make_note):
    found = rows(con)
    if not found:
        return make_page("Run history", make_note("No runs yet. Start one from New run."),
                         dcc.Link("New run", href="/new"))
    pipelines = sorted({r["pipeline"] for r in found})
    versions = sorted({f"{r['pipeline']} {r['version']}" for r in found})
    filters = html.Div([
        _dropdown("rh-pipeline", "Pipeline", pipelines),
        _dropdown("rh-version", "Version", versions),
        _dropdown("rh-status", "Status", [s for s in STATUSES if any(r["status"] == s for r in found)]),
    ], style={"display": "flex", "gap": "16px", "flexWrap": "wrap", "marginBottom": "16px"})
    table = dash_table.DataTable(
        id="run-history",
        data=found,
        columns=[{"name": label, "id": key, "presentation": "markdown" if key in LINK_COLUMNS else "input"}
                 for key, label in COLUMNS],
        tooltip_data=_tooltips(found),
        tooltip_duration=None,
        sort_action="native",
        filter_action="native",
        filter_options={"case": "insensitive"},
        page_size=25,
        markdown_options={"link_target": "_self"},
        style_table={"overflowX": "auto"},
        style_cell={"textAlign": "left", "padding": "6px", "whiteSpace": "normal"},
        style_data_conditional=[
            {"if": {"filter_query": f"{{status}} = {status}", "column_id": "status"},
             "color": colour, "fontWeight": "600"}
            for status, colour in STATUS_COLOURS.items()],
    )
    return make_page("Run history",
                     make_note("Narrow the list with the filters, or type in a column's header. "
                               "Open results shows a finished run's results; Run again opens the New run form "
                               "with the same pipeline, version, input and settings."),
                     filters, table)


@callback(Output("run-history", "data"), Output("run-history", "tooltip_data"),
        Input("rh-pipeline", "value"), Input("rh-version", "value"), Input("rh-status", "value"))
def on_filter(pipelines, versions, statuses):
    con = connect()
    try:
        shown = filter_rows(rows(con), pipelines, versions, statuses)
    finally:
        con.close()
    return shown, _tooltips(shown)
