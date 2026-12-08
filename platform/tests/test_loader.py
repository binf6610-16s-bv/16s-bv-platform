#!/usr/bin/env python3
"""The results loader on a small fake results folder.  python3 platform/tests/test_loader.py

No AWS needed: output_uri points at a local folder laid out as scripts/run_batch.sh writes it.
"""
import math
import os
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLATFORM = os.path.join(HERE, "..")
sys.path.insert(0, PLATFORM)
import loader  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def tsv(*rows):
    return "\n".join("\t".join(r) for r in rows) + "\n"


def fake_16s_results(out, depth="10000", skipped=False, stray_sample=False):
    write(os.path.join(out, "_SUCCESS"),
          "status=SUCCEEDED\npipeline_version=1.1.0\npipeline_commit=abc1234\njob_id=job-1\n"
          f"completed_at=2026-12-07T18:00:00Z\nthreads=4\nrarefaction_depth={depth}\nseed=6610\nmin_prevalence=0.1\n")
    a = os.path.join(out, "analysis")
    write(os.path.join(a, "sample_qc.tsv"), tsv(
        ["sample_id", "group", "sample_type", "reads_in", "pairs_kept", "merged", "assigned"],
        ["s1", "bv", "Cervical swab", "30000", "25000", "17000", "16000"],
        ["s2", "no_bv", "Cervical swab", "30000", "20000", "13000", "12500"],
        ["neg_1", "negative_control", "Nuclease free water", "500", "0", "0", "0"]))
    write(os.path.join(a, "genus_counts.tsv"), tsv(
        ["sample_id", "genus", "lineage", "reads", "share"],
        ["s1", "Gardnerella", "Bacteria;Gardnerella", "9000", "0.529"],
        ["s2" if not stray_sample else "s_other_run", "Lactobacillus", "Bacteria;Lactobacillus", "11000", "0.846"]))
    write(os.path.join(a, "genus_counts_rarefied.tsv"), tsv(
        ["sample_id", "genus", "reads"], ["s1", "Gardnerella", "5600"], ["s2", "Lactobacillus", "8700"]))
    write(os.path.join(a, "rarefaction_excluded.tsv"), tsv(
        ["sample_id", "group", "assigned_reads"], ["neg_1", "negative_control", "0"]))
    write(os.path.join(a, "diversity.tsv"), tsv(
        ["sample_id", "group", "shannon", "pc1", "pc2"], ["s1", "bv", "2.1", "0.3", "-0.1"], ["s2", "no_bv", "0.8", "-0.3", "0.1"]))
    write(os.path.join(a, "pcoa_ordination.tsv"), tsv(
        ["axis", "eigenvalue", "proportion_explained"], ["PC1", "0.9", "0.6"], ["PC2", "0.3", "0.2"]))
    if skipped:
        write(os.path.join(a, "tests.tsv"), tsv(
            ["test", "statistic", "p_value", "status", "reason"],
            ["shannon_mannwhitney", "", "", "skipped", "bv keeps 1 swab at depth 30000"],
            ["permanova", "", "", "skipped", "bv keeps 1 swab at depth 30000"]))
    else:
        write(os.path.join(a, "tests.tsv"), tsv(
            ["test", "statistic", "p_value"], ["shannon_mannwhitney", "4.0", "0.03"], ["permanova", "2.5", "0.01"]))
    write(os.path.join(a, "differential_genera.tsv"), tsv(
        ["genus", "prevalence", "mean_share_bv", "mean_share_no_bv", "log2_fold_change", "p_value", "fdr"],
        ["Lactobacillus", "0.5", "0.0", "0.846", "-inf", "0.04", "0.08"],
        ["Gardnerella", "0.5", "0.529", "0.0", "inf", "0.04", "0.08"]))
    write(os.path.join(a, "controls.tsv"), tsv(
        ["sample_id", "genus", "reads", "expected_in_mock"], ["neg_1", "Pseudomonas", "3", ""]))
    write(os.path.join(out, "multiqc", "multiqc_report.html"), "<html></html>")
    write(os.path.join(out, "logs", "pipeline.log"), "ok\n")


d = tempfile.mkdtemp()
con = sqlite3.connect(os.path.join(d, "platform.db"))
con.execute("PRAGMA foreign_keys = ON")
con.executescript(open(os.path.join(PLATFORM, "schema.sql")).read())
con.execute("PRAGMA foreign_keys = ON")
con.execute("INSERT INTO pipelines VALUES (1, '16s-bv', '16S BV', NULL, '16s-bv-pipeline')")
con.execute("INSERT INTO pipelines VALUES (2, 'variant-call', 'Variant call', NULL, 'variant-call')")
con.execute("INSERT INTO pipeline_versions (version_id, pipeline_id, version, git_tag, image_tag, job_definition) "
            "VALUES (1, 1, '1.1.0', 'v1.1.0', '1.1.0', '16s-bv:2')")
con.execute("INSERT INTO pipeline_versions (version_id, pipeline_id, version, git_tag, image_tag, job_definition) "
            "VALUES (2, 2, '1.0.0', 'variant-call-v1.0.0', '1.0.0', 'variant-call:1')")
