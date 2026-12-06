import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import visual_pack


@pytest.fixture
def workspace(tmp_path):
    paths = {"ROOT": tmp_path, "PACK": tmp_path / "pack", "RUNTIME": tmp_path / "run",
             "SETTINGS": tmp_path / "run/settings.json", "ORIGINALS": tmp_path / "originals",
             "HUD_ORIGINALS": tmp_path / "original-hud", "OVERRIDES": tmp_path / "user"}
    for key in ("PACK", "ORIGINALS", "HUD_ORIGINALS"):
        paths[key].mkdir()
    for folder in ("load", "hud", "hud-svg"):
        (paths["PACK"] / folder).mkdir()
    config = tmp_path / "runtime/keisho/config"
    config.mkdir(parents=True)
    (config / "keisho.ini").write_text("upscale_2d = scalefx\n")
    saves = tmp_path / "runtime/keisho/saves"
    saves.mkdir()
    (saves / "daytona2.nv").write_bytes(b"nvram")
    entries = []
    for index, category in enumerate(("car", "track")):
        name = f"tex_{index:016x}.png"
        Image.new("RGBA", (4, 4), (30, 60, 90, 128)).save(paths["ORIGINALS"] / name)
        Image.new("RGBA", (16, 16), (90, 60, 30, 128)).save(paths["PACK"] / "load" / name)
        entries.append({"file": name, "category": category, "label": category, "method": "fixture"})
    (paths["PACK"] / "pack.json").write_text(json.dumps({"assets": entries}))
    with patch.multiple(visual_pack, **paths):
        yield paths


def test_categories_and_original_mode_are_reversible(workspace):
    settings = dict(visual_pack.DEFAULTS)
    assert len(visual_pack.build_pack(settings)) == 2
    settings["car"] = False
    assert [entry["category"] for entry in visual_pack.build_pack(settings)] == ["track"]
    load = workspace["RUNTIME"] / "saves/textures/daytona2/load"
    assert not (load / "tex_0000000000000000.png").exists()
    settings["preset"] = "original"
    assert not visual_pack.build_pack(settings)
    assert not list(load.glob("*.png"))
    assert (workspace["ORIGINALS"] / "tex_0000000000000000.png").exists()


def test_import_restores_alpha_and_keeps_source(workspace):
    name = "tex_0000000000000000.png"
    source_bytes = (workspace["ORIGINALS"] / name).read_bytes()
    edit = workspace["ROOT"] / "edit.png"
    Image.new("RGBA", (32, 32), (1, 2, 3, 0)).save(edit)
    destination = visual_pack.import_replacement(name, edit)
    assert Image.open(destination).getchannel("A").getextrema() == (128, 128)
    assert (workspace["ORIGINALS"] / name).read_bytes() == source_bytes
    assert visual_pack.replacement_for(name) == destination


def test_wrong_dimensions_and_identity_are_rejected(workspace):
    edit = workspace["ROOT"] / "bad.png"
    Image.new("RGB", (12, 16)).save(edit)
    with pytest.raises(ValueError):
        visual_pack.import_replacement("tex_0000000000000000.png", edit)
    with pytest.raises(ValueError):
        visual_pack.import_replacement("../escape.png", edit)


def test_hud_import_requires_exact_four_times_size(workspace):
    name = "hud_1234567890abcdef_3x5.png"
    Image.new("RGBA", (3, 5)).save(workspace["HUD_ORIGINALS"] / name)
    edit = workspace["ROOT"] / "hud.png"
    Image.new("RGBA", (12, 20), (1, 2, 3, 64)).save(edit)
    target = visual_pack.import_replacement(name, edit)
    assert Image.open(target).getchannel("A").getextrema() == (64, 64)
    Image.new("RGBA", (6, 10)).save(edit)
    with pytest.raises(ValueError):
        visual_pack.import_replacement(name, edit)


