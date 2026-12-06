"""Non-destructive pack controls shared by the launcher and desktop workbench."""

import json
import os
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "assets/daytona2/v3"
RUNTIME = ROOT / "runtime/visual-lab"
SETTINGS = RUNTIME / "settings.json"
ORIGINALS = ROOT / "runtime/keisho/saves/textures/daytona2/dump"
HUD_ORIGINALS = ROOT / "evidence/hud-native"
OVERRIDES = ROOT / "assets/daytona2/user"
DEFAULTS = {"preset": "evolution", "car": True, "track": True, "hud": True,
            "render_scale": 4, "hud_filter": "xbrz", "ink_weight": 0.0,
            "outline_weight": 0.0, "arcade_strength": 0.65, "disabled": []}
NAME = re.compile(r"(?:tex_[0-9a-f]{16}|hud_[0-9a-f]{16}_[0-9]+x[0-9]+)\.png\Z")


def load_settings():
    settings = dict(DEFAULTS)
    if SETTINGS.exists():
        settings.update(json.loads(SETTINGS.read_text()))
    return settings


def validate_settings(settings):
    if settings["preset"] not in ("original", "evolution", "arcade"):
        raise ValueError("Unknown visual preset")
    if settings["render_scale"] not in (2, 4, 6):
        raise ValueError("Render scale must be 2, 4 or 6")
    if settings["hud_filter"] not in ("nearest", "xbrz"):
        raise ValueError("Unknown HUD fallback")
    for field in ("ink_weight", "outline_weight", "arcade_strength"):
        if not 0 <= settings[field] <= 1:
            raise ValueError(f"{field} must be between zero and one")


def save_settings(settings):
    validate_settings(settings)
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    temporary = SETTINGS.with_suffix(".pending")
    temporary.write_text(json.dumps(settings, indent=2) + "\n")
    temporary.replace(SETTINGS)


def catalogue():
    entries = json.loads((PACK / "pack.json").read_text())["assets"]
    known = {entry["file"] for entry in entries}
    for path in sorted((PACK / "hud").glob("hud_*.png")):
        entries.append({"file": path.name, "category": "hud", "label": "Editable text: " + path.stem[4:12],
                        "method": "separated vector ink, outline and colour"})
        known.add(path.name)
    for folder, category in (("load", "other"), ("hud", "hud")):
        for path in sorted((OVERRIDES / folder).glob("*.png")):
            if path.name not in known and NAME.fullmatch(path.name):
                entries.append({"file": path.name, "category": category,
                                "label": "User asset: " + path.stem[4:12], "method": "user override"})
    return entries


def source_for(name):
    return (HUD_ORIGINALS if name.startswith("hud_") else ORIGINALS) / name


def replacement_for(name):
    folder = "hud" if name.startswith("hud_") else "load"
    override = OVERRIDES / folder / name
    return override if override.exists() else PACK / folder / name


def active_replacement_for(name):
    folder = RUNTIME / "hud" if name.startswith("hud_") else RUNTIME / "saves/textures/daytona2/load"
    return folder / name


def import_replacement(name, path):
    if not NAME.fullmatch(name):
        raise ValueError("Select a valid renderer identity first")
    source = Image.open(source_for(name)).convert("RGBA")
    with Image.open(path) as image:
        if image.format != "PNG":
            raise ValueError("Replacement must be a PNG")
        image.load()
        width, height = image.size
        if name.startswith("hud_"):
            if image.size != (source.width * 4, source.height * 4):
                raise ValueError("HUD replacements must be exactly 4× the original dimensions")
        elif (width % source.width or height % source.height or width // source.width != height // source.height
              or width // source.width < 1 or max(image.size) > 4064):
            raise ValueError("3D replacements need an integer scale, unchanged aspect ratio and maximum side 4064px")
        result = image.convert("RGBA")
        if name.startswith("tex_"):
            result.putalpha(source.getchannel("A").resize(result.size, Image.Resampling.NEAREST))
    destination = OVERRIDES / ("hud" if name.startswith("hud_") else "load") / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".pending.png")
    result.save(temporary)
    temporary.replace(destination)
    return destination


def weighted_hud(master, destination, settings):
    from vector_assets import render_svg

    root = ET.fromstring(master.read_text())
    namespace = "{http://www.w3.org/2000/svg}"
    groups = root.findall(namespace + "g")
    for index, group in enumerate(groups):
        weight = settings["outline_weight"] if index == 0 else settings["ink_weight"]
        if weight:
            group.set("stroke", group.get("fill", "#ffffff"))
            group.set("stroke-width", str(weight * 1.5))
            group.set("stroke-linejoin", "round")
    svg = destination.with_suffix(".svg")
    svg.write_text(ET.tostring(root, encoding="unicode"))
    render_svg(svg, destination, int(root.get("width")) * 4, int(root.get("height")) * 4)


def build_pack(settings=None, *, runtime=None, persist_settings=True):
    settings = settings or load_settings()
    validate_settings(settings)
    if persist_settings:
        save_settings(settings)
    runtime = RUNTIME if runtime is None else Path(runtime)
    load = runtime / "saves/textures/daytona2/load"
    hud = runtime / "hud"
    load.mkdir(parents=True, exist_ok=True)
    hud.mkdir(parents=True, exist_ok=True)
    wanted = {"load": set(), "hud": set()}
    installed = []
    for entry in catalogue():
        name, category = entry["file"], entry["category"]
        if (settings["preset"] == "original" or not settings.get(category, True)
                or name in settings["disabled"]):
            continue
        folder = "hud" if category == "hud" else "load"
        destination = (hud if folder == "hud" else load) / name
        override = OVERRIDES / folder / name
        master = PACK / "hud-svg" / Path(name).with_suffix(".svg")
        if folder == "hud" and master.exists() and not override.exists():
            weighted_hud(master, destination, settings)
        else:
            temporary = destination.with_suffix(".pending.png")
            shutil.copyfile(replacement_for(name), temporary)
            temporary.replace(destination)
        wanted[folder].add(name)
        installed.append(entry)
    for folder, directory in (("load", load), ("hud", hud)):
        for path in directory.glob("*.png"):
            if NAME.fullmatch(path.name) and path.name not in wanted[folder]:
                path.unlink()
    config = runtime / "config"
    config.mkdir(exist_ok=True)
    if not (config / "keisho.ini").exists():
        text = (ROOT / "runtime/keisho/config/keisho.ini").read_text()
        text = re.sub(r"^upscale_2d\s*=.*$", "upscale_2d = faithful", text, flags=re.MULTILINE)
        (config / "keisho.ini").write_text(text)
    save = runtime / "saves/daytona2.nv"
    if not save.exists():
        shutil.copyfile(ROOT / "runtime/keisho/saves/daytona2.nv", save)
    (runtime / "installed.json").write_text(json.dumps(installed, indent=2) + "\n")
    return installed


def launch_environment(settings, *, runtime=None):
    runtime = RUNTIME if runtime is None else Path(runtime)
    environment = dict(os.environ)
    for key in ("DAYTONA_HD_2D_DIR", "DAYTONA_DUMP_2D_DIR", "DAYTONA_HUD_FILTER", "DAYTONA_ARCADE_STYLE"):
        environment.pop(key, None)
    if settings["hud"] and settings["preset"] != "original":
        environment["DAYTONA_HD_2D_DIR"] = str(runtime / "hud")
        environment["DAYTONA_HUD_FILTER"] = settings["hud_filter"]
    environment["DAYTONA_ARCADE_STYLE"] = str(settings["arcade_strength"] if settings["preset"] == "arcade" else 0)
    return environment
