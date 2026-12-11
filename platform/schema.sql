-- SCRUM-15: the platform's SQLite database.
--
-- Build it with:   sqlite3 platform/platform.db < platform/schema.sql
-- Every connection must turn foreign keys on (SQLite leaves them off):
--   PRAGMA foreign_keys = ON;
--
-- Four layers:
--   1. pipelines and their released versions, with each version's settings
--      (the rarefaction depth exists only for 16s-bv 1.1.0);
--   2. runs: one AWS Batch job each, with the settings it used and its status;
--   3. samples of a run, from its samplesheet;
--   4. 16S results, one table per output file of the Output Tables page,
--      loaded from the run's results folder in S3 once the run SUCCEEDS.
-- Every results row belongs to a run, so deleting a run deletes its results.
--
-- How the loader maps a run's analysis/ files in S3 to tables:
--   sample_qc.tsv                  -> sample_qc
--   genus_counts.tsv               -> genus_counts
--   genus_counts_rarefied.tsv      -> genus_counts_rarefied
--   rarefaction_excluded.tsv       -> rarefaction_excluded (its group column comes from samples)
--   diversity.tsv                  -> diversity (its group column comes from samples)
--   pcoa_ordination.tsv            -> pcoa_axes (axis, eigenvalue, proportion_explained)
--   tests.tsv                      -> tests; blank statistic/p_value become NULL, and when
--                                     the row has status=skipped its reason goes to tests.note
--                                     (older files without status/reason leave note NULL)
--   differential_genera.tsv        -> differential_genera ('inf'/'-inf' read as floats)
--   controls.tsv                   -> controls (expected_in_mock: yes/no -> 1/0, empty for
--                                     blanks and 'unassigned' rows -> NULL)
--   samplesheet.csv                -> samples (sample_id, group -> grp, sample_type)
--   _SUCCESS                       -> runs (status, finished_at) and run_settings
--                                     (rarefaction_depth, seed, min_prevalence)
-- Kept in S3 and not loaded:
--   sample_assigned.tsv            its reads/assigned counts are already in sample_qc
--                                  (sample_qc.assigned); the UI reads them from there
--   assignments.tsv                one row per read, too large to load
--   bray_curtis_distances.tsv      only PERMANOVA needs it, and the result is in tests
--   trim_counts.tsv, merge_counts.tsv  already summarised in sample_qc

PRAGMA foreign_keys = ON;

-- 1. Pipelines, versions and settings ----------------------------------------

CREATE TABLE pipelines (
    pipeline_id   INTEGER PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,          -- '16s-bv', 'variant-call'
    title         TEXT NOT NULL,                 -- shown on the New run form
    description   TEXT,
    ecr_repository TEXT NOT NULL                 -- '16s-bv-pipeline', 'variant-call'
);

CREATE TABLE pipeline_versions (
    version_id     INTEGER PRIMARY KEY,
    pipeline_id    INTEGER NOT NULL REFERENCES pipelines(pipeline_id),
    version        TEXT NOT NULL,                -- '1.0.0', '1.1.0'
    git_tag        TEXT NOT NULL,                -- 'v1.0.0', 'variant-call-v1.0.0'
    git_commit     TEXT,                         -- from the run's _SUCCESS file
    image_tag      TEXT NOT NULL,                -- ECR image tag, e.g. '1.1.0'
    job_definition TEXT NOT NULL,                -- Batch job definition name:revision
    released_at    TEXT,                         -- ISO 8601, UTC
    UNIQUE (pipeline_id, version)
);

-- The settings the New run form shows for a version, with their defaults.
-- 16s-bv 1.0.0 has none; 1.1.0 has rarefaction_depth.
CREATE TABLE version_settings (
    setting_id     INTEGER PRIMARY KEY,
    version_id     INTEGER NOT NULL REFERENCES pipeline_versions(version_id) ON DELETE CASCADE,
    name           TEXT NOT NULL,                -- passed to the job, e.g. 'rarefaction_depth'
    label          TEXT NOT NULL,                -- shown on the form
    value_type     TEXT NOT NULL CHECK (value_type IN ('integer', 'number', 'text')),
    default_value  TEXT NOT NULL,
    min_value      REAL,                         -- accepted range (Decision record)
    max_value      REAL,
    step           REAL,
    help_text      TEXT,
    UNIQUE (version_id, name),
    CHECK (min_value IS NULL OR max_value IS NULL OR min_value <= max_value)
);

