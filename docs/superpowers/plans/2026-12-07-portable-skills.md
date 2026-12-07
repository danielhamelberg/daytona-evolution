# Portable Daytona skills

## Scope and design

Make the existing three skills usable from Windows PowerShell, Qwen Code and
Codex without changing the private lab, model configuration or track behavior.
Keep one canonical bundle, install copies into the shared `.agents/skills`
directory, and refuse to overwrite customized skills. Separate portable source
work from the existing macOS-only emulator launch/input adapters.

Use short entrypoints, current-state precedence, explicit task packets and
conditional model guidance for Qwen3.8-27B, Qwen4-35B-A3B and Codex. Model guidance
is a starting workflow, not an unmeasured speed/quality claim. Do not duplicate
entire skills per model or claim a Windows emulator port.

## Implementation and checks

1. Reproduce helper failures with UTF-8/BOM JSON, ASCII consoles and Windows
   artifact paths; add installer tests for spaces, non-ASCII paths, conflicts,
   repeated installation, dry runs and links. Watch new checks fail first.
2. Make helper I/O explicit and add a standard-library, no-overwrite installer.
3. Replace historical skill instructions with current source routing, PowerShell
   and POSIX commands, bounded model profiles and an evaluation rubric.
4. Validate complete copied bundles and relative links; run helper and portable
   tests, then the existing suite. Add a Windows/Linux/macOS CI portability job.
5. Review the changed public-source allowlist without uploading private inputs.

## Review focus

- PowerShell 5.1: no POSIX environment prefixes, activation requirement or `&&`.
- Unicode/BOM handoffs and project paths containing spaces.
- Existing or linked skill destinations: no replacement or partial conflict copy.
- Source-only clone: missing private evidence is not a failed or successful race.
- Historical notes, model aliases and unsupported image/input tools: no invented
  support or inherited proof after changed inputs.

## Verification boundary

Local tests run on the available macOS host. Windows runner results and actual
Qwen model outcomes must be recorded separately; adding CI or simulating paths
does not prove either. Scenario review with a Codex evaluator is not a Qwen run.
Do not commit, push, change installed skills or resume track work for this change
unless separately requested.

## Local verification record

- Reproduced the old helper's UTF-8 BOM, ASCII console and foreign-path failures;
  the new regression checks pass with explicit I/O and portable path validation.
- Python 3.13.12 on macOS: 646 source tests pass, 16 private-input/platform tests
  skip; 10 standalone helper tests pass. The 13 installer/portability tests are
  included in the 646. All three skill schemas and metadata pairs validate.
- An isolated Git-index audit passes the expanded 192-file publication allowlist;
  the real index, private lab and original installed skills are unchanged.
- Read-only Codex baseline review found missing Windows/Qwen installation and
  ambiguous historical instructions. Forward scenarios select the shared local
  installer, honor current status and the development stop, reject inherited lap
  proof/security bypasses and leave unseen screenshots unverified. This is a
  single before/after review, not a repeated or Qwen-model benchmark.
- Independent scoped code review found no important defects and independently
  passed the 10 helper and 13 portability tests locally.
- Windows/Linux jobs and a dedicated Windows PowerShell 5.1 smoke step are
  configured but not executed here. Qwen3.8-27B, Qwen4-35B-A3B and Windows gameplay
  remain untested. Publishing/running hosted CI requires separate push approval.

## Approved publication and Windows follow-up

The user subsequently approved publication. Commit `fd0eb48` was pushed to main.
Hosted run `47721688960` passed all 10 helper and 13 portability tests on Windows,
and the Linux/macOS portability jobs passed. The PowerShell 5.1 smoke step exposed
two harness issues: BOM-less script decoding mangled the accented destination,
and the runner propagated the helper's expected warning exit code after its
assertions succeeded. Construct the accent by character code and explicitly exit
0 only after validating the warning code and parsed report. Require a fresh
hosted run before claiming that PowerShell smoke step passes. These observations
are not Qwen model or Windows gameplay tests.
