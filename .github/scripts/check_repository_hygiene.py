"""Reject tracked private inputs and recognizable Tally report artifacts."""

from __future__ import annotations

import json
import posixpath
import subprocess
import sys
from dataclasses import dataclass


PROTECTED_DIRECTORIES = frozenset({"data", "output", "report", "reports"})
PROTECTED_ROOT_SUFFIXES = frozenset(
    {
        ".csv",
        ".tsv",
        ".ofx",
        ".qfx",
        ".qif",
        ".xls",
        ".xlsx",
        ".html",
        ".pdf",
        ".json",
    }
)
GENERATED_SIDECAR_NAMES = frozenset(
    {"spending_data.js", "spending_report.css", "spending_report.js"}
)
PATH_ALLOWLIST = frozenset(
    {
        ".mcp.json",
        "src/tally/spending_report.css",
        "src/tally/spending_report.js",
    }
)
CONTENT_ALLOWLIST = frozenset(
    {
        "tests/fixtures/rule_snapshot/expected_output.json",
    }
)
STATIC_SIDECAR_SOURCES = frozenset(
    {
        "src/tally/spending_report.css",
        "src/tally/spending_report.js",
    }
)
TALLY_JSON_KEYS = frozenset(
    {"summary", "by_month", "by_category", "credits", "merchants"}
)
TALLY_SUMMARY_KEYS = frozenset(
    {
        "total_spending",
        "gross_spending",
        "credits_total",
        "monthly_budget",
        "num_months",
        "income_total",
        "spending_total",
        "cash_flow",
        "transfers_total",
    }
)


@dataclass(frozen=True)
class IndexEntry:
    path: str
    oid: str
    mode: str


def run_git(*args: str) -> bytes:
    return subprocess.run(
        ["git", *args],
        check=True,
        stdout=subprocess.PIPE,
    ).stdout


def normalize_path(path: str) -> str:
    normalized = posixpath.normpath(path.replace("\\", "/"))
    while normalized.startswith("../"):
        normalized = normalized[3:]
    return normalized.removeprefix("./").strip("/").casefold()


def staged_entries() -> list[IndexEntry]:
    entries = []
    for record in run_git(
        "ls-files",
        "--full-name",
        "--stage",
        "-z",
        "--",
        ":/",
    ).split(b"\0"):
        if not record:
            continue
        metadata, raw_path = record.split(b"\t", 1)
        mode, oid, stage = metadata.decode("ascii").split()
        if stage != "0" or mode == "160000":
            continue
        entries.append(
            IndexEntry(
                path=raw_path.decode("utf-8", errors="surrogateescape"),
                oid=oid,
                mode=mode,
            )
        )
    return entries


def read_index_blobs(entries: list[IndexEntry]) -> dict[str, bytes]:
    oids = list(dict.fromkeys(entry.oid for entry in entries))
    if not oids:
        return {}

    result = subprocess.run(
        ["git", "cat-file", "--batch"],
        input="".join(f"{oid}\n" for oid in oids).encode("ascii"),
        check=True,
        stdout=subprocess.PIPE,
    )
    output = result.stdout
    offset = 0
    blobs = {}

    for requested_oid in oids:
        header_end = output.find(b"\n", offset)
        if header_end == -1:
            raise ValueError(f"Missing git cat-file header for {requested_oid}")
        header = output[offset:header_end].decode("ascii")
        offset = header_end + 1

        parts = header.split()
        if len(parts) != 3 or parts[1] != "blob":
            raise ValueError(f"Expected blob {requested_oid}, received: {header}")
        returned_oid, _, raw_size = parts
        size = int(raw_size)
        blobs[returned_oid] = output[offset:offset + size]
        offset += size
        if output[offset:offset + 1] != b"\n":
            raise ValueError(f"Malformed git cat-file output for {requested_oid}")
        offset += 1

    return blobs


