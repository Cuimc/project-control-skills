#!/usr/bin/env python3
"""Reconcile Git and .project state, optionally rebuilding derived STATUS.md."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from _common import (
    CONTROL_BEGIN,
    CONTROL_END,
    EnvironmentUnavailable,
    ProjectControlError,
    SCHEMA_VERSION,
    error_result,
    find_repo_root,
    format_result,
    gate_definition_hash,
    git_changed_since,
    git_file_sets,
    git_head,
    hash_json,
    project_control_dir,
    read_control_block,
    scope_fingerprint,
    utc_now,
    validate_architecture,
    validate_plan,
    validate_project,
    validate_spec,
    validate_status,
    write_atomic,
)


TOOL = "inspect-project"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="Git repository path (default: current directory)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--write-status", action="store_true", help="Atomically rebuild .project/STATUS.md")
    return parser.parse_args()


def _load_plans(project_dir: Path) -> List[Tuple[Path, Dict[str, Any]]]:
    plans: List[Tuple[Path, Dict[str, Any]]] = []
    work_dir = project_dir / "work"
    if not work_dir.exists():
        return plans
    for path in sorted(work_dir.glob("*/PLAN.md")):
        data = read_control_block(path, "work-plan")
        validate_plan(data)
        plans.append((path, data))
    return plans


def _finding(level: str, code: str, message: str, **extra: Any) -> Dict[str, Any]:
    value = {"level": level, "code": code, "message": message}
    value.update(extra)
    return value


def inspect(repo_arg: str) -> Dict[str, Any]:
    repo = find_repo_root(Path(repo_arg))
    project_dir = project_control_dir(repo)
    head = git_head(repo)
    file_sets = git_file_sets(repo)
    findings: List[Dict[str, Any]] = []

    if not project_dir.exists():
        return {
            "schema_version": SCHEMA_VERSION,
            "tool": TOOL,
            "result": "uninitialized",
            "repo": str(repo),
            "head": head,
            "dirty": bool(file_sets["changed"]),
            "files": file_sets,
            "active_work": None,
            "active_milestone": None,
            "findings": [_finding("warning", "uninitialized", "repository has no .project control directory")],
        }

    project = read_control_block(project_dir / "PROJECT.md", "project")
    validate_project(project)
    architecture = read_control_block(project_dir / "ARCHITECTURE.md", "architecture")
    validate_architecture(architecture)
    plans = _load_plans(project_dir)
    spec_status_by_work: Dict[str, Optional[str]] = {}

    current = [(path, data) for path, data in plans if data["status"] in {"active", "blocked"}]
    if len(current) > 1:
        findings.append(
            _finding(
                "error",
                "multiple-current-work",
                "one worktree may have at most one active or blocked Work",
                work_ids=[data["work_id"] for _, data in current],
            )
        )

    for path, plan in plans:
        if path.parent.name != plan["work_id"]:
            findings.append(
                _finding(
                    "error",
                    "work-id-mismatch",
                    f"PLAN work_id {plan['work_id']!r} does not match directory {path.parent.name!r}",
                    path=str(path.relative_to(repo)),
                )
            )
        if plan["status"] == "done":
            findings.append(
                _finding(
                    "warning",
                    "done-not-archived",
                    f"completed Work {plan['work_id']} remains in .project/work",
                )
            )

        spec_path = path.with_name("SPEC.md")
        if plan["rigor"] == "full" and not spec_path.exists():
            findings.append(
                _finding(
                    "error",
                    "full-spec-missing",
                    f"Full Work {plan['work_id']} requires SPEC.md",
                    path=str(spec_path.relative_to(repo)),
                )
            )
        elif spec_path.exists():
            spec = read_control_block(spec_path, "work-spec")
            validate_spec(spec)
            spec_status_by_work[plan["work_id"]] = spec["status"]
            if spec["work_id"] != plan["work_id"]:
                findings.append(
                    _finding(
                        "error",
                        "spec-work-id-mismatch",
                        f"SPEC work_id {spec['work_id']!r} does not match PLAN work_id {plan['work_id']!r}",
                        path=str(spec_path.relative_to(repo)),
                    )
                )
            if spec["status"] == "superseded" and plan["status"] in {"active", "blocked", "done"}:
                findings.append(
                    _finding(
                        "error",
                        "active-work-spec-superseded",
                        f"current Work {plan['work_id']} cannot use a superseded SPEC",
                        path=str(spec_path.relative_to(repo)),
                    )
                )

    active_plan: Optional[Dict[str, Any]] = current[0][1] if len(current) == 1 else None
    active_work = active_plan["work_id"] if active_plan else None
    active_milestone = active_plan.get("active_milestone") if active_plan else None
    remaining_milestones = [
        {"id": item["id"], "status": item["status"], "outcome": item["outcome"]}
        for item in (active_plan or {}).get("milestones", [])
        if item["status"] != "done"
    ]
    blockers = (active_plan or {}).get("blockers", [])
    next_action = (active_plan or {}).get("next")
    last_gate = (active_plan or {}).get("last_gate")
    last_gate_current: Optional[bool] = None
    if active_plan and last_gate is not None:
        stale_reasons: List[str] = []
        implementation_changed = sorted(
            item
            for item in git_changed_since(repo, active_plan["base_ref"])
            if not item.startswith(".project/")
        )
        if last_gate["change_set_hash"] != hash_json(implementation_changed):
            stale_reasons.append("Work implementation change set changed")
        current_scope_fingerprint = scope_fingerprint(
            repo,
            active_plan["scope"]["include"],
            active_plan["scope"].get("exclude", []),
        )
        if last_gate["scope_fingerprint"] != current_scope_fingerprint:
            stale_reasons.append("Work-scope content changed")
        current_definition_hash = gate_definition_hash(
            active_plan,
            architecture,
            spec_status_by_work.get(active_plan["work_id"]),
        )
        if last_gate["definition_hash"] != current_definition_hash:
            stale_reasons.append("Gate definition changed")
        last_gate_current = not stale_reasons
        if stale_reasons:
            findings.append(
                _finding(
                    "warning",
                    "gate-stale",
                    "the last recorded gate no longer matches repository reality",
                    reasons=stale_reasons,
                )
            )
    status_gate = last_gate if last_gate_current is not False else None

    status_path = project_dir / "STATUS.md"
    status: Optional[Dict[str, Any]] = None
    if status_path.exists():
        status = read_control_block(status_path, "status")
        validate_status(status)
        expected = {
            "head": head,
            "active_work": active_work,
            "active_milestone": active_milestone,
            "gate": status_gate,
        }
        mismatches = {key: {"status": status.get(key), "actual": value} for key, value in expected.items() if status.get(key) != value}
        if mismatches:
            findings.append(
                _finding("warning", "status-stale", "STATUS.md disagrees with authoritative sources", mismatches=mismatches)
            )
    else:
        findings.append(_finding("warning", "status-missing", "derived STATUS.md is missing"))

    has_error = any(item["level"] == "error" for item in findings)
    has_warning = any(item["level"] == "warning" for item in findings)
    result = "fail" if has_error else ("warning" if has_warning else "pass")
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL,
        "result": result,
        "repo": str(repo),
        "head": head,
        "dirty": bool(file_sets["changed"]),
        "files": file_sets,
        "project": {"project_id": project["project_id"], "status": project["status"]},
        "architecture_invariants": len(architecture["invariants"]),
        "work_count": len(plans),
        "active_work": active_work,
        "active_milestone": active_milestone,
        "rigor": active_plan.get("rigor") if active_plan else None,
        "goal": active_plan.get("goal") if active_plan else None,
        "remaining_milestones": remaining_milestones,
        "blockers": blockers,
        "next": next_action,
        "last_gate": last_gate,
        "last_gate_current": last_gate_current,
        "findings": findings,
    }


def _gate_label(gate: Optional[Dict[str, Any]]) -> str:
    if gate is None:
        return "UNKNOWN"
    return f"{gate['result'].upper()} ({gate['transition']} @ {gate['head'][:12]})"


def _status_markdown(data: Dict[str, Any]) -> str:
    control = {
        "schema_version": SCHEMA_VERSION,
        "kind": "status",
        "generated_at": utc_now(),
        "head": data["head"],
        "active_work": data.get("active_work"),
        "active_milestone": data.get("active_milestone"),
        "gate": data.get("last_gate") if data.get("last_gate_current") is not False else None,
    }
    blockers = data.get("blockers", [])
    next_action = data.get("next") or "none"
    lines = [
        "<!-- project-control:generated; do not edit manually -->",
        CONTROL_BEGIN,
        "```json",
        json.dumps(control, ensure_ascii=False, indent=2),
        "```",
        CONTROL_END,
        "",
        "# Project Status",
        "",
        f"- Active work: {data.get('active_work') or 'none'}",
        f"- Active milestone: {data.get('active_milestone') or 'none'}",
        f"- Gate: {_gate_label(control['gate'])}",
        f"- Dirty files: {len(data['files']['changed'])}",
        f"- Next: {next_action}",
        "",
        "## Blockers",
        "",
    ]
    lines.extend(f"- {item}" for item in blockers)
    if not blockers:
        lines.append("- None")
    lines.extend(
        [
            "",
            "This file is a generated view. Rebuild it with `inspect_project.py --write-status`.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    args = parse_args()
    try:
        data = inspect(args.repo)
        if args.write_status:
            if data["result"] == "uninitialized":
                raise ProjectControlError("cannot write STATUS before project-control bootstrap")
            if any(item["code"] == "multiple-current-work" for item in data["findings"]):
                raise ProjectControlError("cannot write STATUS while multiple Work items are active or blocked")
            status_path = Path(data["repo"]) / ".project" / "STATUS.md"
            write_atomic(status_path, _status_markdown(data))
            data = inspect(data["repo"])
            data["status_written"] = str(status_path)
    except EnvironmentUnavailable as exc:
        print(error_result(TOOL, str(exc), args.format))
        return 3
    except ProjectControlError as exc:
        print(error_result(TOOL, str(exc), args.format))
        return 2

    lines = [
        f"INSPECT: {data['result'].upper()}",
        f"HEAD: {data['head']}",
        f"Dirty files: {len(data['files']['changed'])}",
        f"Active work: {data.get('active_work') or 'none'}",
        f"Active milestone: {data.get('active_milestone') or 'none'}",
    ]
    lines.extend(f"{item['level'].upper()} {item['code']}: {item['message']}" for item in data["findings"])
    print(format_result(data, args.format, lines))
    return 0 if data["result"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
