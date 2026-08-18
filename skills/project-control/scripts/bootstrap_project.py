#!/usr/bin/env python3
"""Initialize repository-native project-control state without overwriting files."""

from __future__ import annotations

import argparse
import datetime as dt
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Optional

from _common import (
    EnvironmentUnavailable,
    ProjectControlError,
    SCHEMA_VERSION,
    error_result,
    find_repo_root,
    format_result,
    git_file_sets,
    git_head,
    project_control_dir,
    render_template,
    skill_root,
    slugify,
    utc_now,
    write_atomic,
)


TOOL = "bootstrap-project"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="Git repository path (default: current directory)")
    parser.add_argument("--project-name", help="Human-readable project name (default: repository directory name)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    return parser.parse_args()


def bootstrap(repo_arg: str, project_name_arg: Optional[str]) -> dict:
    repo = find_repo_root(Path(repo_arg))
    project_dir = project_control_dir(repo)
    if project_dir.exists() or project_dir.is_symlink():
        raise ProjectControlError(f"refusing to overwrite existing control directory: {project_dir}")

    project_name = (project_name_arg or repo.name).strip()
    if not project_name:
        raise ProjectControlError("project name must not be empty")

    captured_at = utc_now()
    date_compact = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d")
    head = git_head(repo)
    file_sets = git_file_sets(repo)
    dirty_files = file_sets["changed"]
    templates = skill_root() / "assets" / "templates"
    replacements = {
        "PROJECT_ID": slugify(project_name),
        "PROJECT_NAME": project_name,
        "HEAD": head,
        "DATE_COMPACT": date_compact,
        "GENERATED_AT": captured_at,
        "DIRTY_COUNT": str(len(dirty_files)),
        "DIRTY_FILES": ", ".join(f"`{path}`" for path in dirty_files) if dirty_files else "none",
        "REPO_ROOT": str(repo),
    }

    rendered = {
        "PROJECT.md": render_template(templates / "PROJECT.md", replacements),
        "ARCHITECTURE.md": render_template(templates / "ARCHITECTURE.md", replacements),
        "STATUS.md": render_template(templates / "STATUS.md", replacements),
        f"archive/bootstrap-{date_compact}/BASELINE.md": render_template(templates / "BASELINE.md", replacements),
    }

    temp_root = Path(tempfile.mkdtemp(prefix=".project-bootstrap-", dir=str(repo)))
    try:
        (temp_root / "work").mkdir(parents=True)
        for relative, content in rendered.items():
            write_atomic(temp_root / relative, content)
        os.replace(temp_root, project_dir)
    except Exception:
        if temp_root.exists():
            shutil.rmtree(temp_root)
        raise

    return {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL,
        "result": "pass",
        "repo": str(repo),
        "head": head,
        "preexisting_dirty_files": dirty_files,
        "created": [f".project/{path}" for path in sorted(rendered)] + [".project/work/"],
    }


def main() -> int:
    args = parse_args()
    try:
        data = bootstrap(args.repo, args.project_name)
    except EnvironmentUnavailable as exc:
        print(error_result(TOOL, str(exc), args.format))
        return 3
    except ProjectControlError as exc:
        print(error_result(TOOL, str(exc), args.format))
        return 2

    lines = [
        "BOOTSTRAP: PASS",
        f"Repository: {data['repo']}",
        f"HEAD: {data['head']}",
        f"Created: {len(data['created'])} control paths",
        "Next: replace high-impact UNKNOWN values, capture verification baseline, then rebuild STATUS.",
    ]
    print(format_result(data, args.format, lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
