# Daytona project skills

- `daytona-development`: project handoff, dependency-ready work and evidence boundaries.
- `daytona-city-track`: native Belém/Rio geometry, scenery, collision and reversible packaging.
- `daytona-race-validation`: native laps, AI, restart, controls and actual gameplay evidence.

## Install for Qwen Code and Codex

Use Python 3.13 from the checkout root. Windows PowerShell, without activation or administrator access:

```powershell
py -3.13 -X utf8 tools/install_skills.py --dry-run
py -3.13 -X utf8 tools/install_skills.py
py -3.13 -X utf8 skills/daytona-development/scripts/status.py --lab .
```

On macOS/Linux:

```sh
python3 tools/install_skills.py --dry-run
python3 tools/install_skills.py
python3 skills/daytona-development/scripts/status.py --lab .
```

The installer copies all three complete folders to this checkout's ignored `.agents/skills/`, discovered by [Codex](https://learn.chatgpt.com/docs/build-skills) and [Qwen Code](https://qwenlm.github.io/qwen-code-docs/en/users/features/skills/). It preserves customized/global skills: identical copies are unchanged, conflicting or linked destinations fail before copying. Review and back up older copies before updating; no automatic overwrite. `--destination` selects another supported skill directory when explicitly wanted.

In Qwen Code, inspect `/skills` and invoke `/daytona-development`. In Codex, invoke `$daytona-development`. Confirm the loaded skill's path if older global copies have the same name; Codex can show duplicates. Refresh/restart the session if discovery does not update. The canonical source remains `skills/`; reinstall reviewed updates explicitly. No third-party Superpowers skillpack or unrelated account skills are bundled.

## Work on the selected project

Read `docs/status.md` before historical notes. Installed skill paths are not project roots: run the helper with `--lab` pointing to the chosen checkout/private lab. Exit 0 means no warnings, 1 means warnings (missing private artifacts are expected in a public clone), and 2 means inspection failed. No helper result certifies gameplay.

- [Windows/PowerShell and native-runtime boundaries](daytona-development/references/platforms.md)
- [Qwen3.8-27B, Qwen4-35B-A3B and Codex profiles](daytona-development/references/agent-profiles.md)
- [Current source map](daytona-development/references/project-map.md)
- [Model evaluation scenarios and acceptance checks](daytona-development/references/evaluation.md)

The profiles reduce unnecessary context and make each task testable. They do not constitute measured Qwen performance results or change model/provider settings. The existing macOS launch/input adapters are **not a Windows emulator port**. Windows skill/helper tests do not establish native racing support.

The private lab, original installed skills and emulator installations are unchanged.
