#!/usr/bin/env python3
"""Shared, dependency-free helpers for the project-control skill."""

from __future__ import annotations

import datetime as dt
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple


SCHEMA_VERSION = 1
CONTROL_BEGIN = "<!-- project-control:begin -->"
CONTROL_END = "<!-- project-control:end -->"
WORK_STATES = {"proposed", "active", "blocked", "done"}
MILESTONE_STATES = {"pending", "active", "blocked", "done"}
RIGOR_LEVELS = {"standard", "full"}
INVARIANT_LEVELS = {"observed", "candidate", "confirmed", "enforced"}
SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
GATE_RESULTS = {"pass", "fail", "needs_decision", "warning"}
GATE_TRANSITIONS = {"audit", "milestone", "work"}
GATE_VALUES = {"PASS", "FAIL", "NEEDS_DECISION", "STALE"}
GATE_DIMENSIONS = {"scope", "architecture", "evidence", "continuity"}


class ProjectControlError(Exception):
    """Raised when repository state violates the project-control contract."""


class EnvironmentUnavailable(ProjectControlError):
    """Raised when a required local tool or repository is unavailable."""


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "project"


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ProjectControlError(message)


def _require_string(value: Any, field: str, *, allow_empty: bool = False) -> str:
    _require(isinstance(value, str), f"{field} must be a string")
    if not allow_empty:
        _require(bool(value.strip()), f"{field} must not be empty")
    return value


def _require_string_list(value: Any, field: str, *, allow_empty: bool = True) -> List[str]:
    _require(isinstance(value, list), f"{field} must be an array")
    _require(all(isinstance(item, str) and item for item in value), f"{field} must contain non-empty strings")
    if not allow_empty:
        _require(bool(value), f"{field} must not be empty")
    return value


def _require_slug(value: Any, field: str) -> str:
    slug = _require_string(value, field)
    _require(bool(SLUG_PATTERN.fullmatch(slug)), f"{field} must be kebab-case")
    return slug


def _require_patterns(value: Any, field: str, *, allow_empty: bool = True) -> List[str]:
    patterns = _require_string_list(value, field, allow_empty=allow_empty)
    for pattern in patterns:
        pattern_path = Path(pattern)
        _require(not pattern_path.is_absolute(), f"{field} entries must be repository-relative")
        _require(".." not in pattern_path.parts, f"{field} entries must not escape the repository")
    return patterns


def read_control_block(path: Path, expected_kind: Optional[str] = None) -> Dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ProjectControlError(f"missing control file: {path}") from exc
    except (OSError, UnicodeError) as exc:
        raise ProjectControlError(f"cannot read control file {path}: {exc}") from exc

    _require(text.count(CONTROL_BEGIN) == 1, f"{path}: expected exactly one {CONTROL_BEGIN}")
    _require(text.count(CONTROL_END) == 1, f"{path}: expected exactly one {CONTROL_END}")
    begin_index = text.index(CONTROL_BEGIN)
    end = text.index(CONTROL_END)
    _require(begin_index < end, f"{path}: control markers are out of order")
    start = begin_index + len(CONTROL_BEGIN)
    payload = text[start:end].strip()

    _require(payload.startswith("```"), f"{path}: control block must use a JSON fence")
    lines = payload.splitlines()
    _require(lines[0].strip() in {"```json", "```"}, f"{path}: control block must use a JSON fence")
    _require(lines[-1].strip() == "```", f"{path}: unterminated JSON fence")
    payload = "\n".join(lines[1:-1]).strip()

    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ProjectControlError(f"{path}: invalid control JSON: {exc}") from exc

    _require(isinstance(data, dict), f"{path}: control JSON must be an object")
    _require(data.get("schema_version") == SCHEMA_VERSION, f"{path}: unsupported schema_version")
    _require_string(data.get("kind"), f"{path}: kind")
    if expected_kind:
        _require(data["kind"] == expected_kind, f"{path}: expected kind {expected_kind!r}, got {data['kind']!r}")
    return data


