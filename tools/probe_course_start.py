"""Diagnostic-only shared rolling-start timer experiment in a private native ROM copy."""

import argparse
import hashlib
import json
import struct
from pathlib import Path

from course_compile import compile_course
from course_inspect import load_crom
from package_course import package


TIMERS = ((0x6AEBDC, 627), (0x6AEBE0, 610))


def extend_timers(crom, delay):
    if not isinstance(delay, int) or not 1 <= delay <= 1800:
        raise ValueError("Diagnostic delay must be 1..1800 native frames")
    result = bytearray(crom)
    for offset, expected in TIMERS:
        if struct.unpack_from(">I", crom, offset)[0] != expected:
            raise ValueError("Rolling-start timer source is not the verified original table")
        struct.pack_into(">I", result, offset, expected + delay)
    return bytes(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--original-crom", type=Path, required=True)
    parser.add_argument("--delay", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = json.loads((args.package / "course-build.json").read_text())
    crom, _, _ = compile_course(load_crom(args.original_crom, "daytona2"), report["design"])
    if hashlib.sha256(crom).hexdigest() != report["region_sha256"]["crom"]:
        raise ValueError("Current compiler does not reproduce the source package CROM")
    changed = extend_timers(crom, args.delay)
    revisions = package(args.package / "daytona2.zip", {"crom": changed}, args.output, args.package / "games.xml")
    report["status"] = "Diagnostic shared intro timer experiment; not a course-scoped release patch"
    report["timer_experiment"] = {"source_package": str(args.package.resolve()), "extra_frames": args.delay,
                                  "changes": [{"crom_offset": offset, "original": value, "new": value + args.delay}
                                              for offset, value in TIMERS],
                                  "limitations": "Shared forward/reverse timer table; may affect other courses. "
                                                 "Does not modify physics, positions, laps or checkpoints."}
    report["timer_changed_chips"] = revisions
    report["region_sha256"]["crom"] = hashlib.sha256(changed).hexdigest()
    (args.output / "course-build.json").write_text(json.dumps(report, indent=2) + "\n")
    (args.output / "EXPERIMENTAL.txt").write_text(report["status"] + "\nDo not redistribute ROM-derived output.\n")
    print(f"Created shared timer diagnostic with {args.delay} extra native frames")


if __name__ == "__main__":
    main()
