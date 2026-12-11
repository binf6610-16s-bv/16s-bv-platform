#!/usr/bin/env python3
"""Results loader: a finished run's outputs in S3 -> the platform's database (platform/schema.sql).

    python3 platform/loader.py platform.db            # load every SUCCEEDED run not loaded yet
    python3 platform/loader.py platform.db RUN_ID     # load one run

For a run whose status is SUCCEEDED and results_loaded = 0, it reads the run's results folder
(runs.output_uri, written by scripts/run_batch.sh) and fills the tables, in one transaction:
either everything loads and results_loaded becomes 1, or nothing does.

16s-bv runs:
  <output_uri>_SUCCESS                     -> runs.finished_at, run_settings (rarefaction_depth, seed,
                                              min_prevalence), pipeline_versions.git_commit (if empty)
  runs.samplesheet_uri                     -> samples (sample_id, group -> grp, sample_type)
  <output_uri>analysis/sample_qc.tsv       -> sample_qc
  .../genus_counts.tsv                     -> genus_counts
  .../genus_counts_rarefied.tsv            -> genus_counts_rarefied
  .../rarefaction_excluded.tsv             -> rarefaction_excluded
  .../diversity.tsv                        -> diversity
  .../pcoa_ordination.tsv (optional)       -> pcoa_axes
  .../tests.tsv                            -> tests (blank -> NULL; status=skipped -> its reason in note)
  .../differential_genera.tsv              -> differential_genera ('inf'/'-inf' as floats)
  .../controls.tsv                         -> controls (expected_in_mock yes/no -> 1/0, blank -> NULL)
  multiqc/multiqc_report.html, logs/pipeline.log -> run_files (linked, not loaded)
variant-call runs: only run_files 'vcf' and 'manifest' (their results page reads them from S3);
  no samples are loaded.

Columns are matched by name, so extra columns in a file (such as group) are ignored.
output_uri may be s3://bucket/prefix/ or a local folder (used by the tests).
"""
import csv
import io
import os
import sqlite3
import sys

SETTINGS = ("rarefaction_depth", "seed", "min_prevalence")
VARIANT_CALL_FILES = {"vcf": "cohort.filtered.vcf.gz", "manifest": "manifest.json"}
LINKED_16S = {"multiqc": "multiqc/multiqc_report.html", "log": "logs/pipeline.log"}


def _blank(v):
    return v is None or v.strip() == ""


def as_int(v):
    return None if _blank(v) else int(float(v))


def as_float(v):
    return None if _blank(v) else float(v)          # float() reads 'inf' and '-inf'


def as_text(v):
    return None if _blank(v) else v.strip()


def as_yes_no(v):
    if _blank(v):
        return None
    v = v.strip().lower()
    if v in ("yes", "true", "1"):
        return 1
    if v in ("no", "false", "0"):
        return 0
    raise ValueError(f"expected_in_mock must be yes/no or empty, not {v!r}")


# table -> (file under analysis/, required?, [(column in file, column in table, converter)])
TABLES = [
    ("sample_qc", "sample_qc.tsv", True,
     [("sample_id", "sample_id", as_text), ("reads_in", "reads_in", as_int), ("pairs_kept", "pairs_kept", as_int),
      ("merged", "merged", as_int), ("assigned", "assigned", as_int)]),
    ("genus_counts", "genus_counts.tsv", True,
     [("sample_id", "sample_id", as_text), ("genus", "genus", as_text), ("lineage", "lineage", as_text),
      ("reads", "reads", as_int), ("share", "share", as_float)]),
    ("genus_counts_rarefied", "genus_counts_rarefied.tsv", True,
     [("sample_id", "sample_id", as_text), ("genus", "genus", as_text), ("reads", "reads", as_int)]),
    ("rarefaction_excluded", "rarefaction_excluded.tsv", True,
     [("sample_id", "sample_id", as_text), ("assigned_reads", "assigned_reads", as_int)]),
    ("diversity", "diversity.tsv", True,
     [("sample_id", "sample_id", as_text), ("shannon", "shannon", as_float),
      ("pc1", "pc1", as_float), ("pc2", "pc2", as_float)]),
    ("pcoa_axes", "pcoa_ordination.tsv", False,
     [("axis", "axis", as_text), ("eigenvalue", "eigenvalue", as_float),
      ("proportion_explained", "proportion_explained", as_float)]),
    ("differential_genera", "differential_genera.tsv", True,
     [("genus", "genus", as_text), ("prevalence", "prevalence", as_float),
      ("mean_share_bv", "mean_share_bv", as_float), ("mean_share_no_bv", "mean_share_no_bv", as_float),
      ("log2_fold_change", "log2_fold_change", as_float), ("p_value", "p_value", as_float),
      ("fdr", "fdr", as_float)]),
    ("controls", "controls.tsv", True,
     [("sample_id", "sample_id", as_text), ("genus", "genus", as_text), ("reads", "reads", as_int),
      ("expected_in_mock", "expected_in_mock", as_yes_no)]),
]


