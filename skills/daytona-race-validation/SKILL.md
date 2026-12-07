---
name: daytona-race-validation
description: Use when testing or reviewing Daytona USA 2 custom-course laps, finish, restart, AI, controls or actual gameplay visuals, especially before any playable or release-ready claim.
---

# Daytona race validation

Read the current project `docs/status.md` when present and
`assets/courses/development-handoff.json`. An old report is evidence for its own
inputs, not proof for today's package or another operating system.

Read the sibling development skill's [platform guide](../daytona-development/references/platforms.md)
before native commands and [agent profiles](../daytona-development/references/agent-profiles.md)
when changing harness/model. Use repository skill copies if siblings are missing.

## Keep gates separate

| Gate | Required evidence | Does not establish |
| --- | --- | --- |
| Geometry | Road/collision, lanes, spawns, seams and metadata checks | Complete lap |
| Package | Exact input hashes and reversible outputs | Runtime launch |
| Race | Continuous native checkpoint/lap/finish telemetry | Human-driven race |
| Restart | Fresh start of the same package and settings | Another version |
| AI | Normal-grid opponent laps, stalls/contact/recovery audit | Human controls |
| Input | Focused normal steering, pedals and release | Physical human playtest |
| Human | Independent player observation with package identified | All presets/cameras |
| Identity | Inspected actual matched gameplay images | Collision correctness |

## Procedure

1. Identify city, package/design/ROM/executable hashes, preset, scale, camera and
   start state. Read the actual verifier and CLI help. Start with a focused check:
   `tests/test_course_laps.py`, `tests/test_course_ai_trace.py` or
   `tests/test_city_delivery.py`, as appropriate. These are not real races.
2. Confirm host support and private prerequisites before launch. The current
   capture/play adapters use a macOS app path; the input checker uses macOS
   ApplicationServices. **They are not Windows validation tools.** A Windows port
   needs an explicit implementation and fresh tests, not renamed executable paths.
3. Capture into a new directory. `capture_course.py --drive` is an input-only
   automated driver, not opponent AI or human driving. Verify native laps and
   restart for the same package; inspect AI independently without hiding failures.
4. Inspect the actual gameplay images at matched frame/state, camera, scale and
   preset. If image viewing is unavailable, request image access or independent
   review and leave identity unverified. Filenames, hashes and offline renders
   cannot substitute. Do not infer a difference caused by unmatched viewpoints.
5. Handoff: exact inputs, command, observations, gate results and remaining defects.
   Any changed bound input invalidates the relevant old proof, including scenery
   updates. Never attach a v1 lap proof to v2 without fresh validation.

## Safety and completion

Keep locked-session refusal and owned-process input targeting. Never unlock a
machine, inject global keys, disable security or request extra privileges just to
make a test pass. Recheck current focus/lock state instead of trusting an old note.
Synthetic input failure does not prove physical controls are broken; preserve the
result and isolate one layer or request a precise hands-on check.

For each delivered city require one continuous start-through-registered-lap
capture, a fresh start and recognizable in-game city views. No stitched successes,
inherited proof or test-only readiness claim. Preserve ROMs and private evidence;
no footage publication or social posting without separate authorization.
