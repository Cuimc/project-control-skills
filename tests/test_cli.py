from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import (
    bootstrap_and_commit,
    control_document,
    git,
    init_repo,
    plan_data,
    run_script,
    write_plan,
)


class CliIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp.name)
        init_repo(self.repo)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_bootstrap_refuses_overwrite_and_inspect_rebuilds_status(self) -> None:
        first = run_script("bootstrap_project.py", self.repo, "--project-name", "Example", "--format", "json")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        payload = json.loads(first.stdout)
        self.assertTrue((self.repo / ".project" / "PROJECT.md").exists())
        self.assertEqual(payload["result"], "pass")

        second = run_script("bootstrap_project.py", self.repo, "--project-name", "Example", "--format", "json")
        self.assertEqual(second.returncode, 2)

        inspected = run_script("inspect_project.py", self.repo, "--write-status", "--format", "json")
        self.assertEqual(inspected.returncode, 0, inspected.stdout + inspected.stderr)
        inspected_payload = json.loads(inspected.stdout)
        self.assertEqual(inspected_payload["result"], "pass")
        self.assertNotIn("active_plan", inspected_payload)

    def test_verify_evidence_then_detect_content_staleness(self) -> None:
        base = bootstrap_and_commit(self.repo)
        plan_path = write_plan(self.repo, plan_data(base))

        verified = run_script(
            "verify_work.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--format",
            "json",
        )
        self.assertEqual(verified.returncode, 0, verified.stdout + verified.stderr)
        evidence = json.loads(verified.stdout)["evidence"]
        self.assertEqual(evidence[0]["result"], "pass")

        plan = plan_data(base, evidence=evidence)
        write_plan(self.repo, plan)
        clean_check = run_script(
            "check_drift.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--format",
            "json",
        )
        self.assertEqual(clean_check.returncode, 0, clean_check.stdout + clean_check.stderr)
        self.assertEqual(json.loads(clean_check.stdout)["gates"]["evidence"], "PASS")

        (self.repo / "src" / "value.txt").write_text("changed after evidence\n", encoding="utf-8")
        stale_check = run_script(
            "check_drift.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--format",
            "json",
        )
        stale_payload = json.loads(stale_check.stdout)
        self.assertEqual(stale_check.returncode, 1)
        self.assertEqual(stale_payload["result"], "warning")
        self.assertEqual(stale_payload["gates"]["evidence"], "STALE")
        self.assertTrue(stale_payload["evidence"]["stale_evidence"])

    def test_verification_fails_if_command_mutates_impact_scope(self) -> None:
        base = bootstrap_and_commit(self.repo)
        data = plan_data(base)
        data["verification"][0]["argv"] = [
            sys.executable,
            "-c",
            "from pathlib import Path; Path('src/value.txt').write_text('mutated\\n')",
        ]
        plan_path = write_plan(self.repo, data)

        verified = run_script(
            "verify_work.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--format",
            "json",
        )
        payload = json.loads(verified.stdout)
        self.assertEqual(verified.returncode, 1)
        self.assertEqual(payload["result"], "fail")
        self.assertNotEqual(
            payload["runs"][0]["impact_fingerprint_before"],
            payload["runs"][0]["impact_fingerprint_after"],
        )

    def test_verification_defaults_to_active_milestone(self) -> None:
        base = bootstrap_and_commit(self.repo)
        data = plan_data(base)
        data["acceptance"].append({"id": "AC-02", "text": "Future check succeeds", "required": True})
        data["milestones"].append(
            {"id": "M2", "status": "pending", "outcome": "Future stage", "acceptance": ["AC-02"]}
        )
        data["verification"].append(
            {
                "id": "V-02",
                "acceptance": ["AC-02"],
                "argv": [sys.executable, "-c", "raise SystemExit(1)"],
                "cwd": ".",
                "timeout_sec": 30,
            }
        )
        plan_path = write_plan(self.repo, data)

        focused = run_script(
            "verify_work.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--format",
            "json",
        )
        focused_payload = json.loads(focused.stdout)
        self.assertEqual(focused.returncode, 0, focused.stdout + focused.stderr)
        self.assertEqual(focused_payload["selection_mode"], "active-milestone")
        self.assertEqual([item["verification_id"] for item in focused_payload["runs"]], ["V-01"])

        all_checks = run_script(
            "verify_work.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--all",
            "--format",
            "json",
        )
        all_payload = json.loads(all_checks.stdout)
        self.assertEqual(all_checks.returncode, 1)
        self.assertEqual(all_payload["selection_mode"], "all")
        self.assertEqual([item["verification_id"] for item in all_payload["runs"]], ["V-01", "V-02"])

    def test_scope_drift_is_a_gate_failure(self) -> None:
        base = bootstrap_and_commit(self.repo)
        plan_path = write_plan(self.repo, plan_data(base))
        (self.repo / "outside.txt").write_text("not in scope\n", encoding="utf-8")

        checked = run_script(
            "check_drift.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--format",
            "json",
        )
        payload = json.loads(checked.stdout)
        self.assertEqual(checked.returncode, 1)
        self.assertEqual(payload["result"], "fail")
        self.assertEqual(payload["outside_scope"], ["outside.txt"])

    def test_done_work_without_evidence_fails(self) -> None:
        base = bootstrap_and_commit(self.repo)
        data = plan_data(
            base,
            status="done",
            milestone_status="done",
            active_milestone=None,
            next_action=None,
        )
        plan_path = write_plan(self.repo, data)

        checked = run_script(
            "check_drift.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--format",
            "json",
        )
        payload = json.loads(checked.stdout)
        self.assertEqual(checked.returncode, 1)
        self.assertEqual(payload["result"], "fail")
        self.assertIn("work-evidence-missing", {item["code"] for item in payload["findings"]})

    def test_milestone_transition_requires_current_evidence(self) -> None:
        base = bootstrap_and_commit(self.repo)
        plan_path = write_plan(self.repo, plan_data(base))

        checked = run_script(
            "check_drift.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--transition",
            "milestone",
            "--format",
            "json",
        )
        payload = json.loads(checked.stdout)
        self.assertEqual(checked.returncode, 1)
        self.assertEqual(payload["transition"], "milestone")
        self.assertIn("milestone-evidence-missing", {item["code"] for item in payload["findings"]})

    def test_work_transition_passes_before_done_state_is_written(self) -> None:
        base = bootstrap_and_commit(self.repo)
        initial_path = write_plan(self.repo, plan_data(base))
        verified = run_script(
            "verify_work.py",
            self.repo,
            "--plan",
            str(initial_path.relative_to(self.repo)),
            "--format",
            "json",
        )
        self.assertEqual(verified.returncode, 0, verified.stdout + verified.stderr)
        evidence = json.loads(verified.stdout)["evidence"]
        ready = plan_data(
            base,
            milestone_status="done",
            active_milestone=None,
            evidence=evidence,
            next_action=None,
        )
        plan_path = write_plan(self.repo, ready)

        checked = run_script(
            "check_drift.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--transition",
            "work",
            "--format",
            "json",
        )
        payload = json.loads(checked.stdout)
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertEqual(payload["result"], "pass")
        self.assertEqual(payload["transition"], "work")
        ready["last_gate"] = payload["gate_record"]
        write_plan(self.repo, ready)
        inspected = run_script("inspect_project.py", self.repo, "--write-status", "--format", "json")
        inspected_payload = json.loads(inspected.stdout)
        self.assertEqual(inspected.returncode, 0, inspected.stdout + inspected.stderr)
        self.assertTrue(inspected_payload["last_gate_current"])
        self.assertEqual(inspected_payload["last_gate"]["transition"], "work")

        (self.repo / "src" / "value.txt").write_text("changed after gate\n", encoding="utf-8")
        stale = run_script("inspect_project.py", self.repo, "--format", "json")
        stale_payload = json.loads(stale.stdout)
        self.assertEqual(stale.returncode, 1)
        self.assertFalse(stale_payload["last_gate_current"])
        self.assertIn("gate-stale", {item["code"] for item in stale_payload["findings"]})

    def test_full_work_transition_requires_approved_spec(self) -> None:
        base = bootstrap_and_commit(self.repo)
        initial = plan_data(base)
        initial["rigor"] = "full"
        plan_path = write_plan(self.repo, initial)
        spec = {
            "schema_version": 1,
            "kind": "work-spec",
            "work_id": initial["work_id"],
            "status": "draft",
        }
        plan_path.with_name("SPEC.md").write_text(control_document(spec, "Specification"), encoding="utf-8")
        verified = run_script(
            "verify_work.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--format",
            "json",
        )
        self.assertEqual(verified.returncode, 0, verified.stdout + verified.stderr)
        ready = plan_data(
            base,
            milestone_status="done",
            active_milestone=None,
            evidence=json.loads(verified.stdout)["evidence"],
            next_action=None,
        )
        ready["rigor"] = "full"
        write_plan(self.repo, ready)

        checked = run_script(
            "check_drift.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--transition",
            "work",
            "--format",
            "json",
        )
        payload = json.loads(checked.stdout)
        self.assertEqual(checked.returncode, 1)
        self.assertEqual(payload["result"], "needs_decision")
        self.assertIn("full-spec-not-approved", {item["code"] for item in payload["findings"]})
        self.assertEqual(payload["gates"]["architecture"], "PASS")
        self.assertEqual(payload["gates"]["continuity"], "NEEDS_DECISION")

    def test_inspect_rejects_full_work_without_spec(self) -> None:
        base = bootstrap_and_commit(self.repo)
        full = plan_data(base)
        full["rigor"] = "full"
        write_plan(self.repo, full)

        inspected = run_script("inspect_project.py", self.repo, "--format", "json")
        payload = json.loads(inspected.stdout)
        self.assertEqual(inspected.returncode, 1)
        self.assertEqual(payload["result"], "fail")
        self.assertIn("full-spec-missing", {item["code"] for item in payload["findings"]})

    def test_confirmed_invariant_requires_decision(self) -> None:
        base = bootstrap_and_commit(self.repo)
        plan_path = write_plan(self.repo, plan_data(base))
        architecture_path = self.repo / ".project" / "ARCHITECTURE.md"
        architecture = {
            "schema_version": 1,
            "kind": "architecture",
            "invariants": [
                {
                    "id": "ARCH-001",
                    "level": "confirmed",
                    "description": "Review changes to source structure",
                    "scope": ["src/**"],
                }
            ],
        }
        architecture_path.write_text(control_document(architecture, "Architecture"), encoding="utf-8")
        (self.repo / "src" / "value.txt").write_text("architecture-sensitive\n", encoding="utf-8")

        checked = run_script(
            "check_drift.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--format",
            "json",
        )
        payload = json.loads(checked.stdout)
        self.assertEqual(checked.returncode, 1)
        self.assertEqual(payload["result"], "needs_decision")
        self.assertEqual(payload["gates"]["architecture"], "NEEDS_DECISION")

    def test_enforced_invariant_failure_blocks_gate(self) -> None:
        base = bootstrap_and_commit(self.repo)
        plan_path = write_plan(self.repo, plan_data(base))
        architecture_path = self.repo / ".project" / "ARCHITECTURE.md"
        architecture = {
            "schema_version": 1,
            "kind": "architecture",
            "invariants": [
                {
                    "id": "ARCH-001",
                    "level": "enforced",
                    "description": "Changed source must pass the boundary check",
                    "scope": ["src/**"],
                    "check": {
                        "argv": [sys.executable, "-c", "raise SystemExit(1)"],
                        "cwd": ".",
                        "timeout_sec": 30,
                    },
                }
            ],
        }
        architecture_path.write_text(control_document(architecture, "Architecture"), encoding="utf-8")
        (self.repo / "src" / "value.txt").write_text("architecture-sensitive\n", encoding="utf-8")

        checked = run_script(
            "check_drift.py",
            self.repo,
            "--plan",
            str(plan_path.relative_to(self.repo)),
            "--format",
            "json",
        )
        payload = json.loads(checked.stdout)
        self.assertEqual(checked.returncode, 1)
        self.assertEqual(payload["result"], "fail")
        self.assertEqual(payload["gates"]["architecture"], "FAIL")
        self.assertIn("enforced-invariant-failed", {item["code"] for item in payload["findings"]})

    def test_bootstrap_rejects_project_control_symlink(self) -> None:
        outside = self.repo / "outside-control"
        outside.mkdir()
        (self.repo / ".project").symlink_to(outside, target_is_directory=True)

        bootstrapped = run_script(
            "bootstrap_project.py",
            self.repo,
            "--project-name",
            "Example",
            "--format",
            "json",
        )
        self.assertEqual(bootstrapped.returncode, 2)
        self.assertIn("not a symlink", json.loads(bootstrapped.stdout)["error"])

    def test_inspect_rejects_multiple_active_work(self) -> None:
        base = bootstrap_and_commit(self.repo)
        write_plan(self.repo, plan_data(base))
        second = plan_data(base)
        second["work_id"] = "second-work"
        second_path = self.repo / ".project" / "work" / "second-work" / "PLAN.md"
        second_path.parent.mkdir(parents=True)
        second_path.write_text(control_document(second, "Second"), encoding="utf-8")

        inspected = run_script("inspect_project.py", self.repo, "--format", "json")
        payload = json.loads(inspected.stdout)
        self.assertEqual(inspected.returncode, 1)
        self.assertEqual(payload["result"], "fail")
        self.assertIn("multiple-current-work", {item["code"] for item in payload["findings"]})


if __name__ == "__main__":
    unittest.main()
