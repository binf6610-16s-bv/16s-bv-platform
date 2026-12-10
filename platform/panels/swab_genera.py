"""SCRUM-52: the results page's panel for section 5's "What does each swab hold?".

Each swab's main genera, as shares of all of the swab's reads, with the swabs grouped by BV
status. Up to 20 genera are named, each with its own colour: first each swab's largest genus, so a
swab dominated by a genus that is rare elsewhere still shows it, then the run's most common genera.
The rest are summed as "Other genera". Only if more than 20 swabs have different largest genera
does a swab's largest genus go into "Other"; the panel then says which swabs.
genus_counts.share counts the unassigned reads in each swab's total, so what no genus took is
shown as "Unassigned", and each swab's bar adds up to 100 %.

    data(con, run_id, top=10)  pandas.DataFrame: sample_id, grp, genus, share (one row per bar segment);
                               frame.attrs["order"] holds the genera from the bottom of the bars up;
                               frame.attrs["largest_not_named"] the swabs whose largest genus is in "Other"
    colors(order)              one colour per genus: distinct colours for named genera, greys for the rest
    no_reads(con, run_id)      the swabs without any assigned read (they have no bar)
    figure(frame)              plotly Figure: stacked bars, one per swab
    panel(con, run_id)         Dash component for the results page
"""
import pandas as pd

SWAB_GROUPS = ("bv", "no_bv", "bv_unknown")
GROUP_LABELS = {"bv": "BV", "no_bv": "No BV", "bv_unknown": "BV unknown"}
OTHER, UNASSIGNED = "Other genera", "Unassigned"
COLUMNS = ["sample_id", "grp", "genus", "share"]
# 20 distinct colours (no greys), so no two named genera share one; greys are kept for the rest.
PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#17becf", "#e377c2", "#8c564b", "#bcbd22",
           "#393b79", "#ad494a", "#637939", "#7b4173", "#e6550d", "#3182bd", "#31a354", "#843c39", "#de9ed6",
           "#6baed6", "#fdae6b"]
REST_COLORS = {OTHER: "#9e9e9e", UNASSIGNED: "#d9d9d9"}
MAX_NAMED = len(PALETTE)


def _swabs(con, run_id):
    return pd.read_sql_query("SELECT sample_id, grp FROM samples WHERE run_id = ? AND grp IN (?, ?, ?) "
                             "ORDER BY sample_id", con, params=(run_id, *SWAB_GROUPS))


def data(con, run_id, top=10):
    counts = pd.read_sql_query(
        "SELECT g.sample_id, s.grp, g.genus, g.share FROM genus_counts g "
        "JOIN samples s ON s.run_id = g.run_id AND s.sample_id = g.sample_id "
        "WHERE g.run_id = ? AND s.grp IN (?, ?, ?)", con, params=(run_id, *SWAB_GROUPS))
    if counts.empty:
        empty = pd.DataFrame(columns=COLUMNS)
        empty.attrs.update(order=[], largest_not_named=[])
        return empty
    ranked = counts.groupby("genus")["share"].sum().reset_index().sort_values(["share", "genus"], ascending=[False, True])
    by_rank = list(ranked["genus"])
    largest = counts.sort_values(["share", "genus"], ascending=[False, True]).groupby("sample_id")["genus"].first()
    # The run's `top` most common genera and each swab's largest genus are named. When that is more
    # than the cap, the swabs' largest genera go first (the run's most common of them, if even they
    # are more than the cap), and the most common genera fill the places left.
    chosen = [g for g in by_rank if g in set(largest)][:MAX_NAMED]
    for g in by_rank[:top]:
        if g not in chosen and len(chosen) < MAX_NAMED:
            chosen.append(g)
    named = [g for g in by_rank if g in set(chosen)]
    not_named = sorted(s for s, g in largest.items() if g not in set(named))
    counts["genus"] = counts["genus"].where(counts["genus"].isin(named), OTHER)
    bars = counts.groupby(["sample_id", "grp", "genus"], as_index=False)["share"].sum()
    left = (1 - bars.groupby(["sample_id", "grp"])["share"].sum()).clip(lower=0).reset_index()
    left["genus"] = UNASSIGNED
    bars = pd.concat([bars, left[left["share"] > 1e-9]], ignore_index=True)
    order = {g: i for i, g in enumerate(named + [OTHER, UNASSIGNED])}
    group_order = {g: i for i, g in enumerate(SWAB_GROUPS)}
    bars["_g"], bars["_k"] = bars["grp"].map(group_order), bars["genus"].map(order)
    frame = bars.sort_values(["_g", "sample_id", "_k"])[COLUMNS].reset_index(drop=True)
    frame.attrs["order"] = [g for g in named + [OTHER, UNASSIGNED] if g in set(frame["genus"])]
    frame.attrs["largest_not_named"] = not_named
    return frame


def colors(order):
    named = [g for g in order if g not in REST_COLORS]
    return {**{g: PALETTE[i % len(PALETTE)] for i, g in enumerate(named)},
            **{g: c for g, c in REST_COLORS.items() if g in order}}


def no_reads(con, run_id):
    with_reads = set(pd.read_sql_query("SELECT DISTINCT sample_id FROM genus_counts WHERE run_id = ?",
                                       con, params=(run_id,))["sample_id"])
    return [s for s in _swabs(con, run_id)["sample_id"] if s not in with_reads]


def figure(frame):
    import plotly.graph_objects as go
    order = frame.attrs.get("order") or list(dict.fromkeys(frame["genus"]))
    palette = colors(order)
    fig = go.Figure()
    for genus in order:
        part = frame[frame["genus"] == genus]
        fig.add_trace(go.Bar(x=[[GROUP_LABELS[g] for g in part["grp"]], list(part["sample_id"])], y=list(part["share"]),
                             name=genus, marker_color=palette[genus],
                             hovertemplate="%{x}<br>" + genus + ": %{y:.1%}<extra></extra>"))
    fig.update_layout(barmode="stack", yaxis_title="Share of the swab's reads", yaxis_tickformat=".0%",
                      legend_title_text="Genus", legend_traceorder="reversed", margin=dict(t=30))
    return fig


def panel(con, run_id):
    from dash import dcc, html
    frame = data(con, run_id)
    parts = [html.H4("What does each swab hold?"),
             html.P("Each swab's main genera, as shares of all its reads, with the swabs grouped by BV status. "
                    f"Up to {MAX_NAMED} genera are named, each with its own colour: first each swab's largest genus, "
                    "then the run's most common genera. The rest are summed as \"Other genera\", and reads that "
                    "matched no genus are \"Unassigned\".")]
    if frame.empty:
        parts.append(html.P("No swab of this run has an assigned read."))
    else:
        parts.append(dcc.Graph(figure=figure(frame)))
    unnamed = frame.attrs.get("largest_not_named", [])
    if unnamed:
        parts.append(html.P(f"More than {MAX_NAMED} swabs have different largest genera, so for these swabs the "
                            "largest genus is in \"Other genera\": " + ", ".join(unnamed) + "."))
    missing = no_reads(con, run_id)
    if missing and not frame.empty:
        parts.append(html.P("Swabs without any assigned read (no bar): " + ", ".join(missing) + "."))
    return html.Div(parts, className="panel")
