from __future__ import annotations

import argparse
import os
import re
import stat
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Sequence


class State(str, Enum):
    COMPLIANT = "COMPLIANT"
    MISSING = "MISSING"
    DRIFTED = "DRIFTED"
    INVALID = "INVALID"
    UNSUPPORTED = "UNSUPPORTED"


@dataclass(frozen=True)
class Inspection:
    state: State
    detail: str


STATUS_EXIT_CODES = {
    State.COMPLIANT: 0,
    State.MISSING: 1,
    State.DRIFTED: 1,
    State.INVALID: 2,
    State.UNSUPPORTED: 2,
}

MANAGED_VALUES = {
    "model": "gpt-5.6-luna",
    "model_reasoning_effort": "max",
}
MANAGED_KEYS = tuple(MANAGED_VALUES)
ASSIGNMENT_RE = re.compile(r"^[ \t]*(model|model_reasoning_effort)[ \t]*=")
DEVELOPER_INSTRUCTIONS_RE = re.compile(r"^[ \t]*developer_instructions[ \t]*=")
TABLE_HEADER_RE = re.compile(r"^[ \t]*\[\[")
SINGLE_TABLE_HEADER_RE = re.compile(r"^[ \t]*\[")

MISSING_TEMPLATE = '''name = "luna_worker"
description = "Execution-focused worker for clear, bounded, repeatable, or high-volume tasks delegated by the primary agent."
model = "gpt-5.6-luna"
model_reasoning_effort = "max"
sandbox_mode = "workspace-write"

developer_instructions = """
Work only on the concrete task delegated by the primary agent.

- Treat the delegated scope, constraints, and success criteria as hard boundaries.
- Inspect the relevant context before editing and make the smallest necessary change.
- Do not broaden the task or modify unrelated files.
- Run focused validation appropriate to the change.
- Return a concise summary of work performed, validation evidence, and unresolved issues.
- Do not commit, push, deploy, purchase, or perform external writes unless the user explicitly authorizes that action.
- If the task is ambiguous, destructive, or conflicts with existing work, stop and report the blocker to the primary agent.
"""
'''


def _line_without_ending(line: str) -> str:
    return line.rstrip("\r\n")


def _line_ending(line: str) -> str:
    if line.endswith("\r\n"):
        return "\r\n"
    if line.endswith("\n"):
        return "\n"
    return ""