class LoadError(Exception):
    pass


# ---------- reading files from S3 or a local folder ----------
class Store:
    """Reads files under s3://bucket/prefix/ or a local folder."""

    def __init__(self):
        self._s3 = None

    def _client(self):
        if self._s3 is None:
            import boto3                                  # only needed for s3:// paths
            self._s3 = boto3.client("s3")
        return self._s3

    @staticmethod
    def _split(uri):
        bucket, _, key = uri[len("s3://"):].partition("/")
        return bucket, key

    def read_text(self, uri):
        if uri.startswith("s3://"):
            bucket, key = self._split(uri)
            try:
                body = self._client().get_object(Bucket=bucket, Key=key)["Body"].read()
            except Exception as e:                        # NoSuchKey and friends
                raise FileNotFoundError(uri) from e
            return body.decode("utf-8-sig")
        with open(uri, encoding="utf-8-sig") as f:
            return f.read()

    def exists(self, uri):
        if uri.startswith("s3://"):
            bucket, key = self._split(uri)
            try:
                self._client().head_object(Bucket=bucket, Key=key)
                return True
            except Exception:
                return False
        return os.path.isfile(uri)


def join(base, rel):
    return base if not rel else (base.rstrip("/") + "/" + rel)


def read_table(store, uri, delimiter="\t"):
    return list(csv.DictReader(io.StringIO(store.read_text(uri)), delimiter=delimiter))


def read_success(store, output_uri):
    text = store.read_text(join(output_uri, "_SUCCESS"))
    marker = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    if marker.get("status") != "SUCCEEDED":
        raise LoadError(f"_SUCCESS says status={marker.get('status')!r}, not SUCCEEDED")
    return marker