-- 2. Runs ---------------------------------------------------------------------

CREATE TABLE runs (
    run_id          INTEGER PRIMARY KEY,
    version_id      INTEGER NOT NULL REFERENCES pipeline_versions(version_id),
    label           TEXT,                        -- optional name the scientist gives
    input_uri       TEXT NOT NULL,               -- s3://.../input/smoke/
    samplesheet_uri TEXT NOT NULL,
    output_uri      TEXT,                        -- s3://.../results/<set>/<version>/<job id>/
    batch_job_id    TEXT UNIQUE,                 -- set when Batch accepts the job
    status          TEXT NOT NULL DEFAULT 'SUBMITTED'
                    CHECK (status IN ('SUBMITTED', 'PENDING', 'RUNNABLE', 'STARTING',
                                      'RUNNING', 'SUCCEEDED', 'FAILED')),
    status_reason   TEXT,                        -- Batch's reason when it fails
    submitted_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    started_at      TEXT,
    finished_at     TEXT,
    results_loaded  INTEGER NOT NULL DEFAULT 0 CHECK (results_loaded IN (0, 1)),
    rerun_of        INTEGER REFERENCES runs(run_id),   -- "Run again with these settings"
    CHECK (finished_at IS NULL OR status IN ('SUCCEEDED', 'FAILED'))
);
CREATE INDEX runs_by_status  ON runs(status);
CREATE INDEX runs_by_version ON runs(version_id);

-- The value of every setting a run used, defaults included, so the run history
-- and the results page can show the depth even when the scientist kept 10,000.
CREATE TABLE run_settings (
    run_id  INTEGER NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    name    TEXT NOT NULL,
    value   TEXT NOT NULL,
    PRIMARY KEY (run_id, name)
);

-- Files of a run that stay in S3 and are linked, not loaded (MultiQC report, logs,
-- the variant-call VCF and manifest).
CREATE TABLE run_files (
    run_id  INTEGER NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    kind    TEXT NOT NULL,                       -- 'multiqc', 'log', 'vcf', ...
    s3_uri  TEXT NOT NULL,
    PRIMARY KEY (run_id, kind, s3_uri)
);

-- 3. Samples ------------------------------------------------------------------

CREATE TABLE samples (
    run_id      INTEGER NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    sample_id   TEXT NOT NULL,
    grp         TEXT NOT NULL CHECK (grp IN ('bv', 'no_bv', 'bv_unknown', 'mock_even',
                                             'mock_staggered', 'negative_control')),
    sample_type TEXT,
    PRIMARY KEY (run_id, sample_id)
);

-- 4. 16S results (Output Tables page) -----------------------------------------
-- Rows carry (run_id, sample_id) so they must match a sample of the same run.

-- sample_qc.tsv, steps 1-7. assigned is the same count as sample_assigned.tsv's,
-- which is why that file is not loaded separately.
CREATE TABLE sample_qc (
    run_id     INTEGER NOT NULL,
    sample_id  TEXT NOT NULL,
    reads_in   INTEGER CHECK (reads_in   >= 0),
    pairs_kept INTEGER CHECK (pairs_kept >= 0),
    merged     INTEGER CHECK (merged     >= 0),
    assigned   INTEGER CHECK (assigned   >= 0),
    PRIMARY KEY (run_id, sample_id),
    FOREIGN KEY (run_id, sample_id) REFERENCES samples(run_id, sample_id) ON DELETE CASCADE
);

-- genus_counts.tsv, step 7 (unrarefied; share includes unassigned reads)
CREATE TABLE genus_counts (
    run_id    INTEGER NOT NULL,
    sample_id TEXT NOT NULL,
    genus     TEXT NOT NULL,
    lineage   TEXT,
    reads     INTEGER NOT NULL CHECK (reads >= 0),
    share     REAL CHECK (share BETWEEN 0 AND 1),
    PRIMARY KEY (run_id, sample_id, genus),
    FOREIGN KEY (run_id, sample_id) REFERENCES samples(run_id, sample_id) ON DELETE CASCADE
);
CREATE INDEX genus_counts_by_genus ON genus_counts(run_id, genus);