write(os.path.join(d, "input", "samplesheet.csv"),
      "sample_id,biosample,run,fastq_1,fastq_2,group,sample_type\n"
      "s1,B,R,a,b,bv,Cervical swab\ns2,B,R,a,b,no_bv,Cervical swab\nneg_1,B,R,a,b,negative_control,Nuclease free water\n")
ss = os.path.join(d, "input", "samplesheet.csv")


def add_run(run_id, version_id, out, status="SUCCEEDED"):
    con.execute("INSERT INTO runs (run_id, version_id, input_uri, samplesheet_uri, output_uri, batch_job_id, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)", (run_id, version_id, d + "/input/", ss, out + "/", f"job-{run_id}", status))
    con.commit()


def count(table, run_id):
    return con.execute(f"SELECT COUNT(*) FROM {table} WHERE run_id = ?", (run_id,)).fetchone()[0]


# 1. a normal 16S run loads every table, its settings and its links
out1 = os.path.join(d, "results", "run1"); fake_16s_results(out1); add_run(1, 1, out1)
msg = loader.load_run(con, 1)
assert count("samples", 1) == 3 and count("sample_qc", 1) == 3 and count("genus_counts", 1) == 2
assert count("genus_counts_rarefied", 1) == 2 and count("rarefaction_excluded", 1) == 1 and count("diversity", 1) == 2
assert count("pcoa_axes", 1) == 2 and count("tests", 1) == 2 and count("differential_genera", 1) == 2 and count("controls", 1) == 1
assert dict(con.execute("SELECT name, value FROM run_settings WHERE run_id = 1")) == \
       {"rarefaction_depth": "10000", "seed": "6610", "min_prevalence": "0.1"}
assert con.execute("SELECT results_loaded, finished_at FROM runs WHERE run_id = 1").fetchone() == (1, "2026-12-07T18:00:00Z")
assert con.execute("SELECT git_commit FROM pipeline_versions WHERE version_id = 1").fetchone()[0] == "abc1234"
assert {k for (k,) in con.execute("SELECT kind FROM run_files WHERE run_id = 1")} == {"multiqc", "log"}
lfc = dict(con.execute("SELECT genus, log2_fold_change FROM differential_genera WHERE run_id = 1"))
assert math.isinf(lfc["Lactobacillus"]) and lfc["Lactobacillus"] < 0 and math.isinf(lfc["Gardnerella"])
assert con.execute("SELECT expected_in_mock FROM controls WHERE run_id = 1").fetchone()[0] is None
assert con.execute("SELECT grp FROM samples WHERE run_id = 1 AND sample_id = 'neg_1'").fetchone()[0] == "negative_control"
assert loader.load_run(con, 1).endswith("already loaded")             # loading twice changes nothing
assert count("genus_counts", 1) == 2

# 2. a deep depth: skipped tests keep NULL statistics and their reason in note
out2 = os.path.join(d, "results", "run2"); fake_16s_results(out2, depth="30000", skipped=True); add_run(2, 1, out2)
loader.load_run(con, 2)
row = con.execute("SELECT statistic, p_value, note FROM tests WHERE run_id = 2 AND test = 'permanova'").fetchone()
assert row == (None, None, "bv keeps 1 swab at depth 30000"), row
assert con.execute("SELECT value FROM run_settings WHERE run_id = 2 AND name = 'rarefaction_depth'").fetchone()[0] == "30000"

# 3. a bad file (a sample not in the run's samplesheet) loads nothing at all
out3 = os.path.join(d, "results", "run3"); fake_16s_results(out3, stray_sample=True); add_run(3, 1, out3)
try:
    loader.load_run(con, 3); raise AssertionError("a bad file was accepted")
except loader.LoadError as e:
    assert "FOREIGN KEY" in str(e) or "IntegrityError" in str(e), e
assert count("samples", 3) == 0 and count("sample_qc", 3) == 0 and count("run_settings", 3) == 0
assert con.execute("SELECT results_loaded FROM runs WHERE run_id = 3").fetchone()[0] == 0

# 4. a run that has not succeeded is not loaded
add_run(4, 1, os.path.join(d, "results", "run4"), status="RUNNING")
try:
    loader.load_run(con, 4); raise AssertionError("a RUNNING run was loaded")
except loader.LoadError as e:
    assert "not SUCCEEDED" in str(e)

# 5. variant-call: only the vcf and manifest links, no samples
out5 = os.path.join(d, "results", "vc5")
write(os.path.join(out5, "cohort.filtered.vcf.gz"), "x"); write(os.path.join(out5, "manifest.json"), "{}")
add_run(5, 2, out5); loader.load_run(con, 5)
assert dict(con.execute("SELECT kind, s3_uri FROM run_files WHERE run_id = 5")) == {
    "vcf": out5 + "/cohort.filtered.vcf.gz", "manifest": out5 + "/manifest.json"}
assert count("samples", 5) == 0

# 6. load_finished_runs picks up only what is left (run 3 fails, the rest are loaded or not SUCCEEDED)
done, errors = loader.load_finished_runs(con)
assert done == [] and len(errors) == 1 and "run 3" in errors[0], (done, errors)

print("loader ok: a 16S run fills every table in one go; settings, commit and links recorded; skipped tests keep "
      "their reason; inf read as floats; a bad file loads nothing; non-SUCCEEDED runs refused; variant-call links only")
