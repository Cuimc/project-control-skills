from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "project-control"
SCRIPTS = SKILL / "scripts"


def git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def init_repo(repo: Path) -> None:
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "Project Control Test")
    (repo / "src").mkdir()
    (repo / "src" / "value.txt").write_text("baseline\n", encoding="utf-8")
    git(repo, "add", "src/value.txt")
    git(repo, "commit", "-q", "-m", "baseline")


def run_script(script: str, repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), "--repo", str(repo), *args],
        check=False,
        capture_output=True,
        text=True,
    )


def control_document(data: Dict[str, Any], title: str = "Control") -> str:
    return "\n".join(
        [
            "<!-- project-control:begin -->",
            "```json",
            json.dumps(data, ensure_ascii=False, indent=2),
            "```",
            "<!-- project-control:end -->",
            "",
            f"# {title}",
            "",
        ]
    )


def plan_data(
    base_ref: str,
    *,
    status: str = "active",
    milestone_status: str = "active",
    active_milestone: Optional[str] = "M1",
    evidence: Optional[List[Dict[str, Any]]] = None,
    next_action: Optional[str] = "Run V-01",
) -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "kind": "work-plan",
        "work_id": "sample-work",
        "status": status,
        "rigor": "standard",
        "base_ref": base_ref,
        "goal": "Keep sample behavior working",
        "scope": {"include": ["src/**"], "exclude": [".project/**"]},
        "acceptance": [{"id": "AC-01", "text": "Verification succeeds", "required": True}],
        "active_milestone": active_milestone,
        "milestones": [
            {
                "id": "M1",
                "status": milestone_status,
                "outcome": "Produce verified sample behavior",
                "acceptance": ["AC-01"],
            }
        ],
        "verification": [
            {
                "id": "V-01",
                "acceptance": ["AC-01"],
                "argv": [sys.executable, "-c", "print('verified')"],
                "cwd": ".",
                "timeout_sec": 30,
            }
        ],
        "evidence": evidence or [],
        "last_gate": None,
        "blockers": [],
        "next": next_action,
    }


def write_plan(repo: Path, data: Dict[str, Any]) -> Path:
    path = repo / ".project" / "work" / data["work_id"] / "PLAN.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(control_document(data, f"Work: {data['work_id']}"), encoding="utf-8")
    return path


def bootstrap_and_commit(repo: Path) -> str:
    completed = run_script("bootstrap_project.py", repo, "--project-name", "Test Project", "--format", "json")
    if completed.returncode != 0:
        raise AssertionError(completed.stdout + completed.stderr)
    git(repo, "add", ".project")
    git(repo, "commit", "-q", "-m", "bootstrap project control")
    return git(repo, "rev-parse", "HEAD")
