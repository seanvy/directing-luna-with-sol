from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path


def manager_script_path() -> Path:
    override = os.environ.get("LUNA_MANAGER_SCRIPT")
    if override:
        return Path(override)
    return (
        Path(__file__).resolve().parents[1]
        / "skills"
        / "directing-luna-with-sol"
        / "scripts"
        / "manage_luna_worker.py"
    )


SCRIPT = manager_script_path()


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
        expected = before.replace(
            'model = "wrong-model"\n', 'model = "gpt-5.6-luna"\n'
        ).replace(
            'model_reasoning_effort = "medium"\n',
            'model_reasoning_effort = "max"\n',
        )
        self.assertEqual(expected, after)

    def test_apply_preserves_inline_comment_when_repairing_assignment(self) -> None:
        before = (
            'name = "luna_worker"\n'
            'model = "wrong" # keep this comment\n'
            'model_reasoning_effort = "max"\n'
            'sandbox_mode = "read-only"\n'
        )
        self.write(before)

        result = self.run_manager("--apply")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            before.replace('model = "wrong"', 'model = "gpt-5.6-luna"'),
            self.target.read_text(),
        )

    def test_manager_script_path_defaults_relative_to_test_file(self) -> None:
        module = sys.modules[__name__]
        with (
            mock.patch.dict(os.environ, {}, clear=True),
            mock.patch.object(
                module,
                "__file__",
                "/fresh-clone/tests/test_manage_luna_worker.py",
            ),
        ):
            self.assertEqual(
                manager_script_path(),
                Path(
                    "/fresh-clone/skills/directing-luna-with-sol/scripts/"
                    "manage_luna_worker.py"
                ),
            )

    def test_manager_script_path_honors_environment_override(self) -> None:
        with mock.patch.dict(
            os.environ,
            {"LUNA_MANAGER_SCRIPT": "/custom/manage_luna_worker.py"},
            clear=True,
        ):
            self.assertEqual(
                manager_script_path(), Path("/custom/manage_luna_worker.py")
            )

    def test_apply_preserves_crlf_when_repairing(self) -> None:
        before = (
            'name = "luna_worker"\r\n'
            'model = "wrong-model"\r\n'
            'model_reasoning_effort = "medium"\r\n'
            'sandbox_mode = "read-only"\r\n'
        )
        expected = before.replace(
            'model = "wrong-model"\r\n', 'model = "gpt-5.6-luna"\r\n'
        ).replace(
            'model_reasoning_effort = "medium"\r\n',
            'model_reasoning_effort = "max"\r\n',
        )
        self.write(before)

        result = self.run_manager("--apply")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(expected.encode(), self.target.read_bytes())

    def test_apply_replaces_complete_multiline_managed_assignment(self) -> None:
        before = (
            'name = "luna_worker"\n'
            'model = """wrong\n'
            'multiline value"""\n'
            'model_reasoning_effort = "medium"\n'
            'sandbox_mode = "read-only"\n'
        )
        expected = (
            'name = "luna_worker"\n'
            'model = "gpt-5.6-luna"\n'
            'model_reasoning_effort = "max"\n'
            'sandbox_mode = "read-only"\n'
        )
        self.write(before)

        result = self.run_manager("--apply")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(expected, self.target.read_text())

    def test_apply_ignores_triple_delimiters_inside_single_line_strings(self) -> None:
        before = (
            'description = \'literal """ delimiter\'\n'
            'note = "basic \'\'\' delimiter"\n'
            'model = "wrong-model"\n'
            'model_reasoning_effort = "medium"\n'
        )
        expected = before.replace(
            'model = "wrong-model"\n', 'model = "gpt-5.6-luna"\n'
        ).replace(
            'model_reasoning_effort = "medium"\n',
            'model_reasoning_effort = "max"\n',
        )
        self.write(before)

        result = self.run_manager("--apply")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(expected, self.target.read_text())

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
