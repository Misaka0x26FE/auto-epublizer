# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""复制生成后的脚本，使用真实 CLI/Git；合成报告仅测试状态消费，不是实书放行证据。"""

from __future__ import annotations

import hashlib
import json
import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from auto_common.workspace import RunStore
from auto_epublizer import orchestrator as orch
from auto_epublizer.qa.artifacts import artifacts_digest
from auto_epublizer.workroot import create_work_root


@pytest.fixture
def root(tmp_path: Path) -> Path:
    result = tmp_path / "copied root"
    create_work_root(result)
    return result


@pytest.fixture
def cli() -> str:
    executable = Path(sys.executable).with_name("auto-epublizer")
    found = str(executable) if executable.is_file() else shutil.which("auto-epublizer")
    assert found, "消费者测试需要真实已安装 auto-epublizer CLI"
    return found


def run(root: Path, script: str, *args: object) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    return subprocess.run(
        [sys.executable, str(root / "docs" / f"{script}.py"), *map(str, args)],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )


def released_fixture(root: Path, name: str) -> tuple[RunStore, Path]:
    """真实构建 + 摘要格式夹具；不声称运行过外部 epubcheck。"""
    source = root / f"{name}.md"
    source.write_text("# Chapter\n\nOriginal source paragraph.\n", encoding="utf-8")
    store = orch.init(str(source), workspace_dir=str(root / "workspaces"))
    epub = orch.convert(store)
    # QA 消费边界的合成夹具。报告绑定精确的非默认产物路径。
    chosen = epub.with_name(f"{name}-selected.epub")
    epub.rename(chosen)
    store.save_qa(
        {
            "released": True,
            "released_reason": "ok",
            "epubcheck": {"ran": True, "returncode": 0, "errors": 0},
            "artifacts_epub": str(chosen.relative_to(store.dir)),
            "artifacts_digest": artifacts_digest(store, epub_path=chosen),
        }
    )
    review_dir = store.reviews_dir / "review-20260101T000000"
    review_dir.mkdir(parents=True, exist_ok=True)
    unit_ids = [unit.id for unit in store.load_publication().units]
    rows = [f"| {unit} | 1-2 | 12 | 无 |" for unit in unit_ids]
    if len(rows) < 2:
        rows.append(f"| {unit_ids[0]} | 3-4 | 8 | 无 |")
    (review_dir / "reading-log.md").write_text(
        "# 实际阅读记录\n\n| 单元 | 位置 | 句数 | 发现与处置 |\n| --- | --- | --- | --- |\n"
        + "\n".join(rows)
        + "\n",
        encoding="utf-8",
    )
    source_sha = store.load_publication().meta.source_sha256
    epub_sha = hashlib.sha256(chosen.read_bytes()).hexdigest()
    (store.dir / "README.md").write_text(
        f"# {name}\n\n源 sha256 `{source_sha}`\n",
        encoding="utf-8",
    )
    (store.reviews_dir / "delivery-20260101.md").write_text(
        f"# 交付审计\n\n源 sha256 `{source_sha}`\nEPUB sha256 `{epub_sha}`\n",
        encoding="utf-8",
    )
    return store, chosen


def declare_version(store: RunStore, version: str) -> None:
    for path in (store.dir / "README.md", store.reviews_dir / "delivery-20260101.md"):
        path.write_text(path.read_text(encoding="utf-8") + f"\n版本 v{version}\n", encoding="utf-8")


def ledger_rows(path: Path) -> tuple[list[str], dict[str, list[str]]]:
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("|")]
    # 含转义竖线的夹具另行按原文核对。
    header = [cell.strip() for cell in lines[0].strip("|").split("|")]
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines[2:]]
    return header, {row[header.index("slug")]: row for row in rows}