def validate_project(data: Dict[str, Any]) -> None:
    _require(data.get("kind") == "project", "PROJECT.md must have kind=project")
    _require_slug(data.get("project_id"), "project.project_id")
    _require(data.get("status") in {"active", "paused", "completed"}, "project.status is invalid")


def _validate_command(command: Any, field: str) -> None:
    _require(isinstance(command, dict), f"{field} must be an object")
    argv = _require_string_list(command.get("argv"), f"{field}.argv", allow_empty=False)
    executable = Path(argv[0]).name.lower()
    shell_eval_flags = {"-c", "/c", "-command", "-encodedcommand"}
    if executable in {"sh", "bash", "zsh", "fish", "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe"}:
        _require(
            not any(argument.lower() in shell_eval_flags for argument in argv[1:]),
            f"{field}.argv must not invoke a shell command string",
        )
    cwd = command.get("cwd", ".")
    _require_string(cwd, f"{field}.cwd")
    cwd_path = Path(cwd)
    _require(not cwd_path.is_absolute(), f"{field}.cwd must be repository-relative")
    _require(".." not in cwd_path.parts, f"{field}.cwd must not escape the repository")
    timeout = command.get("timeout_sec", 300)
    _require(isinstance(timeout, int) and 1 <= timeout <= 3600, f"{field}.timeout_sec must be 1..3600")


def _validate_gate_record(value: Any, field: str) -> None:
    _require(isinstance(value, dict), f"{field} must be an object or null")
    _require(value.get("result") in GATE_RESULTS, f"{field}.result is invalid")
    _require(value.get("transition") in GATE_TRANSITIONS, f"{field}.transition is invalid")
    _require_string(value.get("head"), f"{field}.head")
    _require_string(value.get("checked_at"), f"{field}.checked_at")
    _require_string(value.get("base_ref"), f"{field}.base_ref")
    _require_string(value.get("change_set_hash"), f"{field}.change_set_hash")
    _require_string(value.get("definition_hash"), f"{field}.definition_hash")
    _require_string(value.get("scope_fingerprint"), f"{field}.scope_fingerprint")
    gates = value.get("gates")
    _require(isinstance(gates, dict), f"{field}.gates must be an object")
    _require(set(gates) == GATE_DIMENSIONS, f"{field}.gates must contain the four mechanical dimensions")
    _require(all(item in GATE_VALUES for item in gates.values()), f"{field}.gates contains an invalid value")


def validate_architecture(data: Dict[str, Any]) -> None:
    _require(data.get("kind") == "architecture", "ARCHITECTURE.md must have kind=architecture")
    invariants = data.get("invariants")
    _require(isinstance(invariants, list), "architecture.invariants must be an array")
    seen: Set[str] = set()
    for index, invariant in enumerate(invariants):
        field = f"architecture.invariants[{index}]"
        _require(isinstance(invariant, dict), f"{field} must be an object")
        invariant_id = _require_string(invariant.get("id"), f"{field}.id")
        _require(invariant_id not in seen, f"duplicate invariant id: {invariant_id}")
        seen.add(invariant_id)
        _require(invariant.get("level") in INVARIANT_LEVELS, f"{field}.level is invalid")
        _require_string(invariant.get("description"), f"{field}.description")
        _require_patterns(invariant.get("scope", ["**"]), f"{field}.scope", allow_empty=False)
        if invariant.get("level") == "enforced":
            _require("check" in invariant, f"{field}: enforced invariant requires check")
        if "check" in invariant:
            _validate_command(invariant["check"], f"{field}.check")


def validate_status(data: Dict[str, Any]) -> None:
    _require(data.get("kind") == "status", "STATUS.md must have kind=status")
    _require_string(data.get("generated_at"), "status.generated_at")
    _require_string(data.get("head"), "status.head")
    _require(data.get("active_work") is None or isinstance(data.get("active_work"), str), "status.active_work is invalid")
    _require(
        data.get("active_milestone") is None or isinstance(data.get("active_milestone"), str),
        "status.active_milestone is invalid",
    )
    if data.get("gate") is not None:
        _validate_gate_record(data["gate"], "status.gate")


