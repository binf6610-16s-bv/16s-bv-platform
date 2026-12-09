"""SCRUM-19 and SCRUM-22: start a run from the New run form on AWS Batch.

    submit_run(con, version_id, input_uri, samplesheet, label, values, batch=None) -> run_id

What it does, in order:
  1. checks the input folder is in the host bucket's input/ folder and the samplesheet name is plain;
  2. checks every setting the version declares (version_settings) against its type, range and step,
     and fills in the defaults the scientist kept, so run_settings holds every value the run used;
  3. records the run as SUBMITTED, with its settings, before calling AWS;
  4. submits one Batch job on the version's own job definition, passing the run's input, output
     and settings as environment variables (the job definitions read them: see
     scripts/run_batch.sh and variant-call/aws/batch_run.sh);
  5. stores the Batch job ID and the results folder, or marks the run FAILED with AWS's reason.

The job definitions themselves are registered by CD and never changed here. Version 1.0.0 of
16s-bv has no settings, so its job runs at the 10,000 depth its job definition fixes; 1.1.0
passes RAREFACTION_DEPTH.

AWS access comes from the platform's own profile (SCRUM-80), e.g. AWS_PROFILE=platform: no keys
are read or stored here.
"""
import os
import re
from datetime import datetime, timezone

BUCKET = "s3-16s-bv-platform"
REGION = os.environ.get("AWS_REGION", "us-east-2")
JOB_QUEUE = os.environ.get("PLATFORM_JOB_QUEUE", "16s-bv-queue")

# Where each pipeline's input usually is, for the form's first value.
DEFAULT_INPUT = {
    "16s-bv": f"s3://{BUCKET}/input/smoke/",
    "variant-call": f"s3://{BUCKET}/input/variant-call-smoke/",
}
# Environment variable each 16S setting is passed in.
SETTING_ENV = {"rarefaction_depth": "RAREFACTION_DEPTH"}


class SubmitError(ValueError):
    """A value on the form is not acceptable; the message is shown to the scientist."""


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- Checking the form ----------------------------------------------------------------------

def version_settings(con, version_id):
    cursor = con.execute(
        "SELECT name, label, value_type, default_value, min_value, max_value, step, help_text "
        "FROM version_settings WHERE version_id = ? ORDER BY setting_id", (version_id,))
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row)) for row in cursor]


def check_setting(setting, raw):
    """Return the setting's value as text, or raise SubmitError saying what is wrong."""
    label = setting["label"]
    if raw is None or str(raw).strip() == "":
        return setting["default_value"]
    text = str(raw).strip()
    if setting["value_type"] == "text":
        return text
    try:
        number = float(text)
    except ValueError:
        raise SubmitError(f"{label} must be a number.") from None
    if setting["value_type"] == "integer":
        if number != int(number):
            raise SubmitError(f"{label} must be a whole number.")
        number = int(number)
    low, high, step = setting["min_value"], setting["max_value"], setting["step"]
    if low is not None and number < low or high is not None and number > high:
        raise SubmitError(f"{label} must be between {low:,.0f} and {high:,.0f}.")
    if step and low is not None and round((number - low) / step, 9) % 1:
        raise SubmitError(f"{label} must be in steps of {step:,.0f} (for example {low + step:,.0f}).")
    return str(number)


def check_settings(con, version_id, values):
    """Every declared setting with its checked value (defaults filled in); unknown names refused."""
    declared = version_settings(con, version_id)
    unknown = set(values or {}) - {s["name"] for s in declared}
    if unknown:
        raise SubmitError(f"This version has no setting {', '.join(sorted(unknown))}.")
    return {s["name"]: check_setting(s, (values or {}).get(s["name"])) for s in declared}


# variant-call's batch_run.sh always runs samplesheet.csv from its DATA folder, so the form
# can't choose another name for it: the run would record one file and Batch would use another.
FIXED_SAMPLESHEET = {"variant-call": "samplesheet.csv"}


def check_input(input_uri, samplesheet):
    uri = (input_uri or "").strip()
    if not uri.endswith("/"):
        uri += "/"
    if not re.fullmatch(rf"s3://{re.escape(BUCKET)}/input/[A-Za-z0-9._/-]+/", uri) or "/../" in uri:
        raise SubmitError(f"The input folder must be inside s3://{BUCKET}/input/, for example {DEFAULT_INPUT['16s-bv']}")
    name = (samplesheet or "samplesheet.csv").strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.csv", name):
        raise SubmitError("The samplesheet must be a .csv file name inside the input folder, such as samplesheet.csv.")
    return uri, name


