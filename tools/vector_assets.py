#!/usr/bin/env python3
"""Build editable vector masters and deterministic high-resolution replacements."""

import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from PIL import Image
import numpy as np
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
import vtracer


def render_svg(source, output, width, height):
    renderer = QSvgRenderer(str(source))
    if not renderer.isValid():
        raise ValueError(f"Invalid SVG: {source}")
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, width, height))
    painter.end()
    temporary = output.with_suffix(".pending.png")
    if not image.save(str(temporary)):
        raise OSError(f"Cannot save {output}")
    temporary.replace(output)


def vectorize(source, output, masters, scale=4, corner=90, length=3.0):
    output.mkdir(parents=True, exist_ok=True)
    masters.mkdir(parents=True, exist_ok=True)
    original = Image.open(source).convert("RGBA")
    master = masters / source.with_suffix(".svg").name
    config = vtracer.Config(mode="spline", hierarchical="stacked", filter_speckle=0,
                           color_precision=8, layer_difference=12, corner_threshold=corner,
                           length_threshold=length, splice_threshold=45, path_precision=3,
                           optimize=0)
    config.convert_file(str(source), str(master))
    destination = output / source.name
    render_svg(master, destination, original.width * scale, original.height * scale)
    return {"source": str(source), "master": str(master), "output": str(destination),
            "native_size": list(original.size), "scale": scale, "method": "vtracer-spline",
            "vtracer_version": vtracer.__version__, "corner": corner, "length": length}


def trace_mask(mask):
    rgba = np.zeros((*mask.shape, 4), dtype=np.uint8)
    rgba[:, :, 3] = mask.astype(np.uint8) * 255
    config = vtracer.Config(mode="spline", hierarchical="stacked", filter_speckle=0,
                           corner_threshold=90, length_threshold=3.0,
                           splice_threshold=45, path_precision=3, optimize=0)
    root = ET.fromstring(config.convert_pixels(rgba.tobytes(), mask.shape[1], mask.shape[0]))
    paths = []
    for element in root:
        if element.tag.endswith("path"):
            element.attrib.pop("fill", None)
            paths.append(ET.tostring(element, encoding="unicode"))
    return "".join(paths)


def hud_vectorize(source, output, masters):
    output.mkdir(parents=True, exist_ok=True)
    masters.mkdir(parents=True, exist_ok=True)
    rgba = np.array(Image.open(source).convert("RGBA"))
    height, width = rgba.shape[:2]
    visible = rgba[:, :, 3] >= 128
    bright = visible & (rgba[:, :, :3].max(axis=2) >= 128)
    green = bright & (rgba[:, :, 1] > 200) & (rgba[:, :, 2] < 64)
    red = bright & (rgba[:, :, 0] > 200) & (rgba[:, :, 1] < 64) & (rgba[:, :, 2] < 64)
    ink = np.median(rgba[bright, :3], axis=0) if bright.any() else np.array([255, 255, 255])
    fill = "#" + "".join(f"{int(channel):02x}" for channel in ink)
    definitions = ""
    if green.sum() > bright.sum() * 0.6:
        greenlike = visible & (rgba[:, :, 1] > 80) & (rgba[:, :, 2] < 64)
        rows = np.flatnonzero(greenlike.any(axis=1))
        stops = []
        for row in rows:
            samples = rgba[row, greenlike[row], :3].astype(float)
            red_level = int(np.clip(np.median(samples[:, 0] / samples[:, 1]) * 255, 0, 255))
            colour = f"#{red_level:02x}ff00"
            stops.append(f'<stop offset="{row / max(height - 1, 1):.5f}" stop-color="{colour}"/>')
        definitions = f'<defs><linearGradient id="ink" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2="{height - 1}">' + "".join(stops) + '</linearGradient></defs>'
        fill = "url(#ink)"
    body = f'<g fill="#000000">{trace_mask(visible)}</g><g fill="{fill}">{trace_mask(bright)}</g>'
    if red.any():
        body += f'<g fill="#ff0000">{trace_mask(red)}</g>'
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">{definitions}{body}</svg>'
    master = masters / source.with_suffix(".svg").name
    master.write_text(svg)
    render_svg(master, output / source.name, width * 4, height * 4)
    return {"source": str(source), "master": str(master), "output": str(output / source.name),
            "native_size": [width, height], "scale": 4, "method": "separate-ink-coverage-and-colour"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--masters", type=Path, required=True)
    parser.add_argument("--scale", type=int, default=4, choices=range(2, 9))
    parser.add_argument("--corner", type=int, default=90)
    parser.add_argument("--length", type=float, default=3.0)
    parser.add_argument("--hud", action="store_true", help="Separate ink coverage from text colour and outline")
    args = parser.parse_args()
    results = [(hud_vectorize(source, args.output, args.masters) if args.hud else
                vectorize(source, args.output, args.masters, args.scale, args.corner, args.length))
               for source in args.sources]
    (args.masters / "build-report.json").write_text(json.dumps(results, indent=2) + "\n")
    print(f"Built {len(results)} editable SVG masters and {args.scale}x PNG replacements")


if __name__ == "__main__":
    main()
