---
name: directing-luna-with-sol
description: Use when a user explicitly asks Sol to direct, manage, or delegate work to Luna; asks to use Luna for subagent work; or asks to install, configure, inspect, repair, or update a Luna worker.
---

# Direct Luna with Sol

Keep Sol responsible for task framing, difficult judgment, review, and the final answer. Use `luna_worker` only for clear, bounded, repeatable, or independently verifiable work.

## Configure the worker

Resolve the bundled `scripts/manage_luna_worker.py` relative to the directory containing this `SKILL.md`; never resolve it from the current working directory.

1. Run the resolved manager with Python 3 and `--check`.
2. For `MISSING` or `DRIFTED`, run `--apply`; request permission only for the reported Luna worker target when needed.
3. Run `--check` again and require `COMPLIANT` before delegation.
4. For `INVALID` or `UNSUPPORTED`, stop and report the exact blocker. Do not overwrite the file.

The manager owns only `model = "gpt-5.6-luna"` and `model_reasoning_effort = "max"`. Preserve existing instructions and unrelated Codex configuration. Never set a global default subagent model.

Use `--target PATH` only for isolated tests or when the user explicitly names another target.

## Delegate work

Before spawning Luna, define:

- objective and expected deliverable;
- exact input and file scope;
- hard constraints and authorization boundary;
- validation command or evidence requirement.

Delegate only work whose ambiguity and dependencies are low. Keep architecture decisions, cross-cutting changes, destructive actions, and final acceptance with Sol. Parallelize read-heavy work; serialize writes unless ownership is explicitly disjoint. Never let agents edit the same file concurrently.

Wait for every requested Luna result. Review its diff, evidence, and unresolved issues. Run proportionate final validation before claiming completion. If Luna is unavailable, report it and ask whether Sol should continue; never silently substitute another model.

## Output

Return one consolidated answer containing:

1. work delegated to Luna;
2. Sol's review and validation evidence;
3. remaining risks or verification boundaries.

Example: `Use $directing-luna-with-sol: configure luna_worker if needed, delegate the bounded scan to Luna, wait, and verify its findings before answering.`
