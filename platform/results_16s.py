"""Read-only Dash results page for a single 16S run (SCRUM-21)."""

import math
from dataclasses import dataclass, field

from dash import dcc, html
import plotly.graph_objects as go

GROUPS = (("bv", "BV", "#6243A3"), ("no_bv", "No BV", "#126C73"))
PANEL_SLOTS = (
    ("sample_qc", "Sample quality"),
    ("composition", "Community composition by swab"),
    ("named_genera", "Selected genera"),
    ("controls", "Mock and blank controls"),
)
DIFFERENTIAL_LIMIT = 20
SECTION_STYLE = {"background": "#fff", "border": "1px solid #dce3ed",
                 "borderRadius": "12px", "padding": "18px", "marginBottom": "14px"}


@dataclass
class Results16S:
    run: dict
    settings: dict = field(default_factory=dict)
    diversity: list = field(default_factory=list)
    tests: dict = field(default_factory=dict)
    axes: dict = field(default_factory=dict)
    excluded: list = field(default_factory=list)
    differential: list = field(default_factory=list)


def _rows(db, sql, *params):
    cursor = db.execute(sql, params)
    return [dict(zip((column[0] for column in cursor.description), row)) for row in cursor]


def read_results(db, run_id):
    """Read from an existing SQLite connection; never use an unscoped result query."""
    runs = _rows(db, """
        SELECT r.run_id, r.label, r.status, r.results_loaded, r.finished_at,
               v.version, p.title
          FROM runs AS r
          JOIN pipeline_versions AS v USING (version_id)
          JOIN pipelines AS p USING (pipeline_id)
         WHERE r.run_id = ? AND p.name = '16s-bv'
    """, run_id)
    if not runs:
        return None
    result = Results16S(runs[0])
    result.settings = {
        row["name"]: row["value"] for row in _rows(
            db, "SELECT name, value FROM run_settings WHERE run_id = ? ORDER BY name", run_id
        )
    }
    if result.run["status"] != "SUCCEEDED" or not result.run["results_loaded"]:
        return result
    result.diversity = _rows(db, """
        SELECT d.sample_id, s.grp, d.shannon, d.pc1, d.pc2
          FROM diversity AS d JOIN samples AS s USING (run_id, sample_id)
         WHERE d.run_id = ? ORDER BY d.sample_id
    """, run_id)
    result.tests = {row["test"]: row for row in _rows(
        db, "SELECT test, statistic, p_value, note FROM tests WHERE run_id = ?", run_id
    )}
    result.axes = {row["axis"]: row["proportion_explained"] for row in _rows(
        db, "SELECT axis, proportion_explained FROM pcoa_axes WHERE run_id = ?", run_id
    )}
    result.excluded = _rows(db, """
        SELECT sample_id, grp, assigned_reads FROM rarefaction_excluded_named
         WHERE run_id = ? ORDER BY assigned_reads, sample_id
    """, run_id)
    result.differential = _rows(db, """
        SELECT genus, prevalence, mean_share_bv, mean_share_no_bv,
               log2_fold_change, p_value, fdr
          FROM differential_genera WHERE run_id = ?
         ORDER BY fdr IS NULL, fdr, p_value IS NULL, p_value, genus
    """, run_id)
    return result


def _finite(value):
    return isinstance(value, (float, int)) and math.isfinite(value)


def _number(value):
    return f"{value:.4g}" if _finite(value) else "Not available"


def _percent(value):
    return f"{value:.1%}" if _finite(value) else "Not available"


def _label(group):
    return {"bv": "BV", "no_bv": "No BV", "bv_unknown": "BV status unknown"}.get(group, group)


def _section(title, content):
    return html.Section([html.H2(title), *content], style=SECTION_STYLE)


def _table(headers, rows):
    return html.Div(html.Table([
        html.Thead(html.Tr([html.Th(h, scope="col") for h in headers])),
        html.Tbody([html.Tr([html.Td(v) for v in row]) for row in rows]),
    ], style={"width": "100%", "textAlign": "left", "borderSpacing": "12px 8px"}),
        style={"overflowX": "auto"})


def _test_summary(label, test):
    if not test:
        return html.P(f"{label}: no test record was loaded.")
    if test["note"] and test["statistic"] is None and test["p_value"] is None:
        return html.P([html.Strong(f"{label} not run. "), test["note"]], role="status")
    return html.P(f"{label}: statistic {_number(test['statistic'])}, p = {_number(test['p_value'])}.")


def _figure(x, y):
    return go.Figure(layout={
        "template": "plotly_white", "height": 325, "margin": dict(l=30, r=24, b=48, t=28),
        "xaxis_title": x, "yaxis_title": y, "legend": {"orientation": "h"},
    })


def _shannon(result):
    fig = _figure("Swab group", "Shannon index")
    for group, label, color in GROUPS:
        rows = [r for r in result.diversity if r["grp"] == group and _finite(r["shannon"])]
        if rows:
            fig.add_box(name=label, y=[r["shannon"] for r in rows], text=[r["sample_id"] for r in rows],
                        boxpoints="all", jitter=0.25, marker_color=color)
    return _section("Shannon diversity", [
        html.P("How diverse is each retained swab? Each point represents one swab."),
        _test_summary("Mann–Whitney U", result.tests.get("shannon_mannwhitney")),
        dcc.Graph(figure=fig, config={"displayModeBar": False}) if fig.data
        else html.P("No Shannon values are available for this run."),
    ])


