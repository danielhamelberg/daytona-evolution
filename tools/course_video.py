"""Encode a single manifest-bound, uniformly sampled native run without cuts."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from PIL import Image

from capture_course import digest


def encode_capture(capture, output, mode="custom"):
    manifest_path = capture / "capture.json"
    manifest = json.loads(manifest_path.read_text())
    frames = manifest.get("continuous_frames", [])
    if (len(frames) < 2 or any(type(frame) is not int or frame < 1 for frame in frames)
            or frames[1] <= frames[0]
            or any(second - first != frames[1] - frames[0] for first, second in zip(frames, frames[1:]))):
        raise ValueError("Video requires one uniform native frame interval")
    paths = [capture / mode / f"frame_{frame:06}.png" for frame in frames]
    if any(not path.is_file() for path in paths):
        raise ValueError("Continuous capture has missing frames")
    runs = [run for run in manifest.get("runs", []) if run.get("mode") == mode and run.get("exit_code") == 0]
    if len(runs) != 1:
        raise ValueError("Video requires one successfully captured native run")
    if runs[0].get("outputs_verified") is not True:
        raise ValueError("Video requires a run with verified native outputs")
    trace = capture / mode / "cars.csv"
    if not trace.is_file() or digest(trace) != runs[0].get("trace_sha256"):
        raise ValueError("Native trace differs from the verified capture")
    hashes = runs[0]["screenshots"]
    chain = hashlib.sha256()
    dimensions = None
    for frame, path in zip(frames, paths):
        checksum = digest(path)
        if checksum != hashes.get(path.name):
            raise ValueError("Captured frame differs from the original run manifest")
        chain.update(f"{frame}:{checksum}\n".encode())
        with Image.open(path) as picture:
            if dimensions is None:
                dimensions = picture.size
            if picture.size != dimensions:
                raise ValueError("Capture dimensions changed within one run")
    if output.exists() or output.with_suffix(".json").exists():
        raise ValueError("Video output already exists")
    import imageio_ffmpeg
    fps = 57.524160 / (frames[1] - frames[0])
    writer = imageio_ffmpeg.write_frames(str(output), dimensions, fps=fps, codec="libx264",
                                       pix_fmt_out="yuv420p", quality=8, macro_block_size=1)
    writer.send(None)
    try:
        for path in paths:
            with Image.open(path) as picture:
                writer.send(picture.convert("RGB").tobytes())
    finally:
        writer.close()
    inspection = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(output),
                                 "-map", "0:v:0", "-progress", "pipe:1", "-f", "null", "-"],
                                check=True, capture_output=True, text=True)
    decoded = [int(line.split("=", 1)[1]) for line in inspection.stdout.splitlines() if line.startswith("frame=")]
    if not decoded or decoded[-1] != len(frames):
        raise ValueError("Encoded video did not preserve the complete captured frame count")
    report = {"scope": "One continuous uniformly sampled native run, no cuts, interpolation or stitched fragments",
              "capture_manifest_sha256": digest(manifest_path), "video_sha256": digest(output), "trace_sha256": digest(trace),
              "ordered_frame_hash_chain": chain.hexdigest(), "frame_count": len(frames), "decoded_frame_count": decoded[-1],
              "first_native_frame": frames[0], "last_native_frame": frames[-1], "stride": frames[1] - frames[0],
              "frames_per_second": fps, "input_only_driver": manifest.get("input_only_driver", False),
              "audio": False, "limitations": "Native lap/continuity verifier and visual inspection remain separate gates; private footage only"}
    output.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(encode_capture(args.capture, args.output), indent=2))


if __name__ == "__main__":
    main()
