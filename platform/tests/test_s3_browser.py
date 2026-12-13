"""SCRUM-59: the S3 data page, against a stand-in for S3 (no AWS needed, like FakeBatch in test_submit.py).

    python3 -m unittest discover -s platform/tests -v
"""
import base64
import importlib.util
import sys
import unittest
from pathlib import Path

PLATFORM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLATFORM))

HAS_DASH = all(importlib.util.find_spec(m) for m in ("dash", "plotly", "pandas"))


class FakeS3:
    """Enough of boto3's S3 client for the page: list_objects_v2, get_object, put_object."""

    def __init__(self, objects=None, page_size=1000):
        self.objects = dict(objects or {})
        self.page_size = page_size
        self.puts = []

    def list_objects_v2(self, Bucket, Prefix="", Delimiter=None, ContinuationToken=None):
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        folders, files = [], []
        for key in keys:
            rest = key[len(Prefix):]
            if Delimiter and Delimiter in rest:
                folder = Prefix + rest.split(Delimiter)[0] + Delimiter
                if folder not in folders:
                    folders.append(folder)
            else:
                files.append(key)
        start = int(ContinuationToken or 0)
        chunk = files[start:start + self.page_size]
        page = {"CommonPrefixes": [{"Prefix": f} for f in folders] if start == 0 else [],
                "Contents": [{"Key": k, "Size": len(self.objects[k]), "LastModified": "2026-12-12 10:00:00"}
                             for k in chunk],
                "IsTruncated": start + self.page_size < len(files)}
        if page["IsTruncated"]:
            page["NextContinuationToken"] = str(start + self.page_size)
        return page

    def get_object(self, Bucket, Key):
        data = self.objects[Key]

        class Body:
            def read(self):
                return data
        return {"Body": Body()}

    def put_object(self, Bucket, Key, Body):
        self.puts.append(Key)
        self.objects[Key] = Body


SHEET = (b"sample_id,biosample,run,fastq_1,fastq_2,group,sample_type\n"
         b"s1,B,R,fastq/s1_1.fastq.gz,fastq/s1_2.fastq.gz,bv,Cervical swab\n")
FILES = [("samplesheet.csv", SHEET), ("s1_1.fastq.gz", b"R1"), ("s1_2.fastq.gz", b"R2")]