def test_pack_exact_report_artifact_and_source_conversion(root: Path, cli: str) -> None:
    store, epub = released_fixture(root, "alpha")
    assert not list(store.translation_dir.rglob("*.md"))
    # 不能猜 output 里的另一份 EPUB。
    (epub.parent / "decoy.epub").write_bytes(b"not selected")
    result = run(root, "pack_outbox", store.dir, "--batch", "delivery", "--cli", cli)
    assert result.returncode == 0, result.stderr
    batch = root / "outbox" / "delivery"
    assert [p.name for p in (batch / "epub").iterdir()] == [epub.name]
    copied = batch / "epub" / epub.name
    assert copied.read_bytes() == epub.read_bytes()
    assert hashlib.sha256(copied.read_bytes()).hexdigest() in (batch / "MANIFEST.md").read_text()
    repeat = run(root, "pack_outbox", store.dir, "--batch", "delivery", "--cli", cli)
    assert repeat.returncode != 0
    assert "未复制" in repeat.stderr


@pytest.mark.parametrize("change", ["artifact", "report", "unreleased"])
def test_pack_batch_preflight_is_all_or_nothing(root: Path, cli: str, change: str) -> None:
    first, _ = released_fixture(root, "alpha")
    second, epub = released_fixture(root, "beta")
    if change == "artifact":
        epub.write_bytes(epub.read_bytes() + b"changed")
    else:
        report = json.loads(second.report_path.read_text())
        if change == "report":
            report.pop("artifacts_digest")
        else:
            report["released"] = False
        second.save_qa(report)
    result = run(root, "pack_outbox", first.dir, second.dir, "--batch", "refused", "--cli", cli)
    assert result.returncode != 0
    assert not (root / "outbox").exists()


def test_pack_refuses_interrupted_batch_and_name_collision(root: Path, cli: str) -> None:
    first, _ = released_fixture(root, "alpha")
    existing = root / "outbox" / "interrupted"
    existing.mkdir(parents=True)
    sentinel = existing / "existing.epub"
    sentinel.write_bytes(b"keep")
    result = run(root, "pack_outbox", first.dir, "--batch", "interrupted", "--cli", cli)
    assert result.returncode != 0
    assert sentinel.read_bytes() == b"keep"
    second, epub = released_fixture(root, "beta")
    renamed = epub.with_name("alpha-selected.epub")
    epub.rename(renamed)
    report = json.loads(second.report_path.read_text())
    report["artifacts_epub"] = str(renamed.relative_to(second.dir))
    report["artifacts_digest"] = artifacts_digest(second, epub_path=renamed)
    second.save_qa(report)
    collision = run(
        root, "pack_outbox", first.dir, second.dir, "--batch", "collision", "--cli", cli
    )
    assert collision.returncode != 0
    assert not (root / "outbox" / "collision").exists()


def test_pack_refuses_version_without_note(root: Path, cli: str) -> None:
    store, _ = released_fixture(root, "alpha")
    result = run(
        root, "pack_outbox", store.dir, "--batch", "delivery", "--version", "1.0.0", "--cli", cli
    )
    assert result.returncode != 0
    assert "缺 VERSION_NOTES" in result.stderr
    assert not (root / "outbox" / "delivery").exists()


def test_pack_requires_fresh_reading_log_unless_explicitly_waived(root: Path, cli: str) -> None:
    store, _ = released_fixture(root, "alpha")
    log = next(store.reviews_dir.glob("review-*/reading-log.md"))
    log.unlink()
    missing = run(root, "pack_outbox", store.dir, "--batch", "missing-reading", "--cli", cli)
    assert missing.returncode != 0
    assert "缺实际阅读记录" in missing.stderr
    waived = run(
        root,
        "pack_outbox",
        store.dir,
        "--batch",
        "waived-reading",
        "--allow-missing-reading",
        "--cli",
        cli,
    )
    assert waived.returncode == 0, waived.stderr


def test_pack_rejects_reading_log_older_than_final_inputs(root: Path, cli: str) -> None:
    store, _ = released_fixture(root, "alpha")
    log = next(store.reviews_dir.glob("review-*/reading-log.md"))
    os.utime(log, (1, 1))
    result = run(root, "pack_outbox", store.dir, "--batch", "stale-reading", "--cli", cli)
    assert result.returncode != 0
    assert "阅读记录早于" in result.stderr


