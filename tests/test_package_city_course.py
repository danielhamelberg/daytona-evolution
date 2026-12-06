import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))


def test_city_coast_tracks_its_own_geometry_and_visual_design():
    from package_city_course import city_coast

    quad = [[-150, 0, -50], [-170, 0, -50], [-170, 0, 100], [-150, 0, 100]]
    course = {"ribbon": [quad], "surfaces": [{"vertices": [[-195, 0, 0], *quad[:3]]}]}
    assert city_coast(course, "belem") == [-200, 270]
    assert city_coast(course, "rio") == [-250, 300]


def test_unknown_city_cannot_silently_build_belem():
    from package_city_course import city_coast

    with pytest.raises(ValueError, match="city"):
        city_coast({}, "unknown")
