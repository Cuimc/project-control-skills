#!/usr/bin/env python3
"""Check scope, architecture, evidence freshness, and milestone continuity."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set

from _common import (
    EnvironmentUnavailable,
    ProjectControlError,
    SCHEMA_VERSION,
    acceptance_hash,
    error_result,
    find_repo_root,
    format_result,
    gate_definition_hash,
    git_changed_since,
    git_file_sets,
    git_head,
    hash_json,
    matches_any,
    path_in_scope,
    project_control_dir,
    read_control_block,
    resolve_repo_path,
    run_argv,
    run_git,
    scope_fingerprint,
    utc_now,
    validate_architecture,
    validate_plan,
    validate_spec,
    verification_hash,
)


TOOL = "check-drift"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="Git repository path (default: current directory)")
    parser.add_argument("--plan", help="PLAN.md path; defaults to the sole active or blocked Work")
    parser.add_argument(
        "--transition",
        choices=("audit", "milestone", "work"),
        default="audit",
        help="State transition to gate (default: audit persisted state only)",
    )
    parser.add_argument("--format", choices=("text", "json"), default="text")
    return parser.parse_args()


def _plan_path(repo: Path, plan_arg: Optional[str]) -> Path:
    if plan_arg:
        candidate = Path(plan_arg)
        if candidate.is_absolute():
            try:
                candidate.resolve().relative_to(repo)
            except ValueError as exc:
                raise ProjectControlError(f"PLAN path escapes repository: {candidate}") from exc
            return candidate.resolve()
        return resolve_repo_path(repo, plan_arg)

    candidates: List[Path] = []
    for path in sorted((repo / ".project" / "work").glob("*/PLAN.md")):
        data = read_control_block(path, "work-plan")
        validate_plan(data)
        if data["status"] in {"active", "blocked"}:
            candidates.append(path)
    if len(candidates) != 1:
        raise ProjectControlError("--plan is required unless exactly one active or blocked Work exists")
    return candidates[0]


def _finding(level: str, code: str, message: str, **extra: Any) -> Dict[str, Any]:
    item = {"level": level, "code": code, "message": message}
    item.update(extra)
    return item


def _revision_exists(repo: Path, revision: str) -> bool:
    if revision == "UNBORN":
        return git_head(repo) == "UNBORN"
    output = run_git(repo, ["rev-parse", "--verify", f"{revision}^{{commit}}"], allow_failure=True)
    return bool(output.strip())


def _evidence_state(repo: Path, plan: Dict[str, Any]) -> Dict[str, Any]:
    verification_by_id = {item["id"]: item for item in plan["verification"]}
    current: List[str] = []
    stale: List[Dict[str, Any]] = []
    covered_acceptance: Set[str] = set()

    for evidence in plan["evidence"]:
        if evidence["result"] != "pass":
            continue
        reasons: List[str] = []
        verification = verification_by_id[evidence["verification_id"]]
        if not _revision_exists(repo, evidence["head"]):
            reasons.append("evidence Git revision is unavailable")
        if evidence["verification_hash"] != verification_hash(verification):
            reasons.append("verification definition changed")
        if evidence["acceptance_hash"] != acceptance_hash(plan, evidence["acceptance"]):
            reasons.append("acceptance criterion changed")
        fingerprint = scope_fingerprint(repo, evidence["impact_scope"], evidence.get("impact_exclude", []))
        if evidence["impact_fingerprint"] != fingerprint:
            reasons.append("impact-scope content changed")
        if reasons:
            stale.append({"evidence_id": evidence["id"], "reasons": reasons})
        else:
            current.append(evidence["id"])
            covered_acceptance.update(evidence["acceptance"])

    required = {item["id"] for item in plan["acceptance"] if item.get("required", True)}
    return {
        "current_evidence": current,
        "stale_evidence": stale,
        "covered_acceptance": sorted(covered_acceptance),
        "missing_required_acceptance": sorted(required - covered_acceptance),
    }


def check(repo_arg: str, plan_arg: Optional[str], transition: str) -> Dict[str, Any]:
    repo = find_repo_root(Path(repo_arg))
    project_dir = project_control_dir(repo)
    if not project_dir.exists():
        raise ProjectControlError("repository has no .project control directory")

    plan_path = _plan_path(repo, plan_arg)
    plan = read_control_block(plan_path, "work-plan")
    validate_plan(plan)
    architecture = read_control_block(project_dir / "ARCHITECTURE.md", "architecture")
    validate_architecture(architecture)

    findings: List[Dict[str, Any]] = []
    spec_status: Optional[str] = None
    spec_path = plan_path.with_name("SPEC.md")
    if plan["rigor"] == "full" and not spec_path.exists():
        findings.append(
            _finding(
                "error",
                "full-spec-missing",
                "Full Work requires SPEC.md",
                path=str(spec_path.relative_to(repo)),
            )
        )
    elif spec_path.exists():
        spec = read_control_block(spec_path, "work-spec")
        validate_spec(spec)
        spec_status = spec["status"]
        if spec["work_id"] != plan["work_id"]:
            findings.append(
                _finding(
                    "error",
                    "spec-work-id-mismatch",
                    "SPEC and PLAN work_id values disagree",
                    spec_work_id=spec["work_id"],
                    plan_work_id=plan["work_id"],
                )
            )
        if spec["status"] == "superseded" and plan["status"] in {"active", "blocked", "done"}:
            findings.append(
                _finding(
                    "error",
                    "active-work-spec-superseded",
                    "current Work cannot use a superseded SPEC",
                )
            )
        if plan["rigor"] == "full" and transition == "work" and spec["status"] != "approved":
            findings.append(
                _finding(
                    "decision",
                    "full-spec-not-approved",
                    "Full Work requires an approved SPEC before the Work transition",
                    spec_status=spec["status"],
                )
            )
        if plan["rigor"] == "full" and plan["status"] == "done" and spec["status"] != "approved":
            findings.append(
                _finding(
                    "error",
                    "done-work-spec-not-approved",
                    "done Full Work must retain an approved SPEC",
                    spec_status=spec["status"],
                )
            )
    changed = git_changed_since(repo, plan["base_ref"])
    implementation_changed = sorted(path for path in changed if not path.startswith(".project/"))
    outside_scope = sorted(
        path
        for path in implementation_changed
        if not path_in_scope(path, plan["scope"]["include"], plan["scope"].get("exclude", []))
    )
    if outside_scope:
        findings.append(
            _finding(
                "error",
                "scope-drift",
                "implementation files changed outside PLAN scope",
                files=outside_scope,
            )
        )

    invariant_runs: List[Dict[str, Any]] = []
    for invariant in architecture["invariants"]:
        affected = sorted(path for path in implementation_changed if matches_any(path, invariant.get("scope", ["**"])))
        if not affected:
            continue
        level = invariant["level"]
        if level == "observed":
            findings.append(
                _finding("info", "observed-pattern-affected", invariant["description"], invariant_id=invariant["id"], files=affected)
            )
        elif level == "candidate":
            findings.append(
                _finding("warning", "candidate-invariant-affected", invariant["description"], invariant_id=invariant["id"], files=affected)
            )
        elif level == "confirmed":
            findings.append(
                _finding(
                    "decision",
                    "confirmed-invariant-review",
                    invariant["description"],
                    invariant_id=invariant["id"],
                    files=affected,
                )
            )
        elif level == "enforced":
            head_before = git_head(repo)
            dirty_before = git_file_sets(repo)["changed"]
            run = run_argv(repo, invariant["check"])
            head_after = git_head(repo)
            dirty_after = git_file_sets(repo)["changed"]
            mutated = head_before != head_after or dirty_before != dirty_after
            invariant_runs.append(
                {
                    "invariant_id": invariant["id"],
                    "files": affected,
                    "head_before": head_before,
                    "head_after": head_after,
                    "dirty_before": dirty_before,
                    "dirty_after": dirty_after,
                    "mutated_repository": mutated,
                    **run,
                }
            )
            if mutated:
                findings.append(
                    _finding(
                        "error",
                        "invariant-check-mutated-repository",
                        f"enforced check {invariant['id']} changed repository state",
                        invariant_id=invariant["id"],
                    )
                )
            if run["returncode"] != 0:
                findings.append(
                    _finding(
                        "error",
                        "enforced-invariant-failed",
                        invariant["description"],
                        invariant_id=invariant["id"],
                        files=affected,
                        returncode=run["returncode"],
                    )
                )

    evidence = _evidence_state(repo, plan)
    for item in evidence["stale_evidence"]:
        findings.append(
            _finding(
                "warning",
                "evidence-stale",
                f"evidence {item['evidence_id']} is stale",
                reasons=item["reasons"],
            )
        )

    current_covered = set(evidence["covered_acceptance"])
    milestones_to_gate = [item for item in plan["milestones"] if item["status"] == "done"]
    if transition == "milestone":
        active_id = plan.get("active_milestone")
        active = next((item for item in plan["milestones"] if item["id"] == active_id), None)
        if active is None:
            findings.append(
                _finding(
                    "error",
                    "milestone-transition-unavailable",
                    "milestone transition requires an active or blocked milestone",
                )
            )
        else:
            milestones_to_gate.append(active)
            if plan["status"] == "blocked" or active["status"] == "blocked" or plan.get("blockers"):
                findings.append(
                    _finding(
                        "error",
                        "milestone-transition-blocked",
                        f"milestone {active['id']} cannot complete while blockers remain",
                        blockers=plan.get("blockers", []),
                    )
                )

    gated_milestones: Set[str] = set()
    for milestone in milestones_to_gate:
        if milestone["id"] in gated_milestones:
            continue
        gated_milestones.add(milestone["id"])
        missing = sorted(set(milestone.get("acceptance", [])) - current_covered)
        if missing:
            findings.append(
                _finding(
                    "error",
                    "milestone-evidence-missing",
                    f"milestone {milestone['id']} lacks current evidence",
                    milestone_id=milestone["id"],
                    acceptance=missing,
                )
            )

    gate_work_completion = plan["status"] == "done" or transition == "work"
    if gate_work_completion:
        if evidence["missing_required_acceptance"]:
            findings.append(
                _finding(
                    "error",
                    "work-evidence-missing",
                    "done Work lacks current evidence for required acceptance",
                    acceptance=evidence["missing_required_acceptance"],
                )
            )
        remaining = [item["id"] for item in plan["milestones"] if item["status"] != "done"]
        if remaining:
            findings.append(
                _finding(
                    "error",
                    "work-milestones-remaining",
                    "Work cannot complete while milestones remain",
                    milestones=remaining,
                )
            )
        if plan.get("active_milestone") is not None:
            findings.append(
                _finding(
                    "error",
                    "work-active-milestone",
                    "Work cannot complete while active_milestone is set",
                    active_milestone=plan["active_milestone"],
                )
            )
        if plan["status"] in {"proposed", "blocked"}:
            findings.append(
                _finding(
                    "error",
                    "work-status-not-ready",
                    f"Work status {plan['status']} is not ready for completion",
                )
            )
        if plan.get("blockers"):
            findings.append(_finding("error", "done-work-blocked", "done Work still contains blockers"))
        if plan.get("next"):
            findings.append(_finding("error", "done-work-has-next", "done Work still declares a next action"))

    has_error = any(item["level"] == "error" for item in findings)
    needs_decision = any(item["level"] == "decision" for item in findings)
    has_stale_evidence = bool(evidence["stale_evidence"])
    result = "fail" if (has_error or (has_stale_evidence and transition != "audit")) else (
        "needs_decision" if needs_decision else ("warning" if has_stale_evidence else "pass")
    )
    scope_gate = "FAIL" if outside_scope else "PASS"
    architecture_needs_decision = any(item["code"] == "confirmed-invariant-review" for item in findings)
    architecture_gate = "FAIL" if any(
        item["code"] in {"enforced-invariant-failed", "invariant-check-mutated-repository"} for item in findings
    ) else (
        "NEEDS_DECISION" if architecture_needs_decision else "PASS"
    )
    evidence_gate = "FAIL" if any(
        item["code"] in {"milestone-evidence-missing", "work-evidence-missing"} for item in findings
    ) else ("STALE" if evidence["stale_evidence"] else "PASS")
    continuity_failed = any(
        item["code"]
        in {
            "milestone-transition-unavailable",
            "milestone-transition-blocked",
            "work-milestones-remaining",
            "work-active-milestone",
            "work-status-not-ready",
            "done-work-blocked",
            "done-work-has-next",
        }
        for item in findings
    )
    continuity_needs_decision = any(item["code"] == "full-spec-not-approved" for item in findings)
    continuity_gate = "FAIL" if continuity_failed else (
        "NEEDS_DECISION" if continuity_needs_decision else "PASS"
    )
    gates = {
        "scope": scope_gate,
        "architecture": architecture_gate,
        "evidence": evidence_gate,
        "continuity": continuity_gate,
    }
    current_head = git_head(repo)
    gate_record = {
        "result": result,
        "transition": transition,
        "head": current_head,
        "checked_at": utc_now(),
        "base_ref": plan["base_ref"],
        "change_set_hash": hash_json(implementation_changed),
        "definition_hash": gate_definition_hash(plan, architecture, spec_status),
        "scope_fingerprint": scope_fingerprint(
            repo,
            plan["scope"]["include"],
            plan["scope"].get("exclude", []),
        ),
        "gates": gates,
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL,
        "result": result,
        "repo": str(repo),
        "head": current_head,
        "plan": str(plan_path.relative_to(repo)),
        "work_id": plan["work_id"],
        "spec_status": spec_status,
        "transition": transition,
        "changed_files": sorted(changed),
        "implementation_changed_files": implementation_changed,
        "outside_scope": outside_scope,
        "evidence": evidence,
        "invariant_runs": invariant_runs,
        "gates": gates,
        "gate_record": gate_record,
        "findings": findings,
    }


def main() -> int:
    args = parse_args()
    try:
        data = check(args.repo, args.plan, args.transition)
    except EnvironmentUnavailable as exc:
        print(error_result(TOOL, str(exc), args.format))
        return 3
    except ProjectControlError as exc:
        print(error_result(TOOL, str(exc), args.format))
        return 2

    lines = [
        f"DRIFT: {data['result'].upper()}",
        f"Work: {data['work_id']}",
        f"Transition: {data['transition']}",
        f"HEAD: {data['head']}",
        f"Scope: {data['gates']['scope']}",
        f"Architecture: {data['gates']['architecture']}",
        f"Evidence: {data['gates']['evidence']}",
        f"Continuity: {data['gates']['continuity']}",
    ]
    lines.extend(f"{item['level'].upper()} {item['code']}: {item['message']}" for item in data["findings"])
    print(format_result(data, args.format, lines))
    return 0 if data["result"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
