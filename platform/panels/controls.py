"""SCRUM-54: the results page's panel for section 5's "Did the controls work?".

The mocks (HM-782D even, HM-783D staggered) should hold the 17 expected genera of their 20
strains, in SILVA's names; the blanks show what the lab's reagents add. From controls.tsv (step 12).
Section 6 of the request: the staggered mock's smallest members are below 0.1 %, so not all of
them appear, and the blanks hold up to about a thousand reads.

    data(con, run_id)       pandas.DataFrame: sample_id, grp, genus, reads, expected_in_mock (1, 0 or None)
    mock_summary(frame)     one row per mock: expected genera found, strays and their reads
    blank_summary(frame)    one row per blank: its reads and its main genera
    figure(frame, mock)     plotly Figure: one mock's genera, expected or not
    panel(con, run_id)      Dash component for the results page
"""
import pandas as pd

MOCKS = {"mock_even": "Even mock (HM-782D)", "mock_staggered": "Staggered mock (HM-783D)"}
BLANK = "negative_control"


def data(con, run_id):
    return pd.read_sql_query(
        "SELECT c.sample_id, s.grp, c.genus, c.reads, c.expected_in_mock FROM controls c "
        "JOIN samples s ON s.run_id = c.run_id AND s.sample_id = c.sample_id "
        "WHERE c.run_id = ? ORDER BY c.sample_id, c.reads DESC, c.genus", con, params=(run_id,))


def mock_summary(frame):
    rows = []
    for sample, part in frame[frame["grp"].isin(MOCKS)].groupby("sample_id", sort=True):
        expected = part[part["expected_in_mock"] == 1]
        strays = part[(part["expected_in_mock"] == 0) & (part["reads"] > 0)]
        missing = sorted(expected[expected["reads"] == 0]["genus"])
        rows.append({"sample_id": sample, "mock": MOCKS[part["grp"].iloc[0]],
                     "expected_found": int((expected["reads"] > 0).sum()), "expected_total": len(expected),
                     "missing": ", ".join(missing) or "none",
                     "stray_genera": len(strays), "stray_reads": int(strays["reads"].sum())})
    return pd.DataFrame(rows, columns=["sample_id", "mock", "expected_found", "expected_total", "missing",
                                       "stray_genera", "stray_reads"])


def blank_summary(frame, top=3):
    rows = []
    for sample, part in frame[frame["grp"] == BLANK].groupby("sample_id", sort=True):
        named = part[(part["genus"] != "unassigned") & (part["reads"] > 0)].sort_values(["reads", "genus"],
                                                                                       ascending=[False, True])
        rows.append({"sample_id": sample, "reads": int(part["reads"].sum()), "assigned_reads": int(named["reads"].sum()),
                     "main_genera": ", ".join(f"{g} ({r})" for g, r in zip(named["genus"][:top], named["reads"][:top]))
                                    or "none"})
    return pd.DataFrame(rows, columns=["sample_id", "reads", "assigned_reads", "main_genera"])


def figure(frame, mock):
    import plotly.graph_objects as go
    part = frame[(frame["sample_id"] == mock) & (frame["genus"] != "unassigned")]
    fig = go.Figure()
    for flag, name in [(1, "Expected in the mock"), (0, "Not expected")]:
        sub = part[part["expected_in_mock"] == flag]
        if not sub.empty:
            fig.add_trace(go.Bar(x=list(sub["genus"]), y=list(sub["reads"]), name=name))
    fig.update_layout(title=mock, yaxis_title="Reads", xaxis_tickangle=-45, margin=dict(t=40))
    return fig


def panel(con, run_id):
    from dash import dash_table, dcc, html
    frame = data(con, run_id)
    mocks, blanks = mock_summary(frame), blank_summary(frame)
    parts = [html.H4("Did the controls work?"),
             html.P("Each mock should hold the 17 genera of its 20 strains, in SILVA's names. The staggered mock's "
                    "smallest members are below 0.1 %, so some may not appear. The blanks show what the reagents "
                    "add; up to about a thousand reads is expected (request, section 6).")]
    if frame.empty:
        parts.append(html.P("No control results for this run."))
        return html.Div(parts, className="panel")
    if not mocks.empty:
        table = mocks.assign(found=mocks["expected_found"].astype(str) + " of " + mocks["expected_total"].astype(str))
        parts.append(dash_table.DataTable(
            data=table.to_dict("records"),
            columns=[{"name": "Mock", "id": "mock"}, {"name": "Expected genera found", "id": "found"},
                     {"name": "Missing", "id": "missing"}, {"name": "Unexpected genera", "id": "stray_genera"},
                     {"name": "Their reads", "id": "stray_reads"}], style_table={"overflowX": "auto"}))
        parts += [dcc.Graph(figure=figure(frame, m)) for m in mocks["sample_id"]]
    if not blanks.empty:
        parts.append(html.H5("Blanks"))
        parts.append(dash_table.DataTable(
            data=blanks.to_dict("records"),
            columns=[{"name": "Blank", "id": "sample_id"}, {"name": "Reads", "id": "reads"},
                     {"name": "Assigned reads", "id": "assigned_reads"}, {"name": "Main genera (reads)", "id": "main_genera"}],
            style_table={"overflowX": "auto"}))
    return html.Div(parts, className="panel")