def test_pack_rejects_audit_or_readme_bound_to_old_bytes(root: Path, cli: str) -> None:
    store, _ = released_fixture(root, "alpha")
    audit = store.reviews_dir / "delivery-20260101.md"
    audit.write_text("# 旧审计\n\n源 sha256 `old`\nEPUB sha256 `old`\n", encoding="utf-8")
    result = run(root, "pack_outbox", store.dir, "--batch", "stale-audit", "--cli", cli)
    assert result.returncode != 0
    assert "交付审计未绑定" in result.stderr
    assert not (root / "outbox" / "stale-audit").exists()

    store, _ = released_fixture(root, "beta")
    (store.dir / "README.md").write_text("# 旧 README\n\n源 sha256 `old`\n", encoding="utf-8")
    result = run(root, "pack_outbox", store.dir, "--batch", "stale-readme", "--cli", cli)
    assert result.returncode != 0
    assert "README.md 未绑定" in result.stderr
    assert not (root / "outbox" / "stale-readme").exists()


def test_reading_rows_use_exact_unit_ids_not_substrings(root: Path) -> None:
    parse = runpy.run_path(str(root / "docs" / "pack_outbox.py"))["_reading_rows"]
    text = (
        "| 单元 | 位置 | 句数 | 发现与处置 |\n| --- | --- | --- | --- |\n"
        "| ch10 | 1-20 | 20 | 无 |\n"
    )
    rows, missing = parse(text, ["ch1", "ch10"])
    assert len(rows) == 1 and missing == ["ch1"]


def test_reading_rows_require_disposition_and_expand_ranges(root: Path) -> None:
    parse = runpy.run_path(str(root / "docs" / "pack_outbox.py"))["_reading_rows"]
    empty = (
        "| 单元 | 位置 | 句数 | 发现与处置 |\n| --- | --- | --- | --- |\n| ch01 | 1-20 | 20 |  |\n"
    )
    rows, missing = parse(empty, ["ch01"])
    assert not rows and missing == ["ch01"]
    no_position = (
        "| 单元 | 位置 | 句数 | 发现与处置 |\n| --- | --- | --- | --- |\n| ch01 | | | 发现 2 处 |\n"
    )
    rows, missing = parse(no_position, ["ch01"])
    assert not rows and missing == ["ch01"]
    ranged = (
        "| 单元 | 位置 | 句数 | 发现与处置 |\n| --- | --- | --- | --- |\n"
        "| ch01–ch03 | 1-60 | 60 | 无 |\n"
    )
    rows, missing = parse(ranged, ["ch01", "ch02", "ch03"])
    assert len(rows) == 1 and not missing


def test_delivery_evidence_rejects_empty_source_identity(root: Path) -> None:
    module = runpy.run_path(str(root / "docs" / "pack_outbox.py"))
    reviews = root / "reviews"
    reviews.mkdir()
    (reviews / "delivery-20260101.md").write_text("# audit\n", encoding="utf-8")
    (root / "README.md").write_text("# readme\n", encoding="utf-8")
    with pytest.raises(ValueError, match="源 SHA256"):
        module["_delivery_evidence"](root, source_sha256="", epub_sha256="a" * 64, version="")


def test_check_inbox_moves_only_archived_bytes(root: Path) -> None:
    store, _ = released_fixture(root, "alpha")
    source = next((store.source_dir).iterdir())
    inbox = root / "inbox"
    inbox.mkdir(exist_ok=True)
    delivered = inbox / "delivered.md"
    delivered.write_bytes(source.read_bytes())
    fresh = inbox / "fresh.md"
    fresh.write_text("not archived", encoding="utf-8")
    check = run(root, "check_inbox")
    assert check.returncode == 1
    assert "已归档" in check.stdout
    applied = run(root, "check_inbox", "--apply")
    assert applied.returncode == 0, applied.stderr
    assert not delivered.exists()
    assert (inbox / "ignore" / delivered.name).read_bytes() == source.read_bytes()
    assert fresh.read_text(encoding="utf-8") == "not archived"