def _newline_convention(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _update_multiline_quote(content: str, quote: str | None) -> str | None:
    index = 0
    while index < len(content):
        if quote is not None:
            closing = content.find(quote, index)
            if closing == -1:
                return quote
            quote = None
            index = closing + 3
            continue

        if content[index] == "#":
            return None
        if content.startswith('"""', index):
            quote = '"""'
            index += 3
            continue
        if content.startswith("'''", index):
            quote = "'''"
            index += 3
            continue
        index += 1
    return quote


def _top_level_locations(text: str) -> tuple[dict[str, list[int]], int | None, int | None]:
    assignments = {key: [] for key in MANAGED_KEYS}
    developer_instructions: int | None = None
    first_table: int | None = None
    in_table = False
    multiline_quote: str | None = None
    lines = text.splitlines(keepends=True)

    for index, line in enumerate(lines):
        content = _line_without_ending(line)
        was_in_multiline = multiline_quote is not None
        multiline_quote = _update_multiline_quote(content, multiline_quote)
        if was_in_multiline:
            continue

        if SINGLE_TABLE_HEADER_RE.match(content):
            in_table = True
            if first_table is None:
                first_table = index
            continue
        if in_table:
            continue

        assignment = ASSIGNMENT_RE.match(content)
        if assignment:
            assignments[assignment.group(1)].append(index)
        if developer_instructions is None and DEVELOPER_INSTRUCTIONS_RE.match(content):
            developer_instructions = index

    return assignments, developer_instructions, first_table


def _duplicate_detail(assignments: dict[str, list[int]]) -> str | None:
    for key, locations in assignments.items():
        if len(locations) > 1:
            return f"duplicate top-level {key} assignments"
    return None


def inspect_target(path: Path) -> Inspection:
    if path.is_symlink():
        return Inspection(State.UNSUPPORTED, "target is a symlink")
    if not path.exists():
        return Inspection(State.MISSING, "target does not exist")
    if not path.is_file():
        return Inspection(State.UNSUPPORTED, "target is not a regular file")

    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return Inspection(State.INVALID, "target is not valid UTF-8")

    assignments, _, _ = _top_level_locations(text)
    duplicate_detail = _duplicate_detail(assignments)
    if duplicate_detail is not None:
        return Inspection(State.INVALID, duplicate_detail)

    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        return Inspection(State.INVALID, f"invalid TOML: {error}")

    if all(parsed.get(key) == value for key, value in MANAGED_VALUES.items()):
        return Inspection(State.COMPLIANT, "managed assignments are compliant")
    return Inspection(State.DRIFTED, "managed assignments need repair")


def _assignment_is_compliant(line: str, key: str) -> bool:
    try:
        return tomllib.loads(_line_without_ending(line)).get(key) == MANAGED_VALUES[key]
    except tomllib.TOMLDecodeError:
        return False


def render_repair(text: str) -> str:
    assignments, developer_instructions, first_table = _top_level_locations(text)
    duplicate_detail = _duplicate_detail(assignments)
    if duplicate_detail is not None:
        raise ValueError(duplicate_detail)

    lines = text.splitlines(keepends=True)
    newline = _newline_convention(text)
    missing: list[str] = []

    for key in MANAGED_KEYS:
        locations = assignments[key]
        if not locations:
            missing.append(key)
            continue
        location = locations[0]
        if not _assignment_is_compliant(lines[location], key):
            lines[location] = f'{key} = "{MANAGED_VALUES[key]}"{_line_ending(lines[location])}'

    if not missing:
        return "".join(lines)

    insertion_index = (
        developer_instructions
        if developer_instructions is not None
        else first_table
        if first_table is not None
        else len(lines)
    )
    insertion = "".join(f'{key} = "{MANAGED_VALUES[key]}"{newline}' for key in missing)
    if insertion_index == len(lines) and text and not text.endswith(("\n", "\r")):
        insertion = newline + insertion.rstrip("\r\n")
    elif insertion_index > 0 and not _line_ending(lines[insertion_index - 1]):
        insertion = newline + insertion
    lines.insert(insertion_index, insertion)
    return "".join(lines)


def atomic_write(path: Path, text: str) -> None:
    descriptor: int | None = None
    temporary_path: Path | None = None
    existing_mode: int | None = None
    if path.exists() and path.is_file() and not path.is_symlink():
        existing_mode = stat.S_IMODE(path.stat().st_mode)

    try:
        descriptor, temporary_name = tempfile.mkstemp(
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
        )
        temporary_path = Path(temporary_name)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as temporary_file:
            descriptor = None
            temporary_file.write(text)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        if existing_mode is not None:
            os.chmod(temporary_path, existing_mode)
        os.replace(temporary_path, path)
        temporary_path = None
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def apply_target(path: Path) -> Inspection:
    inspection = inspect_target(path)
    if inspection.state in {State.INVALID, State.UNSUPPORTED}:
        return inspection
    if inspection.state is State.COMPLIANT:
        return inspection

    if inspection.state is State.MISSING:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, MISSING_TEMPLATE)
        return Inspection(State.COMPLIANT, "created compliant target")

    repaired = render_repair(path.read_text(encoding="utf-8"))
    atomic_write(path, repaired)
    repaired_inspection = inspect_target(path)
    if repaired_inspection.state is not State.COMPLIANT:
        raise RuntimeError(f"repair did not produce a compliant target: {repaired_inspection.detail}")
    return Inspection(State.COMPLIANT, "repaired managed assignments")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect or repair the Luna worker TOML file.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="inspect without modifying the target")
    mode.add_argument("--apply", action="store_true", help="create or repair the target")
    parser.add_argument(
        "--target",
        type=Path,
        default=Path.home() / ".codex" / "agents" / "luna-worker.toml",
        help="target TOML path",
    )
    arguments = parser.parse_args(argv)

    try:
        inspection = apply_target(arguments.target) if arguments.apply else inspect_target(arguments.target)
    except OSError as error:
        print(f"unexpected OS error for {arguments.target}: {error}", file=sys.stderr)
        print("INVALID: unexpected OS error")
        return 2
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        print("INVALID: repair did not produce a compliant target")
        return 2

    print(f"{inspection.state.value}: {inspection.detail}")
    if arguments.apply and inspection.state in {State.MISSING, State.DRIFTED}:
        return 2
    return STATUS_EXIT_CODES[inspection.state]


if __name__ == "__main__":
    raise SystemExit(main())