# ---------- loading ----------
def load_run(con, run_id, store=None):
    """Load one run. Returns a short message. Raises LoadError; nothing is written on failure."""
    store = store or Store()
    row = con.execute("""
        SELECT r.status, r.results_loaded, r.output_uri, r.samplesheet_uri, v.version_id, v.git_commit, p.name
        FROM runs r JOIN pipeline_versions v ON v.version_id = r.version_id
                    JOIN pipelines p ON p.pipeline_id = v.pipeline_id
        WHERE r.run_id = ?""", (run_id,)).fetchone()
    if row is None:
        raise LoadError(f"run {run_id} does not exist")
    status, loaded, output_uri, samplesheet_uri, version_id, git_commit, pipeline = row
    if loaded:
        return f"run {run_id}: already loaded"
    if status != "SUCCEEDED":
        raise LoadError(f"run {run_id} is {status}, not SUCCEEDED")
    if not output_uri:
        raise LoadError(f"run {run_id} has no output_uri")
    output_uri = output_uri if output_uri.endswith("/") else output_uri + "/"

    try:
        with con:                                          # one transaction: all or nothing
            if pipeline == "variant-call":
                for kind, name in VARIANT_CALL_FILES.items():
                    uri = join(output_uri, name)
                    if not store.exists(uri):
                        raise LoadError(f"run {run_id}: {uri} not found")
                    con.execute("INSERT INTO run_files (run_id, kind, s3_uri) VALUES (?, ?, ?)", (run_id, kind, uri))
                con.execute("UPDATE runs SET results_loaded = 1 WHERE run_id = ?", (run_id,))
                return f"run {run_id} (variant-call): vcf and manifest linked"

            marker = read_success(store, output_uri)
            con.execute("UPDATE runs SET finished_at = COALESCE(finished_at, ?) WHERE run_id = ?",
                        (marker.get("completed_at"), run_id))
            for name in SETTINGS:
                if name in marker and marker[name] != "":
                    con.execute("INSERT OR REPLACE INTO run_settings (run_id, name, value) VALUES (?, ?, ?)",
                                (run_id, name, marker[name]))
            if not git_commit and marker.get("pipeline_commit"):
                con.execute("UPDATE pipeline_versions SET git_commit = ? WHERE version_id = ?",
                            (marker["pipeline_commit"], version_id))

            samples = read_table(store, samplesheet_uri, delimiter=",")
            con.executemany("INSERT INTO samples (run_id, sample_id, grp, sample_type) VALUES (?, ?, ?, ?)",
                            [(run_id, s["sample_id"].strip(), s["group"].strip(), as_text(s.get("sample_type")))
                             for s in samples])

            counts = {"samples": len(samples)}
            for table, filename, required, columns in TABLES:
                uri = join(output_uri, "analysis/" + filename)
                try:
                    rows = read_table(store, uri)
                except FileNotFoundError:
                    if required:
                        raise LoadError(f"run {run_id}: {uri} not found")
                    continue
                missing = [c for c, _, _ in columns if rows and c not in rows[0]]
                if missing:
                    raise LoadError(f"run {run_id}: {filename} has no column {', '.join(missing)}")
                names = ["run_id"] + [t for _, t, _ in columns]
                con.executemany(f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
                                [[run_id] + [conv(r[c]) for c, _, conv in columns] for r in rows])
                counts[table] = len(rows)

            tests = read_table(store, join(output_uri, "analysis/tests.tsv"))
            for t in tests:
                skipped = (t.get("status") or "").strip().lower() == "skipped"
                con.execute("INSERT INTO tests (run_id, test, statistic, p_value, note) VALUES (?, ?, ?, ?, ?)",
                            (run_id, t["test"].strip(), as_float(t.get("statistic")), as_float(t.get("p_value")),
                             as_text(t.get("reason")) if skipped else None))
            counts["tests"] = len(tests)

            for kind, rel in LINKED_16S.items():
                uri = join(output_uri, rel)
                if store.exists(uri):
                    con.execute("INSERT INTO run_files (run_id, kind, s3_uri) VALUES (?, ?, ?)", (run_id, kind, uri))

            con.execute("UPDATE runs SET results_loaded = 1 WHERE run_id = ?", (run_id,))
            return f"run {run_id} (16s-bv): " + ", ".join(f"{k} {v}" for k, v in counts.items())
    except LoadError:
        raise
    except (FileNotFoundError, KeyError, ValueError, sqlite3.Error) as e:
        raise LoadError(f"run {run_id}: {type(e).__name__}: {e}") from e


def load_finished_runs(con, store=None):
    """Load every SUCCEEDED run that is not loaded yet. Returns (loaded messages, errors)."""
    ids = [r[0] for r in con.execute(
        "SELECT run_id FROM runs WHERE status = 'SUCCEEDED' AND results_loaded = 0 ORDER BY run_id")]
    done, errors = [], []
    for run_id in ids:
        try:
            done.append(load_run(con, run_id, store))
        except LoadError as e:
            errors.append(str(e))
    return done, errors


def connect(db_path):
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def main(argv):
    if len(argv) not in (1, 2):
        sys.exit("usage: loader.py platform.db [RUN_ID]")
    con = connect(argv[0])
    if len(argv) == 2:
        try:
            print(load_run(con, int(argv[1])))
        except LoadError as e:
            sys.exit(f"loader: {e}")
        return 0
    done, errors = load_finished_runs(con)
    for m in done:
        print(m)
    for e in errors:
        print(f"loader: {e}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