def validate_plan(data: Dict[str, Any]) -> None:
    _require(data.get("kind") == "work-plan", "PLAN.md must have kind=work-plan")
    _require_slug(data.get("work_id"), "plan.work_id")
    _require(data.get("status") in WORK_STATES, "plan.status is invalid")
    _require(data.get("rigor") in RIGOR_LEVELS, "plan.rigor is invalid")
    _require_string(data.get("base_ref"), "plan.base_ref")
    _require_string(data.get("goal"), "plan.goal")

    scope = data.get("scope")
    _require(isinstance(scope, dict), "plan.scope must be an object")
    _require_patterns(scope.get("include"), "plan.scope.include", allow_empty=False)
    _require_patterns(scope.get("exclude", []), "plan.scope.exclude")

    acceptance = data.get("acceptance")
    _require(isinstance(acceptance, list) and acceptance, "plan.acceptance must be a non-empty array")
    acceptance_ids: Set[str] = set()
    for index, item in enumerate(acceptance):
        field = f"plan.acceptance[{index}]"
        _require(isinstance(item, dict), f"{field} must be an object")
        item_id = _require_string(item.get("id"), f"{field}.id")
        _require(item_id not in acceptance_ids, f"duplicate acceptance id: {item_id}")
        acceptance_ids.add(item_id)
        _require_string(item.get("text"), f"{field}.text")
        _require(isinstance(item.get("required", True), bool), f"{field}.required must be boolean")

    milestones = data.get("milestones")
    _require(isinstance(milestones, list) and milestones, "plan.milestones must be a non-empty array")
    milestone_ids: Set[str] = set()
    active_like: List[str] = []
    for index, milestone in enumerate(milestones):
        field = f"plan.milestones[{index}]"
        _require(isinstance(milestone, dict), f"{field} must be an object")
        milestone_id = _require_string(milestone.get("id"), f"{field}.id")
        _require(milestone_id not in milestone_ids, f"duplicate milestone id: {milestone_id}")
        milestone_ids.add(milestone_id)
        _require(milestone.get("status") in MILESTONE_STATES, f"{field}.status is invalid")
        _require_string(milestone.get("outcome"), f"{field}.outcome")
        milestone_acceptance = _require_string_list(milestone.get("acceptance", []), f"{field}.acceptance")
        _require(set(milestone_acceptance) <= acceptance_ids, f"{field}.acceptance references unknown criteria")
        if milestone.get("status") in {"active", "blocked"}:
            active_like.append(milestone_id)

    active_milestone = data.get("active_milestone")
    _require(active_milestone is None or active_milestone in milestone_ids, "plan.active_milestone is invalid")
    if data["status"] == "active":
        _require(len(active_like) <= 1, "active work may have at most one active or blocked milestone")
        if active_like:
            _require(active_milestone == active_like[0], "plan.active_milestone does not match milestone state")
        else:
            _require(active_milestone is None, "plan.active_milestone must be null when no milestone is active")
            _require(
                all(item["status"] == "done" for item in milestones),
                "active work without an active milestone requires every milestone to be done",
            )
    elif data["status"] == "blocked":
        _require(len(active_like) <= 1, "blocked work may have at most one active or blocked milestone")
        if active_like:
            _require(active_milestone == active_like[0], "plan.active_milestone does not match blocked milestone")
        else:
            _require(active_milestone is None, "blocked work without an active or blocked milestone must use null")
    elif data["status"] == "proposed":
        _require(active_milestone is None, "proposed work must not have an active milestone")
        _require(not active_like, "proposed work must not contain active or blocked milestones")
    elif data["status"] == "done":
        _require(active_milestone is None, "done work must not have an active milestone")
        _require(all(item["status"] == "done" for item in milestones), "done work requires every milestone to be done")

    verification = data.get("verification")
    _require(isinstance(verification, list), "plan.verification must be an array")
    verification_ids: Set[str] = set()
    for index, item in enumerate(verification):
        field = f"plan.verification[{index}]"
        _require(isinstance(item, dict), f"{field} must be an object")
        verification_id = _require_string(item.get("id"), f"{field}.id")
        _require(verification_id not in verification_ids, f"duplicate verification id: {verification_id}")
        verification_ids.add(verification_id)
        mapped = _require_string_list(item.get("acceptance"), f"{field}.acceptance", allow_empty=False)
        _require(set(mapped) <= acceptance_ids, f"{field}.acceptance references unknown criteria")
        if "impact_scope" in item:
            _require_patterns(item["impact_scope"], f"{field}.impact_scope", allow_empty=False)
        if "impact_exclude" in item:
            _require_patterns(item["impact_exclude"], f"{field}.impact_exclude")
        _validate_command(item, field)

    evidence = data.get("evidence")
    _require(isinstance(evidence, list), "plan.evidence must be an array")
    evidence_ids: Set[str] = set()
    for index, item in enumerate(evidence):
        field = f"plan.evidence[{index}]"
        _require(isinstance(item, dict), f"{field} must be an object")
        evidence_id = _require_string(item.get("id"), f"{field}.id")
        _require(evidence_id not in evidence_ids, f"duplicate evidence id: {evidence_id}")
        evidence_ids.add(evidence_id)
        verification_id = _require_string(item.get("verification_id"), f"{field}.verification_id")
        _require(verification_id in verification_ids, f"{field} references unknown verification")
        mapped = _require_string_list(item.get("acceptance"), f"{field}.acceptance", allow_empty=False)
        _require(set(mapped) <= acceptance_ids, f"{field}.acceptance references unknown criteria")
        _require(item.get("result") in {"pass", "fail"}, f"{field}.result is invalid")
        _require_string(item.get("head"), f"{field}.head")
        _require_string(item.get("recorded_at"), f"{field}.recorded_at")
        _require_patterns(item.get("impact_scope", scope["include"]), f"{field}.impact_scope", allow_empty=False)
        _require_patterns(item.get("impact_exclude", scope.get("exclude", [])), f"{field}.impact_exclude")
        _require_string(item.get("verification_hash"), f"{field}.verification_hash")
        _require_string(item.get("acceptance_hash"), f"{field}.acceptance_hash")
        _require_string(item.get("impact_fingerprint"), f"{field}.impact_fingerprint")

    _require_string_list(data.get("blockers", []), "plan.blockers")
    _require(data.get("next") is None or isinstance(data.get("next"), str), "plan.next must be string or null")
    if data.get("last_gate") is not None:
        _validate_gate_record(data["last_gate"], "plan.last_gate")


