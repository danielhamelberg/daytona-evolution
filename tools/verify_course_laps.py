"""Check continuous full-route travel and original-game lap credit in recorded player telemetry."""

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path


def inspect_laps(rows, segment_count=192):
    crossings = [index for index in range(1, len(rows))
                 if int(rows[index - 1]["segment"]) > segment_count - 8 and int(rows[index]["segment"]) < 8]
    if rows and all(rows[0].get(key) == "0" for key in ("segment", "raw_laps", "credited_laps", "player_credited_laps", "sequence_segment")):
        crossings.insert(0, 0)
    laps = []
    for start, finish in zip(crossings, crossings[1:]):
        samples = rows[start:finish + 1]
        steps, distances, issues = [], [], set()
        for previous, current in zip(samples, samples[1:]):
            elapsed = int(current["frame"]) - int(previous["frame"])
            delta = (int(current["segment"]) - int(previous["segment"])) % segment_count
            steps.append(delta if delta <= segment_count // 2 else delta - segment_count)
            distance = math.hypot(float(current["x"]) - float(previous["x"]),
                                  float(current["z"]) - float(previous["z"]))
            distances.append(distance)
            speed = max(abs(float(previous["speed"])), abs(float(current["speed"])))
            if elapsed != 6:
                issues.add("Missing or irregular six-frame telemetry")
            if not math.isfinite(distance) or distance > speed * elapsed + 1.5:
                issues.add("Position discontinuity exceeds sampled speed allowance")
            if int(current["credited_laps"]) - int(previous["credited_laps"]) not in (0, 1):
                issues.add("Native credited counter discontinuity")
        if sum(steps) != segment_count or max(map(abs, steps)) > 4:
            issues.add("Not one continuous net-forward traversal of the complete segment loop")
        for field in ("credited_laps", "raw_laps", "player_credited_laps"):
            if int(samples[-1][field]) - int(samples[0][field]) != 1:
                issues.add(f"Expected exactly one native increment: {field}")
        if any(row["credited_laps"] != row["player_credited_laps"] for row in samples):
            issues.add("Car/global credited counters disagree")
        if samples[-2]["checkpoint_mask"] != samples[-2]["checkpoint_required"]:
            issues.add("Native checkpoint mask incomplete before crossing")
        if any(not all(math.isfinite(float(row[axis])) for axis in ("x", "y", "z", "speed"))
               or float(row["y"]) < -5 or not 0 <= int(row["surface"]) < 1623 for row in samples):
            issues.add("Invalid sampled car position, speed or surface")
        laps.append({"start_frame": int(samples[0]["frame"]), "end_frame": int(samples[-1]["frame"]),
                     "credited_before": int(samples[0]["credited_laps"]), "credited_after": int(samples[-1]["credited_laps"]),
                     "forward_segment_steps": sum(max(step, 0) for step in steps),
                     "backward_segment_steps": -sum(min(step, 0) for step in steps),
                     "net_segment_steps": sum(steps), "maximum_segment_step": max(map(abs, steps)),
                     "sampled_distance": sum(distances), "maximum_position_step": max(distances),
                     "samples": len(samples), "passed": not issues, "issues": sorted(issues)})
    return laps


def finish_evidence(rows, laps):
    keys = ("required_laps", "race_clock", "finish_flag", "credited_laps", "player_credited_laps")
    for row in rows:
        if any(row.get(key) is None for key in keys):
            continue
        required = int(row["required_laps"])
        if (required > 0 and int(row["finish_flag"]) == -1 and int(row["race_clock"]) > 0
                and int(row["credited_laps"]) == required == int(row["player_credited_laps"])
                and sum(lap["passed"] for lap in laps) >= required):
            return {"frame": int(row["frame"]), "required_laps": required,
                    "credited_laps": required, "race_clock_frames_remaining": int(row["race_clock"]),
                    "native_finish_flag": -1, "finished_with_time_remaining": True}
    return None


def select_player_samples(rows):
    selected = []
    for row in rows:
        if row.get("slot") != "-1" or row.get("course") != "1":
            continue
        if row.get("scene") in ("16", "17"):
            selected.append(row)
            continue
        if not selected:
            continue
        if row.get("scene") not in ("18", "19") or selected[-1].get("scene") != "17":
            break
        previous = selected[-1]
        keys = ("frame", "address", "required_laps", "credited_laps", "raw_laps", "player_credited_laps", "segment", "finish_flag", "race_clock")
        if any(row.get(key) is None or previous.get(key) is None for key in keys):
            break
        required = int(row["required_laps"])
        if (row["address"] == previous["address"] and int(row["frame"]) - int(previous["frame"]) == 6
                and required == int(previous["required_laps"]) and required > 0
                and int(previous["finish_flag"]) == 0 and int(row["finish_flag"]) == -1 and int(row["race_clock"]) > 0
                and 184 <= int(previous["segment"]) < 192 and 0 <= int(row["segment"]) < 8
                and all(int(row[field]) == required and int(previous[field]) == required - 1
                        for field in ("credited_laps", "raw_laps", "player_credited_laps"))):
            selected.append(row)
        break
    return selected


def verify(capture, mode):
    manifest = json.loads((capture / "capture.json").read_text())
    run = next(run for run in manifest["runs"] if run["mode"] == mode)
    if run["exit_code"] or not manifest["original_rom_unchanged"] or not manifest["seed_nvram_unchanged"]:
        raise ValueError("Capture failed or changed original ROM/NVRAM")
    trace = capture / mode / "cars.csv"
    with trace.open() as source:
        rows = list(csv.DictReader(source))
    if not rows or any(any(value is None for value in row.values()) for row in rows):
        raise ValueError("Incomplete trace")
    players = select_player_samples(rows)
    if not players or any("credited_laps" not in row for row in players):
        raise ValueError("Missing native lap telemetry")
    laps = inspect_laps(players)
    finish_rows = [row for row in rows if row["slot"] == "-1" and row["course"] == "1" and row["scene"] in ("17", "23")]
    finish_rows += [row for row in players if row["scene"] in ("18", "19")]
    return {"scope": "Continuous player route traversal plus native-game lap/checkpoint counters",
            "capture": str(capture.resolve()), "mode": mode, "trace_sha256": hashlib.sha256(trace.read_bytes()).hexdigest(),
            "binary_sha256": manifest["binary_sha256"], "input_only_driver": manifest.get("input_only_driver", False),
            "rom_sha256": manifest["custom_rom_sha256" if mode == "custom" else "original_rom_sha256"],
            "complete_laps": laps, "passed_laps": sum(lap["passed"] for lap in laps),
            "native_finish": finish_evidence(finish_rows, laps),
            "limitations": "Six-frame sampled continuity, not per-frame collision or visual proof. Initial partial travel "
                           "before the first start-line crossing is excluded unless the race begins at segment zero with zero native counters. "
                           "An immediate scene-18/19 finish crossing is included only with matching car, six-frame cadence and all terminal counters; normal lap continuity checks still apply. "
                           "Local backward segment steps are reported and subtracted from net progress; absolute steps remain limited to four and net travel must be one full loop. "
                           "Only the first continuous race episode is selected. Race completion is claimed only when native_finish is present. Does not verify AI, rolling start or resets."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--mode", choices=("baseline", "custom"), default="custom")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-finish", action="store_true")
    args = parser.parse_args()
    report = verify(args.capture, args.mode)
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print(f"{report['passed_laps']} continuous, natively credited complete laps; goal-wide validation remains separate")
    if args.require_finish:
        print("Native finish with time remaining:", report["native_finish"])
        return 0 if report["native_finish"] else 1
    return 0 if report["passed_laps"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
