"""Opt in to a host model bank only after verifying its local package bindings."""

import hashlib
import json


def model_environment(environment, package=None):
    output = dict(environment)
    output.pop("DAYTONA_COURSE_MODEL_BANK", None)
    if package is None:
        return output
    report = json.loads((package / "course-build.json").read_text())
    bank = report.get("model_bank")
    if bank is None:
        return output
    if bank.get("format") != "D2MBANK1" or bank.get("file") != "models.bin":
        raise ValueError("Unsupported course model bank declaration")
    for filename, key in (("models.bin", "sha256"), ("daytona2.zip", "archive_sha256"), ("games.xml", "database_sha256")):
        with (package / filename).open("rb") as source:
            checksum = hashlib.file_digest(source, "sha256").hexdigest()
        if checksum != bank.get(key):
            raise ValueError(f"Course model bank package hash mismatch: {filename}")
    output["DAYTONA_COURSE_MODEL_BANK"] = str((package / "models.bin").resolve())
    return output
