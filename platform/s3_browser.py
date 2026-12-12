"""SCRUM-59: the S3 data page. Browse the platform's bucket, upload a samplesheet with its files, download results.

    list_folder(s3, prefix)        (folders, files) directly under a folder of the bucket
    prepare_upload(folder, files)  checks an upload and returns the keys it will write (raises UploadError)
    upload(s3, folder, files)      writes them under input/uploads/<folder>/, never over existing files
    download(s3, key)              a file's bytes, for the browser to save
    page(make_page, make_note)     the Dash page for "/s3"

Uploads go only to s3://s3-16s-bv-platform/input/uploads/<folder>/: the platform user may write there and
nowhere else, so input/full/ and input/smoke/ can't be overwritten. An upload is one samplesheet (.csv)
and every FASTQ it lists, placed at the paths the samplesheet gives (relative to it, as the pipeline reads
them). The folder can then be given to the New run form as s3://s3-16s-bv-platform/input/uploads/<folder>/.
Files go through the browser, so this suits test-sized data; the full data are copied with the AWS CLI.
"""
import base64
import csv
import io
import posixpath
import re
import sys

from dash import ALL, Input, Output, State, callback, ctx, dcc, html, no_update

import submit

BUCKET = submit.BUCKET
REGION = submit.REGION
UPLOADS = "input/uploads/"
READABLE = ("input/", "results/")       # the platform user may list and read only these
START = "input/"
FOLDER_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
FILE_PATH = re.compile(r"[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*")


class UploadError(Exception):
    pass


def client():
    import boto3
    return boto3.client("s3", region_name=REGION)


# ---------- reading the bucket ----------
def list_folder(s3, prefix=""):
    """Folders and files directly under prefix ('' is the top of the bucket)."""
    folders, files, token = [], [], None
    while True:
        args = {"Bucket": BUCKET, "Prefix": prefix, "Delimiter": "/"}
        if token:
            args["ContinuationToken"] = token
        page = s3.list_objects_v2(**args)
        folders += [p["Prefix"] for p in page.get("CommonPrefixes", [])]
        files += [{"key": o["Key"], "size": o["Size"], "modified": str(o.get("LastModified", ""))[:19]}
                  for o in page.get("Contents", []) if o["Key"] != prefix]
        if not page.get("IsTruncated"):
            return folders, files
        token = page["NextContinuationToken"]


def download(s3, key):
    if not key.startswith(READABLE) or ".." in key.split("/"):
        raise UploadError(f"{key} is not in input/ or results/")
    return s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()


# ---------- uploading ----------
def prepare_upload(folder, files):
    """files: [(file name, bytes)]. Returns [(key, bytes)] or raises UploadError with a clear message."""
    folder = (folder or "").strip()
    if not FOLDER_NAME.fullmatch(folder):
        raise UploadError("Give the folder a name of letters, digits, '.', '_' or '-' (for example my-run-1).")
    if not files:
        raise UploadError("Choose a samplesheet and its FASTQ files.")
    names = [name for name, _ in files]
    if len(set(names)) != len(names):
        raise UploadError("Two of the chosen files have the same name.")
    sheets = [n for n in names if n.lower().endswith(".csv")]
    if len(sheets) != 1:
        raise UploadError("Choose exactly one samplesheet (.csv) with its FASTQ files.")
    sheet_name = sheets[0]
    by_name = dict(files)
    try:
        rows = list(csv.DictReader(io.StringIO(by_name[sheet_name].decode("utf-8-sig"))))
    except UnicodeDecodeError:
        raise UploadError(f"{sheet_name} is not a text file.")
    if not rows or not {"sample_id", "fastq_1", "fastq_2"} <= set(rows[0]):
        raise UploadError(f"{sheet_name} needs the columns sample_id, fastq_1 and fastq_2.")

    base = f"{UPLOADS}{folder}/"
    keys = {sheet_name: base + sheet_name}
    for row in rows:
        for column in ("fastq_1", "fastq_2"):
            path = (row.get(column) or "").strip()
            if not FILE_PATH.fullmatch(path) or ".." in path.split("/"):
                raise UploadError(f"{row.get('sample_id')}: {column} must be a path relative to the samplesheet, "
                                  f"not {path!r}.")
            name = posixpath.basename(path)
            if name not in by_name:
                raise UploadError(f"{row.get('sample_id')}: {name} is listed in {sheet_name} but was not chosen.")
            keys[name] = base + path
    extra = sorted(set(names) - set(keys))
    if extra:
        raise UploadError(f"Not listed in {sheet_name}: {', '.join(extra)}.")
    return [(keys[name], data) for name, data in files]


def upload(s3, folder, files):
    planned = prepare_upload(folder, files)
    target = f"{UPLOADS}{folder.strip()}/"
    existing_folders, existing_files = list_folder(s3, target)
    if existing_folders or existing_files:
        raise UploadError(f"s3://{BUCKET}/{target} already has files. Choose a new folder name.")
    for key, data in planned:
        s3.put_object(Bucket=BUCKET, Key=key, Body=data)
    return target, [key for key, _ in planned]


