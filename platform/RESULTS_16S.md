# 16S results page (SCRUM-67)

This module reads Divya's SQLite schema from SCRUM-15. It doesn't load files from S3, submit jobs, poll Batch, or register routes.

Once the app's results route has a validated run ID, pass its SQLite connection to the renderer:

```python
from results_16s import render_results_16s

return render_results_16s(db, run_id)
```

The app owns the connection and should enable foreign keys when opening it. The loader should set `runs.results_loaded` in the same committed transaction as the result tables. Until then, the page shows an explicit waiting message for a successful job. A skipped inferential test has a `tests.note` and null `statistic` / `p_value`; a missing row is shown as missing, not skipped.

The page shows the pipeline version and settings, Shannon distributions, Bray–Curtis PCoA, PERMANOVA, the top differential-genus rows by FDR, and rarefaction exclusions. Each teammate can pass a Dash component through the `panels` argument under a named slot: `sample_qc`, `composition`, `named_genera`, or `controls`. Pass `excluded` to replace the built-in exclusion table. These components can be built separately; they should scope their queries to the same run ID.

When the separate panel PRs land, the route can connect them using their
shared `panel(db, run_id)` interface, after confirming the results are loaded:

| Slot | Panel module | Pull request |
| --- | --- | --- |
| `composition` | `panels.swab_genera` | [#26](https://github.com/binf6610-16s-bv/16s-bv-platform/pull/26) |
| `excluded` | `panels.left_out` | [#27](https://github.com/binf6610-16s-bv/16s-bv-platform/pull/27) |
| `controls` | `panels.controls` | [#28](https://github.com/binf6610-16s-bv/16s-bv-platform/pull/28) |

For the exclusions panel, verify that v1.0.0 shows its fixed depth of 10,000
even though it has no configurable setting row. The selected depth for
v1.1.0 should come from the run; if missing, leave it unknown.

Run the page and schema tests from the repository root (requires Dash and Plotly):

```bash
python -m unittest discover -s platform/tests -v
```

The page tests build PR #23's schema in memory, add synthetic runs, and exercise the Dash layout endpoint. They don't validate the live app route, loader, or AWS run.
