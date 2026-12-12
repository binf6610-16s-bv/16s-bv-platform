"""SCRUM-61: the results page's panel for "How does a genus that we name compare between the groups?"

For Lactobacillus, Gardnerella and Fannyhessea, the panel shows each BV and no-BV swab's share of reads
(from genus_counts) and step 11's test result for the genus (from differential_genera).

    data(con, run_id)    pandas.DataFrame: sample_id, grp, genus, share (0 when the swab has none)
    stats(con, run_id)   dict genus -> step 11's row, or None if step 11 did not test it
    panel(con, run_id)   Dash component for the results page (the "named_genera" slot)
"""
import math

import pandas as pd

GENERA = ["Lactobacillus", "Gardnerella", "Fannyhessea"]
QUESTION = "How do Lactobacillus, Gardnerella and Fannyhessea compare between the groups?"
MISSING = "Not available"


def _pct(value):
    return MISSING if value is None else f"{100 * value:.1f} %"


def _fold(value):
    if value is None:
        return MISSING
    if math.isinf(value):                      # the genus is in only one group
        return "only in BV" if value > 0 else "only in no BV"
    return f"{value:.2f}"


def data(con, run_id):
    # every BV and no-BV swab of the run
    swabs = pd.read_sql_query("SELECT sample_id, grp FROM samples WHERE run_id = ? AND grp IN ('bv', 'no_bv')",
                              con, params=(run_id,))
    # the shares of the three genera (a swab without a genus has no row here)
    counts = pd.read_sql_query("SELECT sample_id, genus, share FROM genus_counts "
                               "WHERE run_id = ? AND genus IN (?, ?, ?)", con, params=(run_id, *GENERA))
    # one row for every swab and genus, with 0 where the swab has none of that genus
    every = swabs.merge(pd.DataFrame({"genus": GENERA}), how="cross")
    frame = every.merge(counts, on=["sample_id", "genus"], how="left")
    frame["share"] = frame["share"].fillna(0.0)
    return frame


def stats(con, run_id):
    cursor = con.execute("SELECT genus, mean_share_bv, mean_share_no_bv, log2_fold_change, fdr "
                         "FROM differential_genera WHERE run_id = ?", (run_id,))
    tested = {row[0]: row for row in cursor}
    return {genus: tested.get(genus) for genus in GENERA}


def panel(con, run_id):
    from dash import dash_table, dcc, html
    import plotly.express as px

    frame = data(con, run_id)
    if frame.empty:
        return html.Div([html.H4(QUESTION), html.P("No BV or no-BV swabs in this run.")])

    frame["share (%)"] = 100 * frame["share"]
    frame["group"] = frame["grp"].map({"bv": "BV", "no_bv": "No BV"})
    figure = px.box(frame, x="genus", y="share (%)", color="group", points="all",
                    color_discrete_map={"BV": "#6243A3", "No BV": "#126C73"})

    rows = []
    for genus, row in stats(con, run_id).items():
        if row is None:
            rows.append({"genus": genus, "bv": "Not tested", "no_bv": "Not tested", "fold": "", "fdr": "",
                         "differs": ""})
        else:
            _, bv, no_bv, fold, fdr = row
            rows.append({"genus": genus, "bv": _pct(bv), "no_bv": _pct(no_bv), "fold": _fold(fold),
                         "fdr": MISSING if fdr is None else f"{fdr:.2g}",
                         "differs": MISSING if fdr is None else ("yes" if fdr < 0.05 else "no")})

    return html.Div([
        html.H4(QUESTION),
        html.P("Each dot is one swab's share of its reads. A genus differs between the groups at FDR < 0.05 "
               "(step 11). Fannyhessea is the genus under which SILVA files Atopobium vaginae."),
        dcc.Graph(figure=figure),
        dash_table.DataTable(data=rows, columns=[
            {"name": "Genus", "id": "genus"}, {"name": "Mean share, BV", "id": "bv"},
            {"name": "Mean share, no BV", "id": "no_bv"}, {"name": "log2 fold change", "id": "fold"},
            {"name": "FDR", "id": "fdr"}, {"name": "Differs", "id": "differs"}]),
    ])