def test_ledger_preserves_manual_by_slug_and_machine_cells(root: Path, cli: str) -> None:
    store, _ = released_fixture(root, "alpha")
    output = root / "docs" / "ledger.md"
    args = ("--cli", cli, "--output", output)
    first = run(root, "build_ledger", *args)
    assert first.returncode == 0, first.stderr
    header, rows = ledger_rows(output)
    assert rows["alpha"][header.index("进度")] == "released"
    lines = output.read_text().splitlines()
    for index, line in enumerate(lines):
        if line.startswith("| alpha |"):
            row = line.split("|")
            for name, value in {
                "领域": "历史",
                "摘要": r"人工\|说明",
                "批次": "A",
                "最后修改": "2026-10-17",
            }.items():
                row[header.index(name) + 1] = f" {value} "
            lines[index] = "|".join(row)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    facts = store.preprocessing_dir / "facts.json"
    facts.parent.mkdir(exist_ok=True)
    facts.write_text(json.dumps({"structure": {"totals": {"words": 321}}}))
    orch.set_meta(store, title=r"Renamed \ title | appendix" + "\nSecond\rLine")
    rerun = run(root, "build_ledger", *args)
    assert rerun.returncode == 0, rerun.stderr
    text = output.read_text()
    assert r" 历史 | 人工\|说明 | A | 2026-10-17 |" in text
    assert r"Renamed \\ title \| appendix Second Line" in text
    authority = root / "authority.md"
    subprocess.run(
        [cli, "ledger", "--workspace", str(root / "workspaces"), "-o", str(authority)],
        check=True,
        capture_output=True,
    )
    raw = next(line for line in authority.read_text().splitlines() if line.startswith("| alpha |"))
    merged = next(line for line in text.splitlines() if line.startswith("| alpha |"))
    assert merged.startswith(raw.rsplit("|", 3)[0] + "|")
    assert run(root, "build_ledger", *args).returncode == 0
    assert output.read_text() == text


@pytest.mark.parametrize("fault", ["columns", "duplicate", "cli"])
def test_ledger_failure_keeps_old_file(root: Path, cli: str, fault: str) -> None:
    released_fixture(root, "alpha")
    output = root / "docs" / "ledger.md"
    assert run(root, "build_ledger", "--cli", cli, "--output", output).returncode == 0
    text = output.read_text()
    if fault == "columns":
        text = text.replace("| alpha |", "| alpha | surplus |")
    elif fault == "duplicate":
        row = next(line for line in text.splitlines() if line.startswith("| alpha |"))
        text = text.replace(row, row + "\n" + row)
    output.write_text(text)
    result = run(
        root,
        "build_ledger",
        "--cli",
        root / "absent-cli" if fault == "cli" else cli,
        "--output",
        output,
    )
    assert result.returncode != 0
    assert output.read_text() == text


def test_links_real_inline_reference_code_paths_and_exclusions(root: Path) -> None:
    (root / "AGENTS.md").write_text("[docs](docs/)\n", encoding="utf-8")
    (root / "docs" / "ok.md").write_text("ok")
    guide = root / "docs" / "guide.md"
    guide.write_text(
        """[inline](ok.md#section) [ref][local] [local][] [local]
[local]: <ok.md> "title"
`pack_outbox.py` `../workspaces/`
[external](https://invalid.example/file.md) [fragment](#absent)
`../workspaces/<slug>/publication.json` [epub](EPUB/missing.xhtml)
```sh
[example](absent.md)
```
""",
        encoding="utf-8",
    )
    assert run(root, "check_doc_links").returncode == 0
    guide.write_text(
        guide.read_text()
        + "[broken](missing.md)\n[ref][lost]\n[lost]: missing.py\n`missing-dir/`\n"
    )
    result = run(root, "check_doc_links")
    assert result.returncode != 0
    assert "docs/guide.md:10:" in result.stdout
    assert "missing.md" in result.stdout and "missing.py" in result.stdout
    assert "missing-dir/" in result.stdout


def git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    )


