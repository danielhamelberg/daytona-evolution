# Host and shell guide

## Scope

The skills, installer and read-only status helper use Python 3.13 and no third-party
packages. They do not require a GPU, emulator or model download. Portable source
checks are separate from native gameplay. The Windows CI job is configured to
test the skill helpers, not the full emulator or all project tests; inspect its
actual run result before claiming Windows execution was verified.

## Windows 10/11, PowerShell 5.1 or later

Start in the chosen checkout; quote paths with spaces. Use the installed Python
launcher (`py -3.13`), or an explicitly verified Python 3.13 executable if `py` is
unavailable. No administrator access, venv activation or execution-policy change
is needed:

```powershell
Set-Location -LiteralPath 'C:\Projects\daytona-evolution'
py -3.13 -X utf8 tools/install_skills.py --dry-run
py -3.13 -X utf8 tools/install_skills.py
py -3.13 -X utf8 skills/daytona-development/scripts/test_status.py
py -3.13 -X utf8 skills/daytona-development/scripts/status.py --lab .
$LASTEXITCODE
```

The project path is an example, not a discovery rule. Check each exit code before
continuing. The installer copies into this checkout's `.agents/skills`, recognized
by both Qwen Code and Codex. It checks all three destinations before copying and
refuses modified, extra-file or linked destinations. Identical installations are
left alone. For an update, review/back up the exact old folders before replacing
them yourself; there is no force-overwrite option. Do not delete global skills.

For a focused Python test environment, without activating a script:

```powershell
py -3.13 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install pytest==9.2.0
& .\.venv\Scripts\python.exe -m pytest -q tests/test_skill_portability.py
```

Do not recreate an existing venv. The minimal install above covers skill tests
only; other tasks may need the dependencies in `requirements.txt` or native tools.
PowerShell environment syntax is `$env:QT_QPA_PLATFORM = 'offscreen'`, not a POSIX
prefix. Use separate commands and `$LASTEXITCODE`, not `&&` on PowerShell 5.1.
Read/edit JSON and Markdown as UTF-8. The helper also accepts a UTF-8 BOM; its
ASCII-escaped JSON preserves Belém correctly even in a legacy console. Store
handoff artifact paths project-relative with `/`, not drive letters or UNC paths.
Save PowerShell 5.1 scripts containing non-ASCII literals with a UTF-8 BOM, or
construct those characters explicitly; BOM-less UTF-8 scripts can be misread.
In CI, validate the helper's expected warning code and JSON before exiting 0:
otherwise PowerShell runners may propagate that last native exit code as failure.
Do not normalize unexpected errors to success.

## macOS/Linux or an already configured WSL environment

Use `python3` for the installer/helper. For project tests use `.venv/bin/python`,
not Windows `.venv/Scripts/python.exe`. Do not reuse a venv across operating systems.
In WSL use Linux paths and tools consistently; neither WSL nor Git Bash turns the
macOS capture/input implementation into a Windows one.

## Native work: check capabilities first

| Capability | Current boundary |
| --- | --- |
| Skill loading, status, installer | Cross-platform Python; no game inputs |
| Source geometry/unit tests | Check imports/toolchains for the chosen test |
| Full source suite/bootstrap | Existing macOS job; Bash, compiler, CMake, Cairo/Qt dependencies |
| Capture/play | Current tools assume a macOS Keisho app and private seeds/config/assets |
| Synthetic keyboard test | macOS ApplicationServices, owned PID and lock/focus guards |
| Windows race/input proof | Requires an actual Windows adapter/build and new evidence; not delivered by these skills |

If the next task needs an unavailable capability, name that exact blocker and
continue independent source work. Never substitute a Windows success claim for
a skipped test or a Mac run. No fabricated screenshot inspection.