def protected_path_reason(path: str) -> str | None:
    normalized = normalize_path(path)
    if not normalized:
        return None

    parts = normalized.split("/")
    for index, part in enumerate(parts[:-1]):
        is_fixture_data = (
            part == "data"
            and index >= 2
            and parts[:2] == ["tests", "fixtures"]
        )
        if part in PROTECTED_DIRECTORIES and not is_fixture_data:
            return f"reserved directory '{part}/'"

    basename = parts[-1]
    if len(parts) == 1 and posixpath.splitext(basename)[1] in PROTECTED_ROOT_SUFFIXES:
        return "protected root-level export format"

    if basename in GENERATED_SIDECAR_NAMES:
        return "generated report sidecar name"

    return None


def is_tally_json_report(blob: bytes) -> bool:
    try:
        value = json.loads(blob.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False

    if not isinstance(value, dict) or not TALLY_JSON_KEYS.issubset(value):
        return False
    summary = value.get("summary")
    return isinstance(summary, dict) and TALLY_SUMMARY_KEYS.issubset(summary)


def generated_content_reason(blob: bytes, static_sidecar_oids: set[str], oid: str) -> str | None:
    stripped = blob.lstrip()
    if stripped.startswith(b"window.spendingData ="):
        return "Tally report data JavaScript"

    lowered = blob.lower()
    stripped_lowered = stripped.lower()
    if (
        (
            stripped_lowered.startswith(b"<!doctype html")
            or stripped_lowered.startswith(b"<html")
        )
        and b"generated by tally" in lowered
        and b'data-testid="report-title"' in lowered
        and (
            b"window.spendingdata =" in lowered
            or b'src="spending_data.js"' in lowered
        )
    ):
        return "Tally HTML report"

    if is_tally_json_report(blob):
        return "Tally JSON report"

    if oid in static_sidecar_oids:
        return "copy of a Tally static report sidecar"

    return None


def find_protected_entries(
    entries: list[IndexEntry],
    blobs: dict[str, bytes],
) -> list[tuple[str, str]]:
    entries_by_path = {normalize_path(entry.path): entry for entry in entries}
    static_sidecar_oids = {
        entries_by_path[path].oid
        for path in STATIC_SIDECAR_SOURCES
        if path in entries_by_path
    }
    protected = []

    for entry in entries:
        normalized = normalize_path(entry.path)
        if normalized not in CONTENT_ALLOWLIST:
            content_reason = generated_content_reason(
                blobs[entry.oid],
                static_sidecar_oids,
                entry.oid,
            )
            if (
                content_reason == "copy of a Tally static report sidecar"
                and normalized in STATIC_SIDECAR_SOURCES
            ):
                content_reason = None
            if content_reason:
                protected.append((entry.path, content_reason))
                continue

        if normalized not in PATH_ALLOWLIST:
            path_reason = protected_path_reason(entry.path)
            if path_reason:
                protected.append((entry.path, path_reason))

    return sorted(protected, key=lambda item: normalize_path(item[0]))


def main() -> int:
    entries = staged_entries()
    protected = find_protected_entries(entries, read_index_blobs(entries))
    if not protected:
        return 0

    print(
        "Repository hygiene check failed: private input or generated report "
        "artifacts are tracked in the Git index:",
        file=sys.stderr,
    )
    for path, reason in protected:
        print(f"  - {path} ({reason})", file=sys.stderr)
    print(
        "\nRecovery: keep the file outside the repository, then remove it from "
        "the index with:\n"
        "  git rm --cached -- <path>\n"
        "If it was already pushed, removing it now does not erase Git history; "
        "coordinate history cleanup before continuing.",
        file=sys.stderr,
    )
    print(
        "\nLimit: content checks recognize unmodified Tally HTML, JSON, data "
        "JavaScript, and static sidecars. They cannot recognize artifacts whose "
        "Tally signatures were deliberately removed or transformed.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (subprocess.CalledProcessError, ValueError) as error:
        print(
            "Repository hygiene check could not inspect the current Git index. "
            "Run it from a Git worktree with all staged blobs available.",
            file=sys.stderr,
        )
        print(f"Details: {error}", file=sys.stderr)
        raise SystemExit(2) from error
