
#!/usr/bin/env python3

import argparse
import json
import os
import re
from pathlib import Path


PLACEHOLDERS = (
    "ECR_IMAGE_URI",
    "EXECUTION_ROLE_ARN",
    "JOB_ROLE_ARN",
    "AWS_REGION",
    "RELEASE_TAG",
    "SMOKE_REFERENCE_KEY",
    "GIT_COMMIT_SHA",
)

def get_replacements():
    replacements = {}

    for name in PLACEHOLDERS:
        value = os.environ.get(name)

        if not value:
            raise ValueError(
                f"Required environment variable is missing: {name}"
            )

        replacements[name] = value

    return replacements


def render(value, replacements):
    if isinstance(value, dict):
        return {
            key: render(item, replacements)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [
            render(item, replacements)
            for item in value
        ]

    if isinstance(value, str):
        for placeholder, replacement in replacements.items():
            value = value.replace(placeholder, replacement)

    return value


def main():
    parser = argparse.ArgumentParser(
        description="Render an AWS Batch job definition template."
    )

    parser.add_argument(
        "--template",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--output",
        required=True,
        type=Path,
    )

    args = parser.parse_args()

    try:
        replacements = get_replacements()

        with args.template.open() as file:
            template = json.load(file)

        rendered = render(template, replacements)

        rendered_json = json.dumps(
            rendered,
            indent=4,
        )

        for placeholder in PLACEHOLDERS:
            if re.search(
                rf"\b{re.escape(placeholder)}\b",
                rendered_json,
            ):
                raise ValueError(
                    f"Unresolved placeholder: {placeholder}"
                )

        args.output.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        with args.output.open("w") as file:
            file.write(rendered_json + "\n")

        print("PASS: Batch job definition rendered")
        print(f"Output file: {args.output}")

    except (OSError, ValueError) as error:
        parser.exit(1, f"ERROR: {error}\n")


if __name__ == "__main__":
    main()