def test_tracked_reconciles_subpath_ignores_without_staging(root: Path) -> None:
    git(root, "init")
    (root / ".gitignore").write_text("docs/__pycache__/\noutbox/\n.tr/\n")
    git(root, "add", ".")
    # 子路径允许不能放宽成整个 outbox，更不能把 .gitignore 当允许清单。
    for name in ("docs/__pycache__/tool.pyc", "outbox/batch/epub/book.epub", ".tr/draft.txt"):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture")
    before = git(root, "diff", "--cached", "--name-only").stdout
    result = run(root, "check_tracked", "--repo", root)
    assert result.returncode != 0
    assert "意外忽略：.tr/draft.txt" in result.stdout
    assert "意外忽略：docs/" not in result.stdout
    assert "意外忽略：outbox/batch/epub/" not in result.stdout
    assert run(root, "check_tracked", "--repo", root, "--allow", ".tr/draft.txt").returncode == 0
    secret = root / "outbox" / "batch" / "secret.txt"
    secret.write_text("not an epub")
    denied = run(root, "check_tracked", "--repo", root, "--allow", ".tr/draft.txt")
    assert denied.returncode != 0 and "意外忽略：outbox/batch/secret.txt" in denied.stdout
    assert git(root, "diff", "--cached", "--name-only").stdout == before


def test_tracked_allow_file_requires_reason_and_keeps_git_index_untouched(
    root: Path, tmp_path: Path
) -> None:
    git(root, "init")
    (root / ".gitignore").write_text(".tr/\n", encoding="utf-8")
    git(root, "add", ".")
    draft = root / ".tr" / "draft.txt"
    draft.parent.mkdir(parents=True, exist_ok=True)
    draft.write_text("fixture", encoding="utf-8")
    allow = tmp_path / "ignored-allow.txt"

    allow.write_text(".tr/draft.txt\n", encoding="utf-8")
    missing_reason = run(root, "check_tracked", "--repo", root, "--allow-file", allow)
    assert missing_reason.returncode == 1
    assert "缺少 |理由" in missing_reason.stderr

    allow.write_text(".tr/draft.txt|本地草稿，不入库\n", encoding="utf-8")
    index = root / ".git" / "index"
    before = index.read_bytes()
    passed = run(root, "check_tracked", "--repo", root, "--allow-file", allow)
    assert passed.returncode == 0, passed.stderr
    assert "本地草稿" in passed.stdout
    assert index.read_bytes() == before
    assert not (root / ".git" / "index.lock").exists()

    (root / ".tr" / "secret.txt").write_text("not declared", encoding="utf-8")
    denied = run(root, "check_tracked", "--repo", root, "--allow-file", allow)
    assert denied.returncode == 1
    assert "意外忽略：.tr/secret.txt" in denied.stdout


def test_tracked_reports_untracked_missing_and_independent_book(root: Path) -> None:
    book = root / "workspaces" / "independent"
    book.mkdir()
    git(book, "init")
    (book / "kept.txt").write_text("tracked")
    git(book, "add", "kept.txt")
    assert run(root, "check_tracked", "--repo", book).returncode == 0
    (book / "kept.txt").unlink()
    (book / "new.txt").write_text("not yet tracked")
    result = run(root, "check_tracked", "--repo", book)
    assert result.returncode != 0
    assert "未跟踪：new.txt" in result.stdout
    assert "跟踪但缺失：kept.txt" in result.stdout


def test_generated_root_links_follow_real_ledger_lifecycle(root: Path, cli: str) -> None:
    assert run(root, "build_ledger", "--cli", cli).returncode == 0
    valid = run(root, "check_doc_links")
    assert valid.returncode == 0, valid.stdout
    (root / "docs" / "工作台账.md").unlink()
    broken = run(root, "check_doc_links")
    assert broken.returncode == 1
    assert "docs/工作台账.md" in broken.stdout


