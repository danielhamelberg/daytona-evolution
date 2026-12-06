#!/usr/bin/env python3
"""Catalogue Keisho dumps and condition imagegen detail for faithful replacements.

Creative image changes come from imagegen. This tool performs deterministic
format conversion, source-colour/alpha constraints, and compatibility checks.
It does not generate texture identities or modify game ROMs.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

NAME = re.compile(r"tex_([0-9a-fA-F]{16})(?:_([0-9a-fA-F]{7})(?:_(t|fx|r90|fy|r270|r180|at))?)?\.png\Z")
GAMES = {"daytona": 2, "daytona93": 2, "daytonas": 2, "daytonase": 2,
         "daytonam": 2, "daytonat": 2, "daytonata": 2, "daytonagtx": 2,
         "daytona2": 3, "dayto2pe": 3}

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def load(path):
    with Image.open(path) as im:
        im.load()
        if im.format != "PNG":
            raise ValueError(f"Expected a PNG: {path}")
        return im.convert("RGBA")

def identity(path, game=None):
    match = NAME.fullmatch(Path(path).name)
    if not match:
        raise ValueError(f"Not an original Keisho dump filename: {Path(path).name}")
    model = 2 if match[2] else 3
    if game and GAMES[game] != model:
        raise ValueError(f"Model {model} dump name does not match {game}")
    if match[2] and int(match[2][:3], 16) > 0x3ff:
        raise ValueError("Model 2 colour base exceeds 10 bits")
    return {"hash": match[1].lower(), "model": model,
            "colouring": match[2], "orientation": match[3] or "stored"}

def dump_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")

def block_mean(a, h, w, scale):
    return a.reshape(h, scale, w, scale, 3).mean(axis=(1, 3))

def expand(a, scale):
    return np.repeat(np.repeat(a, scale, axis=0), scale, axis=1)

def check(source, replacement, scale, mode="detail"):
    if mode not in ("detail", "material"):
        raise ValueError(f"Unknown preparation mode: {mode}")
    src = load(source)
    out = load(replacement)
    w, h = src.size
    if out.size != (w * scale, h * scale):
        raise ValueError(f"Replacement must be {w * scale}x{h * scale}; got {out.size}")
    if max(out.size) > 4064:
        raise ValueError("Keisho silently halves textures above 4064 pixels (4096 atlas minus gutters)")
    s = np.asarray(src, dtype=np.float32)
    r = np.asarray(out, dtype=np.float32)
    expected_alpha = expand(s[:, :, 3:4], scale)[:, :, 0]
    visible = s[:, :, 3] > 0
    error = block_mean(r[:, :, :3], h, w, scale) - s[:, :, :3]
    samples = error[visible]
    source_large = src.convert("RGB").resize(out.size, Image.Resampling.BICUBIC)
    broad_source = np.asarray(source_large.filter(ImageFilter.GaussianBlur(8 * scale)), dtype=np.float32)
    broad_result = np.asarray(out.convert("RGB").filter(ImageFilter.GaussianBlur(8 * scale)), dtype=np.float32)
    broad_samples = (broad_result - broad_source)[expected_alpha > 0]
    metrics = {
        "dimensions": list(out.size), "integer_scale": scale,
        "source_sha256": sha(source), "replacement_sha256": sha(replacement),
        "alpha_exact": bool(np.array_equal(r[:, :, 3], expected_alpha)),
        "source_cell_rgb_rmse": float(np.sqrt(np.mean(samples ** 2))) if samples.size else 0,
        "source_cell_rgb_max_error": float(np.max(np.abs(samples))) if samples.size else 0,
        "low_frequency_rgb_rmse": float(np.sqrt(np.mean(broad_samples ** 2))) if broad_samples.size else 0,
        "low_frequency_rgb_max_error": float(np.max(np.abs(broad_samples))) if broad_samples.size else 0,
        "preparation_mode": mode,
        "edge_mae_x": float(np.mean(np.abs(r[:, 0, :3] - r[:, -1, :3]))),
        "edge_mae_y": float(np.mean(np.abs(r[0, :, :3] - r[-1, :, :3]))),
        "source_edge_mae_x": float(np.mean(np.abs(s[:, 0, :3] - s[:, -1, :3]))),
        "source_edge_mae_y": float(np.mean(np.abs(s[0, :, :3] - s[-1, :, :3]))),
        "in_game_verified": False,
    }
    metrics["compatibility_pass"] = metrics["alpha_exact"]
    metrics["fidelity_pass"] = (
        metrics["source_cell_rgb_max_error"] <= 2 if mode == "detail" else
        metrics["low_frequency_rgb_rmse"] <= 8 and metrics["low_frequency_rgb_max_error"] <= 32
    )
    metrics["technical_pass"] = metrics["compatibility_pass"] and metrics["fidelity_pass"]
    return metrics

def catalogue(args):
    root = args.dump.resolve()
    if not root.is_dir():
        raise ValueError(f"Dump directory does not exist: {root}")
    entries = []
    for path in sorted(root.glob("tex_*.png")):
        ident = identity(path, args.game)
        image = load(path)
        alpha = np.asarray(image)[:, :, 3]
        entries.append({"file": path.name, **ident, "width": image.width,
                        "height": image.height, "sha256": sha(path),
                        "has_alpha": bool(np.any(alpha != 255)),
                        "max_safe_integer_scale": 4064 // max(image.size)})
    if not entries:
        raise ValueError("No named Keisho texture PNGs found; Supermodel BMP sheets are not interchangeable")
    dump_json(args.out, {"game": args.game, "emulator": "Keisho 0.9.64",
                          "dump": str(root), "synthetic": args.synthetic,
                          "textures": entries, "in_game_verified": False})
    print(f"Catalogued {len(entries)} textures in {args.out}")

def condition(args):
    source = args.source.resolve()
    candidate = args.candidate.resolve()
    out = args.out.resolve()
    identity(source, args.game)
    if out.name != source.name:
        raise ValueError("Output basename must exactly match the original dump name")
    if out in (source, candidate) or out.exists():
        raise ValueError("Output must be a new file, separate from source and candidate")
    src = load(source)
    gen = load(candidate)
    w, h = src.size
    size = (w * args.scale, h * args.scale)
    if max(size) > 4064:
        raise ValueError("Requested texture exceeds Keisho's 4064-pixel safe atlas size")
    if gen.width * h != gen.height * w:
        raise ValueError("Generated aspect ratio differs from source; regenerate without cropping or padding")
    s = np.asarray(src, dtype=np.float32)
    gen = gen.resize(size, Image.Resampling.LANCZOS).convert("RGB")
    source_large = src.convert("RGB").resize(size, Image.Resampling.BICUBIC)
    base = np.asarray(source_large, dtype=np.float32)
    target = s[:, :, :3]
    if args.mode == "material":
        broad_source = np.asarray(source_large.filter(ImageFilter.GaussianBlur(8 * args.scale)), dtype=np.float32)
        broad_candidate = np.asarray(gen.filter(ImageFilter.GaussianBlur(8 * args.scale)), dtype=np.float32)
        rgb = np.clip(broad_source + args.strength * (np.asarray(gen, dtype=np.float32) - broad_candidate), 0, 255)
    else:
        fine = np.asarray(gen, dtype=np.float32) - np.asarray(
            gen.filter(ImageFilter.GaussianBlur(max(args.scale / 2, 1))), dtype=np.float32)
        rgb = base + args.strength * fine
        for _ in range(32):
            rgb = np.clip(rgb + expand(target - block_mean(rgb, h, w, args.scale), args.scale), 0, 255)
    baseline = expand(target, args.scale)
    # Outer source texels remain exact on periodic axes. This preserves the
    # original seam instead of trusting a generative seamlessness claim.
    if "x" in args.tile:
        rgb[:, :args.scale] = baseline[:, :args.scale]
        rgb[:, -args.scale:] = baseline[:, -args.scale:]
    if "y" in args.tile:
        rgb[:args.scale] = baseline[:args.scale]
        rgb[-args.scale:] = baseline[-args.scale:]
    for rect in args.protect:
        x0, y0, x1, y1 = map(int, rect.split(","))
        if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
            raise ValueError(f"Protected source rectangle outside texture: {rect}")
        sl = np.s_[y0 * args.scale:y1 * args.scale, x0 * args.scale:x1 * args.scale]
        rgb[sl] = baseline[sl]
    rgba = np.concatenate([np.rint(rgb).astype(np.uint8),
                           expand(s[:, :, 3:4], args.scale).astype(np.uint8)], axis=2)
    out.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents accidental replacement of existing pack data.
    with out.open("xb") as stream:
        Image.fromarray(rgba).save(stream, format="PNG")
    metrics = check(source, out, args.scale, args.mode)
    metrics.update({"candidate_sha256": sha(candidate), "source": str(source),
                    "candidate": str(candidate), "replacement": str(out),
                    "tile_axes": args.tile, "protected_rectangles": args.protect,
                    "method": ("imagegen fine detail; source texel means and nearest alpha preserved" if args.mode == "detail" else
                               "imagegen material detail; broad source colour, protected regions, repeat edges and nearest alpha preserved"),
                    "synthetic": args.synthetic})
    dump_json(out.with_suffix(".validation.json"), metrics)
    if not metrics["technical_pass"]:
        out.unlink()
        raise ValueError("Texture failed technical validation; inspect its validation JSON before use")
    print(json.dumps(metrics, indent=2))

def verify(args):
    identity(args.source, args.game)
    identity(args.replacement, args.game)
    if args.source.name != args.replacement.name:
        raise ValueError("Replacement filename differs from original")
    result = check(args.source, args.replacement, args.scale, args.mode)
    print(json.dumps(result, indent=2))
    if not result["technical_pass"]:
        raise ValueError("Technical validation failed")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("catalogue")
    c.add_argument("--dump", required=True, type=Path)
    c.add_argument("--out", required=True, type=Path)
    c.add_argument("--synthetic", action="store_true")
    c.set_defaults(run=catalogue)
    c = sub.add_parser("condition")
    c.add_argument("--source", required=True, type=Path)
    c.add_argument("--candidate", required=True, type=Path)
    c.add_argument("--out", required=True, type=Path)
    c.add_argument("--scale", type=int, choices=range(2, 17), default=4)
    c.add_argument("--strength", type=float, default=0.65)
    c.add_argument("--mode", choices=["detail", "material"], default="detail",
                   help="detail locks original texel means; material retains generated detail at native mip levels")
    c.add_argument("--tile", choices=["none", "x", "y", "xy"], default="none")
    c.add_argument("--protect", action="append", default=[], metavar="X0,Y0,X1,Y1")
    c.add_argument("--synthetic", action="store_true")
    c.set_defaults(run=condition)
    c = sub.add_parser("verify")
    c.add_argument("--source", required=True, type=Path)
    c.add_argument("--replacement", required=True, type=Path)
    c.add_argument("--scale", type=int, choices=range(1, 17), default=4)
    c.add_argument("--mode", choices=["detail", "material"], default="detail")
    c.set_defaults(run=verify)
    for c in sub.choices.values():
        c.add_argument("--game", choices=GAMES, required=True)
    args = p.parse_args()
    if hasattr(args, "strength") and not (0 <= args.strength <= 2):
        p.error("strength must be between 0 and 2")
    try:
        args.run(args)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