# ---------- the page ----------
def _size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def _log(what, error):
    """AWS's own message can hold the account number, so it goes to the app's console, never the page."""
    print(f"s3_browser: {what}: {error}", file=sys.stderr)


def listing(s3, prefix):
    if not prefix.startswith(READABLE):                      # the top: only input/ and results/ can be opened
        folders, files = list(READABLE), []
        prefix = ""
    else:
        try:
            folders, files = list_folder(s3, prefix)
        except Exception as e:                               # no credentials, no access, no network
            _log(f"listing {prefix}", e)
            return html.P(f"Could not list {prefix}. Check that the app has the platform's AWS access.",
                          className="error")
    crumbs = [html.Button(BUCKET, id={"type": "s3-open", "prefix": ""}, n_clicks=0, className="link")]
    walked = ""
    for part in [p for p in prefix.split("/") if p]:
        walked += part + "/"
        crumbs += [" / ", html.Button(part, id={"type": "s3-open", "prefix": walked}, n_clicks=0, className="link")]
    rows = [html.Tr([html.Td(html.Button("📁 " + f[len(prefix):], id={"type": "s3-open", "prefix": f},
                                         n_clicks=0, className="link")), html.Td(""), html.Td(""), html.Td("")])
            for f in folders]
    rows += [html.Tr([html.Td(f["key"][len(prefix):]), html.Td(_size(f["size"])), html.Td(f["modified"]),
                      html.Td(html.Button("Download", id={"type": "s3-get", "key": f["key"]}, n_clicks=0)
                              if f["key"].startswith(READABLE) else "")])
             for f in files]
    if not rows:
        rows = [html.Tr(html.Td("This folder is empty.", colSpan=4))]
    return html.Div([
        html.P(crumbs),
        html.Table([html.Thead(html.Tr([html.Th("Name"), html.Th("Size"), html.Th("Modified (UTC)"), html.Th("")])),
                    html.Tbody(rows)], className="s3-table"),
    ])


def page(make_page, make_note):
    return make_page(
        "S3 data",
        make_note(f"The input/ and results/ folders of s3://{BUCKET}/. Click a folder to open it, and Download to save a file. "
                  f"Uploads go to input/uploads/; give that folder to the New run form as its input."),
        dcc.Store(id="s3-prefix", data=START),
        dcc.Download(id="s3-download"),
        html.Div(id="s3-listing"),
        html.H3("Upload a samplesheet with its files"),
        html.P("Choose one samplesheet (.csv) and every FASTQ it lists. They are stored at the paths the samplesheet "
               "gives, under the new folder."),
        html.Label(["Folder name ", dcc.Input(id="s3-folder", type="text", placeholder="my-run-1")]),
        dcc.Upload(id="s3-files", multiple=True, max_size=200 * 1024 * 1024,
                   children=html.Div(["Drag files here, or ", html.A("choose files")]),
                   style={"border": "1px dashed #888", "padding": "16px", "margin": "8px 0", "textAlign": "center"}),
        html.Div(id="s3-chosen"),
        html.Button("Upload", id="s3-upload", n_clicks=0),
        html.Div(id="s3-upload-status"),
    )


@callback(Output("s3-prefix", "data"), Input({"type": "s3-open", "prefix": ALL}, "n_clicks"),
          prevent_initial_call=True)
def on_open(clicks):
    if not ctx.triggered_id or not any(clicks):          # a redraw, not a click
        return no_update
    return ctx.triggered_id["prefix"]


@callback(Output("s3-listing", "children"), Input("s3-prefix", "data"), Input("s3-upload-status", "children"))
def on_show(prefix, _status):
    return listing(client(), START if prefix is None else prefix)


@callback(Output("s3-download", "data"), Input({"type": "s3-get", "key": ALL}, "n_clicks"), prevent_initial_call=True)
def on_download(clicks):
    if not ctx.triggered_id or not any(clicks):
        return no_update
    key = ctx.triggered_id["key"]
    try:
        return dcc.send_bytes(download(client(), key), posixpath.basename(key))
    except Exception as e:
        _log(f"downloading {key}", e)
        return no_update


@callback(Output("s3-chosen", "children"), Input("s3-files", "filename"))
def on_choose(names):
    return f"Chosen: {', '.join(names)}" if names else ""


def _decode(contents):
    return base64.b64decode(contents.split(",", 1)[1])


@callback(Output("s3-upload-status", "children"), Input("s3-upload", "n_clicks"),
          State("s3-folder", "value"), State("s3-files", "contents"), State("s3-files", "filename"),
          prevent_initial_call=True)
def on_upload(_clicks, folder, contents, names):
    try:
        files = [(name, _decode(c)) for name, c in zip(names or [], contents or [])]
        target, keys = upload(client(), folder, files)
    except UploadError as e:
        return html.P(str(e), className="error")
    except Exception as e:                               # AWS refused, or no network
        _log(f"uploading to {folder}", e)
        return html.P("The upload failed. Check that the app has the platform's AWS access, or ask the AWS host.",
                      className="error")
    return html.P(f"Uploaded {len(keys)} files to s3://{BUCKET}/{target}. Use that folder as the input on New run.")
