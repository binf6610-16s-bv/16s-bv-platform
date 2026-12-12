# The 16S BV platform (Dash app)

A small web app for the two pipelines in this repository, **16s-bv** and **variant-call**. With it, a user can:

- start a run of a released pipeline version on AWS Batch, from a form;
- follow each run's status, which updates by itself;
- see each run's results once they are loaded into the platform's database.

The app is a Dash app (`app.py`) with one SQLite database file. It runs on the user's own computer and reaches AWS through a profile of its own.

## Contents

1. [What you need](#1-what-you-need)
2. [Set up the database](#2-set-up-the-database)
3. [Register the pipeline versions](#3-register-the-pipeline-versions)
4. [Start the app](#4-start-the-app)
5. [Submit a run](#5-submit-a-run)
6. [Follow the run](#6-follow-the-run)
7. [Load the results](#7-load-the-results)
8. [See the results](#8-see-the-results)
9. [When a new version is released](#9-when-a-new-version-is-released)
10. [Tests and CI](#10-tests-and-ci)
11. [Files](#11-files)
12. [Troubleshooting](#12-troubleshooting)

## 1. What you need

- **Python 3.11 or newer.** CI uses 3.11.
- **The app's packages:**

  ```
  pip install -r platform/requirements.txt
  ```

  These are dash, plotly, pandas and boto3.
- **An AWS profile named `platform`,** for the host project's account (region `us-east-2`). The profile belongs to the IAM user `16s-bv-platform-app`, whose inline policy `16s-bv-platform-app-access` allows only what the platform does:

  | Statement | Allows |
  |---|---|
  | SubmitPlatformRuns | `batch:SubmitJob`, `batch:TagResource` |
  | FollowRuns | `batch:DescribeJobs`, `batch:DescribeJobDefinitions`, `batch:ListJobs` |
  | ListProjectBucket | listing `s3-16s-bv-platform` |
  | ReadInputsAndResults | reading inputs and results in that bucket |
  | ReadJobLogs | reading the jobs' CloudWatch logs |

  The AWS host creates the access key. You enter it yourself:

  ```
  aws configure --profile platform
  ```

  It is then kept only in `~/.aws/credentials`. **Never put keys or the AWS account ID in this repository, in Jira, in Confluence or in screenshots.** The setup is described on the Confluence page *AWS host setup*.

Every command below is run from the repository root.

## 2. Set up the database

The database is one SQLite file. Its path comes from the `PLATFORM_DB` environment variable, or `platform/platform.db` if that is not set.

If the file has no tables yet, the app and the scripts build them from `schema.sql`, so a fresh checkout starts with an empty, valid database. The tables and their links are drawn on the Confluence page *Architecture*, under "Database schema (SCRUM-16)".

**Optional:** to try the results pages before any run of your own, load the v1.0.0 smoke run of 4 December into the database:

```
AWS_PROFILE=platform python3 platform/seed_smoke_run.py platform.db
```

The script can also read a local copy of the results:

```
python3 platform/seed_smoke_run.py platform.db RESULTS_FOLDER SAMPLESHEET
```

Running it again reuses the same run instead of adding a second one.

## 3. Register the pipeline versions

The New Run form offers only the versions registered in the database. Register them once:

```
python3 platform/register_versions.py platform.db --16s-job-definition 16s-bv-pipeline:2
```

This registers:

| Pipeline | Version | Job definition | Settings |
|---|---|---|---|
| 16s-bv | 1.0.0 | `16s-bv-pipeline:1` | none (depth fixed at 10,000) |
| 16s-bv | 1.1.0 | the one you pass, e.g. `16s-bv-pipeline:2` | rarefaction depth: default 10,000, 1,000–20,000 in steps of 1,000 |
| variant-call | 1.0.1 | `variant-call:3` (change it with `--variant-job-definition`) | none |

Things to know:

- The script is safe to run again. It updates the job definition of a version that is already registered, and never changes IDs, so old runs keep pointing to their version.
- It refuses `16s-bv-pipeline:1` for 1.1.0, because revision 1 runs the v1.0.0 image.
- Without `--16s-job-definition`, 1.1.0 is skipped.

## 4. Start the app

```
AWS_PROFILE=platform PLATFORM_DB=platform.db python3 platform/app.py
```

Then open <http://127.0.0.1:8050>. The app only listens on your own computer.

| Page | What it shows |
|---|---|
| `/` | **Run history:** every run, newest first, with its pipeline, version, depth and status. You can filter it. |
| `/new` | **New run form** |
| `/new?rerun=<id>` | The form filled in from an earlier run ("Run again with these settings") |
| `/runs/<id>` | **Results** of one run |
| `/s3` | The bucket's contents (still a placeholder) |

## 5. Submit a run

On **New run**:

1. **Pick the pipeline version.** If the version has settings, they appear below it. For 16S 1.1.0, this is the rarefaction depth.
2. **Give the input folder.** It must be inside `s3://s3-16s-bv-platform/input/` and end with `/`, for example `s3://s3-16s-bv-platform/input/smoke/`.
3. **Give the samplesheet's file name** inside that folder, usually `samplesheet.csv`. For variant-call this box is locked to `samplesheet.csv`, because that pipeline always reads that name.
4. **Add a label** if you like, then click **Submit**.

What the platform does with it:

1. It checks the input folder, the file name and every setting (its type, range and step).
2. It records the run as **SUBMITTED** with all its settings, including any defaults you kept.
3. It starts one AWS Batch job on the queue `16s-bv-queue`, using the version's own job definition. The input, the output folder and the settings are passed as environment variables.

If AWS refuses the job, the run is marked **FAILED** with AWS's reason.

Results are written to:
- 16S: `s3://s3-16s-bv-platform/results/platform/v<version>/...`
- variant-call: `s3://s3-16s-bv-platform/results/variant-call/...`

## 6. Follow the run

While the app is open, it asks AWS Batch every 15 seconds about the runs that haven't finished, and updates them in the database. A run moves from **SUBMITTED** through **PENDING**, **RUNNABLE** and **STARTING** to **RUNNING**, and finally **SUCCEEDED** or **FAILED**, with its start and stop times and AWS's reason if it failed.

You don't need to refresh the page. If AWS can't be reached for a moment, the status stays as it was, and the next check tries again.

## 7. Load the results

When a run is **SUCCEEDED**, load its results into the database:

```
AWS_PROFILE=platform python3 platform/loader.py platform.db RUN_ID
```

Or load every SUCCEEDED run that hasn't been loaded yet:

```
AWS_PROFILE=platform python3 platform/loader.py platform.db
```

The loader works in one transaction: either everything loads and the run is marked loaded, or nothing does, so you can simply run it again.

- **16S runs:** it loads the samples, sample quality, genus counts (raw and rarefied), the swabs left out by rarefaction, diversity, PCoA, the tests, the differential genera and the controls. It links the MultiQC report and the pipeline log.
- **variant-call runs:** it links the VCF and the manifest.

The file-by-file list is at the top of `loader.py`.

## 8. See the results

Click a run in Run history, or open `/runs/<id>`.

**16S runs** show:
- the version and settings
- Shannon diversity and the Bray–Curtis PCoA
- PERMANOVA and the differential genera
- the swabs left out at the chosen depth
- the panels: Sample quality, genus composition, the named genera (Lactobacillus, Gardnerella, Fannyhessea) and the controls

Details are in `RESULTS_16S.md`.

**variant-call runs** show their VCF and manifest.

A run that succeeded but isn't loaded yet shows a waiting message until you run the loader.

## 9. When a new version is released

CD builds and pushes the image and registers a new job-definition revision. You then add the new revision to the platform:

1. **Check the revision number.** It is shown in the AWS Batch console, under Job definitions.
2. **Register it:**

   ```
   python3 platform/register_versions.py platform.db --16s-job-definition 16s-bv-pipeline:<revision>
   ```

3. **Restart the app.** The form now uses the new revision.

The platform never creates or changes job definitions itself. For a version that isn't in `register_versions.py` yet, add it there in a PR.

## 10. Tests and CI

```
python3 -m unittest discover -s platform/tests -v
```

The tests use a stand-in for AWS Batch, so they need no AWS access.

**Platform CI** (`.github/workflows/platform-ci.yml`) runs on every PR that changes `platform/`. It checks that the app starts and serves its pages, then runs all the tests. Merge only when it passes.

## 11. Files

| File | What it does | Ticket |
|---|---|---|
| `app.py` | The Dash app: pages, navigation, the New Run form, status polling | SCRUM-17, 19, 20 |
| `schema.sql`, `db.py` | The database schema and how it is opened | SCRUM-15, 16 |
| `submit.py` | Checks a run and submits it to AWS Batch | SCRUM-19, 22 |
| `batch_status.py` | Updates unfinished runs from AWS Batch | SCRUM-20 |
| `loader.py` | Loads a finished run's results from S3 | |
| `register_versions.py` | Registers the pipeline versions and their settings | SCRUM-76 |
| `seed_smoke_run.py` | Adds the v1.0.0 smoke run, for testing | SCRUM-69 |
| `run_history.py` | The Run history page and its filters | SCRUM-60, 62, 84 |
| `results_16s.py` | The 16S results page | SCRUM-67 |
| `panels/` | The results panels: sample quality, composition, named genera, controls, swabs left out, variant-call | |
| `tests/` | The tests | |

## 12. Troubleshooting

**The loader says a file was not found.**
The shell has no AWS profile. Add `AWS_PROFILE=platform` before the command.

**A version is missing from the form.**
It isn't registered yet. Run `register_versions.py` (step 3), then restart the app.

**A run stays SUBMITTED.**
The status only updates while the app is open. Leave the page open for 15 seconds.

**AccessDenied when submitting.**
Check that the app was started with `AWS_PROFILE=platform`, and that the profile's key is still active.

**A version points to `seeded-for-testing`.**
`seed_smoke_run.py` registers v1.0.0 with this placeholder job definition, which can't run. Run `register_versions.py` (step 3) afterwards: it sets v1.0.0 to `16s-bv-pipeline:1`. Until then, don't submit that version.
