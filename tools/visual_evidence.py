#!/usr/bin/env python3
"""Assemble diagnostic comparisons from unretouched emulator screenshots."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
PRESETS = (("original", "Original"), ("evolution", "Sega Evolution"), ("arcade", "Wild Arcade"))


def font(size=22):
    path = Path("/System/Library/Fonts/Supplemental/Arial.ttf")
    return ImageFont.truetype(str(path), size) if path.exists() else ImageFont.load_default(size=size)


def contact_sheet(rows, destination):
    width = rows[0][2][2] - rows[0][2][0]
    height = sum(bounds[3] - bounds[1] + 42 for _, _, bounds in rows)
    canvas = Image.new("RGB", (width * 3, height), "#121c29")
    drawing = ImageDraw.Draw(canvas)
    top = 0
    for label, stem, bounds in rows:
        for column, (preset, title) in enumerate(PRESETS):
            path = EVIDENCE / stem.format(preset=preset)
            drawing.text((column * width + 10, top + 8), title + " / " + label, font=font(), fill="white")
            with Image.open(path) as source:
                canvas.paste(source.crop(bounds).convert("RGB"), (column * width, top + 42))
        top += bounds[3] - bounds[1] + 42
    canvas.save(EVIDENCE / destination)


def motion():
    frames = []
    for frame in range(1800, 2161, 6):
        canvas = Image.new("RGB", (1488, 424), "#121c29")
        drawing = ImageDraw.Draw(canvas)
        for column, (preset, label) in enumerate(PRESETS):
            with Image.open(EVIDENCE / f"motion-{preset}_{frame:06}.png") as source:
                canvas.paste(source.convert("RGB").resize((496, 384), Image.Resampling.LANCZOS), (column * 496, 40))
            drawing.text((column * 496 + 10, 8), f"{label} / frame {frame}", font=font(), fill="white")
        frames.append(canvas)
    frames[0].save(EVIDENCE / "comparison-motion.webp", save_all=True, append_images=frames[1:],
                   duration=100, loop=0, lossless=True, method=4)
    frames[::10][0].save(EVIDENCE / "motion-first-frame.png")


def metrics():
    report = {"note": "Differences measure changes, not perceptual quality or ground-truth recovery.", "frames": []}
    for stem, frames in (("final", range(1800, 2161, 20)), ("gameplay", (2400, 3600, 4800, 6000))):
        for frame in frames:
            original = np.array(Image.open(EVIDENCE / f"{stem}-original_{frame:06}.png").convert("RGB"))
            for preset in ("evolution", "arcade"):
                output = np.array(Image.open(EVIDENCE / f"{stem}-{preset}_{frame:06}.png").convert("RGB"))
                difference = np.abs(original.astype(np.int16) - output.astype(np.int16))
                report["frames"].append({"mode": stem, "frame": frame, "preset": preset,
                                         "changed_pixel_fraction": float(np.any(difference, axis=2).mean()),
                                         "mean_absolute_channel_difference": float(difference.mean())})
    earlier = np.array(Image.open(EVIDENCE / "hd-native_001800.png").convert("RGB"))
    current = np.array(Image.open(EVIDENCE / "final-original_001800.png").convert("RGB"))
    report["disabled_matches_earlier_native_1800"] = bool(np.array_equal(earlier, current))
    (EVIDENCE / "visual-validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"matched_comparisons": len(report["frames"]),
                      "disabled_matches_earlier_native_1800": report["disabled_matches_earlier_native_1800"]}))


HTML = '''<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Daytona Visual Lab — Actual emulator comparisons</title>
<style>
body{margin:0 auto;padding:32px;max-width:1450px;background:#101a27;color:#e3edf8;font:17px system-ui;line-height:1.55}
h1{font-size:clamp(28px,4vw,48px);line-height:1.1}h2{margin-top:42px}a{color:#8fd8ff}
button,select{font:inherit;background:#203d5d;color:white;border:1px solid #7694b4;border-radius:6px;padding:8px;margin:6px}
input{width:100%}.stage{position:relative;width:100%;aspect-ratio:1984/1536;overflow:hidden;background:black}
.stage img{position:absolute;width:100%;height:100%;inset:0}.tag{background:#101a27df;padding:5px 12px;position:absolute;top:10px;z-index:2}
.right{right:10px}.left{left:10px}img.sheet{max-width:100%;height:auto}.note{color:#b4c9de}code{overflow-wrap:anywhere}
</style>
<h1>DAYTONA / VISUAL LAB</h1>
<p>Real emulator captures. Same emulated frame, camera, inputs, initial NVRAM and 4× rendering.
No AI-generated game screenshots; AI-assisted textures are installed inside the renderer.</p>
<label for="scene">Scene</label><select id="scene"><option value="final:001800">Phantom close-up — frame 1800</option>
<option value="final:001920">Moving skull close-up — frame 1920</option><option value="final:002100">Track / car — frame 2100</option><option value="gameplay:006000">Live race HUD — frame 6000</option></select>
<label for="look">Enhanced look</label><select id="look"><option value="evolution">Sega Evolution</option><option value="arcade">Wild Arcade</option></select>
<div class="stage"><img id="after" alt="Enhanced emulator frame"><img id="before" alt="Original emulator frame">
<span class="tag left">Original</span><span id="label" class="tag right">Sega Evolution</span></div>
<label for="split">Drag to compare: original on the left, enhanced on the right.</label>
<input id="split" type="range" min="0" max="100" value="50">
<p><a id="originalLink">Open original PNG at full resolution</a> · <a id="enhancedLink">Open enhanced PNG at full resolution</a></p>
<h2>Car details — exact pixel crops</h2><a href="comparison-car.png"><img class="sheet" src="comparison-car.png" alt="Original, Sega Evolution and Wild Arcade: Phantom hood and grille"></a>
<h2>Text / live HUD — exact pixel crops</h2><a href="comparison-hud.png"><img class="sheet" src="comparison-hud.png" alt="Comparison of Japanese lettering and in-race lap display"></a>
<p class="note">Click a crop sheet to view 1:1. This page fits images to your screen; browser downsampling can conceal the improvement.</p>
<h2>Matched motion sample</h2><a href="comparison-motion.webp"><img class="sheet" src="comparison-motion.webp" alt="Animated three-preset comparison"></a>
<p class="note">61 real frames per look, sampled every six emulated frames (10 fps assuming 60 Hz), frames 1800–2160.
Downscaled for this overview; not an emulator performance benchmark or full-track validation.</p>
<h2>What is and isn't covered</h2>
<p>8 curated 3D textures; 18 editable 4× text components; xBRZ fallback for other live 2D content.
Phantom hood/front fascia are restored; other cars and tiny sponsor marks are not fully remastered.
Wild Arcade deliberately changes 3D colour/shading. Its intensity is adjustable, including zero.</p>
<p>Models can invent detail. Sponsor-logo outputs that changed lettering were rejected.
Coverage, alpha, mip transitions and speed still need broader track-by-track review.</p>
<p><a href="../VISUAL-LAB.txt">Controls, editing, provenance and reproducibility</a> ·
<a href="visual-lab-workbench.png">Control panel</a> · <a href="rae-model3-workspace.png">RAE workspace</a> ·
<a href="visual-validation.json">Pixel-difference data</a> · <a href="motion-capture.json">Motion capture manifest</a></p>
<script>
const scene=document.getElementById('scene'),look=document.getElementById('look'),split=document.getElementById('split');
const before=document.getElementById('before'),after=document.getElementById('after');
function update(){const [mode,frame]=scene.value.split(':');before.src=`${mode}-original_${frame}.png`;
after.src=`${mode}-${look.value}_${frame}.png`;document.getElementById('label').textContent=look.selectedOptions[0].textContent;
document.getElementById('originalLink').href=before.src;document.getElementById('enhancedLink').href=after.src;
before.style.clipPath=`inset(0 ${100-Number(split.value)}% 0 0)`;}
scene.addEventListener('change',update);look.addEventListener('change',update);split.addEventListener('input',update);update();
</script></html>
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-motion", action="store_true", help="Keep the existing animation when updating the viewer")
    args = parser.parse_args()
    contact_sheet([("hood / 1:1", "final-{preset}_001800.png", (480, 880, 1180, 1120)),
                   ("fascia / 1:1", "final-{preset}_001800.png", (420, 1130, 1120, 1430))], "comparison-car.png")
    contact_sheet([("text / 1:1", "final-{preset}_001800.png", (110, 410, 810, 660)),
                   ("race HUD / 1:1", "gameplay-{preset}_006000.png", (40, 20, 740, 270))], "comparison-hud.png")
    metrics()
    if not args.skip_motion:
        motion()
    (EVIDENCE / "START-HERE.html").write_text(HTML)


if __name__ == "__main__":
    main()
