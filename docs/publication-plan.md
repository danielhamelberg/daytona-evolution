# Public source publication

Approved target: `danielhamelberg/daytona-evolution`, public, `main`, GPL-3.0 for original code.

1. Isolate an explicitly selected source snapshot from the private lab.
2. Audit source, tests, course designs and pinned Keisho modifications. Exclude all game data and unlicensed RAE modifications.
3. Supply a deterministic synthetic example, clean dependencies and ROM-free CI.
4. Review the actual staged allowlist and scan for private paths, secrets, symlinks and prohibited content.
5. Commit, publish, clone and verify the actual public repository.

This publication is experimental development source, not a playable Belém release.
The original lab, ROMs, saves and installed emulator are not modified.
The default editor input in this publication is synthetic, not Belém geography.
Keisho and xBRZ remain separately pinned upstream dependencies with their original notices.
No third-party license is replaced by the license for our original code.

## Execution record

- Clean sibling checkout initialized; private lab is not a public Git working tree.
- Original editor test reproduced the missing private-runtime dependency before changes.
- Original-source license choice and repository name were explicitly approved.
- Ruling: no map extracts or derived geographic exports in this initial snapshot. Authored city design specifications remain; source maps must be supplied separately with their attribution.
- Ruling: build small native test dependencies separately from the full Vulkan emulator so public CI needs no graphics device or ROM.
- Ruling: use only explicitly selected code/design files, not a broad copy of local evidence or assets.
- Publication deferred at the user's request; no remote repository was created and no files were uploaded. Authentication is not required for ongoing local track development.
- Pinned Keisho patch applied successfully to a fresh upstream checkout; native miniz test dependency built from its pinned upstream submodule.
- Nine staged-publication safety tests pass. Clean-environment regression initially found one undeclared dependency, vtracer; it is now explicitly pinned.
- The user subsequently stopped development and explicitly requested a push including the project skills. Publication preparation resumes under the same rights-safe source-only boundary.
- Latest course source, native input/trace changes and three portable Daytona skills are selected for the snapshot; private installed skills remain untouched. Public synthetic-editor defaults are retained.
- README, current non-ready status, notices and pinned-action CI are supplied. Validate the final allowlist and clean-environment tests before committing and publishing.
- After declaring vtracer, the independent public-checkout environment passes all 524 tests in 40.30 seconds, without ROMs or private runtime files. Focused UI/example/publication/visual-pack tests also pass (27 tests).
- Current expanded source snapshot: 633 tests pass, 16 private-input/platform tests skip; all six bundled skill-helper tests pass. The 186-file staged allowlist passes the publication checker. The updated native patch applies cleanly to the pinned upstream revision. These checks do not certify either city as ready.