# --- The Batch job --------------------------------------------------------------------------

def job_request(pipeline, version, job_definition, input_uri, samplesheet, settings, run_id):
    """The submit_job request and the results folder for one run."""
    prefix = input_uri[len(f"s3://{BUCKET}/"):]
    if pipeline == "16s-bv":
        output_prefix = f"results/platform/v{version}/"
        env = {"S3_INPUT_PREFIX": prefix, "SAMPLESHEET_RELATIVE_PATH": samplesheet,
               "S3_OUTPUT_PREFIX": output_prefix}
        env.update({SETTING_ENV[name]: value for name, value in settings.items() if name in SETTING_ENV})
    elif pipeline == "variant-call":
        output_prefix = "results/variant-call/"
        env = {"DATA": input_uri.rstrip("/"), "RESULTS": f"s3://{BUCKET}/{output_prefix.rstrip('/')}"}
    else:
        raise SubmitError(f"The platform can't start {pipeline!r} runs yet.")
    request = {
        "jobName": f"platform-run-{run_id}-{pipeline}-{version}".replace(".", "-"),
        "jobQueue": JOB_QUEUE,
        "jobDefinition": job_definition,
        "containerOverrides": {"environment": [{"name": k, "value": str(v)} for k, v in env.items()]},
        "tags": {"platform-run": str(run_id)},
    }
    return request, f"s3://{BUCKET}/{output_prefix}"


def batch_client():
    import boto3
    return boto3.client("batch", region_name=REGION)


def submit_run(con, version_id, input_uri, samplesheet="samplesheet.csv", label="", values=None,
               batch=None, rerun_of=None):
    """Record the run, submit its Batch job and return its run_id. Raises SubmitError for bad input."""
    found = con.execute(
        "SELECT p.name, v.version, v.job_definition FROM pipeline_versions v "
        "JOIN pipelines p USING (pipeline_id) WHERE v.version_id = ?", (version_id,)).fetchone()
    if found is None:
        raise SubmitError("Choose a registered pipeline version.")
    pipeline, version, job_definition = found
    input_uri, samplesheet = check_input(input_uri, samplesheet)
    fixed = FIXED_SAMPLESHEET.get(pipeline)
    if fixed and samplesheet != fixed:
        raise SubmitError(f"{pipeline} always reads {fixed} from the input folder. "
                          f"Name your samplesheet {fixed}.")
    settings = check_settings(con, version_id, values)

    with con:
        run_id = con.execute(
            "INSERT INTO runs (version_id, label, input_uri, samplesheet_uri, status, submitted_at, rerun_of) "
            "VALUES (?, ?, ?, ?, 'SUBMITTED', ?, ?)",
            (version_id, (label or "").strip() or None, input_uri, input_uri + samplesheet, _now(), rerun_of),
        ).lastrowid
        con.executemany("INSERT INTO run_settings (run_id, name, value) VALUES (?, ?, ?)",
                        [(run_id, name, value) for name, value in settings.items()])

    request, results_folder = job_request(pipeline, version, job_definition, input_uri, samplesheet,
                                          settings, run_id)
    try:
        answer = (batch or batch_client()).submit_job(**request)
    except Exception as error:  # AWS refused or could not be reached: keep the run, say why
        with con:
            con.execute("UPDATE runs SET status = 'FAILED', status_reason = ?, finished_at = ? WHERE run_id = ?",
                        (f"Batch did not accept the job: {error}", _now(), run_id))
        return run_id
    job_id = answer["jobId"]
    with con:
        con.execute("UPDATE runs SET batch_job_id = ?, output_uri = ? WHERE run_id = ?",
                    (job_id, f"{results_folder}{job_id}/", run_id))
    return run_id


# --- "Run again with these settings" --------------------------------------------------------

def rerun_values(con, run_id):
    """The form's values from an earlier run, or None if there is no such run."""
    row = con.execute("SELECT version_id, label, input_uri, samplesheet_uri FROM runs WHERE run_id = ?",
                      (run_id,)).fetchone()
    if row is None:
        return None
    version_id, label, input_uri, samplesheet_uri = row
    settings = dict(con.execute("SELECT name, value FROM run_settings WHERE run_id = ?", (run_id,)).fetchall())
    return {"version_id": version_id, "input_uri": input_uri,
            "samplesheet": samplesheet_uri.rsplit("/", 1)[-1],
            "label": f"{label or 'Run ' + str(run_id)} (again)", "settings": settings}
