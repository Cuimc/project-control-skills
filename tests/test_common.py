from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from helpers import SCRIPTS, control_document, init_repo, plan_data


sys.path.insert(0, str(SCRIPTS))

from _common import (  # noqa: E402
    ProjectControlError,
    path_in_scope,
    read_control_block,
    scope_fingerprint,
    validate_plan,
)


class CommonContractTests(unittest.TestCase):
    def test_read_and_validate_plan(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "PLAN.md"
            data = plan_data("a" * 40)
            path.write_text(control_document(data), encoding="utf-8")
            parsed = read_control_block(path, "work-plan")
            validate_plan(parsed)
            self.assertEqual(parsed["work_id"], "sample-work")

    def test_rejects_unknown_schema_version(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "PLAN.md"
            data = plan_data("a" * 40)
            data["schema_version"] = 99
            path.write_text(control_document(data), encoding="utf-8")
            with self.assertRaises(ProjectControlError):
                read_control_block(path)

    def test_control_block_requires_json_fence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "PLAN.md"
            path.write_text(
                "<!-- project-control:begin -->\n{}\n<!-- project-control:end -->\n",
                encoding="utf-8",
            )
            with self.assertRaises(ProjectControlError):
                read_control_block(path)

    def test_work_id_must_be_kebab_case(self) -> None:
        data = plan_data("a" * 40)
        data["work_id"] = "Invalid Work"
        with self.assertRaises(ProjectControlError):
            validate_plan(data)

    def test_active_work_requires_one_active_milestone(self) -> None:
        data = plan_data("a" * 40)
        data["milestones"][0]["status"] = "pending"
        with self.assertRaises(ProjectControlError):
            validate_plan(data)

    def test_active_work_may_wait_for_final_gate_after_all_milestones(self) -> None:
        data = plan_data(
            "a" * 40,
            milestone_status="done",
            active_milestone=None,
            next_action=None,
        )
        validate_plan(data)

    def test_verification_cwd_cannot_escape_repository(self) -> None:
        data = plan_data("a" * 40)
        data["verification"][0]["cwd"] = "../outside"
        with self.assertRaises(ProjectControlError):
            validate_plan(data)

    def test_verification_cannot_embed_shell_command_string(self) -> None:
        data = plan_data("a" * 40)
        data["verification"][0]["argv"] = ["sh", "-c", "echo unsafe && exit 0"]
        with self.assertRaises(ProjectControlError):
            validate_plan(data)

    def test_verification_impact_scope_must_be_an_array(self) -> None:
        data = plan_data("a" * 40)
        data["verification"][0]["impact_scope"] = "src/**"
        with self.assertRaises(ProjectControlError):
            validate_plan(data)

    def test_scope_matching_honors_excludes(self) -> None:
        self.assertTrue(path_in_scope("src/auth/token.py", ["src/**"], ["src/generated/**"]))
        self.assertFalse(path_in_scope("src/generated/token.py", ["src/**"], ["src/generated/**"]))
        self.assertFalse(path_in_scope("docs/guide.md", ["src/**"], []))

    def test_scope_fingerprint_changes_with_content(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            init_repo(repo)
            first = scope_fingerprint(repo, ["src/**"], [])
            (repo / "src" / "value.txt").write_text("changed\n", encoding="utf-8")
            second = scope_fingerprint(repo, ["src/**"], [])
            self.assertNotEqual(first, second)


if __name__ == "__main__":
    unittest.main()
