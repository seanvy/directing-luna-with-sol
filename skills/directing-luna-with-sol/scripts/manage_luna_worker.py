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


@dataclass(frozen=True)
class AssignmentSpan:
    start: int
    end: int


def _line_ending(text: str) -> str:
    if text.endswith("\r\n"):
        return "\r\n"
    if text.endswith("\n"):
        return "\n"
    return ""


def _newline_convention(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _line_end(text: str, start: int) -> int:
    newline = text.find("\n", start)
    return len(text) if newline == -1 else newline + 1


def _find_assignment_equals(line: str) -> int | None:
    quote: str | None = None
    index = 0
    while index < len(line):
        character = line[index]
        if quote == "basic":
            if character == "\\":
                index += 2
                continue
            if character == '"':
                quote = None
        elif quote == "literal":
            if character == "'":
                quote = None
        elif character == "#":
            return None
        elif character == '"':
            quote = "basic"
        elif character == "'":
            quote = "literal"
        elif character == "=":
            return index
        index += 1
    return None


def _assignment_end(text: str, start: int) -> int:
    quote: str | None = None
    nesting = 0
    index = start
    while index < len(text):
        character = text[index]
        if quote == "basic":
            if character == "\\":
                index += 2
                continue
            if character == '"':
                quote = None
        elif quote == "literal":
            if character == "'":
                quote = None
        elif quote == "multiline_basic":
            if character == "\\":
                index += 2
                continue
            if text.startswith('"""', index):
                quote = None
                index += 3
                continue
        elif quote == "multiline_literal":
            if text.startswith("'''", index):
                quote = None
                index += 3
                continue
        elif character == "#":
            if nesting == 0:
                comment_start = index
                while comment_start > start and text[comment_start - 1] in " \t":
                    comment_start -= 1
                return comment_start
            line_end = _line_end(text, index)
            index = line_end
            continue
        elif text.startswith('"""', index):
            quote = "multiline_basic"
            index += 3
            continue
        elif text.startswith("'''", index):
            quote = "multiline_literal"
            index += 3
            continue
        elif character == '"':
            quote = "basic"
        elif character == "'":
            quote = "literal"
        elif character in "[{":
            nesting += 1
        elif character in "]}" and nesting:
            nesting -= 1
        elif character == "\n" and nesting == 0:
            return index + 1
        index += 1
    return len(text)


def _top_level_locations(
    text: str,
) -> tuple[dict[str, list[AssignmentSpan]], int | None, int | None]:
    assignments = {key: [] for key in MANAGED_KEYS}
    developer_instructions: int | None = None
    first_table: int | None = None
    index = 0

    while index < len(text):
        line_end = _line_end(text, index)
        content = text[index:line_end].rstrip("\r\n")
        stripped = content.lstrip(" \t")
        if not stripped or stripped.startswith("#"):
            index = line_end
            continue
        if SINGLE_TABLE_HEADER_RE.match(content):
            first_table = index
            break

        equals = _find_assignment_equals(content)
        if equals is None:
            index = line_end
            continue

        key = content[:equals].strip()
        end = _assignment_end(text, index + equals + 1)
        if key in MANAGED_KEYS:
            assignments[key].append(AssignmentSpan(index, end))
        if key == "developer_instructions" and developer_instructions is None:
            developer_instructions = index
        index = end

    return assignments, developer_instructions, first_table


def _duplicate_detail(assignments: dict[str, list[AssignmentSpan]]) -> str | None:
    for key, locations in assignments.items():
        if len(locations) > 1:
            return f"duplicate top-level {key} assignments"
    return None


def _read_text(path: Path) -> str:
    with path.open(encoding="utf-8", newline="") as target:
        return target.read()


def inspect_target(path: Path) -> Inspection:
    if path.is_symlink():
        return Inspection(State.UNSUPPORTED, "target is a symlink")
    if not path.exists():
        return Inspection(State.MISSING, "target does not exist")
    if not path.is_file():
        return Inspection(State.UNSUPPORTED, "target is not a regular file")

    try:
        text = _read_text(path)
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


def _assignment_is_compliant(text: str, span: AssignmentSpan, key: str) -> bool:
    try:
        return tomllib.loads(text[span.start : span.end]).get(key) == MANAGED_VALUES[key]
    except tomllib.TOMLDecodeError:
        return False


def render_repair(text: str) -> str:
    assignments, developer_instructions, first_table = _top_level_locations(text)
    duplicate_detail = _duplicate_detail(assignments)
    if duplicate_detail is not None:
        raise ValueError(duplicate_detail)

    newline = _newline_convention(text)
    missing: list[str] = []
    replacements: list[tuple[int, int, str]] = []

    for key in MANAGED_KEYS:
        spans = assignments[key]
        if not spans:
            missing.append(key)
            continue
        span = spans[0]
        if not _assignment_is_compliant(text, span, key):
            replacements.append(
                (
                    span.start,
                    span.end,
                    f'{key} = "{MANAGED_VALUES[key]}"{_line_ending(text[span.start : span.end])}',
                )
            )

    insertion_index = (
        developer_instructions
        if developer_instructions is not None
        else first_table
        if first_table is not None
        else len(text)
    )
    if missing:
        insertion = "".join(f'{key} = "{MANAGED_VALUES[key]}"{newline}' for key in missing)
        if insertion_index == len(text) and text and not text.endswith(("\n", "\r")):
            insertion = newline + insertion.rstrip("\r\n")
        elif insertion_index > 0 and not text[:insertion_index].endswith(("\n", "\r")):
            insertion = newline + insertion
        replacements.append((insertion_index, insertion_index, insertion))

    repaired = text
    for start, end, replacement in sorted(replacements, reverse=True):
        repaired = repaired[:start] + replacement + repaired[end:]
    return repaired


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

    text = _read_text(path)
    try:
        repaired = render_repair(text)
        tomllib.loads(repaired)
    except (ValueError, tomllib.TOMLDecodeError) as error:
        return Inspection(State.INVALID, f"rendered repair is invalid TOML: {error}")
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
