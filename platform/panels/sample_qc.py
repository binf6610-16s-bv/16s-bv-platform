"""The results page's QC panel: "Did each sample give enough good reads?" (section 5 of the request).

One table holds every sample of the run, from sample_qc.tsv (steps 1-7): the reads in, the pairs kept
after primer removal, the merged reads and the reads assigned to a genus, each also as a share of the
reads in. Swabs with fewer assigned reads than the run's rarefaction depth are marked, because step 8
leaves them out of the diversity tests (steps 9 and 10).

    depth(con, run_id)    the run's rarefaction depth as an int, or None if it wasn't recorded
    data(con, run_id)     pandas.DataFrame, one row per sample (swabs first, then mocks, then blanks)
    summary(frame, depth) one sentence for the page
    panel(con, run_id)    Dash component for the results page (the "sample_qc" slot)
"""
import pandas as pd

GROUP_LABELS = {"bv": "BV", "no_bv": "No BV", "bv_unknown": "BV unknown", "mock_even": "Mock (even)",
                "mock_staggered": "Mock (staggered)", "negative_control": "Blank"}
GROUP_ORDER = ["bv", "no_bv", "bv_unknown", "mock_even", "mock_staggered", "negative_control"]
SWABS = {"bv", "no_bv", "bv_unknown"}


def depth(con, run_id):
    row = con.execute("SELECT value FROM run_settings WHERE run_id = ? AND name = 'rarefaction_depth'",
                      (run_id,)).fetchone()
    return int(row[0]) if row and str(row[0]).strip().isdigit() else None


def _share(part, whole):
    return round(100 * part / whole, 1) if whole else None


def data(con, run_id):
    frame = pd.read_sql_query(
        "SELECT q.sample_id, s.grp, q.reads_in, q.pairs_kept, q.merged, q.assigned "
        "FROM sample_qc q JOIN samples s ON s.run_id = q.run_id AND s.sample_id = q.sample_id "
        "WHERE q.run_id = ?", con, params=(run_id,))
    d = depth(con, run_id)
    frame["order"] = frame["grp"].map({g: i for i, g in enumerate(GROUP_ORDER)}).fillna(len(GROUP_ORDER))
    frame = frame.sort_values(["order", "sample_id"]).drop(columns="order").reset_index(drop=True)
    for col, name in (("pairs_kept", "pct_kept"), ("merged", "pct_merged"), ("assigned", "pct_assigned")):
        frame[name] = [_share(p, w) for p, w in zip(frame[col], frame["reads_in"])]

    def reaches(row):
        if row["grp"] not in SWABS or d is None:
            return ""                                    # controls are checked on their own (step 12)
        return "yes" if (row["assigned"] or 0) >= d else "no: left out"
    frame["reaches_depth"] = frame.apply(reaches, axis=1)
    frame["group"] = frame["grp"].map(lambda g: GROUP_LABELS.get(g, g))
    return frame[["sample_id", "group", "reads_in", "pairs_kept", "pct_kept", "merged", "pct_merged",
                  "assigned", "pct_assigned", "reaches_depth"]]


def summary(frame, depth_reads):
    if frame.empty:
        return "This run has no QC results loaded."
    swabs = frame[frame["group"].isin([GROUP_LABELS[g] for g in SWABS])]
    parts = [f"{len(frame)} samples ({len(swabs)} swabs)."]
    if not swabs.empty:
        parts.append(f"In the swabs, a median {swabs['pct_kept'].median():.0f} % of read pairs kept their primers "
                     f"and passed trimming, {swabs['pct_merged'].median():.0f} % became merged reads and "
                     f"{swabs['pct_assigned'].median():.0f} % were assigned to a genus.")
    if depth_reads is not None and not swabs.empty:
        below = int((swabs["reaches_depth"] == "no: left out").sum())
        parts.append(f"{below} swab{'s' if below != 1 else ''} had fewer than {depth_reads:,} assigned reads "
                     "and {} left out of the diversity tests.".format("is" if below == 1 else "are")
                     if below else f"Every swab reached the rarefaction depth of {depth_reads:,} assigned reads.")
    return " ".join(parts)


def panel(con, run_id):
    from dash import dash_table, html
    frame, d = data(con, run_id), depth(con, run_id)
    parts = [html.H4("Did each sample give enough good reads?"), html.P(summary(frame, d))]
    if not frame.empty:
        pct = {"type": "numeric", "format": {"specifier": ".1f"}}
        parts.append(dash_table.DataTable(
            data=frame.to_dict("records"),
            columns=[{"name": "Sample", "id": "sample_id"}, {"name": "Group", "id": "group"},
                     {"name": "Reads in", "id": "reads_in", "type": "numeric"},
                     {"name": "Pairs kept", "id": "pairs_kept", "type": "numeric"},
                     {"name": "% kept", "id": "pct_kept", **pct},
                     {"name": "Merged", "id": "merged", "type": "numeric"},
                     {"name": "% merged", "id": "pct_merged", **pct},
                     {"name": "Assigned", "id": "assigned", "type": "numeric"},
                     {"name": "% assigned", "id": "pct_assigned", **pct},
                     {"name": f"Reaches depth{f' ({d:,})' if d else ''}", "id": "reaches_depth"}],
            sort_action="native", style_table={"overflowX": "auto"},
            style_data_conditional=[{"if": {"filter_query": '{reaches_depth} contains "no"'},
                                     "backgroundColor": "#fdecea"}]))
    return html.Div(parts, className="panel")
