---
name: daytona-city-track
description: Develop the Belém and later Rio native Daytona USA 2 courses, from attributed street geometry through road/collision, AI, scenery and reversible packaging. Use for this project's city-track implementation, not concept art or a standalone racing game.
---

# Native city tracks

Root: `<checkout-root>`.
First read `assets/courses/development-handoff.json` and
`assets/courses/brazil-course-plan.json`. For tool locations read sibling
`daytona-development/references/project-map.md`; inspect actual code before use.

For a public checkout, `<checkout-root>` means this repository's root. Read
`docs/status.md` first; private evidence is intentionally not distributed.

## Current design contract

Belém — Circuito da Cidade Velha comes first: Docas approach, Ver-o-Peso,
Sé area and Campina return, with recognizable waterfront and historic streets.
Rio — Circuito Atlântico follows the Belém playable milestone: proposed
Copacabana/Arpoador/Ipanema and a possible Lagoa-side return, not yet verified.
Do not start a parallel Rio implementation unless the user changes the priority.
Preserve both Sega Evolution and Wild Arcade styles and existing launchers.

## Geographic work

Reuse the successful local OSM extract and source-bound Belém route before
downloading anything. Retain OSM attribution and official landmark references.
The planner currently hardcodes Belém. Rio requires explicit course selection
and route validation, not substituting new coordinates under the Belém name.

`closed_route` guarantees no repeated node, not no spatial crossing. It uses
greedy leg routing, so failure is not proof no valid loop exists. Validate finite
coordinates, closure, nonzero edges, nonadjacent intersections/touches and
clearance separately. Distinguish shared adjacent endpoints from actual crossings.
Mapped centerlines say nothing definitive about road width, elevation or obstacles.
Use local east/south metres with recorded origin; GeoJSON uses longitude/latitude.

Before native mapping, establish a reproducible racing centerline and record
arcade widening, smoothing, scale and other departures from geography. Test seam
continuity and avoid new intersections or lane-offset foldovers. Do not equate
a smoothed preview with a validated native road.

## Native implementation order

1. Inspect the verified 192-segment beginner topology, lane data, road quads,
   surface IDs and wrap look-ahead. There is no general geographic importer yet.
2. Prototype an explicit geographic-to-native coordinate binding in isolated
   outputs. Determine scale from decoded data, not a guessed metres/unit ratio.
   Resampling onto existing topology is a candidate approach, not proven support.
3. Test identity and seam behavior before a large displacement. Preserve winding,
   normals, bank/elevation meaning, lane order, surface references and native
   numeric representation. Reject collapsed/reversed quads and unsafe clearances.
4. Make visible road, collision, barriers, AI lanes/speeds, spawns, checkpoint/lap
   data and minimap agree. Extending point transforms alone is insufficient:
   update inverse/normal/heading transforms and dependent geometry tools too.
5. Build city-specific meshes and compatible culling/placements. Replace scenery
   that does not belong; old dome/waterfall scenery plus city signs is not delivery.
   Keep decorative geometry clear of all racing lanes and camera paths.
6. Bind the native model bank to its exact ROM inputs and design. Package into a
   fresh directory; inspect CLI help for current required arguments. Test both
   visual presets at 2x before promoting a new reversible launcher.
7. Use `daytona-race-validation` for native laps/AI/input and screenshot evidence.

Do not expand compiler limits or disable format checks simply to accept a route.
If a new mapping cannot be justified, isolate the missing native semantic and
write a small probe/test before modifying ROM structures. Preserve originals.

## Focused checks

Run the relevant existing tests first, for example:

```sh
.venv/bin/python -m pytest -q tests/test_city_course_plan.py
.venv/bin/python -m pytest -q tests/test_course_layout.py tests/test_course_compile.py tests/test_course_surface.py
```

These are component tests, not playability proof. Add regression cases for each
new geometry invariant. Update the compact handoff with the next unmet gate;
keep previews explicitly marked offline until actual native captures exist.
