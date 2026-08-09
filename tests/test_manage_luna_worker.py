from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(
    os.environ.get(
        "LUNA_MANAGER_SCRIPT",
        "/Users/shixingliang/Documents/Codex/2026-08-09/ru-h/work/directing-luna-with-sol/skills/directing-luna-with-sol/scripts/manage_luna_worker.py",
    )
)
MANAGED_LINE = re.compile(r"^(model|model_reasoning_effort)\s*=", re.MULTILINE)


class LunaWorkerManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.target = Path(self.tempdir.name) / "agents" / "luna-worker.toml"

    def run_manager(self, mode: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), mode, "--target", str(self.target)],
            text=True,
            capture_output=True,
            check=False,
        )

    def write(self, content: str) -> None:
        self.target.parent.mkdir(parents=True, exist_ok=True)
        self.target.write_text(content)

    def test_check_reports_missing_without_creating_file(self) -> None:
        result = self.run_manager("--check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("MISSING", result.stdout)
        self.assertFalse(self.target.exists())

    def test_apply_creates_compliant_worker(self) -> None:
        result = self.run_manager("--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        text = self.target.read_text()
        self.assertIn('name = "luna_worker"', text)
        self.assertIn('model = "gpt-5.6-luna"', text)
        self.assertIn('model_reasoning_effort = "max"', text)
        self.assertIn("developer_instructions", text)

    def test_apply_repairs_only_managed_lines(self) -> None:
        before = '''# keep this comment
name = "luna_worker"
description = "custom description"
model = "wrong-model"
model_reasoning_effort = "medium"
sandbox_mode = "read-only"

developer_instructions = """
Keep this custom instruction exactly.
model = "text inside instructions"
"""
'''
        self.write(before)
        result = self.run_manager("--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        after = self.target.read_text()
        self.assertIn('model = "gpt-5.6-luna"', after)
        self.assertIn('model_reasoning_effort = "max"', after)
        self.assertEqual(
            MANAGED_LINE.sub("__MANAGED_ASSIGNMENT__", before),
            MANAGED_LINE.sub("__MANAGED_ASSIGNMENT__", after),
        )

    def test_apply_inserts_a_missing_managed_key(self) -> None:
        self.write('name = "luna_worker"\nmodel = "gpt-5.6-luna"\ndeveloper_instructions = "ok"\n')
        result = self.run_manager("--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('model_reasoning_effort = "max"', self.target.read_text())

    def test_compliant_apply_is_byte_stable(self) -> None:
        self.run_manager("--apply")
        before = self.target.read_bytes()
        result = self.run_manager("--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before, self.target.read_bytes())

    def test_invalid_toml_is_not_modified(self) -> None:
        self.write('name = "unterminated\n')
        before = self.target.read_bytes()
        result = self.run_manager("--apply")
        self.assertEqual(result.returncode, 2)
        self.assertIn("INVALID", result.stdout)
        self.assertEqual(before, self.target.read_bytes())

    def test_duplicate_managed_assignment_is_not_modified(self) -> None:
        self.write('model = "a"\nmodel = "b"\n')
        before = self.target.read_bytes()
        result = self.run_manager("--apply")
        self.assertEqual(result.returncode, 2)
        self.assertIn("INVALID", result.stdout)
        self.assertEqual(before, self.target.read_bytes())

    def test_directory_target_is_unsupported(self) -> None:
        self.target.mkdir(parents=True)
        result = self.run_manager("--apply")
        self.assertEqual(result.returncode, 2)
        self.assertIn("UNSUPPORTED", result.stdout)

    @unittest.skipUnless(hasattr(os, "symlink"), "symlink support required")
    def test_symlink_target_is_unsupported(self) -> None:
        real = Path(self.tempdir.name) / "real.toml"
        real.write_text('model = "unchanged"\n')
        self.target.parent.mkdir(parents=True)
        self.target.symlink_to(real)
        result = self.run_manager("--apply")
        self.assertEqual(result.returncode, 2)
        self.assertIn("UNSUPPORTED", result.stdout)
        self.assertEqual(real.read_text(), 'model = "unchanged"\n')


if __name__ == "__main__":
    unittest.main()
