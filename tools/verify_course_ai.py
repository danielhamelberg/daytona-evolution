"""Audit native rolling-start state and continuous opponent laps without counting retired-car cleanup thresholds."""

import argparse
import collections
import csv
import hashlib
import json
import math
from pathlib import Path

from verify_course_laps import verify


NORMAL_TASK = 0x28A7C
RETIRED_TASK = 0x28834


def inspect_ai_laps(rows, segment_count=192):
    crossings = [index for index in range(1, len(rows))
                 if int(rows[index - 1]["segment"]) > segment_count - 12 and int(rows[index]["segment"]) < 12]
    laps = []
    for start, end in zip(crossings, crossings[1:]):
        samples = rows[start:end + 1]
        issues, steps = set(), []
        for previous, current in zip(samples, samples[1:]):
            elapsed = int(current["frame"]) - int(previous["frame"])
            step = (int(current["segment"]) - int(previous["segment"])) % segment_count
            steps.append(step)
            distance = math.dist([float(previous[axis]) for axis in ("x", "y", "z")],
                                 [float(current[axis]) for axis in ("x", "y", "z")])
            speed = max(abs(float(previous["speed"])), abs(float(current["speed"])))
            if elapsed != 6 or not math.isfinite(distance) or distance > speed * elapsed + 1.5:
                issues.add("Missing telemetry or position discontinuity")
            for key in ("raw_laps", "credited_laps"):
                if int(current[key]) - int(previous[key]) not in (0, 1):
                    issues.add("Native counter discontinuity")
        if sum(steps) != segment_count or max(steps) > 4:
            issues.add("Not one continuous forward course traversal")
        if any(int(row["task"]) != NORMAL_TASK for row in samples):
            issues.add("Opponent left its normal driving task")
        if any(row["credited_laps"] != row["raw_laps"] for row in samples):
            issues.add("Opponent credited/raw counters disagree")
        for key in ("raw_laps", "credited_laps"):
            if int(samples[-1][key]) - int(samples[0][key]) != 1:
                issues.add("Expected one native lap increment")
        if any(not all(math.isfinite(float(row[axis])) for axis in ("x", "y", "z", "speed"))
               or float(row["y"]) < -5 or not 0 <= int(row["surface"]) < 1623 for row in samples):
            issues.add("Invalid sampled position, speed or surface")
        laps.append({"start_frame": int(samples[0]["frame"]), "end_frame": int(samples[-1]["frame"]),
                     "credited_before": int(samples[0]["credited_laps"]), "credited_after": int(samples[-1]["credited_laps"]),
                     "forward_segment_steps": sum(steps), "passed": not issues, "issues": sorted(issues)})
    return laps


def audit(capture):
    player = verify(capture, "custom")
    trace = capture / "custom/cars.csv"
    with trace.open() as source:
        rows = list(csv.DictReader(source))
    race = [row for row in rows if row["course"] == "1" and row["scene"] == "17"]
    first_frame = min(int(row["frame"]) for row in race)
    first_rows = [row for row in race if int(row["frame"]) == first_frame]
    first_player = next(row for row in first_rows if row["slot"] == "-1")
    opponents = collections.defaultdict(list)
    for row in race:
        if row["slot"] != "-1":
            opponents[row["address"]].append(row)
    starting_grid = {row["address"]: int(row["task"]) for row in first_rows if row["slot"] != "-1"}
    reports = {address: {"laps": inspect_ai_laps(samples),
                         "first_race_retirement": next((int(row["frame"]) for row in samples
                                                        if int(row["task"]) == RETIRED_TASK), None)}
               for address, samples in opponents.items()}
    intro_retirements, normal_seen = {}, set()
    for row in rows:
        if row["course"] != "1" or row["scene"] != "15" or row["slot"] == "-1":
            continue
        address = row["address"]
        if int(row["task"]) == NORMAL_TASK:
            normal_seen.add(address)
        elif int(row["task"]) == RETIRED_TASK and address in normal_seen:
            intro_retirements.setdefault(address, int(row["frame"]))
    zeroed_start = all(first_player[key] == "0" for key in
                       ("segment", "raw_laps", "credited_laps", "player_credited_laps", "sequence_segment"))
    complete_opponents = sum(any(lap["passed"] for lap in report["laps"]) for report in reports.values())
    grid_normal = len(starting_grid) == 39 and all(task == NORMAL_TASK for task in starting_grid.values())
    passed = grid_normal and not intro_retirements and zeroed_start and complete_opponents == 39 and player["native_finish"] is not None
    return {"scope": "Native starting grid, player full race and at least one sampled complete normal-task lap per opponent",
            "capture": str(capture.resolve()), "trace_sha256": hashlib.sha256(trace.read_bytes()).hexdigest(),
            "passed": passed, "first_race_frame": first_frame, "player_zeroed_start_line": zeroed_start,
            "all_39_start_in_normal_task": grid_normal, "intro_retirements_after_normal_driving": intro_retirements,
            "opponents_with_complete_normal_lap": complete_opponents, "opponents": reports,
            "native_player_finish": player["native_finish"],
            "limitations": "Six-frame sampled evidence; native AI lap counters are not the player's checkpoint masks. "
                           "Later crashes/retirements remain reported, not hidden. Does not verify human controls or all settings."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.capture)
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print("Opponents with complete normal-task laps:", report["opponents_with_complete_normal_lap"])
    print("Native grid and race audit:", "PASS" if report["passed"] else "FAIL")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
