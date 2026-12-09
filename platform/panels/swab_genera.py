"""SCRUM-52: the results page's panel for section 5's "What does each swab hold?".

Each swab's main genera, as shares of all of the swab's reads, with the swabs grouped by BV
status. The run's top genera are shown by name; the rest are summed as "Other genera".
genus_counts.share counts the unassigned reads in each swab's total, so what no genus took is
shown as "Unassigned", and each swab's bar adds up to 100 %.

    data(con, run_id, top=10)  pandas.DataFrame: sample_id, grp, genus, share (one row per bar segment)
    no_reads(con, run_id)      the swabs without any assigned read (they have no bar)
    figure(frame)              plotly Figure: stacked bars, one per swab
    panel(con, run_id)         Dash component for the results page
"""
import pandas as pd

SWAB_GROUPS = ("bv", "no_bv", "bv_unknown")
GROUP_LABELS = {"bv": "BV", "no_bv": "No BV", "bv_unknown": "BV unknown"}
OTHER, UNASSIGNED = "Other genera", "Unassigned"
COLUMNS = ["sample_id", "grp", "genus", "share"]


def _swabs(con, run_id):
    return pd.read_sql_query("SELECT sample_id, grp FROM samples WHERE run_id = ? AND grp IN (?, ?, ?) "
                             "ORDER BY sample_id", con, params=(run_id, *SWAB_GROUPS))


def data(con, run_id, top=10):
    counts = pd.read_sql_query(
        "SELECT g.sample_id, s.grp, g.genus, g.share FROM genus_counts g "
        "JOIN samples s ON s.run_id = g.run_id AND s.sample_id = g.sample_id "
        "WHERE g.run_id = ? AND s.grp IN (?, ?, ?)", con, params=(run_id, *SWAB_GROUPS))
    if counts.empty:
        return pd.DataFrame(columns=COLUMNS)
    ranked = counts.groupby("genus")["share"].sum().reset_index().sort_values(["share", "genus"], ascending=[False, True])
    named = list(ranked["genus"][:top])
    counts["genus"] = counts["genus"].where(counts["genus"].isin(named), OTHER)
    bars = counts.groupby(["sample_id", "grp", "genus"], as_index=False)["share"].sum()
    left = (1 - bars.groupby(["sample_id", "grp"])["share"].sum()).clip(lower=0).reset_index()
    left["genus"] = UNASSIGNED
    bars = pd.concat([bars, left[left["share"] > 1e-9]], ignore_index=True)
    order = {g: i for i, g in enumerate(named + [OTHER, UNASSIGNED])}
    group_order = {g: i for i, g in enumerate(SWAB_GROUPS)}
    bars["_g"], bars["_k"] = bars["grp"].map(group_order), bars["genus"].map(order)
    return bars.sort_values(["_g", "sample_id", "_k"])[COLUMNS].reset_index(drop=True)


def no_reads(con, run_id):
    with_reads = set(pd.read_sql_query("SELECT DISTINCT sample_id FROM genus_counts WHERE run_id = ?",
                                       con, params=(run_id,))["sample_id"])
    return [s for s in _swabs(con, run_id)["sample_id"] if s not in with_reads]


def figure(frame):
    import plotly.graph_objects as go
    fig = go.Figure()
    for genus in dict.fromkeys(frame["genus"]):
        part = frame[frame["genus"] == genus]
        fig.add_trace(go.Bar(x=[[GROUP_LABELS[g] for g in part["grp"]], list(part["sample_id"])], y=list(part["share"]),
                             name=genus, hovertemplate="%{x}<br>" + genus + ": %{y:.1%}<extra></extra>"))
    fig.update_layout(barmode="stack", yaxis_title="Share of the swab's reads", yaxis_tickformat=".0%",
                      legend_title_text="Genus", margin=dict(t=30))
    return fig


def panel(con, run_id):
    from dash import dcc, html
    frame = data(con, run_id)
    parts = [html.H4("What does each swab hold?"),
             html.P("Each swab's main genera, as shares of all its reads, with the swabs grouped by BV status. "
                    "The run's ten most common genera are named; the rest are summed as \"Other genera\", "
                    "and reads that matched no genus are \"Unassigned\".")]
    if frame.empty:
        parts.append(html.P("No swab of this run has an assigned read."))
    else:
        parts.append(dcc.Graph(figure=figure(frame)))
    missing = no_reads(con, run_id)
    if missing and not frame.empty:
        parts.append(html.P("Swabs without any assigned read (no bar): " + ", ".join(missing) + "."))
    return html.Div(parts, className="panel")