-- genus_counts_rarefied.tsv, step 8
CREATE TABLE genus_counts_rarefied (
    run_id    INTEGER NOT NULL,
    sample_id TEXT NOT NULL,
    genus     TEXT NOT NULL,
    reads     INTEGER NOT NULL CHECK (reads >= 0),
    PRIMARY KEY (run_id, sample_id, genus),
    FOREIGN KEY (run_id, sample_id) REFERENCES samples(run_id, sample_id) ON DELETE CASCADE
);

-- rarefaction_excluded.tsv, step 8: the swabs left out at this run's depth
-- (the results page names them; the depth is in run_settings)
CREATE TABLE rarefaction_excluded (
    run_id         INTEGER NOT NULL,
    sample_id      TEXT NOT NULL,
    assigned_reads INTEGER NOT NULL CHECK (assigned_reads >= 0),
    PRIMARY KEY (run_id, sample_id),
    FOREIGN KEY (run_id, sample_id) REFERENCES samples(run_id, sample_id) ON DELETE CASCADE
);

-- diversity.tsv, steps 9-10 (shannon from step 9, pc1 and pc2 from step 10)
CREATE TABLE diversity (
    run_id    INTEGER NOT NULL,
    sample_id TEXT NOT NULL,
    shannon   REAL,
    pc1       REAL,
    pc2       REAL,
    PRIMARY KEY (run_id, sample_id),
    FOREIGN KEY (run_id, sample_id) REFERENCES samples(run_id, sample_id) ON DELETE CASCADE
);

-- pcoa_ordination.tsv, step 10: axis labels for the PCoA plot
CREATE TABLE pcoa_axes (
    run_id               INTEGER NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    axis                 TEXT NOT NULL,
    eigenvalue           REAL,
    proportion_explained REAL,
    PRIMARY KEY (run_id, axis)
);

-- tests.tsv, steps 9-10: 'shannon_mannwhitney' and 'permanova'.
-- statistic and p_value stay NULL when a deep depth leaves a group with fewer
-- than two swabs and the test cannot run (v1.1.0): steps 9-10 then write blank
-- fields with status=skipped and a reason, and the reason goes into note.
CREATE TABLE tests (
    run_id    INTEGER NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    test      TEXT NOT NULL,
    statistic REAL,
    p_value   REAL CHECK (p_value IS NULL OR p_value BETWEEN 0 AND 1),
    note      TEXT,
    PRIMARY KEY (run_id, test)
);

-- differential_genera.tsv, step 11. log2_fold_change may be +inf or -inf
-- when a genus is absent from one group (SQLite stores both).
CREATE TABLE differential_genera (
    run_id           INTEGER NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    genus            TEXT NOT NULL,
    prevalence       REAL CHECK (prevalence BETWEEN 0 AND 1),
    mean_share_bv    REAL,
    mean_share_no_bv REAL,
    log2_fold_change REAL,
    p_value          REAL CHECK (p_value BETWEEN 0 AND 1),
    fdr              REAL CHECK (fdr BETWEEN 0 AND 1),
    PRIMARY KEY (run_id, genus)
);

-- controls.tsv, step 12
CREATE TABLE controls (
    run_id           INTEGER NOT NULL,
    sample_id        TEXT NOT NULL,
    genus            TEXT NOT NULL,
    reads            INTEGER NOT NULL CHECK (reads >= 0),
    expected_in_mock INTEGER CHECK (expected_in_mock IN (0, 1)),
    PRIMARY KEY (run_id, sample_id, genus),
    FOREIGN KEY (run_id, sample_id) REFERENCES samples(run_id, sample_id) ON DELETE CASCADE
);

-- Views for the pages ---------------------------------------------------------

-- Run history: one row per run, with its pipeline, version and depth.
CREATE VIEW run_history AS
SELECT r.run_id, p.name AS pipeline, v.version, r.label, r.status,
       (SELECT value FROM run_settings s
         WHERE s.run_id = r.run_id AND s.name = 'rarefaction_depth') AS rarefaction_depth,
       r.input_uri, r.output_uri, r.batch_job_id,
       r.submitted_at, r.started_at, r.finished_at, r.rerun_of
FROM runs r
JOIN pipeline_versions v ON v.version_id = r.version_id
JOIN pipelines p ON p.pipeline_id = v.pipeline_id;

-- Left-out swabs with their group, for the results page.
CREATE VIEW rarefaction_excluded_named AS
SELECT e.run_id, e.sample_id, s.grp, e.assigned_reads
FROM rarefaction_excluded e
JOIN samples s ON s.run_id = e.run_id AND s.sample_id = e.sample_id;
