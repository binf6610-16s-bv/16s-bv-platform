"""SCRUM-53: the results page's panel naming the swabs left out of the diversity tests, and the depth.

Step 8 rarefies each swab to the run's depth; a swab with fewer assigned reads is left out of
steps 9 (Shannon) and 10 (Bray-Curtis, PCoA, PERMANOVA). The change of 4 December asks that the
results page show the depth and name these swabs.

    depth(con, run_id)    the run's rarefaction depth as an int, or None if it wasn't recorded
    data(con, run_id)     pandas.DataFrame: sample_id, group, assigned_reads (fewest reads first)
    summary(depth, frame) one sentence for the page
    panel(con, run_id)    Dash component for the results page
"""
import pandas as pd

GROUP_LABELS = {"bv": "BV", "no_bv": "No BV", "bv_unknown": "BV unknown"}


def depth(con, run_id):
    row = con.execute("SELECT value FROM run_settings WHERE run_id = ? AND name = 'rarefaction_depth'",
                      (run_id,)).fetchone()
    return int(row[0]) if row and str(row[0]).strip().isdigit() else None


def data(con, run_id):
    frame = pd.read_sql_query("SELECT sample_id, grp, assigned_reads FROM rarefaction_excluded_named "
                              "WHERE run_id = ? ORDER BY assigned_reads, sample_id", con, params=(run_id,))
    frame["grp"] = frame["grp"].map(lambda g: GROUP_LABELS.get(g, g))
    return frame.rename(columns={"grp": "group"})[["sample_id", "group", "assigned_reads"]]


def summary(depth_reads, frame):
    if depth_reads is None:
        return "This run's rarefaction depth was not recorded."
    n = len(frame)
    at = f"At a depth of {depth_reads:,} assigned reads per swab"
    if n == 0:
        return f"{at}, every swab reached the depth: none was left out of the diversity tests."
    swabs = "swab was" if n == 1 else "swabs were"
    return (f"{at}, {n} {swabs} left out of the Shannon (step 9) and community (step 10) comparisons, "
            "because they had fewer assigned reads:")


def panel(con, run_id):
    from dash import dash_table, html
    frame, d = data(con, run_id), depth(con, run_id)
    parts = [html.H4("Swabs left out of the diversity tests"), html.P(summary(d, frame))]
    if not frame.empty:
        parts.append(dash_table.DataTable(
            data=frame.to_dict("records"),
            columns=[{"name": "Swab", "id": "sample_id"}, {"name": "Group", "id": "group"},
                     {"name": "Assigned reads", "id": "assigned_reads", "type": "numeric"}],
            sort_action="native", style_table={"overflowX": "auto"}))
    return html.Div(parts, className="panel")
