# Direct Luna with Sol

`directing-luna-with-sol` is a Codex Skill for configuring the named `luna_worker` and delegating clear, bounded work from Sol. Sol keeps task framing, difficult judgment, review, and the final answer.

## Prerequisites

- Codex with Skill support and the official Skill Installer.
- Python 3.11 or newer for the manager's standard-library `tomllib` dependency.
- Access to the Codex custom-agent configuration and the `gpt-5.6-luna` model. Installing this repository does not grant model access.

## Install

From the official Skill Installer environment, install the repository subtree:

```bash
python3 ~/.codex/skills/.system/skill-installer/scripts/install-skill-from-github.py \
  --repo sxl1993/directing-luna-with-sol \
  --path skills/directing-luna-with-sol
```

After installation, a new Codex task may be required before the skill appears in discovery or implicit invocation.

## Explicit invocation

Use the skill directly when the request names Sol and Luna:

```text
Use $directing-luna-with-sol to configure luna_worker and have Sol delegate bounded work to Luna, wait, and review the result.
```

## Repository layout

```text
skills/directing-luna-with-sol/
├── SKILL.md
├── agents/openai.yaml
└── scripts/manage_luna_worker.py
tests/test_manage_luna_worker.py
```

## Safety boundary

The manager defaults to `~/.codex/agents/luna-worker.toml` and owns only `model = "gpt-5.6-luna"` and `model_reasoning_effort = "max"`. It preserves existing instructions and unrelated Codex configuration; invalid or unsupported targets are not overwritten. Use `--target PATH` only for an isolated test or an explicitly named target. Sol retains architecture decisions, cross-cutting changes, destructive actions, final acceptance, and responsibility for the final answer. Luna is never silently replaced with another model.

## Tests and validation

Run from the repository root:

```bash
python3 -m unittest discover -s tests -v
python3 ~/.codex/skills/.system/skill-creator/scripts/quick_validate.py \
  skills/directing-luna-with-sol
python3 skills/directing-luna-with-sol/scripts/manage_luna_worker.py --check
```

This repository does not declare an open-source license.
