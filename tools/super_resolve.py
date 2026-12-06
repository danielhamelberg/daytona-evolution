#!/usr/bin/env python3
"""Run pinned Real-ESRGAN weights locally on reusable assets, never live frames."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image
import torch
from spandrel import ImageModelDescriptor, ModelLoader

ROOT = Path(__file__).resolve().parents[1]
MODELS = {
    "general": ("RealESRGAN_x4plus", "4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1",
                "https://huggingface.co/amd/realesrgan-x4plus"),
    "illustration": ("RealESRGAN_x4plus_anime_6B", "f872d837d3c90ed2e05227bed711af5671a6fd1c9f7d7e91c911a61f155e99da",
                     "https://huggingface.co/amd/realesrgan-x4plus-anime-6b"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("mps", "cpu"), default="mps")
    parser.add_argument("--model", choices=tuple(MODELS), default="general")
    args = parser.parse_args()
    model_name, expected_sha, model_source = MODELS[args.model]
    weights = ROOT / "models" / (model_name + ".pth")
    if hashlib.sha256(weights.read_bytes()).hexdigest() != expected_sha:
        raise ValueError("Model checksum differs from the verified upstream release")
    state = torch.load(weights, map_location="cpu", weights_only=True)
    model = ModelLoader().load_from_state_dict(state)
    if not isinstance(model, ImageModelDescriptor):
        raise TypeError("Expected an image model")
    model = model.to(args.device).eval()
    args.output.mkdir(parents=True, exist_ok=True)
    report = []
    for path in args.sources:
        source = Image.open(path).convert("RGBA")
        if max(source.size) > 512:
            raise ValueError("This asset runner limits native inputs to 512px per side")
        started = time.monotonic()
        rgb = np.asarray(source.convert("RGB"), dtype=np.float32) / 255
        tensor = torch.from_numpy(rgb.transpose(2, 0, 1).copy()).unsqueeze(0).to(args.device)
        with torch.inference_mode():
            prediction = model(tensor).clamp(0, 1).squeeze(0).permute(1, 2, 0).cpu().numpy()
        result = Image.fromarray(np.rint(prediction * 255).astype(np.uint8)).convert("RGBA")
        result.putalpha(source.getchannel("A").resize(result.size, Image.Resampling.NEAREST))
        destination = args.output / path.name
        result.save(destination)
        elapsed = time.monotonic() - started
        report.append({"source": str(path), "output": str(destination), "seconds": elapsed,
                       "native_size": list(source.size), "output_size": list(result.size),
                       "alpha": "exact nearest-scaled original", "device": args.device})
        print(f"{path.name}: {elapsed:.2f}s", flush=True)
    (args.output / "model-report.json").write_text(json.dumps({
        "model": model_name, "sha256": expected_sha,
        "weights_source": model_source,
        "upstream": "https://github.com/xinntao/Real-ESRGAN",
        "torch": torch.__version__, "assets": report,
        "limitations": "May invent or oversmooth detail. Does not recover ground truth. "
                        "Results require visual inspection; not used to rewrite HUD text.",
    }, indent=2) + "\n")


if __name__ == "__main__":
    main()
