---
name: daytona-development
description: Continue the local Daytona USA 2 / Keisho visual and custom-course project, including Belém first and Rio afterward. Use for implementation, project status, or handoff in daytona-texture-lab; not unrelated emulator projects.
---

# Daytona development

For a public checkout, `<checkout-root>` means this repository's root. Read
`docs/status.md` first; private evidence is intentionally not distributed.

## Start cheaply

Project root: `<checkout-root>`.
Use the project's `.venv/bin/python`. Honor applicable AGENTS.md before edits,
especially inside vendor trees. Existing uncommitted changes are not disposable.

1. Run this skill's `scripts/status.py --lab <project-root>` with Python 3.
   It is read-only, summarizes the handoff, checks route provenance, and reads
   selected evidence. It does not certify gameplay or run a build.
2. Read `assets/courses/development-handoff.json`. Treat its dated status as a
   starting point, not live truth. Verify the files relevant to today's task.
   If it has `release_planning`, read that design and the next task's linked plan.
   The release roadmap records later gates; pending tasks are not current support.
3. Pick the first unfinished dependency-ready task. Read only its source files
   and nearby tests. Do not reload the huge COURSE-LAB.txt history by default.
4. State the next concrete artifact and acceptance check, implement it, then
   run focused tests. Broaden validation when shared compiler/runtime code changes.
5. Update the handoff with changed paths, actual commands/results, remaining
   limitations and the next executable step. Keep old evidence intact.

Read [references/project-map.md](references/project-map.md) to locate a subsystem.
For native city-course work use sibling skill `daytona-city-track/SKILL.md`.
For capture, input, AI or completion claims use `daytona-race-validation/SKILL.md`.
If sibling skills are unavailable, read the named project tools and their tests;
do not invent their behavior or assume a missing dependency succeeded.

## Non-negotiable project boundaries

- The requested game is **Daytona USA 2 itself**, not a standalone racer.
- Belém is first; Rio remains planning-only until Belém's playable milestone,
  unless the user changes that order. Never rename Switchyard as a city delivery.
- Preserve original ROMs, saves, presets, prior packages and launchers. Use new
  output directories. Never fetch replacement commercial ROMs or publish ROM data.
- Map preview, native compile, emulator launch, race finish, keyboard usability,
  and human playtest are different milestones. Report only demonstrated ones.
- Skills do not change the active model or make paid API calls. Do not change
  model/provider settings, install large models, or initiate external training
  merely because the user wants cheaper development.

## Bounded iteration

Prefer one testable vertical slice over a large speculative rewrite. For a failed
experiment, record the hypothesis, observation and next discriminating test.
Do not repeat an expensive capture without a relevant change or a new diagnostic.
After two attempts with the same unexplained outcome, preserve evidence and
report the exact unresolved assumption; continue independent useful work rather
than weakening a verifier or declaring the whole project impossible.

When reverse-engineered semantics are unclear, stop before patching unknown ROM
offsets. Produce a minimal probe/fixture or a precise question for deeper review.
Do not replace an unknown format with guesses to keep implementation moving.

Final updates: what changed, what passed, what remains, next task. Include actual
artifact paths. Never inherit a prior proof after changing its bound inputs.

Handoff task states are `ready`, `pending`, `queued`, `done` or `blocked`. Promote
the next task to `ready` only when its `depends_on` tasks are `done`; status.py
checks those dependencies. A blocked task needs a concrete reason and next probe.
For changes to the helper, run `python3 <skill-directory>/scripts/test_status.py`;
its fixtures do not touch the user's game data.