def test_launch_environment_does_not_inherit_stale_mods(workspace):
    with patch.dict("os.environ", {"DAYTONA_HD_2D_DIR": "wrong", "DAYTONA_ARCADE_STYLE": "1"}):
        settings = dict(visual_pack.DEFAULTS, preset="original")
        environment = visual_pack.launch_environment(settings)
        assert "DAYTONA_HD_2D_DIR" not in environment
        assert environment["DAYTONA_ARCADE_STYLE"] == "0"
        settings["preset"] = "arcade"
        assert visual_pack.launch_environment(settings)["DAYTONA_ARCADE_STYLE"] == "0.65"


def test_invalid_controls_rejected(workspace):
    for change in ({"render_scale": 0}, {"preset": "unknown"}, {"ink_weight": float("nan")}):
        with pytest.raises(ValueError):
            visual_pack.save_settings(dict(visual_pack.DEFAULTS, **change))


def test_isolated_course_pack_preserves_visual_lab_settings_and_assets(workspace):
    settings = dict(visual_pack.DEFAULTS)
    visual_pack.build_pack(settings)
    originals = {path.relative_to(workspace["RUNTIME"]): path.read_bytes()
                 for path in workspace["RUNTIME"].rglob("*") if path.is_file()}
    course_runtime = workspace["ROOT"] / "course-run"
    alternate = dict(settings, preset="arcade", car=False)
    visual_pack.build_pack(alternate, runtime=course_runtime, persist_settings=False)
    assert {path.relative_to(workspace["RUNTIME"]): path.read_bytes()
            for path in workspace["RUNTIME"].rglob("*") if path.is_file()} == originals
    assert (course_runtime / "saves/daytona2.nv").read_bytes() == b"nvram"
    assert visual_pack.launch_environment(alternate, runtime=course_runtime)["DAYTONA_HD_2D_DIR"] == str(course_runtime / "hud")


def test_human_course_launcher_never_inherits_test_driver(workspace):
    from play_course import course_environment
    with patch.dict("os.environ", {"DAYTONA_COURSE_DRIVE": "1", "DAYTONA_COURSE_TRACE": "unwanted.csv",
                                   "DAYTONA_COURSE_SCENE_TRACE": "unwanted-scene.csv",
                                   "DAYTONA_COURSE_AI_TRACE": "unwanted-ai.csv",
                                   "DAYTONA_COURSE_ACTOR_TRACE": "unwanted-actors.csv",
                                   "DAYTONA_COURSE_MODEL_BANK": "unwanted-models.bin",
                                   "KEISHO_UI_SCRIPT": "unwanted-input-script"}):
        environment = course_environment(dict(visual_pack.DEFAULTS), workspace["ROOT"] / "course-run")
    assert "DAYTONA_COURSE_DRIVE" not in environment
    assert "DAYTONA_COURSE_TRACE" not in environment
    assert "DAYTONA_COURSE_SCENE_TRACE" not in environment
    assert "DAYTONA_COURSE_AI_TRACE" not in environment
    assert "DAYTONA_COURSE_ACTOR_TRACE" not in environment
    assert "DAYTONA_COURSE_MODEL_BANK" not in environment
    assert "KEISHO_UI_SCRIPT" not in environment


def test_hud_weights_change_applied_pixels_not_master(workspace):
    name = "hud_1234567890abcdef_12x12.png"
    Image.new("RGBA", (48, 48)).save(workspace["PACK"] / "hud" / name)
    master = workspace["PACK"] / "hud-svg" / Path(name).with_suffix(".svg")
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12">'
           '<g fill="#000000"><rect x="2" y="2" width="8" height="8"/></g>'
           '<g fill="#ffffff"><rect x="4" y="4" width="4" height="4"/></g></svg>')
    master.write_text(svg)
    settings = dict(visual_pack.DEFAULTS)
    visual_pack.build_pack(settings)
    output = visual_pack.active_replacement_for(name)
    original = Image.open(output).tobytes()
    for field in ("ink_weight", "outline_weight"):
        visual_pack.build_pack(dict(settings, **{field: 1.0}))
        assert Image.open(output).tobytes() != original
        assert master.read_text() == svg
    visual_pack.build_pack(dict(settings, hud=False))
    assert not output.exists()
