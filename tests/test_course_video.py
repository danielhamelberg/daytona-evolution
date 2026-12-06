import json
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))


def test_video_rejects_nonuniform_or_missing_capture(tmp_path):
    from course_video import encode_capture
    (tmp_path / "custom").mkdir()
    (tmp_path / "capture.json").write_text(json.dumps({"continuous_frames": [10, 12, 16]}))
    with pytest.raises(ValueError, match="uniform"):
        encode_capture(tmp_path, tmp_path / "lap.mp4")
    (tmp_path / "capture.json").write_text(json.dumps({"continuous_frames": [10, 12, 14]}))
    with pytest.raises(ValueError, match="missing"):
        encode_capture(tmp_path, tmp_path / "lap.mp4")
    assert not (tmp_path / "lap.mp4").exists()


def test_video_encodes_all_frames_in_order_without_stitching(tmp_path):
    pytest.importorskip("imageio_ffmpeg")
    from course_video import encode_capture
    from capture_course import digest
    run = tmp_path / "custom"
    run.mkdir()
    hashes = {}
    for frame, color in zip((10, 12, 14), ("red", "green", "blue")):
        path = run / f"frame_{frame:06}.png"
        Image.new("RGB", (32, 32), color).save(path)
        hashes[path.name] = digest(path)
    trace = run / "cars.csv"
    trace.write_text("frame,slot,scene\n10,-1,17\n12,-1,17\n14,-1,17\n")
    (tmp_path / "capture.json").write_text(json.dumps({"continuous_frames": [10, 12, 14],
        "runs": [{"mode": "custom", "exit_code": 0, "screenshots": hashes,
                  "outputs_verified": True, "trace_sha256": digest(trace)}], "input_only_driver": True}))
    report = encode_capture(tmp_path, tmp_path / "lap.mp4")
    assert report["frame_count"] == report["decoded_frame_count"] == 3
    assert report["first_native_frame"] == 10 and report["last_native_frame"] == 14
    assert report["input_only_driver"] is True
    assert report["trace_sha256"] == digest(trace)
    assert (tmp_path / "lap.mp4").stat().st_size > 100


def test_video_rejects_rejected_run_and_changed_trace(tmp_path):
    from course_video import encode_capture
    from capture_course import digest
    run = tmp_path / "custom"
    run.mkdir()
    for frame in (10, 12):
        Image.new("RGB", (32, 32)).save(run / f"frame_{frame:06}.png")
    trace = run / "cars.csv"
    trace.write_text("original trace")
    record = {"mode": "custom", "exit_code": 0, "outputs_verified": False, "trace_sha256": digest(trace)}
    manifest = {"continuous_frames": [10, 12], "runs": [record]}
    (tmp_path / "capture.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="verified"):
        encode_capture(tmp_path, tmp_path / "rejected.mp4")
    record["outputs_verified"] = True
    (tmp_path / "capture.json").write_text(json.dumps(manifest))
    trace.write_text("changed trace")
    with pytest.raises(ValueError, match="trace"):
        encode_capture(tmp_path, tmp_path / "changed.mp4")
