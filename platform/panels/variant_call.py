"""The results page for a variant-call run: what the germline variant-calling pipeline found.

A variant-call run's filtered cohort VCF and its manifest stay in S3; the loader records their
links in run_files, with the kinds "vcf" and "manifest". This page reads both files when it
opens and shows the views of Assignment 10: the samples, the variants by filter, quality,
position and type, the Ti/Tv ratio, and the sites.

    links(con, run_id)            {"vcf": uri, "manifest": uri} from run_files
    read(uri)                     the file's bytes, from s3://bucket/key or from a local path
    parse_vcf(data)               (samples, sites): the sample names, and one row per site
    read_manifest(data)           the manifest as a dict ({} when it can't be read)
    sample_summary(...)           one row per sample: its variant calls at PASS sites
    titv(sites)                   transitions / transversions among PASS SNPs (None if none)
    panel(con, run_id, read=read) Dash component for the results page
"""
import gzip
import json

import pandas as pd

TRANSITIONS = {frozenset("AG"), frozenset("CT")}
SITE_COLUMNS = ["chrom", "pos", "ref", "alt", "qual", "filter", "type"]


def links(con, run_id):
    rows = con.execute("SELECT kind, s3_uri FROM run_files WHERE run_id = ? AND kind IN ('vcf', 'manifest')",
                       (run_id,)).fetchall()
    return {kind: uri for kind, uri in rows}


def read(uri):
    if uri.startswith("s3://"):
        import boto3
        bucket, _, key = uri[len("s3://"):].partition("/")
        return boto3.client("s3").get_object(Bucket=bucket, Key=key)["Body"].read()
    with open(uri, "rb") as f:
        return f.read()


def variant_type(ref, alts):
    alts = [a for a in alts if a not in ("*", ".")]
    if alts and len(ref) == 1 and all(len(a) == 1 for a in alts):
        return "SNP"
    if alts and any(len(a) != len(ref) for a in alts):
        return "indel"
    return "other"


def parse_vcf(data):
    text = gzip.decompress(data).decode() if data[:2] == b"\x1f\x8b" else data.decode()
    samples, rows, calls = [], [], []
    for line in text.splitlines():
        if line.startswith("##") or not line.strip():
            continue
        fields = line.split("\t")
        if line.startswith("#CHROM"):
            samples = fields[9:]
            continue
        chrom, pos, _id, ref, alt, qual, flt = fields[:7]
        alts = alt.split(",")
        rows.append((chrom, int(pos), ref, alt, float(qual) if qual not in (".", "") else None,
                     flt if flt not in ("", ".") else "PASS", variant_type(ref, alts)))
        keys = fields[8].split(":") if len(fields) > 8 else []
        gts = [dict(zip(keys, f.split(":"))).get("GT", ".") for f in fields[9:]]
        calls.append(gts)
    sites = pd.DataFrame(rows, columns=SITE_COLUMNS)
    sites.attrs["genotypes"] = calls
    return samples, sites


def read_manifest(data):
    try:
        return json.loads(data)
    except (ValueError, TypeError):
        return {}


def sample_summary(samples, sites):
    rows = []
    passed = sites.index[sites["filter"] == "PASS"]
    calls = sites.attrs.get("genotypes", [])
    for j, sample in enumerate(samples):
        het = hom = 0
        for i in passed:
            alleles = calls[i][j].replace("|", "/").split("/")
            if "." in alleles or all(a == "0" for a in alleles):
                continue
            if len(set(alleles)) == 1:
                hom += 1
            else:
                het += 1
        rows.append({"sample": sample, "variant_calls": het + hom, "heterozygous": het, "homozygous_alt": hom})
    return pd.DataFrame(rows, columns=["sample", "variant_calls", "heterozygous", "homozygous_alt"])


def titv(sites):
    snps = sites[(sites["filter"] == "PASS") & (sites["type"] == "SNP") & (~sites["alt"].str.contains(","))]
    ti = sum(frozenset(r + a) in TRANSITIONS for r, a in zip(snps["ref"], snps["alt"]))
    tv = len(snps) - ti
    return round(ti / tv, 2) if tv else None


def figures(sites):
    import plotly.graph_objects as go
    by_filter = sites["filter"].value_counts()
    by_type = sites.groupby(["type", "filter"]).size().unstack(fill_value=0)
    out = [go.Figure(go.Bar(x=list(by_filter.index), y=list(by_filter.values))).update_layout(
               title="Sites by filter", yaxis_title="Sites"),
           go.Figure([go.Histogram(x=list(sites.loc[sites["filter"] == f, "qual"].dropna()), name=f, opacity=0.7)
                      for f in by_filter.index]).update_layout(title="Quality (QUAL) by filter", barmode="overlay",
                                                              xaxis_title="QUAL", yaxis_title="Sites"),
           go.Figure([go.Scatter(x=list(sites.loc[sites["filter"] == f, "pos"]), y=list(sites.loc[sites["filter"] == f, "qual"]),
                                 mode="markers", name=f) for f in by_filter.index]).update_layout(
               title="Position and quality", xaxis_title="Position", yaxis_title="QUAL"),
           go.Figure([go.Bar(x=list(by_type.index), y=list(by_type[f]), name=f) for f in by_type.columns]).update_layout(
               title="Sites by type", barmode="stack", yaxis_title="Sites")]
    return out


def panel(con, run_id, read=read):
    from dash import dash_table, dcc, html
    found = links(con, run_id)
    parts = [html.H4("What did the variant-call run find?")]
    if "vcf" not in found:
        parts.append(html.P("This run's filtered VCF isn't recorded yet, so there is nothing to show."))
        return html.Div(parts, className="panel")
    samples, sites = parse_vcf(read(found["vcf"]))
    manifest = read_manifest(read(found["manifest"])) if "manifest" in found else {}
    made_by = manifest.get("pipeline", {})
    version = con.execute("SELECT v.version FROM runs r JOIN pipeline_versions v ON v.version_id = r.version_id "
                          "WHERE r.run_id = ?", (run_id,)).fetchone()
    passed, ratio = int((sites["filter"] == "PASS").sum()), titv(sites)
    parts.append(html.P(f"Version {version[0] if version else '?'}"
                        + (f", commit {str(made_by['git_sha'])[:7]}" if made_by.get("git_sha") else "")
                        + f": {len(samples)} samples, {len(sites)} sites, {passed} passing the filters"
                        + (f"; Ti/Tv of the passing SNPs {ratio}." if ratio is not None else ".")))
    parts.append(dash_table.DataTable(data=sample_summary(samples, sites).to_dict("records"),
                                      columns=[{"name": n, "id": i} for n, i in [
                                          ("Sample", "sample"), ("Variant calls (PASS)", "variant_calls"),
                                          ("Heterozygous", "heterozygous"), ("Homozygous alt", "homozygous_alt")]],
                                      style_table={"overflowX": "auto"}))
    parts += [dcc.Graph(figure=f) for f in figures(sites)]
    parts.append(dash_table.DataTable(data=sites[SITE_COLUMNS].to_dict("records"),
                                      columns=[{"name": c.upper(), "id": c} for c in SITE_COLUMNS],
                                      page_size=15, sort_action="native", filter_action="native",
                                      style_table={"overflowX": "auto"}))
    return html.Div(parts, className="panel")
