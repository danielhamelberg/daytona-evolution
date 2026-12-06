# Daytona project skills

- `daytona-development`: project handoff, dependency-ready work and evidence boundaries.
- `daytona-city-track`: native Belém/Rio geometry, scenery, collision and reversible packaging.
- `daytona-race-validation`: native laps, AI, restart, controls and actual gameplay evidence.

Copy the desired complete folders into your agent's supported skills directory. For Codex, that is normally `$CODEX_HOME/skills` or `~/.codex/skills`. Do not overwrite an existing customized skill without reviewing the differences. No unrelated account skills or third-party Superpowers skillpack are bundled.

In these public copies, `<checkout-root>` means this repository. Read `docs/status.md` before older historical notes. Run the status helper from the checkout root or pass `--lab <checkout-root>` explicitly. Its missing-private-artifact warnings are expected in a source-only clone and must not be interpreted as gameplay failures or successes.

```sh
python3 skills/daytona-development/scripts/test_status.py
python3 skills/daytona-development/scripts/status.py --lab .
```

The original installed private skills and their local project paths are left unchanged.
