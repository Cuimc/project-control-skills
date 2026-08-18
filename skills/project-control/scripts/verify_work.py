#!/usr/bin/env python3
"""Run PLAN-declared verification commands and emit compact, paste-ready evidence."""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from _common import (
    EnvironmentUnavailable,
    ProjectControlError,
    SCHEMA_VERSION,
    acceptance_hash,
    error_result,
    find_repo_root,
    format_result,
    git_file_sets,
    git_head,
    project_control_dir,
    read_control_block,
    resolve_repo_path,
    run_argv,
    scope_fingerprint,
    utc_now,
    validate_plan,
    verification_hash,
)


TOOL = "verify-work"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="Git repository path (default: current directory)")
    parser.add_argument("--plan", help="PLAN.md path; defaults to the sole active or blocked Work")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--verification",
        action="append",
        dest="verification_ids",
        help="Verification ID to run; repeat to select several",
    )
    selection.add_argument(
        "--all",
        action="store_true",
        dest="run_all",
        help="Run every PLAN verification (default: commands mapped to the active milestone)",
    )
    parser.add_argument("--continue-on-failure", action="store_true")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    return parser.parse_args()


def _plan_path(repo: Path, plan_arg: Optional[str]) -> Path:
    project_dir = project_control_dir(repo)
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
    for path in sorted((project_dir / "work").glob("*/PLAN.md")):
        data = read_control_block(path, "work-plan")
        validate_plan(data)
        if data["status"] in {"active", "blocked"}:
            candidates.append(path)
    if len(candidates) != 1:
        raise ProjectControlError("--plan is required unless exactly one active or blocked Work exists")
    return candidates[0]


def _observed(run: Dict[str, Any]) -> str:
    source = run["stdout"].strip() or run["stderr"].strip()
    first_line = source.splitlines()[0] if source else f"exit {run['returncode']}"
    return first_line[:240]


def verify(
    repo_arg: str,
    plan_arg: Optional[str],
    selected_ids: Optional[List[str]],
    run_all: bool,
    continue_on_failure: bool,
) -> Dict[str, Any]:
    repo = find_repo_root(Path(repo_arg))
    plan_path = _plan_path(repo, plan_arg)
    plan = read_control_block(plan_path, "work-plan")
    validate_plan(plan)

    definitions = plan["verification"]
    selection_mode = "all" if run_all else "active-milestone"
    target_milestone: Optional[str] = None
    if selected_ids:
        selection_mode = "explicit"
        unknown = sorted(set(selected_ids) - {item["id"] for item in definitions})
        if unknown:
            raise ProjectControlError(f"unknown verification id(s): {', '.join(unknown)}")
        wanted = set(selected_ids)
        definitions = [item for item in definitions if item["id"] in wanted]
    elif not run_all and plan.get("active_milestone") is not None:
        target_milestone = plan["active_milestone"]
        milestone = next(item for item in plan["milestones"] if item["id"] == target_milestone)
        target_acceptance = set(milestone.get("acceptance", []))
        definitions = [item for item in definitions if target_acceptance.intersection(item["acceptance"])]
    elif not run_all:
        selection_mode = "all-no-active-milestone"
    if not definitions:
        raise ProjectControlError("PLAN declares no verification commands to run")

    head_at_start = git_head(repo)
    runs: List[Dict[str, Any]] = []
    evidence: List[Dict[str, Any]] = []
    all_passed = True

    for definition in definitions:
        include = definition.get("impact_scope", plan["scope"]["include"])
        exclude = definition.get("impact_exclude", plan["scope"].get("exclude", []))
        head_before = git_head(repo)
        dirty_before = git_file_sets(repo)["changed"]
        fingerprint_before = scope_fingerprint(repo, include, exclude)
        run = run_argv(repo, definition)
        head_after = git_head(repo)
        dirty_after = git_file_sets(repo)["changed"]
        fingerprint_after = scope_fingerprint(repo, include, exclude)
        passed = (
            run["returncode"] == 0
            and head_before == head_after
            and dirty_before == dirty_after
            and fingerprint_before == fingerprint_after
        )
        if not passed:
            all_passed = False

        recorded_at = utc_now()
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        item = {
            "id": f"E-{stamp}-{definition['id']}",
            "verification_id": definition["id"],
            "acceptance": definition["acceptance"],
            "result": "pass" if passed else "fail",
            "head": head_after,
            "recorded_at": recorded_at,
            "impact_scope": include,
            "impact_exclude": exclude,
            "verification_hash": verification_hash(definition),
            "acceptance_hash": acceptance_hash(plan, definition["acceptance"]),
            "impact_fingerprint": fingerprint_after,
            "observed": _observed(run),
        }
        evidence.append(item)
        runs.append(
            {
                "verification_id": definition["id"],
                "argv": definition["argv"],
                "head_before": head_before,
                "head_after": head_after,
                "dirty_before": dirty_before,
                "dirty_after": dirty_after,
                "impact_fingerprint_before": fingerprint_before,
                "impact_fingerprint_after": fingerprint_after,
                "passed": passed,
                **run,
            }
        )
        if not passed and not continue_on_failure:
            break

    return {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL,
        "result": "pass" if all_passed else "fail",
        "repo": str(repo),
        "plan": str(plan_path.relative_to(repo)),
        "work_id": plan["work_id"],
        "selection_mode": selection_mode,
        "target_milestone": target_milestone,
        "head": git_head(repo),
        "head_at_start": head_at_start,
        "runs": runs,
        "evidence": evidence,
        "persistence_required": "Copy compact evidence entries into PLAN.md; this script does not modify state.",
    }


def main() -> int:
    args = parse_args()
    try:
        data = verify(args.repo, args.plan, args.verification_ids, args.run_all, args.continue_on_failure)
    except EnvironmentUnavailable as exc:
        print(error_result(TOOL, str(exc), args.format))
        return 3
    except ProjectControlError as exc:
        print(error_result(TOOL, str(exc), args.format))
        return 2

    lines = [
        f"VERIFY: {data['result'].upper()}",
        f"Work: {data['work_id']}",
        f"Selection: {data['selection_mode']}",
        f"HEAD: {data['head']}",
    ]
    for run in data["runs"]:
        state = "PASS" if run["passed"] else "FAIL"
        lines.append(f"{run['verification_id']}: {state} exit={run['returncode']} duration={run['duration_sec']}s")
    lines.append("Persist the emitted evidence in PLAN.md before claiming completion.")
    print(format_result(data, args.format, lines))
    return 0 if data["result"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
