---
name: directing-luna-with-sol
description: Use when a user asks to configure, inspect, or repair the Luna worker that Sol uses for clear, bounded subagent work.
---

# Direct Luna with Sol

Use the bundled manager to keep the Luna worker configuration deterministic. Resolve `scripts/manage_luna_worker.py` relative to this `SKILL.md`, never from the current working directory.

1. Run the manager with Python 3 and `--check`.
2. If it reports `MISSING` or `DRIFTED`, run `--apply` only for the reported target.
3. Run `--check` again and require `COMPLIANT` before using the worker.
4. For `INVALID` or `UNSUPPORTED`, stop and report the exact blocker; never overwrite the target.

The manager owns only `model = "gpt-5.6-luna"` and `model_reasoning_effort = "max"`. It preserves existing instructions and unrelated Codex configuration. Use `--target PATH` only for isolated tests or when the user explicitly names another target.
