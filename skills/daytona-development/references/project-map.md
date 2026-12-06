# Project map

All relative paths below are under daytona-texture-lab. These pointers are a
snapshot of 2026-12-05; inspect current functions and CLI help before use.

## City design and geographic draft

- `BRAZIL-COURSES.txt`: ordered city briefs, attribution and reproduction command.
- `assets/courses/brazil-course-plan.json`: authored Belém anchors and Rio brief.
- `tools/plan_city_course.py`, `tests/test_city_course_plan.py`: OSM graph, local
  metre projection, simple node-cycle and planar geometry validation, SVG and
  GeoJSON. NOT a ROM importer. Geometry milestone: 28 focused tests pass.
- `runtime/course-research/belem-reference-v1/map-downtown.osm`: successful source.
- `runtime/course-research/belem-route-draft-v1/route.{json,svg,geojson,png}`:
  ~2,495.9 m, 56 edges. The older `roads.png` in the reference directory is only
  diagnostic anchor lines, not the successful connected route.
- `runtime/course-research/belem-route-validated-v1/route.json`: identical route
  points with passing planar validation. Width/clearance remain unvalidated.
- `docs/superpowers/specs/2026-12-05-belem-release-design.md`: proposed full release
  design; `docs/superpowers/plans/2026-12-05-belem-release.md`: dependency roadmap;
  `2026-12-05-belem-centerline.md` in that plans directory: next detailed task.

## Native road and geometry

- `tools/course_inspect.py`, `native_course_probe.cpp`: inspect original structures.
- `tools/course_compile.py`: validates designs and transforms road, routes,
  normals/headings and associated data. Only the verified beginner course is
  supported, with 192 native segments and eight AI lanes with wrap look-ahead.
- `tools/course_layout.py`: invertible composed smooth shears, Jacobians,
  inverse-transpose normals, heading transformation, quad winding checks.
- `tools/course_surface.py`: native road/render correspondence field, tied to
  a specific design; not interchangeable between different deformations.
- `tools/package_course.py`, `package_course_models.py`: ROM package and external
  native model bank. Read their parsers; do not infer commands from filenames.
- `tools/course_model_bank_format.py`: model-bank format/bindings.
- `tools/course_scene.py`, `course_props.py`, `course_local_props.py`,
  `course_animated_props.py`: placements, culling and scenery transforms.
- `tools/course_spawn.py`, `course_grid.py`, `course_start.py`,
  `course_ai_zones.py`, `course_minimap.py`, `course_wrecks.py`: coupled systems.
- Adjacent `tests/test_course_*.py` are the first source for executable examples.

No arbitrary geographic-centerline-to-native-course importer exists at this
snapshot. A valid JSON/map cannot be passed directly to the existing warp compiler.
The two proven warp types are `xz-shear-sine-cubed` and
`xz-composed-splines-v1`. Do not bypass their limits to force an unrelated shape.

## Existing package, not the city deliverable

- `runtime/course-research/switchyard-identity-v1`: experimental Neon Switchyard.
- `Play-Daytona-Neon-Switchyard.command`: existing launcher, beginner/Dome slot.
- `assets/courses/neon-switchyard-identity-prototype.json`: editable identity.
- `tools/course_switchyard_identity.py`: verified decorative hosts only at
  segments 8 and 81. Two portals are not a general city mesh replacement API.
- `tools/decorate_course_models.py`: decoration only; rejects physics changes.
- `tools/play_course.py`: explicit `--package`, `--preset arcade|evolution|original`,
  `--render-scale 2|4|6`, `--dry-run`. Always specify the package; defaults may
  target an older course.
- `evidence/COURSE-ALPHA.html`: existing gallery, not Belém screenshots.

## Inputs and runtime

- Originals: `~/Downloads/SEGA Model 3 Race/ROMs/daytona2.zip` and `dayto2pe.zip`.
- Verified extracted inputs: `runtime/course-research/daytona2/`.
- Keisho binary: `build/keisho-hd/bin/Keisho.app/Contents/MacOS/Keisho`.
- `tools/capture_course.py`, `verify_course_laps.py`, `verify_course_ai_trace.py`,
  `verify_switchyard_identity.py`: capture and scoped evidence checks.
- `tools/check_course_keyboard.py`, `native_course_key.cpp`: targeted OS input;
  refuses locked sessions and targets only its owned emulator process.

Use `rg` for specific history, not an unrestricted dump of runtime traces or ROMs.
For SVG previews, the existing Cairo install needs
`DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib` when using cairosvg.
