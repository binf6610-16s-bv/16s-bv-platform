"""The variant-call results page, on a small made-up VCF and on the real aws-run/ VCF in the repository.

    python3 -m unittest discover -s platform/tests -v
"""
import gzip
import importlib.util
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

PLATFORM = Path(__file__).resolve().parents[1]
REAL_RUN = PLATFORM.parent / "variant-call" / "aws-run"
sys.path.insert(0, str(PLATFORM))
from panels import variant_call  # noqa: E402

HAS_DASH = all(importlib.util.find_spec(m) for m in ("dash", "plotly"))

VCF = "\n".join([
    "##fileformat=VCFv4.2",
    "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tNA1\tNA2",
    "chr1\t100\t.\tA\tG\t50\tPASS\t.\tGT\t0/1\t1/1",      # transition
    "chr1\t200\t.\tA\tC\t60\tPASS\t.\tGT\t0/0\t0/1",      # transversion
    "chr1\t300\t.\tC\tT\t70\tPASS\t.\tGT:DP\t1|1:9\t./.:0",  # transition, phased, one missing
    "chr1\t400\t.\tAT\tA\t5\tQD2\t.\tGT\t0/1\t0/1",       # indel, filtered
    "chr1\t500\t.\tG\tA,T\t40\tPASS\t.\tGT\t1/2\t0/0",    # multi-allelic SNP
]) + "\n"


def database(vcf_path, manifest_path):
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript((PLATFORM / "schema.sql").read_text())
    db.execute("INSERT INTO pipelines (pipeline_id, name, title, ecr_repository) VALUES (1, 'variant-call', 'Variant calling', 'variant-call')")
    db.execute("INSERT INTO pipeline_versions (version_id, pipeline_id, version, git_tag, image_tag, job_definition) "
               "VALUES (1, 1, '1.0.0', 'variant-call-v1.0.0', '1.0.0', 'variant-call:1')")
    db.execute("INSERT INTO runs (run_id, version_id, input_uri, samplesheet_uri) VALUES (1, 1, 's3://b/i/', 's3://b/i/s.csv'), "
               "(2, 1, 's3://b/i/', 's3://b/i/s.csv')")
    db.executemany("INSERT INTO run_files VALUES (1, ?, ?)", [("vcf", str(vcf_path)), ("manifest", str(manifest_path)),
                                                                ("multiqc", "s3://b/r/multiqc.html")])
    return db


class MadeUpVcf(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        self.vcf, self.manifest = d / "cohort.filtered.vcf.gz", d / "manifest.json"
        self.vcf.write_bytes(gzip.compress(VCF.encode()))
        self.manifest.write_text(json.dumps({"pipeline": {"version": "1.0.0", "git_sha": "abc1234def"}}))
        self.db = database(self.vcf, self.manifest)

    def test_links_come_from_run_files(self):
        self.assertEqual(variant_call.links(self.db, 1), {"vcf": str(self.vcf), "manifest": str(self.manifest)})
        self.assertEqual(variant_call.links(self.db, 2), {})

    def test_the_vcf_is_read(self):
        samples, sites = variant_call.parse_vcf(variant_call.read(str(self.vcf)))
        self.assertEqual(samples, ["NA1", "NA2"])
        self.assertEqual(list(sites["type"]), ["SNP", "SNP", "SNP", "indel", "SNP"])
        self.assertEqual(list(sites["filter"]), ["PASS", "PASS", "PASS", "QD2", "PASS"])

    def test_titv_counts_passing_biallelic_snps(self):
        _, sites = variant_call.parse_vcf(variant_call.read(str(self.vcf)))
        self.assertEqual(variant_call.titv(sites), 2.0, "A>G and C>T against A>C")

    def test_each_sample_calls_at_passing_sites(self):
        samples, sites = variant_call.parse_vcf(variant_call.read(str(self.vcf)))
        rows = variant_call.sample_summary(samples, sites).set_index("sample")
        self.assertEqual(tuple(rows.loc["NA1"]), (3, 2, 1), "0/1 and 1/2 het, 1|1 hom; 0/0 and the filtered indel not counted")
        self.assertEqual(tuple(rows.loc["NA2"]), (2, 1, 1), "1/1 and 0/1; ./. and 0/0 not counted")

    def test_the_manifest(self):
        self.assertEqual(variant_call.read_manifest(variant_call.read(str(self.manifest)))["pipeline"]["git_sha"], "abc1234def")
        self.assertEqual(variant_call.read_manifest(b"not json"), {})

    @unittest.skipUnless(HAS_DASH, "needs dash and plotly")
    def test_the_page_draws(self):
        variant_call.panel(self.db, 1)
        variant_call.panel(self.db, 2)


@unittest.skipUnless((REAL_RUN / "cohort.filtered.vcf.gz").exists(), "needs variant-call/aws-run/ in the repository")
class RealAwsRun(unittest.TestCase):
    def test_the_real_vcf_and_manifest(self):
        samples, sites = variant_call.parse_vcf((REAL_RUN / "cohort.filtered.vcf.gz").read_bytes())
        self.assertTrue(samples and len(sites) > 0)
        self.assertGreater(int((sites["filter"] == "PASS").sum()), 0)
        self.assertEqual(len(variant_call.sample_summary(samples, sites)), len(samples))
        ratio = variant_call.titv(sites)
        self.assertTrue(ratio is None or ratio > 0)
        manifest = variant_call.read_manifest((REAL_RUN / "manifest.json").read_bytes())
        self.assertIn("pipeline", manifest)
        print(f"\n  aws-run/: {len(samples)} samples, {len(sites)} sites, "
              f"{int((sites['filter'] == 'PASS').sum())} PASS, Ti/Tv {ratio}")


if __name__ == "__main__":
    unittest.main()
