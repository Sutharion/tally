"""Reject tracked files in paths reserved for private inputs and generated reports."""

from __future__ import annotations

import subprocess
import sys
from pathlib import PurePosixPath


PROTECTED_ROOT_DIRECTORIES = frozenset({"data", "output", "report", "reports"})
PROTECTED_ROOT_SUFFIXES = frozenset(
    {".csv", ".tsv", ".ofx", ".qfx", ".qif", ".xls", ".xlsx", ".html", ".pdf"}
)
GENERATED_ROOT_FILES = frozenset(
    {"spending_data.js", "spending_report.css", "spending_report.js"}
)


def is_protected_path(path: str) -> bool:
    normalized = PurePosixPath(path.replace("\\", "/"))
    if not normalized.parts:
        return False

    root_name = normalized.parts[0].lower()
    if root_name in PROTECTED_ROOT_DIRECTORIES:
        return True

    return len(normalized.parts) == 1 and (
        normalized.suffix.lower() in PROTECTED_ROOT_SUFFIXES
        or normalized.name.lower() in GENERATED_ROOT_FILES
    )


def tracked_paths() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        check=True,
        stdout=subprocess.PIPE,
    )
    return [
        path.decode("utf-8", errors="surrogateescape")
        for path in result.stdout.split(b"\0")
        if path
    ]


def main(paths: list[str]) -> int:
    protected = sorted(path for path in paths if is_protected_path(path))
    if not protected:
        return 0

    print(
        "Repository hygiene check failed: private input or generated report "
        "paths are tracked:",
        file=sys.stderr,
    )
    for path in protected:
        print(f"  - {path}", file=sys.stderr)
    print(
        "Keep private files in ignored local paths. Put non-sensitive fixtures "
        "under tests/ instead.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:] or tracked_paths()))
    except subprocess.CalledProcessError as error:
        print(
            "Repository hygiene check could not inspect tracked files. "
            "Run this command from a Git worktree.",
            file=sys.stderr,
        )
        raise SystemExit(error.returncode) from error
