"""Create an original synthetic Model 3 texture; contains no game assets."""
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

root = Path(__file__).resolve().parents[1] / "assets" / "synthetic"
root.mkdir(parents=True, exist_ok=True)
y, x = np.mgrid[:64, :64]
# Periodic, deliberately low-detail road with a fixed paint marking.
level = np.rint(8 + 0.8 * np.cos(x * np.pi / 8) * np.cos(y * np.pi / 8)).astype(np.uint16)
level[:, 48:52] = 27
raw = (level << 10) | (level << 5) | level
raw.astype("<u2").tofile(root / "source-t1rgb5.bin")
rgba = np.empty((64, 64, 4), dtype=np.uint8)
rgba[:, :, :3] = np.rint(level[:, :, None] * 255 / 31)
rgba[:, :, 3] = 255
# This is Keisho's Model 3 content hash, NOT an invented game texture ID.
mask = (1 << 64) - 1
def mix(h, v):
    h = ((h ^ v) * 0x9e3779b97f4a7c15) & mask
    return h ^ (h >> 29)
h = mix(0xcbf29ce484222325, (64 << 16) | 64)
data = raw.astype("<u2").tobytes()
for i in range(0, len(data), 8):
    h = mix(h, int.from_bytes(data[i:i+8], "little"))
name = f"tex_{h:016x}.png"
Image.fromarray(rgba).save(root / name)
(root / "fixture.json").write_text(json.dumps({
    "synthetic": True, "game_asset": False, "source": name,
    "format": "T1RGB5", "width": 64, "height": 64,
    "native_hash": f"{h:016x}",
    "raw_sha256": hashlib.sha256(data).hexdigest(),
    "purpose": "Original test pattern for generation and native loader verification only"
}, indent=2) + "\n")
print(root / name)

# Separate cut-out fixture exercises the real contour-bit/alpha load path.
# It is a technical fixture derived from our original pattern, not game data.
alpha_root = root / "alpha"
(alpha_root / "dump").mkdir(parents=True, exist_ok=True)
alpha_raw = raw.copy()
alpha_raw[16:32, 16:32] |= 0x8000
alpha_raw.astype("<u2").tofile(alpha_root / "source-t1rgb5.bin")
alpha_rgba = rgba.copy()
alpha_rgba[16:32, 16:32, 3] = 0
h = mix(0xcbf29ce484222325, (64 << 16) | 64)
data = alpha_raw.astype("<u2").tobytes()
for i in range(0, len(data), 8):
    h = mix(h, int.from_bytes(data[i:i+8], "little"))
name = f"tex_{h:016x}.png"
Image.fromarray(alpha_rgba).save(alpha_root / "dump" / name)
(alpha_root / "fixture.json").write_text(json.dumps({
    "synthetic": True, "game_asset": False, "source": name,
    "native_hash": f"{h:016x}", "format": "T1RGB5 with contour bit",
    "width": 64, "height": 64,
    "purpose": "Transparent cut-out preservation in the native loader"
}, indent=2) + "\n")
print(alpha_root / "dump" / name)
