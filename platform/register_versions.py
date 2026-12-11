#!/usr/bin/env python3
"""SCRUM-76: Register released pipeline versions in the platform database."""

import argparse
import re

from db import connect, database_path


def register_version(
    con, name, title, repository, version,
    git_tag, image_tag, job_definition
):
    """Register a pipeline and version without changing existing IDs."""

    con.execute("""
        INSERT INTO pipelines (name, title, ecr_repository)
        VALUES (?, ?, ?)
        ON CONFLICT(name) DO NOTHING
    """, (name, title, repository))

    pipeline_id = con.execute("""
        SELECT pipeline_id
        FROM pipelines
        WHERE name = ?
    """, (name,)).fetchone()[0]

    con.execute("""
        INSERT INTO pipeline_versions (
            pipeline_id, version, git_tag,
            image_tag, job_definition
        )
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(pipeline_id, version) DO UPDATE SET
            git_tag = excluded.git_tag,
            image_tag = excluded.image_tag,
            job_definition = excluded.job_definition
    """, (
        pipeline_id,
        version,
        git_tag,
        image_tag,
        job_definition,
    ))

    return con.execute("""
        SELECT version_id
        FROM pipeline_versions
        WHERE pipeline_id = ? AND version = ?
    """, (pipeline_id, version)).fetchone()[0]


def register_depth_setting(con, version_id):
    """Register the configurable rarefaction depth for 16S BV 1.1.0."""

    con.execute("""
        INSERT INTO version_settings (
            version_id, name, label, value_type,
            default_value, min_value, max_value, step
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(version_id, name) DO UPDATE SET
            label = excluded.label,
            value_type = excluded.value_type,
            default_value = excluded.default_value,
            min_value = excluded.min_value,
            max_value = excluded.max_value,
            step = excluded.step
    """, (
        version_id,
        "rarefaction_depth",
        "Rarefaction depth (assigned reads per swab)",
        "integer",
        "10000",
        1000,
        20000,
        1000,
    ))


def register_versions(db_path, job_16s, job_variant):
    """Register available pipeline versions in a single transaction."""

    con = connect(db_path)

    try:
        with con:
            version_16s_old = register_version(
                con,
                name="16s-bv",
                title="16S BV",
                repository="16s-bv-pipeline",
                version="1.0.0",
                git_tag="v1.0.0",
                image_tag="v1.0.0",
                job_definition="16s-bv-pipeline:1",
            )

            version_16s = None

            if job_16s:
                version_16s = register_version(
                    con,
                    name="16s-bv",
                    title="16S BV",
                    repository="16s-bv-pipeline",
                    version="1.1.0",
                    git_tag="v1.1.0",
                    image_tag="v1.1.0",
                    job_definition=job_16s,
                )

                register_depth_setting(con, version_16s)

            version_variant = register_version(
                con,
                name="variant-call",
                title="Germline variant calling",
                repository="variant-call",
                version="1.0.1",
                git_tag="variant-call-v1.0.1",
                image_tag="1.0.1",
                job_definition=job_variant,
            )

        print(f"Database: {db_path}")

        print(f"Registered 16s-bv 1.0.0 (version ID: {version_16s_old})")
        print("  Job definition: 16s-bv-pipeline:1")
        print("  Rarefaction depth: fixed at 10000")

        if version_16s is not None:
            print(f"Registered 16s-bv 1.1.0 (version ID: {version_16s})")
            print(f"  Job definition: {job_16s}")
            print("  Rarefaction depth: 10000 (1000-20000, step 1000)")
        else:
            print("Skipped 16s-bv 1.1.0 registration: no job definition provided.")

        print(f"Registered variant-call 1.0.1 (version ID: {version_variant})")
        print(f"  Job definition: {job_variant}")

        print("Pipeline version registration complete.")

    finally:
        con.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "db_path",
        nargs="?",
        default=str(database_path()),
        help="Path to the platform SQLite database",
    )

    parser.add_argument(
        "--16s-job-definition",
        dest="job_16s",
        default=None,
        help="16S v1.1.0 job definition (optional until deployed)",
    )

    parser.add_argument(
        "--variant-job-definition",
        dest="job_variant",
        default="variant-call:3",
        help="Variant-call v1.0.1 job definition",
    )

    args = parser.parse_args()

    if args.job_16s and not re.fullmatch(
        r"16s-bv-pipeline:[1-9]\d*", args.job_16s
    ):
        parser.error("Expected 16s-bv-pipeline:<revision>")

    if args.job_16s == "16s-bv-pipeline:1":
        parser.error("Revision 1 runs v1.0.0, not v1.1.0")

    if not re.fullmatch(r"variant-call:[1-9]\d*", args.job_variant):
        parser.error("Expected variant-call:<revision>")

    register_versions(
        args.db_path,
        args.job_16s,
        args.job_variant,
    )


if __name__ == "__main__":
    main()