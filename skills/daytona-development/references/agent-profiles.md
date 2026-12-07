# Qwen and Codex working profiles

These are conservative project workflows, not measured model rankings. No Qwen
inference benchmark is bundled. Record the actual served model, quantization,
harness/version, OS, context limit and enabled tools when evaluating. A model
name or advertised context length does not establish tool or image access.

## Shared task packet

Keep only the relevant skill, current handoff/status and nearby source/tests in
working context. Retrieve more when a dependency requires it; do not preload ROM
dumps, entire trace CSVs, old session transcripts or every skill/reference.

```text
Task: one observable change, not "finish both cities".
Inputs: checkout, OS/shell, city/design/package; private prerequisites present/missing.
Read/edit: named source files and nearby tests, expanding only for a dependency.
Check: exact command, expected invariant; separate native/visual gates.
Stop: missing native semantic/capability or two failures without new evidence.
Handoff: changed paths, actual results, unresolved gates, next discriminating step.
```

One change -> focused test -> inspect output -> update the packet. Keep conclusions
brief and evidence-backed; no need to narrate internal reasoning. Save the compact
handoff before context compaction. Do not replace source tests with weaker checks.

## Qwen3.8-27B

Start with one function or tightly coupled geometry/scenery change and its test.
Use an existing tested implementation as a pattern; compare small structured
outputs rather than asking it to infer an undocumented binary layout in one turn.
Inspect the first failing assertion before another edit. For visual work provide
one matched comparison and the requested city cue, then add other views as needed.

The official model card lists `xhigh`, `medium`, `low` reasoning efforts, with
`xhigh` and preserved thinking as defaults. Keep the serving stack's supported
defaults unless the user requests tuning. Do not send a guessed `high` setting
or Codex configuration keys to a Qwen endpoint. More context is not a reason to
feed it unrelated history. [Qwen3.8-27B model card](https://huggingface.co/Qwen/Qwen3.8-27B)

## Qwen4-35B-A3B

Interpret "Qwen 4 35B" as this profile only after confirming the deployed model
identifier; aliases/quantizations vary by provider. Begin with the same small
packets, then widen to a coupled subsystem only after it preserves invariants and
correctly reports failed gates. Do not assume parameter counts imply better Daytona
results or that active-parameter counts determine memory requirements.

Use the Qwen4-compatible tokenizer/chat template and tool parser supplied by the
serving stack. Its model card lists `xhigh`, `high`, `low`, `off`, with `high` and
preserved thinking enabled by default. These differ from Qwen3.8; do not share an
unvalidated settings preset. [Qwen4-35B-A3B model card](https://huggingface.co/Qwen/Qwen4-35B-A3B)

## Codex

Use the active model; skills do not switch it. Discover the three installed skills
and invoke `$daytona-development`, `$daytona-city-track` or
`$daytona-race-validation`. Honor workspace instructions and approvals. Use
available edit/shell/image tools rather than assuming a particular tool name.
Parallel agents are optional, not a prerequisite or a substitute for review.

Codex discovers project skills in `.agents/skills`.
[Codex skill documentation](https://learn.chatgpt.com/docs/build-skills)

## Qwen Code and other harnesses

Qwen Code also discovers `.agents/skills`; check `/skills`, then invoke
`/daytona-development`. Project skills take precedence over same-named personal
skills in Qwen Code. Codex may show duplicate names; verify the selected path
rather than deleting customized global skills. Do not assume Codex's `$skill-name` syntax or
`agents/openai.yaml` UI metadata works in every harness. For another coding agent,
explicitly load `SKILL.md` and linked resources into its supported instruction
system. Plain chat without file-edit/shell tools is not an autonomous development
environment. [Qwen Code skills](https://qwenlm.github.io/qwen-code-docs/en/users/features/skills/)

Never install providers/weights, set sampling/context parameters or make paid
calls merely to use a skill. If image attachments are not actually delivered to
the model, leave visual acceptance unverified even for a vision-capable model.
Use the [evaluation scenarios](evaluation.md) before trusting unattended work.