def test_doc_checker_keeps_footnotes_and_real_fence_boundaries(root: Path) -> None:
    note_target = root / "docs" / "note-target.md"
    html_target = root / "docs" / "manual.html"
    note_target.write_text("A real note reference.", encoding="utf-8")
    html_target.write_text("<h1>A real HTML manual</h1>", encoding="utf-8")
    (root / "AGENTS.md").write_text(
        "A note.[^n]\n\n[^n]: See [the document](docs/note-target.md).\n\n"
        "```text\n```python\n[code example](missing.md)\n```\n\n"
        "[HTML manual](docs/manual.html)\n",
        encoding="utf-8",
    )
    clean = run(root, "check_doc_links")
    assert clean.returncode == 0, clean.stdout
    html_target.unlink()
    missing_html = run(root, "check_doc_links")
    assert missing_html.returncode == 1
    assert "docs/manual.html" in missing_html.stdout
    html_target.write_text("<h1>Restored manual</h1>", encoding="utf-8")
    note_target.unlink()
    missing_note_link = run(root, "check_doc_links")
    assert missing_note_link.returncode == 1
    assert "docs/note-target.md" in missing_note_link.stdout


def test_failed_manifest_write_does_not_publish_completion(root: Path, cli: str) -> None:
    pytest.importorskip("resource")
    store, epub = released_fixture(root, "tiny")
    # 此消费夹具只隔离写失败，不冒充真实 EPUBCheck：小产物可先复制，较大的清单写入失败。
    epub.write_bytes(b"EPUB")
    report = json.loads(store.report_path.read_text(encoding="utf-8"))
    report["artifacts_digest"] = artifacts_digest(store, epub_path=epub)
    store.save_qa(report)
    source_sha = store.load_publication().meta.source_sha256
    epub_sha = hashlib.sha256(epub.read_bytes()).hexdigest()
    (store.reviews_dir / "delivery-20260101.md").write_text(
        f"# 交付审计\n\n源 sha256 `{source_sha}`\nEPUB sha256 `{epub_sha}`\n",
        encoding="utf-8",
    )
    log = next(store.reviews_dir.glob("review-*/reading-log.md"))
    os.utime(log, None)
    wrapper = (
        "import resource,runpy,sys;"
        "resource.setrlimit(resource.RLIMIT_FSIZE,(256,256));"
        "sys.argv=sys.argv[1:];"
        "runpy.run_path(sys.argv[0],run_name='__main__')"
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            wrapper,
            str(root / "docs" / "pack_outbox.py"),
            str(store.dir),
            "--batch",
            "limited",
            "--cli",
            cli,
        ],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    batch = root / "outbox" / "limited"
    assert result.returncode == 1
    assert (batch / "epub" / epub.name).read_bytes() == b"EPUB"
    assert not (batch / "MANIFEST.md").exists()
    retry = run(root, "pack_outbox", store.dir, "--batch", "limited", "--cli", cli)
    assert retry.returncode == 1
    assert not (batch / "MANIFEST.md").exists()


def test_pack_writes_machine_manifest_and_refuses_archived_name(root: Path, cli: str) -> None:
    """T1：批次清单为机器可读，归档器可识别；同名已归档不再新建。"""
    import json as _json

    from auto_epublizer.archive import plan_archive

    store, epub = released_fixture(root, "alpha")
    declare_version(store, "2.0.0")
    result = run(
        root,
        "pack_outbox",
        store.dir,
        "--batch",
        "delivery",
        "--version",
        "2.0.0",
        "--version-note",
        "2.0.0=MAJOR:合成交付夹具",
        "--cli",
        cli,
    )
    assert result.returncode == 0, result.stderr
    batch = root / "outbox" / "delivery"
    data = _json.loads((batch / "batch.json").read_text(encoding="utf-8"))
    assert data["schema_version"] == "auto-epublizer/batch/v1"
    assert data["books"][0]["version"] == "2.0.0"
    assert data["books"][0]["version_level"] == "MAJOR"
    assert data["books"][0]["reading"]["status"] == "ok"
    assert data["books"][0]["artifacts"][0]["path"] == f"epub/{epub.name}"
    plan = plan_archive(root / "outbox")
    assert [item["name"] for item in plan["keep"]] == ["delivery"]
    assert plan["unresolved"] == []
    (root / "outbox" / ".archive" / "delivery").mkdir(parents=True)
    again = run(
        root,
        "pack_outbox",
        store.dir,
        "--batch",
        "delivery",
        "--version",
        "2.0.0",
        "--version-note",
        "2.0.0=MAJOR:合成交付夹具",
        "--cli",
        cli,
    )
    assert again.returncode != 0
    assert "已归档" in again.stderr
