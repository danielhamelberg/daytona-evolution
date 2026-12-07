---
name: daytona-city-track
description: Use when implementing or debugging native Daytona USA 2 Belém/Rio road geometry, collision, AI, scenery or reversible course packaging; not concept art or a standalone game.
---

# Native city tracks

Read current `docs/status.md` when present and
`assets/courses/development-handoff.json` at the project root. They supersede
old research plans. A skills-maintenance task does not resume track work.

Use the sibling development skill's [platform guide](../daytona-development/references/platforms.md)
and [agent profiles](../daytona-development/references/agent-profiles.md) on a new
host/model. Install all three project skills together; repository copies under
`skills/` are the fallback if a sibling is unavailable.

## Choose the actual implementation path

The current compact city courses deform the verified beginner topology:
192 segments, coupled road/collision, AI lanes, spawns and lap metadata. This is
not an arbitrary geographic importer. Do not restart completed city work because
an older plan calls it unimplemented. Use the user's city priority and the current
handoff rather than assuming Rio is still planning-only.

| Work | Read first | Focused test |
| --- | --- | --- |
| Belém scenery | `tools/city_scenery.py`, `city_architecture.py`, `city_clock_square.py` in `tools/` | `tests/test_city_scenery.py`, `tests/test_city_architecture.py`, `tests/test_city_clock_square.py` |
| Rio scenery | `tools/rio_scenery.py` | `tests/test_rio_scenery.py` |
| Native deformation | `tools/course_layout.py`, `tools/course_compile.py` | `tests/test_course_layout.py`, `tests/test_course_compile.py` |
| Package bindings | `tools/package_city_course.py` | `tests/test_package_city_course.py` |

Confirm paths and interfaces before edits. Keep the task packet small: one visible
cue or one geometry invariant, relevant files and an explicit acceptance check.

## Keep the race and city coherent

- Belém: river/Docas approach, iron market, clock and tiled historic streets.
  Rio: oceanfront promenade, distinct granite terrain and coastal street rhythm.
  Use the references in `docs/status.md`; titles and generic skyline swaps do not
  establish identity. Do not copy reference photographs or protected game assets.
- Keep road winding, normals, bank/elevation, lane order, headings, wrap seam,
  collision, spawns, checkpoint/lap state and minimap consistent. Test identity
  before large displacements. Reject collapsed quads and unsafe clearances.
- Keep scenery outside racing lanes/camera paths and within native culling/format
  limits. Do not disable checks or enlarge bounds just to accept a design.
- Bind each fresh package to its exact ROM, design, model bank and executable.
  Preserve old packages. A public clone lacks the private inputs needed to race.
- For geographic research, retain attribution and local coordinate origin;
  validate closure, intersections and clearance separately. A mapped centerline
  or synthetic corridor is not a validated native course.

Run the relevant component checks using the platform guide. Then use
`daytona-race-validation` for actual driving-camera inspection and new native
lap/restart evidence. Without runtime/image access, deliver source checks and
label visual/playability acceptance **unverified**, not passed.