@unittest.skipUnless(HAS_DASH, "needs dash, plotly and pandas (platform/requirements.txt)")
class S3BrowserTest(unittest.TestCase):
    def setUp(self):
        import s3_browser
        self.s3b = s3_browser
        self.s3 = FakeS3({"input/smoke/samplesheet.csv": b"x", "input/smoke/fastq/a.fastq.gz": b"yy",
                          "results/smoke/v1.0.0/job/analysis/tests.tsv": b"test\tp\n", "README.txt": b"top"})

    def test_list_folders_and_files(self):
        folders, files = self.s3b.list_folder(self.s3, "")
        self.assertEqual(folders, ["input/", "results/"])
        self.assertEqual([f["key"] for f in files], ["README.txt"])
        folders, files = self.s3b.list_folder(self.s3, "input/smoke/")
        self.assertEqual(folders, ["input/smoke/fastq/"])
        self.assertEqual(files[0]["key"], "input/smoke/samplesheet.csv")

    def test_list_follows_pages(self):
        s3 = FakeS3({f"results/r/{i:03d}.tsv": b"x" for i in range(5)}, page_size=2)
        self.assertEqual(len(self.s3b.list_folder(s3, "results/r/")[1]), 5)

    def test_download_only_inside_input_and_results(self):
        self.assertEqual(self.s3b.download(self.s3, "results/smoke/v1.0.0/job/analysis/tests.tsv"), b"test\tp\n")
        with self.assertRaises(self.s3b.UploadError):
            self.s3b.download(self.s3, "README.txt")
        with self.assertRaises(self.s3b.UploadError):
            self.s3b.download(self.s3, "input/../secret")

    def test_upload_keeps_the_samplesheet_layout_under_uploads(self):
        target, keys = self.s3b.upload(self.s3, "my-run-1", FILES)
        self.assertEqual(target, "input/uploads/my-run-1/")
        self.assertEqual(sorted(keys), ["input/uploads/my-run-1/fastq/s1_1.fastq.gz",
                                        "input/uploads/my-run-1/fastq/s1_2.fastq.gz",
                                        "input/uploads/my-run-1/samplesheet.csv"])
        self.assertTrue(all(k.startswith("input/uploads/") for k in self.s3.puts))

    def test_upload_refuses_an_existing_folder(self):
        self.s3b.upload(self.s3, "run-a", FILES)
        with self.assertRaisesRegex(self.s3b.UploadError, "already has files"):
            self.s3b.upload(self.s3, "run-a", FILES)

    def test_upload_checks(self):
        bad = [
            ("../smoke", FILES, "folder a name"),
            ("ok", [], "Choose a samplesheet"),
            ("ok", FILES[1:], "exactly one samplesheet"),
            ("ok", FILES[:2], "s1_2.fastq.gz is listed"),
            ("ok", FILES + [("extra.fastq.gz", b"e")], "Not listed"),
            ("ok", [("samplesheet.csv", b"sample_id,group\ns1,bv\n")] + FILES[1:], "needs the columns"),
            ("ok", [("samplesheet.csv", SHEET.replace(b"fastq/s1_1", b"/etc/s1_1"))] + FILES[1:], "relative"),
        ]
        for folder, files, message in bad:
            with self.subTest(message=message):
                with self.assertRaisesRegex(self.s3b.UploadError, message):
                    self.s3b.upload(self.s3, folder, files)
        self.assertEqual(self.s3.puts, [])

    def test_upload_callback_reports_success_and_errors(self):
        self.s3b.client = lambda: self.s3
        encoded = [f"data:application/octet-stream;base64,{base64.b64encode(d).decode()}" for _, d in FILES]
        ok = self.s3b.on_upload(1, "run-b", encoded, [n for n, _ in FILES])
        self.assertIn("Uploaded 3 files to s3://s3-16s-bv-platform/input/uploads/run-b/", ok.children)
        failed = self.s3b.on_upload(1, "run-b", encoded, [n for n, _ in FILES])
        self.assertIn("already has files", failed.children)

    def test_errors_never_show_aws_text(self):
        secret = "User: arn:aws:iam::123456789012:user/16s-bv-platform-app is not authorized"

        class Broken:
            def list_objects_v2(self, **_):
                raise RuntimeError(secret)

            def put_object(self, **_):
                raise RuntimeError(secret)
        shown = self.s3b.listing(Broken(), "input/").children
        self.assertIn("Could not list input/", shown)
        self.assertNotIn("123456789012", shown)
        self.s3b.client = lambda: Broken()
        encoded = [f"data:x;base64,{base64.b64encode(d).decode()}" for _, d in FILES]
        failed = self.s3b.on_upload(1, "run-c", encoded, [n for n, _ in FILES]).children
        self.assertNotIn("123456789012", failed)

    def test_top_shows_input_and_results_without_listing_the_bucket(self):
        class NoRoot(FakeS3):
            def list_objects_v2(self, Bucket, Prefix="", **kw):
                if not Prefix.startswith(("input/", "results/")):
                    raise RuntimeError("AccessDenied")
                return super().list_objects_v2(Bucket, Prefix, **kw)
        s3 = NoRoot(self.s3.objects)
        top = str(self.s3b.listing(s3, ""))
        self.assertIn("'prefix': 'input/'", top)
        self.assertIn("'prefix': 'results/'", top)
        self.assertNotIn("README.txt", top)
        self.assertIn("'prefix': 'input/smoke/'", str(self.s3b.listing(s3, "input/")))

    def test_page_starts_at_input(self):
        self.assertIn("data='input/'", str(self.s3b.page(lambda title, *c: c, lambda t: t)))

    def test_listing_has_folder_and_download_buttons(self):
        text = str(self.s3b.listing(self.s3, "input/smoke/"))
        self.assertIn("'type': 's3-open', 'prefix': 'input/smoke/fastq/'", text)
        self.assertIn("'type': 's3-get', 'key': 'input/smoke/samplesheet.csv'", text)

    def test_app_serves_the_page(self):
        import app
        layout = str(app.s3_page(None))
        for part in ("s3-listing", "s3-upload", "s3-files", "input/uploads/"):
            self.assertIn(part, layout)


if __name__ == "__main__":
    unittest.main()
