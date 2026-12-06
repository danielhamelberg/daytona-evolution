"""Summarize native car telemetry without treating segment wraps as verified laps."""

import argparse
import collections
import csv
import json
import math
from pathlib import Path


def native_lap_evidence(players):
    fields = ("credited_laps", "raw_laps", "sequence_segment", "checkpoint_mask",
              "checkpoint_required", "player_credited_laps")
    if not players or any(any(row.get(key) is None for key in fields) for row in players):
        return None
    events = []
    for previous, current in zip(players, players[1:]):
        delta = int(current["credited_laps"]) - int(previous["credited_laps"])
        if delta:
            events.append({"frame": int(current["frame"]), "segment": int(current["segment"]),
                           "credited_change": delta, **{key: int(current[key]) for key in fields}})
    return {"initial_credited_laps": int(players[0]["credited_laps"]),
            "final_credited_laps": int(players[-1]["credited_laps"]), "credit_events": events,
            "player_and_global_counters_agree": all(row["credited_laps"] == row["player_credited_laps"] for row in players),
            "limitations": "Native credited counter changes, not merely segment wraps. An initial partial lap can "
                           "also earn credit; confirm continuous full-course travel and the HUD before claiming a completed lap."}


def summarize(path):
    with path.open() as source:
        rows = list(csv.DictReader(source))
    if not rows or any(row.get("field_120") is None or any(value is None for value in row.values()) for row in rows):
        raise ValueError("Trace is empty, incomplete or still being written")
    live = [row for row in rows if row["course"] == "1" and row["scene"] in ("16", "17")]
    if not live:
        raise ValueError("Trace contains no native race scene")
    players = [row for row in live if row["slot"] == "-1"]
    opponents = collections.defaultdict(list)
    for row in live:
        if row["slot"] != "-1":
            opponents[row["address"]].append(row)
    wraps = {address: sum(int(first["segment"]) > 170 and int(second["segment"]) < 20
                          for first, second in zip(samples, samples[1:]))
             for address, samples in opponents.items()}
    fields = ("frame", "address", "x", "y", "z", "speed", "segment", "surface", "race_flag")
    return {
        "trace": str(path.resolve()), "first_race_frame": int(live[0]["frame"]),
        "last_race_frame": int(live[-1]["frame"]), "opponent_addresses": len(opponents),
        "opponent_segment_wrap_counts": dict(collections.Counter(wraps.values())),
        "opponent_wraps_by_address": wraps,
        "player_first": {key: players[0][key] for key in fields} if players else None,
        "player_last": {key: players[-1][key] for key in fields} if players else None,
        "native_lap_evidence": native_lap_evidence(players),
        "nonfinite_positions": sum(not all(math.isfinite(float(row[axis])) for axis in ("x", "y", "z")) for row in live),
        "below_minus_five": sum(float(row["y"]) < -5 for row in live),
        "surface_indices_outside_beginner": sum(int(row["surface"]) >= 1623 for row in live),
        "limitations": "Opponent segment wraps are not verified native lap counts. Consult capture.json for input automation. "
                       "race_flag is recorded but not used as a race filter; it can remain zero on a modified course.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = {mode: summarize(args.capture / mode / "cars.csv") for mode in ("baseline", "custom")}
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    for mode, summary in report.items():
        print(mode, "start segment", summary["player_first"]["segment"],
              "opponent wraps", summary["opponent_segment_wrap_counts"])


if __name__ == "__main__":
    main()
