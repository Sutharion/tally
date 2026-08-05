"""Integration tests for the tracked-file repository hygiene guard."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tally.analyzer import export_json
from tally.report import write_summary_file_vue


ROOT = Path(__file__).parent.parent
GUARD = ROOT / ".github" / "scripts" / "check_repository_hygiene.py"
IGNORE_FILE = ROOT / ".gitignore"
SNAPSHOT = ROOT / "tests" / "fixtures" / "rule_snapshot" / "expected_output.json"
TEMPLATE_FILES = (
    "spending_report.css",
    "spending_report.html",
    "spending_report.js",
)


def run(
    *args: str | Path,
    cwd: Path,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(arg) for arg in args],
        cwd=cwd,
        check=check,
        capture_output=True,
        text=True,
    )


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return run("git", *args, cwd=repo, check=check)


def commit(repo: Path, message: str) -> None:
    git(repo, "add", "--all")
    git(repo, "commit", "-m", message)


def init_repo(path: Path, *, include_templates: bool = False) -> Path:
    path.mkdir()
    git(path, "init", "--initial-branch=main")
    git(path, "config", "user.email", "tests@example.invalid")
    git(path, "config", "user.name", "Tally Tests")
    shutil.copy2(IGNORE_FILE, path / ".gitignore")
    (path / "README.md").write_text("synthetic hygiene test repository\n")

    if include_templates:
        template_dir = path / "src" / "tally"
        template_dir.mkdir(parents=True)
        for filename in TEMPLATE_FILES:
            shutil.copy2(ROOT / "src" / "tally" / filename, template_dir / filename)

    commit(path, "Initialize test repository")
    return path


def guard(repo: Path) -> subprocess.CompletedProcess[str]:
    return run(sys.executable, GUARD, cwd=repo, check=False)


def empty_stats() -> dict:
    return {
        "total": 0,
        "gross_spending": 0,
        "credits_total": 0,
        "monthly_avg": 0,
        "num_months": 1,
        "income_total": 0,
        "spending_total": 0,
        "cash_flow": 0,
        "transfers_in": 0,
        "transfers_out": 0,
        "transfers_net": 0,
        "investment_total": 0,
        "by_month": {},
        "by_category": {},
        "by_merchant": {},
    }


def write_report_pair(html_path: Path, *, embedded_html: bool = True) -> list[Path]:
    html_path.parent.mkdir(parents=True, exist_ok=True)
    stats = empty_stats()
    write_summary_file_vue(stats, html_path, embedded_html=embedded_html)
    json_path = Path(str(html_path).rsplit(".", 1)[0] + ".json")
    json_path.write_text(export_json(stats), encoding="utf-8")

    paths = [html_path, json_path]
    if not embedded_html:
        paths.extend(
            html_path.parent / filename
            for filename in (
                "spending_report.css",
                "spending_report.js",
                "spending_data.js",
            )
        )
    return paths


def force_add(repo: Path, *paths: Path) -> None:
    git(repo, "add", "--force", *(str(path.relative_to(repo)) for path in paths))


@pytest.mark.parametrize(
    "relative_path",
    [
        "DaTa/import.CSV",
        "tally/DaTa/import.CSV",
        "OuTpUt/summary.JSON",
        "tally/OuTpUt/summary.JSON",
        "RePoRt/custom.PDF",
        "RePoRtS/custom.HTML",
        "nested/RePoRtS/custom.HTML",
        "export.QFX",
        "analysis.JsOn",
        "nested/SPENDING_DATA.JS",
        "nested/Spending_Report.CsS",
        "nested/SPENDING_REPORT.JS",
    ],
)
def test_ordinary_add_ignores_case_normalized_private_paths(
    tmp_path: Path,
    relative_path: str,
) -> None:
    repo = init_repo(tmp_path / "repo")
    artifact = repo / relative_path
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text("synthetic test content\n")

    ignored = git(repo, "check-ignore", "--no-index", relative_path, check=False)
    assert ignored.returncode == 0

    git(repo, "add", "--all")
    tracked = git(repo, "ls-files", "--", relative_path)
    assert tracked.stdout == ""
    assert guard(repo).returncode == 0


def test_force_added_root_export_is_rejected(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    artifact = repo / "custom.JSON"
    artifact.write_text("{}\n")
    force_add(repo, artifact)

    result = guard(repo)

    assert result.returncode == 1
    assert "custom.JSON" in result.stderr
    assert "git rm --cached" in result.stderr
    assert "does not erase Git history" in result.stderr


def test_force_added_nested_private_directories_are_rejected(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    input_file = repo / "tally" / "data" / "statement.csv"
    report = repo / "tally" / "output" / "printed.pdf"
    input_file.parent.mkdir(parents=True)
    report.parent.mkdir(parents=True)
    input_file.write_text("synthetic,input\n")
    report.write_bytes(b"%PDF-synthetic-test\n")
    force_add(repo, input_file, report)

    result = guard(repo)

    assert result.returncode == 1
    assert "tally/data/statement.csv" in result.stderr
    assert "tally/output/printed.pdf" in result.stderr


def test_default_html_json_pair_is_ignored_by_ordinary_add(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    artifacts = write_report_pair(repo / "output" / "spending_summary.html")

    git(repo, "add", "--all")

    for artifact in artifacts:
        relative_path = str(artifact.relative_to(repo))
        assert git(repo, "check-ignore", "--no-index", relative_path).returncode == 0
        assert git(repo, "ls-files", "--", relative_path).stdout == ""
    assert guard(repo).returncode == 0


def test_generated_html_json_and_external_sidecars_are_rejected_anywhere(
    tmp_path: Path,
) -> None:
    repo = init_repo(tmp_path / "repo", include_templates=True)
    output = repo / "Nested" / "Custom" / "Quarterly-Review.HTM"
    artifacts = write_report_pair(output, embedded_html=False)
    force_add(repo, *artifacts)

    result = guard(repo)

    assert result.returncode == 1
    for artifact in artifacts:
        assert artifact.relative_to(repo).as_posix() in result.stderr
    assert "Tally HTML report" in result.stderr
    assert "Tally JSON report" in result.stderr
    assert "Tally report data JavaScript" in result.stderr


def test_renamed_json_report_is_rejected_by_content(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    original = repo / "review.json"
    original.write_text(export_json(empty_stats()), encoding="utf-8")
    force_add(repo, original)
    git(repo, "commit", "-m", "Seed synthetic generated report")

    renamed = repo / "archive" / "notes.txt"
    renamed.parent.mkdir()
    git(repo, "mv", str(original.relative_to(repo)), str(renamed.relative_to(repo)))

    result = guard(repo)

    assert result.returncode == 1
    assert "archive/notes.txt" in result.stderr
    assert "Tally JSON report" in result.stderr


def test_renamed_static_sidecar_is_rejected_by_provenance(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo", include_templates=True)
    renamed = repo / "assets" / "theme.txt"
    renamed.parent.mkdir()
    shutil.copy2(ROOT / "src" / "tally" / "spending_report.css", renamed)
    git(repo, "add", str(renamed.relative_to(repo)))

    result = guard(repo)

    assert result.returncode == 1
    assert "assets/theme.txt" in result.stderr
    assert "copy of a Tally static report sidecar" in result.stderr


def test_legitimate_source_and_fixture_json_are_allowed(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo", include_templates=True)
    source_json = repo / "src" / "schema.json"
    source_json.write_text(
        json.dumps(
            {
                "summary": {"description": "public schema metadata"},
                "merchants": {"type": "array"},
            }
        )
    )
    fixture = repo / "tests" / "fixtures" / "rule_snapshot" / "expected_output.json"
    fixture.parent.mkdir(parents=True)
    shutil.copy2(SNAPSHOT, fixture)
    git(repo, "add", str(source_json.relative_to(repo)), str(fixture.relative_to(repo)))

    assert guard(repo).returncode == 0


def test_synthetic_fixture_data_directory_remains_addable(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    fixture = repo / "tests" / "fixtures" / "example" / "data" / "input.csv"
    fixture.parent.mkdir(parents=True)
    fixture.write_text("column\nsynthetic\n")

    git(repo, "add", str(fixture.relative_to(repo)))

    ignored = git(
        repo,
        "check-ignore",
        "--no-index",
        str(fixture.relative_to(repo)),
        check=False,
    )
    assert ignored.returncode == 1
    assert guard(repo).returncode == 0


def test_source_code_containing_report_signatures_is_allowed(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    source = repo / "src" / "signatures.py"
    source.parent.mkdir()
    source.write_text(
        'MARKERS = ("generated by tally", \'data-testid="report-title"\', '
        '"window.spendingData =")\n'
    )
    git(repo, "add", str(source.relative_to(repo)))

    assert guard(repo).returncode == 0


def test_tracked_source_json_exception_is_still_content_scanned(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    source_json = repo / ".mcp.json"
    source_json.write_text(export_json(empty_stats()), encoding="utf-8")
    git(repo, "add", "--force", str(source_json.relative_to(repo)))

    result = guard(repo)

    assert result.returncode == 1
    assert ".mcp.json" in result.stderr
    assert "Tally JSON report" in result.stderr


def test_staged_deletion_recovers_from_previously_tracked_report(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    report = repo / "private-report.json"
    report.write_text(export_json(empty_stats()), encoding="utf-8")
    force_add(repo, report)
    git(repo, "commit", "-m", "Seed synthetic generated report")

    git(repo, "rm", str(report.relative_to(repo)))

    assert guard(repo).returncode == 0


def test_casefolded_nested_generated_content_is_rejected(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    report = repo / "Deep" / "Custom" / "RENAMED.DAT"
    report.parent.mkdir(parents=True)
    report.write_text(export_json(empty_stats()), encoding="utf-8")
    git(repo, "add", str(report.relative_to(repo)))

    result = guard(repo)

    assert result.returncode == 1
    assert "Deep/Custom/RENAMED.DAT" in result.stderr


def test_backslash_separators_are_normalized(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    report = repo / r"OuTpUt\summary.txt"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("synthetic test content\n")
    force_add(repo, report)

    result = guard(repo)

    assert result.returncode == 1
    assert "reserved directory 'output/'" in result.stderr


def test_guard_scans_full_index_from_nested_working_directory(tmp_path: Path) -> None:
    repo = init_repo(tmp_path / "repo")
    source_dir = repo / "src"
    source_dir.mkdir()
    source_json = source_dir / "schema.json"
    source_json.write_text('{"description": "public schema metadata"}\n')
    git(repo, "add", str(source_json.relative_to(repo)))

    safe_result = guard(source_dir)
    assert safe_result.returncode == 0

    report = repo / "root-report.json"
    report.write_text(export_json(empty_stats()), encoding="utf-8")
    force_add(repo, report)

    result = guard(source_dir)

    assert result.returncode == 1
    assert "root-report.json" in result.stderr


def test_guard_uses_only_current_index_in_shallow_checkout(tmp_path: Path) -> None:
    source = init_repo(tmp_path / "source")
    report = source / "historic-report.json"
    report.write_text(export_json(empty_stats()), encoding="utf-8")
    force_add(source, report)
    git(source, "commit", "-m", "Seed synthetic generated report")
    git(source, "rm", str(report.relative_to(source)))
    git(source, "commit", "-m", "Remove synthetic generated report")

    clone = tmp_path / "clone"
    run(
        "git",
        "clone",
        "--depth=1",
        source.resolve().as_uri(),
        clone,
        cwd=tmp_path,
    )

    shallow = git(clone, "rev-parse", "--is-shallow-repository")
    assert shallow.stdout.strip() == "true"
    assert guard(clone).returncode == 0