def _axis(name, axes):
    return f"{name} ({_percent(axes[name])} explained)" if _finite(axes.get(name)) else name


def _community(result):
    fig = _figure(_axis("PC1", result.axes), _axis("PC2", result.axes))
    for group, label, color in GROUPS:
        rows = [r for r in result.diversity if r["grp"] == group
                and _finite(r["pc1"]) and _finite(r["pc2"])]
        if rows:
            fig.add_scatter(name=label, mode="markers", x=[r["pc1"] for r in rows],
                            y=[r["pc2"] for r in rows], text=[r["sample_id"] for r in rows],
                            marker={"color": color, "size": 10},
                            hovertemplate="%{text}<br>PC1: %{x:.3f}<br>PC2: %{y:.3f}<extra></extra>")
    return _section("Community comparison", [
        html.P("Bray–Curtis PCoA shows how the retained swabs compare. PERMANOVA tests the full distance matrix."),
        _test_summary("PERMANOVA", result.tests.get("permanova")),
        dcc.Graph(figure=fig, config={"displayModeBar": False}) if fig.data
        else html.P("No two-axis PCoA coordinates are available for this run."),
    ])


def _fold(row):
    value = row["log2_fold_change"]
    if isinstance(value, (int, float)) and math.isinf(value):
        return "Absent in no BV" if value > 0 else "Absent in BV"
    return _number(value)


def _differential(result):
    rows = result.differential
    if not rows:
        return _section("Differential genera", [html.P("No differential-genus rows were loaded.")])
    shown = rows[:DIFFERENTIAL_LIMIT]
    finite_rows = [r for r in shown if _finite(r["log2_fold_change"])]
    fig = _figure("log₂ fold change (BV / no BV)", "Genus")
    if finite_rows:
        # Plot only finite values; zero-group cases are described in the table.
        fig.add_bar(y=[r["genus"] for r in reversed(finite_rows)],
                    x=[r["log2_fold_change"] for r in reversed(finite_rows)], orientation="h",
                    marker_color=["#6243A3" if r["log2_fold_change"] >= 0 else "#126C73"
                                  for r in reversed(finite_rows)])
        fig.update_yaxes(automargin=True)
        fig.update_layout(height=min(540, max(240, 60 + 21 * len(finite_rows))))
    significant = sum(_finite(r["fdr"]) and r["fdr"] < 0.05 for r in rows)
    return _section("Differential genera", [
        html.P(f"Unrarefied counts. {significant} of {len(rows)} tested genera have FDR < 0.05. "
               f"Showing {len(shown)} ordered by adjusted p-value."),
        *([dcc.Graph(figure=fig, config={"displayModeBar": False})] if fig.data else []),
        _table(("Genus", "Prevalence", "Mean BV", "Mean no BV", "log₂ fold change", "FDR"),
               [(r["genus"], _percent(r["prevalence"]), _percent(r["mean_share_bv"]),
                 _percent(r["mean_share_no_bv"]), _fold(r), _number(r["fdr"])) for r in shown]),
    ])


def _exclusions(result):
    if not result.excluded:
        return html.P("No swabs are listed as excluded by rarefaction for this run.")
    return _table(("Swab", "Group", "Assigned reads"),
                  [(r["sample_id"], _label(r["grp"]), f"{r['assigned_reads']:,}") for r in result.excluded])


def _run_details(result):
    settings = dict(result.settings)
    if "rarefaction_depth" not in settings and result.run["version"] == "1.0.0":
        depth = "10,000 assigned reads per swab (fixed in v1.0.0)"
    else:
        raw = settings.pop("rarefaction_depth", None)
        try:
            depth = f"{int(raw):,} assigned reads per swab"
        except (TypeError, ValueError):
            depth = "Not recorded"
    def row(label, value):
        return html.Div([html.Dt(html.Strong(label)), html.Dd(value)])
    return html.Dl([
        row("Pipeline version", result.run["version"]),
        row("Batch status", result.run["status"]),
        row("Rarefaction depth", depth),
        *[row(name.replace("_", " ").capitalize(), value) for name, value in settings.items()],
    ], style={"display": "flex", "gap": "1.5rem", "flexWrap": "wrap"})


def render_results_16s(db, run_id, *, panels=None):
    """Build a Dash component for the app's run route.

    Supply teammate panels by key (see PANEL_SLOTS; 'excluded' overrides the default table).
    The loader remains responsible for setting results_loaded after committing all rows.
    """
    panels = panels or {}
    result = read_results(db, run_id)
    if result is None:
        return html.Main([html.H1("16S results"), html.P("16S run not found.")])
    run = result.run
    header = [_run_details(result)]
    if run["status"] != "SUCCEEDED":
        header.append(html.P("Results are only available for successful runs."))
    elif not run["results_loaded"]:
        header.append(html.P("The job succeeded, but its results have not been loaded yet."))
    else:
        header.extend([
            _shannon(result), _community(result), _differential(result),
            _section("Swabs left out by rarefaction",
                     [panels["excluded"] if "excluded" in panels else _exclusions(result)]),
        ])
        for key, title in PANEL_SLOTS:
            panel = panels.get(key)
            header.append(_section(title, [panel if panel is not None
                                            else html.P("Panel not available in this build.")]))
    return html.Main(
        [html.H1(f"16S results · {run['label'] or 'Run ' + str(run_id)}"), *header],
        style={"maxWidth": "1100px", "margin": "0 auto", "padding": "24px", "color": "#18263b",
               "fontFamily": "system-ui, sans-serif"},
    )
