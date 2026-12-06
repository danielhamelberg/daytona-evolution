---
name: daytona-race-validation
description: Validate custom Daytona USA 2 packages with native geometry, lap/finish, AI, input and matched screenshot evidence. Use for Keisho course testing or completion claims; distinguish scripted driving, synthetic keyboard input and human playtests.
---

# Daytona evidence and race validation

Project: `<checkout-root>`.
Read `assets/courses/development-handoff.json` for current artifact paths. This
skill's historical context does not override newer source-bound test results.

For a public checkout, `<checkout-root>` means this repository's root. Read
`docs/status.md` first; private evidence is intentionally not distributed.

## Choose the gate actually under test

| Gate | Required evidence | Does not establish |
| --- | --- | --- |
| Geography | Attributed closed route and geometric checks | Native compilation |
| Native geometry | Matching road/collision, lanes, spawns, surfaces, minimap | Successful gameplay |
| Package | Input hashes, valid sidecar bindings, isolated launcher | Usable controls |
| Race | Native checkpoints, laps, finish and AI telemetry | Human-driven race |
| Keyboard | Focused normal input, both steering directions, pedals/release | Physical human playtest |
| Human playtest | Actual user observation with package/settings identified | All presets/cameras |
| Visual result | Actual matched in-game captures, inspected at native size | Collision or AI correctness |

## Procedure

1. Identify the exact design, package, executable, preset, scale and starting state.
   Read the corresponding verifier and CLI `--help`; do not invent options.
2. Run focused unit checks first. Create fresh capture/report directories. Preserve
   original ROMs, seed saves, working settings and existing evidence.
3. Verify model-bank/ROM bindings and visible/collision road agreement. Sampled
   agreement is not exhaustive clearance or all-camera coverage.
4. Capture actual native telemetry and screenshots. `capture_course.py --drive`
   is an input-only route follower, not native opponent AI or human driving.
   Inspect lap/finish and AI verifiers; exit code zero or a moving car is not enough.
5. Test opponents separately: laps, stalls, recovery/contact, corner speeds and
   retirement outcomes. Report exceptions instead of silently excluding them.
6. For visual comparisons use identical frame/state, camera, scale and preset.
   Inspect the images. Label offline maps/renders as such. Avoid attributing a
   lighting/viewpoint difference to geometry or claiming quality from filenames.
7. Write a scoped result with input hashes, command, observations, pass/fail and
   limitations. Update the handoff. New inputs invalidate the relevant old proof.

## Known keyboard trap

As of 2026-12-05, `switchyard-keyboard-v8/keyboard-proof.json` reports gas and
brake samples but zero left/right-with-gas samples: `passed=false`. This occurred
after the Quartz metadata fix. Earlier notes saying only screen unlock or that
fix is needed are superseded. No completed physical human steering test exists.

`check_course_keyboard.py` refuses locked sessions and targets only its own
Keisho PID through `native_course_key.cpp`. Keep these boundaries. Do not unlock
the Mac, post global events, change shortcuts, disable security or request new
privileges just to turn a failed synthetic test green. Temporary owned-PID sleep
assertions are not an unlock mechanism. Inspect current lock/focus state rather
than trusting an old "unlocked" message.

The helper's native tests validate event construction, not delivery. A synthetic
arrow failure does not prove physical steering is broken. After a repeat failure
with no discriminating change, preserve it and request a precise hands-on check
or investigate one layer (Quartz, SDL, emulator mapping) with read-only telemetry.
Do not let this old test block independent city geometry development.

## Existing evidence boundaries

Neon Switchyard has stored eight-lap input-driver finish evidence and reproducible
native geometry/model packages; that evidence belongs to Switchyard, not Belém.
Read exact reports listed in the handoff before quoting counts or claims.
Neither city course has a playable package at the initial handoff.

Useful focused checks:

```sh
.venv/bin/python -m pytest -q tests/test_course_laps.py tests/test_course_ai_trace.py
.venv/bin/python -m pytest -q tests/test_course_keyboard.py tests/test_native_course_key.py
```

These commands do not run a real race. For emulator captures first inspect
`tools/capture_course.py --help`, `tools/verify_course_laps.py --help` and the
relevant AI verifier. Always supply the intended package, never rely on defaults.
