# Project map

Paths are relative to the selected checkout/lab, not the installed skill directory.
Use current source and CLI help; this map is not a list of passing results.

| Area | Source | Test starting point |
| --- | --- | --- |
| State and priorities | `docs/status.md`, `assets/courses/development-handoff.json` | Skill `scripts/test_status.py` |
| City designs | `assets/courses/belem-arcade-prototype.json`, `assets/courses/rio-arcade-prototype.json` | `tests/test_city_scenery.py`, `tests/test_rio_scenery.py` |
| Belém appearance | `tools/city_scenery.py`, `tools/city_architecture.py`, `tools/city_clock_square.py` | Corresponding `tests/test_city_*.py` |
| Rio appearance | `tools/rio_scenery.py` | `tests/test_rio_scenery.py` |
| Scene replacement | `tools/city_models.py`, `tools/city_scene_cleanup.py` | `tests/test_city_models.py`, `tests/test_city_scene_cleanup.py` |
| Native geometry | `tools/course_compile.py`, `tools/course_layout.py`, `tools/course_surface.py` | Corresponding `tests/test_course_*.py` |
| Coupled race data | `tools/course_spawn.py`, `tools/course_grid.py`, `tools/course_start.py`, `tools/course_ai_zones.py`, `tools/course_minimap.py` | Corresponding tests |
| Packaging | `tools/package_city_course.py`, `tools/package_course.py`, `tools/package_course_models.py` | `tests/test_package_city_course.py`, `tests/test_course_model_bank.py` |
| Lap/AI/delivery evidence | `tools/verify_course_laps.py`, `tools/verify_course_ai_trace.py`, `tools/verify_city_delivery.py` | `tests/test_course_laps.py`, `tests/test_course_ai_trace.py`, `tests/test_city_delivery.py` |
| Native runtime/input | `tools/capture_course.py`, `tools/play_course.py`, `tools/check_course_keyboard.py`, `tools/native_course_key.cpp` | Host-specific; see platform guide |
| Continuous video | `tools/course_video.py` | `tests/test_course_video.py` |
| Synthetic editor | `tools/track_studio.py`, `tools/track_studio_model.py`, `examples/synthetic/` | `tests/test_track_studio_ui.py` |
| Geographic research | `tools/plan_city_course.py`, `tools/build_city_centerline.py`, `assets/courses/brazil-course-plan.json` | `tests/test_city_course_plan.py`, `tests/test_city_centerline.py` |
| Public-source safety | `publication.json`, `tools/check_publication.py`, `THIRD_PARTY_NOTICES.md` | `tests/test_publication.py` |

The city packages use the verified 192-segment beginner topology, not a general
geographic importer. Road normals/headings, AI, spawns, lap metadata, model-bank
bindings and scenery placement are coupled; inspect their callers before changes.

Neon Switchyard and the older geographic-importer plans are historical research,
not the current city status or default task. Do not load the entire private lab
history. Search for the specific failing invariant or function.

Private `runtime/`, ROMs, saves, textures, emulator builds and footage are absent
from the public clone. Discover user-supplied paths on the current machine; do not
assume a Downloads folder or a Mac app layout exists on Windows. The source
patch lives in `patches/keisho-daytona.patch`; pinned dependencies are described
by `tools/bootstrap_native.sh`. That Bash build is not native Windows validation.
