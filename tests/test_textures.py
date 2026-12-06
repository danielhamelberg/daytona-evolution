"""Checks the constraints that prevent broken emulator replacement packs."""
import argparse
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import textures

class TextureConstraints(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "dump" / "tex_0123456789abcdef.png"
        self.source.parent.mkdir()
        rgba = np.zeros((8, 8, 4), dtype=np.uint8)
        rgba[:, :, :3] = [40, 100, 160]
        rgba[:2, :2, :3] = [0, 255, 0]
        rgba[:, :, 3] = 255
        rgba[2:4, 2:4, 3] = 0
        rgba[4:6, 4:6, 3] = 123
        Image.fromarray(rgba).save(self.source)
        self.candidate = self.root / "candidate.png"
        rng = np.random.default_rng(42)
        Image.fromarray(rng.integers(0, 256, (128, 128, 3), dtype=np.uint8)).save(self.candidate)
        self.out = self.root / "load" / self.source.name

    def args(self, **kw):
        params = dict(source=self.source, candidate=self.candidate, out=self.out, game="daytona2",
                      scale=4, strength=0.65, tile="none", protect=[], synthetic=True, mode="detail")
        params.update(kw)
        return argparse.Namespace(**params)

    def condition(self, **kw):
        with contextlib.redirect_stdout(io.StringIO()):
            textures.condition(self.args(**kw))

    def test_exact_alpha_including_partial_alpha_and_source_integrity(self):
        before = self.source.read_bytes()
        self.condition()
        result = textures.check(self.source, self.out, 4)
        self.assertTrue(result["technical_pass"])
        self.assertTrue(result["alpha_exact"])
        self.assertLessEqual(result["source_cell_rgb_max_error"], 2)
        self.assertEqual(self.source.read_bytes(), before)
        with Image.open(self.out) as image:
            self.assertEqual(image.mode, "RGBA")

    def test_protected_lettering_regions_and_periodic_edges(self):
        self.condition(protect=["4,0,8,2"], tile="xy")
        src = np.asarray(textures.load(self.source))
        out = np.asarray(textures.load(self.out))
        expected = np.repeat(np.repeat(src, 4, axis=0), 4, axis=1)
        np.testing.assert_array_equal(out[0:8, 16:32], expected[0:8, 16:32])
        np.testing.assert_array_equal(out[:, :4], expected[:, :4])
        np.testing.assert_array_equal(out[-4:], expected[-4:])

    def test_refuses_wrong_aspect_instead_of_distorting_uvs(self):
        Image.new("RGB", (64, 32)).save(self.candidate)
        with self.assertRaisesRegex(ValueError, "aspect ratio"):
            self.condition()
        self.assertFalse(self.out.exists())

    def test_material_detail_survives_native_mip_without_palette_drift(self):
        Image.new("RGBA", (8, 8), (128, 128, 128, 255)).save(self.source)
        rows, columns = np.indices((32, 32))
        pattern = np.where((rows // 8 + columns // 8) % 2, 146, 110).astype(np.uint8)
        Image.fromarray(np.repeat(pattern[:, :, None], 3, axis=2)).save(self.candidate)
        self.condition(mode="material", strength=1)
        native_mip = np.asarray(textures.load(self.out).resize((8, 8), Image.Resampling.BOX))
        self.assertGreater(float(native_mip[:, :, 0].std()), 10)
        self.assertTrue(textures.check(self.source, self.out, 4, "material")["technical_pass"])
        self.assertFalse(textures.check(self.source, self.out, 4, "detail")["fidelity_pass"])

    def test_material_preserves_protected_regions_repeat_edges_and_alpha(self):
        Image.new("RGBA", (8, 8), (100, 100, 100, 123)).save(self.source)
        Image.new("RGB", (32, 32), (140, 140, 140)).save(self.candidate)
        self.condition(mode="material", protect=["2,2,4,4"], tile="xy")
        output = np.asarray(textures.load(self.out))
        self.assertTrue(np.all(output[:, :, 3] == 123))
        self.assertTrue(np.all(output[8:16, 8:16, :3] == 100))
        self.assertTrue(np.all(output[:4, :, :3] == 100))
        self.assertTrue(np.all(output[:, -4:, :3] == 100))

    def test_material_validation_rejects_large_colour_drift(self):
        self.out.parent.mkdir()
        original = textures.load(self.source).resize((32, 32), Image.Resampling.NEAREST)
        changed = Image.new("RGBA", (32, 32), (255, 0, 0, 255))
        changed.putalpha(original.getchannel("A"))
        changed.save(self.out)
        report = textures.check(self.source, self.out, 4, "material")
        self.assertTrue(report["compatibility_pass"])
        self.assertFalse(report["fidelity_pass"])

    def test_refuses_wrong_identity_and_overwriting_pack(self):
        with self.assertRaisesRegex(ValueError, "basename"):
            self.condition(out=self.root / "wrong.png")
        self.condition()
        before = self.out.read_bytes()
        with self.assertRaisesRegex(ValueError, "new file"):
            self.condition()
        self.assertEqual(before, self.out.read_bytes())

    def test_model2_colouring_and_orientation_are_kept_in_identity(self):
        name = "tex_0123456789abcdef_3ff80ff_r90.png"
        info = textures.identity(Path(name), "daytona")
        self.assertEqual(info["orientation"], "r90")
        self.assertEqual(info["colouring"], "3ff80ff")
        with self.assertRaises(ValueError):
            textures.identity(Path(name), "daytona2")
        with self.assertRaises(ValueError):
            textures.identity(Path("tex_0123456789abcdef_fff80ff.png"), "daytona")

    def test_rejects_noninteger_scale_and_changed_alpha(self):
        self.condition()
        Image.new("RGBA", (31, 32)).save(self.out)
        with self.assertRaisesRegex(ValueError, "32x32"):
            textures.check(self.source, self.out, 4)
        Image.new("RGBA", (32, 32), (40, 100, 160, 255)).save(self.out)
        self.assertFalse(textures.check(self.source, self.out, 4)["technical_pass"])

    def test_rejects_atlas_oversize_before_allocating(self):
        Image.new("RGBA", (1024, 1024)).save(self.source)
        with self.assertRaisesRegex(ValueError, "4064"):
            self.condition()
        self.assertFalse(self.out.exists())

if __name__ == "__main__":
    unittest.main()
