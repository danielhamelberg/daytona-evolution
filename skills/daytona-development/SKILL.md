---
name: daytona-development
description: Use when continuing, diagnosing or handing off Daytona Evolution Belém/Rio work in the public source checkout or private Daytona lab, including Windows, Qwen Code and Codex sessions.
---

# Daytona development

Work on **Daytona USA 2 itself**, not a standalone racer. These instructions
transfer project knowledge; they do not select a model or certify playability.

## Establish the current task

1. Locate the checkout/lab root containing `tools/` and `assets/courses/`.
   Installed skill directories are not the project root. Honor applicable
   `AGENTS.md` and preserve existing changes.
2. Read `docs/status.md` when present, then
   `assets/courses/development-handoff.json`. Current source-bound evidence and
   the latest user request take precedence over dated plans and skill examples.
3. Run this skill's `scripts/status.py --lab <project-root>` with Python 3.13.
   From the public checkout in Windows PowerShell:

   ```powershell
   py -3.13 -X utf8 skills/daytona-development/scripts/status.py --lab .
   ```

   POSIX: `python3 skills/daytona-development/scripts/status.py --lab .`.
   For an installed copy, use its actual script path. Exit 0 means no warnings;
   1 means warnings, including missing private evidence; 2 means invalid input
   or an inspection error. None establishes a fresh successful race.
4. Choose one unfinished, dependency-satisfied task within the user's request.
   A maintenance request does not resume stopped track development. If explicitly
   asked to resume and no task is `ready`, inspect `queued`/`pending` dependencies,
   record the selected task as `ready`, and retain the stop history. Do not select
   a `blocked` task until its named condition is resolved.

## Execute a bounded task

Use the [platform guide](references/platforms.md) for Windows or a new host;
use [agent profiles](references/agent-profiles.md) for Qwen3.8-27B,
Qwen4-35B-A3B or Codex. Load only relevant [source pointers](references/project-map.md).

Before edits, record: **outcome; input/package; files; focused check; unmet gate**.
Read the relevant code and nearby tests, reproduce the issue, make one coherent
change, then run that check. Inspect current CLI `--help`; never invent flags.
After two failures without a discriminating observation, preserve results and
isolate the missing assumption rather than repeat a costly capture or weaken tests.

Use sibling `daytona-city-track` for geometry/scenery and
`daytona-race-validation` for race/input/visual proof. If not installed, read their
repository copies under `skills/`. These skills need no Superpowers installation,
subagents, paid APIs or particular tool names; use equivalent available tools.

## Boundaries and handoff

Preserve original ROMs, saves, installations and prior evidence. Never publish
ROMs, extracted assets, private runtime data or unreviewed footage. Source pushes
and social promotion require separate authorization. Do not alter model/provider
settings, download weights or change security permissions to follow this skill.

Report **changed files; actual command/results; remaining gates; next action**.
Update the relevant handoff without promoting missing evidence to success.
Unit tests, synthetic renders, automated driving, normal input and human laps
are different gates. No finished-city claim until all required gates pass.