def validate_spec(data: Dict[str, Any]) -> None:
    _require(data.get("kind") == "work-spec", "SPEC.md must have kind=work-spec")
    _require_slug(data.get("work_id"), "spec.work_id")
    _require(data.get("status") in {"draft", "approved", "superseded"}, "spec.status is invalid")


def find_repo_root(path: Path) -> Path:
    candidate = path.resolve()
    if candidate.is_file():
        candidate = candidate.parent
    try:
        completed = subprocess.run(
            ["git", "-C", str(candidate), "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except FileNotFoundError as exc:
        raise EnvironmentUnavailable("git is not installed or not on PATH") from exc
    if completed.returncode != 0:
        raise EnvironmentUnavailable(f"not inside a Git repository: {candidate}")
    return Path(completed.stdout.strip()).resolve()


def project_control_dir(repo: Path) -> Path:
    """Return the repository control directory without following a directory symlink."""
    candidate = repo / ".project"
    if candidate.is_symlink():
        raise ProjectControlError(".project must be a real repository directory, not a symlink")
    return candidate


def run_git(repo: Path, args: Sequence[str], *, allow_failure: bool = False) -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except FileNotFoundError as exc:
        raise EnvironmentUnavailable("git is not installed or not on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise EnvironmentUnavailable(f"git command timed out: {' '.join(args)}") from exc
    if completed.returncode != 0 and not allow_failure:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise ProjectControlError(f"git {' '.join(args)} failed: {detail}")
    return completed.stdout


def _nul_paths(output: str) -> Set[str]:
    return {item for item in output.split("\0") if item}


def git_head(repo: Path) -> str:
    output = run_git(repo, ["rev-parse", "--verify", "HEAD"], allow_failure=True).strip()
    return output or "UNBORN"


def git_file_sets(repo: Path) -> Dict[str, List[str]]:
    staged = _nul_paths(run_git(repo, ["diff", "--cached", "--name-only", "-z"]))
    unstaged = _nul_paths(run_git(repo, ["diff", "--name-only", "-z"]))
    untracked = _nul_paths(run_git(repo, ["ls-files", "--others", "--exclude-standard", "-z"]))
    changed = staged | unstaged | untracked
    return {
        "changed": sorted(changed),
        "staged": sorted(staged),
        "unstaged": sorted(unstaged),
        "untracked": sorted(untracked),
    }


def git_changed_between(repo: Path, older: str, newer: str = "HEAD") -> Set[str]:
    if older == "UNBORN" or newer == "UNBORN":
        return set(git_file_sets(repo)["changed"])
    verified = run_git(repo, ["rev-parse", "--verify", f"{older}^{{commit}}"], allow_failure=True).strip()
    if not verified:
        raise ProjectControlError(f"unknown Git revision: {older}")
    output = run_git(repo, ["diff", "--name-only", "-z", f"{older}..{newer}"])
    return _nul_paths(output)


def git_changed_since(repo: Path, base_ref: str) -> Set[str]:
    committed = git_changed_between(repo, base_ref, "HEAD") if git_head(repo) != "UNBORN" else set()
    return committed | set(git_file_sets(repo)["changed"])


def matches_any(path: str, patterns: Iterable[str]) -> bool:
    normalized = path.replace(os.sep, "/")
    return any(fnmatch.fnmatchcase(normalized, pattern) for pattern in patterns)


def path_in_scope(path: str, include: Sequence[str], exclude: Sequence[str]) -> bool:
    return matches_any(path, include) and not matches_any(path, exclude)


def hash_json(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def verification_hash(verification: Dict[str, Any]) -> str:
    material = {
        "acceptance": verification.get("acceptance", []),
        "argv": verification.get("argv", []),
        "cwd": verification.get("cwd", "."),
        "timeout_sec": verification.get("timeout_sec", 300),
    }
    return hash_json(material)


def acceptance_hash(plan: Dict[str, Any], acceptance_ids: Sequence[str]) -> str:
    selected_ids = set(acceptance_ids)
    selected = [
        {"id": item["id"], "text": item["text"], "required": item.get("required", True)}
        for item in plan["acceptance"]
        if item["id"] in selected_ids
    ]
    return hash_json(sorted(selected, key=lambda item: item["id"]))


def gate_definition_hash(
    plan: Dict[str, Any],
    architecture: Dict[str, Any],
    spec_status: Optional[str],
) -> str:
    milestones = [
        {
            "id": item["id"],
            "outcome": item["outcome"],
            "acceptance": item.get("acceptance", []),
        }
        for item in plan["milestones"]
    ]
    material = {
        "work_id": plan["work_id"],
        "rigor": plan["rigor"],
        "base_ref": plan["base_ref"],
        "goal": plan["goal"],
        "scope": plan["scope"],
        "acceptance": plan["acceptance"],
        "milestones": milestones,
        "verification": plan["verification"],
        "architecture_invariants": architecture["invariants"],
        "spec_status": spec_status,
    }
    return hash_json(material)


def scope_fingerprint(repo: Path, include: Sequence[str], exclude: Sequence[str]) -> str:
    paths = _nul_paths(run_git(repo, ["ls-files", "-co", "--exclude-standard", "-z"]))
    digest = hashlib.sha256()
    for relative in sorted(path for path in paths if path_in_scope(path, include, exclude)):
        relative_path = Path(relative)
        _require(not relative_path.is_absolute(), f"fingerprint path must be repository-relative: {relative}")
        _require(".." not in relative_path.parts, f"fingerprint path escapes repository: {relative}")
        target = repo / relative_path
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        if target.is_symlink():
            digest.update(b"SYMLINK\0")
            digest.update(os.readlink(target).encode("utf-8"))
        elif target.is_file():
            digest.update(b"FILE\0")
            with target.open("rb") as handle:
                while True:
                    chunk = handle.read(1024 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
        else:
            digest.update(b"MISSING\0")
        digest.update(b"\0")
    return digest.hexdigest()


def resolve_repo_path(repo: Path, relative: str) -> Path:
    target = (repo / relative).resolve()
    try:
        target.relative_to(repo.resolve())
    except ValueError as exc:
        raise ProjectControlError(f"path escapes repository: {relative}") from exc
    return target


def compact_output(value: str, limit: int = 4000) -> Tuple[str, bool]:
    if len(value) <= limit:
        return value, False
    return value[:limit] + "\n...[truncated]", True


def run_argv(repo: Path, command: Dict[str, Any]) -> Dict[str, Any]:
    _validate_command(command, "command")
    cwd = resolve_repo_path(repo, command.get("cwd", "."))
    _require(cwd.exists() and cwd.is_dir(), f"command cwd does not exist: {command.get('cwd', '.')}")
    started = dt.datetime.now(dt.timezone.utc)
    try:
        completed = subprocess.run(
            command["argv"],
            cwd=str(cwd),
            check=False,
            capture_output=True,
            text=True,
            timeout=command.get("timeout_sec", 300),
            shell=False,
        )
        stdout, stdout_truncated = compact_output(completed.stdout)
        stderr, stderr_truncated = compact_output(completed.stderr)
        return {
            "returncode": completed.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "truncated": stdout_truncated or stderr_truncated,
            "duration_sec": round((dt.datetime.now(dt.timezone.utc) - started).total_seconds(), 3),
            "timed_out": False,
        }
    except FileNotFoundError as exc:
        return {
            "returncode": 127,
            "stdout": "",
            "stderr": f"command not found: {command['argv'][0]}",
            "truncated": False,
            "duration_sec": round((dt.datetime.now(dt.timezone.utc) - started).total_seconds(), 3),
            "timed_out": False,
        }
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode() if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        stdout, stdout_truncated = compact_output(stdout)
        stderr, stderr_truncated = compact_output(stderr)
        return {
            "returncode": 124,
            "stdout": stdout,
            "stderr": stderr or "command timed out",
            "truncated": stdout_truncated or stderr_truncated,
            "duration_sec": round((dt.datetime.now(dt.timezone.utc) - started).total_seconds(), 3),
            "timed_out": True,
        }


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(path.parent), delete=False) as handle:
            handle.write(text)
            temp_name = handle.name
        os.replace(temp_name, path)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def render_template(path: Path, replacements: Dict[str, str]) -> str:
    text = path.read_text(encoding="utf-8")
    for key, value in replacements.items():
        text = text.replace("{{" + key + "}}", value)
    unresolved = sorted(set(re.findall(r"\{\{([A-Z0-9_]+)\}\}", text)))
    if unresolved:
        raise ProjectControlError(f"unresolved template values in {path.name}: {', '.join(unresolved)}")
    return text


def skill_root() -> Path:
    return Path(__file__).resolve().parent.parent


def format_result(data: Dict[str, Any], output_format: str, text_lines: Sequence[str]) -> str:
    if output_format == "json":
        return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)
    return "\n".join(text_lines)


def error_result(tool: str, message: str, output_format: str) -> str:
    data = {
        "schema_version": SCHEMA_VERSION,
        "tool": tool,
        "result": "error",
        "error": message,
    }
    return format_result(data, output_format, [f"{tool}: ERROR", message])
