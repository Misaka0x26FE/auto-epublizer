# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""源书完整性门禁：合成 fixture，禁止依赖真实书籍或用户工作区。"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from auto_epublizer import orchestrator as orch
from auto_epublizer.cli import app
from auto_epublizer.qa.artifacts import artifacts_digest
from auto_epublizer.qa.audit import AuditResult
from auto_epublizer.qa.completeness import audit_completeness, scan_completeness
from auto_epublizer.qa.epubcheck import EpubcheckResult
from auto_epublizer.qa.report import generate_report


def _workspace(tmp_path: Path, structured: str, translation: str | None = None):
    source = tmp_path / "book.md"
    source.write_text("# Chapter\n\nSynthetic body.\n", encoding="utf-8")
    store = orch.init(str(source), workspace_dir=str(tmp_path / "ws"))
    unit = store.load_publication().units[0]
    structured_path = store.structured_dir / unit.meta["rel_path"]
    structured_path.write_text(structured, encoding="utf-8")
    if translation is not None:
        translation_path = store.translation_dir / unit.meta["rel_path"]
        translation_path.parent.mkdir(parents=True, exist_ok=True)
        translation_path.write_text(translation, encoding="utf-8")
    return store, unit, structured_path


def _raw_page(store, page: int, blocks: list[dict]) -> None:
    raw = store.structured_dir / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    (raw / f"page-{page:03d}.json").write_text(
        json.dumps({"page_idx": page, "blocks": blocks}, ensure_ascii=False), encoding="utf-8"
    )


def _manifest(store, items: list[dict], *, source_sha256: str | None = None) -> None:
    pub = store.load_publication()
    payload = {
        "schema_version": 1,
        "source_sha256": source_sha256 or pub.meta.source_sha256,
        "items": items,
    }
    (store.preprocessing_dir / "completeness.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def test_scan_finds_placeholder_and_empty_cells_in_both_layers(tmp_path: Path) -> None:
    store, _unit, _path = _workspace(
        tmp_path,
        "# Chapter\n\n| A | B |\n|---|---|\n| 1 | — |\n",
        "# 章\n\n| 甲 | 乙 |\n|---|---|\n| 1 | |\n",
    )
    result = scan_completeness(store)
    cells = [c for c in result["candidates"] if c["kind"] == "table_placeholder_cell"]
    assert {c["layer"] for c in cells} == {"structured", "translation"}
    assert all(c["column"] == 2 for c in cells)
    assert len({c["id"] for c in result["candidates"]}) == len(result["candidates"])


def test_scan_finds_placeholder_image_and_image_only_raw_page(tmp_path: Path) -> None:
    store, _unit, _path = _workspace(
        tmp_path,
        "# Chapter\n\n![原书插图，第 1 页](raw/media/p001-page.png)\n",
    )
    _raw_page(
        store,
        1,
        [
            {
                "type": "image",
                "text": "![p001-page](raw/media/p001-page.png)",
                "bbox": [0, 0, 10, 10],
            }
        ],
    )
    result = scan_completeness(store)
    assert {c["kind"] for c in result["candidates"]} == {
        "image_placeholder",
        "image_only_page",
    }


def test_raw_image_page_can_be_fixed_after_content_is_rebuilt(tmp_path: Path) -> None:
    store, _unit, path = _workspace(
        tmp_path,
        "# Chapter\n\n![原书插图，第 1 页](raw/media/p001-page.png)\n",
    )
    _raw_page(
        store,
        1,
        [
            {
                "type": "image",
                "text": "![p001-page](raw/media/p001-page.png)",
                "bbox": [0, 0, 10, 10],
            }
        ],
    )
    candidate = next(
        c for c in scan_completeness(store)["candidates"] if c["kind"] == "image_only_page"
    )
    path.write_text(
        "# Chapter\n\nTable 1. Rebuilt synthetic table\n\n| A | B |\n|---|---|\n| 1 | 2 |\n",
        encoding="utf-8",
    )
    _manifest(
        store,
        [
            {
                "id": candidate["id"],
                "disposition": "fixed",
                "evidence": [str(path.relative_to(store.dir))],
            }
        ],
    )
    result = audit_completeness(store)
    assert result["ok"] is True, result["findings"]
    assert result["counts"]["fixed"] == 1


def test_scan_finds_unmatched_numbered_table_and_caption_without_table(tmp_path: Path) -> None:
    store, _unit, _path = _workspace(
        tmp_path,
        "# Chapter\n\nTable 8\nSynthetic caption only.\n",
    )
    _raw_page(
        store,
        1,
        [{"type": "text", "text": "Table 7\nSynthetic source output", "bbox": [0, 0, 10, 10]}],
    )
    result = scan_completeness(store)
    assert {c["kind"] for c in result["candidates"]} == {
        "source_table_unmatched",
        "caption_without_table",
    }


def test_missing_manifest_is_hard_failure_when_candidates_exist(tmp_path: Path) -> None:
    store, _unit, _path = _workspace(
        tmp_path,
        "# Chapter\n\n| A | B |\n|---|---|\n| 1 | — |\n",
    )
    result = audit_completeness(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_COMPLETENESS_MANIFEST_MISSING" for f in result["findings"])


def test_fixed_candidate_disappears_and_manifest_with_evidence_passes(tmp_path: Path) -> None:
    store, _unit, path = _workspace(
        tmp_path,
        "# Chapter\n\n| A | B |\n|---|---|\n| 1 | — |\n",
    )
    candidate = scan_completeness(store)["candidates"][0]
    path.write_text("# Chapter\n\n| A | B |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
    _manifest(
        store,
        [
            {
                "id": candidate["id"],
                "disposition": "fixed",
                "evidence": [str(path.relative_to(store.dir))],
            }
        ],
    )
    result = audit_completeness(store)
    assert result["ok"] is True, result["findings"]
    assert result["counts"]["fixed"] == 1


def test_retained_image_requires_reason_description_and_evidence(tmp_path: Path) -> None:
    store, _unit, path = _workspace(
        tmp_path,
        "# Chapter\n\n![原书插图，第 1 页](raw/media/p001-page.png)\n",
    )
    candidate = next(
        c for c in scan_completeness(store)["candidates"] if c["kind"] == "image_placeholder"
    )
    _manifest(
        store,
        [
            {
                "id": candidate["id"],
                "disposition": "retained_source_image",
                "reason": "源书该图即为图片，文字转录会改变内容",
                "description": "合成示意图，仅用于测试",
                "evidence": [str(path.relative_to(store.dir))],
            }
        ],
    )
    result = audit_completeness(store)
    assert result["ok"] is True, result["findings"]
    assert any(f["code"] == "W_COMPLETENESS_RETAINED" for f in result["findings"])


def test_stale_source_hash_and_unknown_item_are_rejected(tmp_path: Path) -> None:
    store, _unit, path = _workspace(tmp_path, "# Chapter\n\nClean body.\n")
    _manifest(
        store,
        [
            {
                "id": "table_placeholder_cell:missing:item",
                "disposition": "legitimate",
                "reason": "合成未知项",
                "evidence": [str(path.relative_to(store.dir))],
            }
        ],
        source_sha256="0" * 64,
    )
    result = audit_completeness(store)
    assert result["ok"] is False
    assert {f["code"] for f in result["findings"]} >= {
        "E_COMPLETENESS_SOURCE_STALE",
        "E_COMPLETENESS_ITEM_UNKNOWN",
    }


def test_evidence_must_exist_inside_workspace(tmp_path: Path) -> None:
    store, _unit, path = _workspace(
        tmp_path,
        "# Chapter\n\n![原书插图，第 1 页](raw/media/p001-page.png)\n",
    )
    candidate = scan_completeness(store)["candidates"][0]
    _manifest(
        store,
        [
            {
                "id": candidate["id"],
                "disposition": "retained_source_image",
                "reason": "合成保留",
                "description": "合成图",
                "evidence": ["../outside.png"],
            }
        ],
    )
    result = audit_completeness(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_COMPLETENESS_EVIDENCE" for f in result["findings"])


def test_clean_workspace_needs_no_manifest(tmp_path: Path) -> None:
    store, _unit, _path = _workspace(tmp_path, "# Chapter\n\nClean body.\n")
    result = audit_completeness(store)
    assert result["ok"] is True
    assert result["candidates"] == []


def test_qa_report_blocks_on_open_completeness() -> None:
    result = generate_report(
        "book",
        AuditResult(ok=True),
        EpubcheckResult(available=True, ran=True, errors=0, warnings=0, returncode=0),
        completeness={"ok": False, "counts": {"open": 1}, "findings": []},
    )
    assert result.released is False
    assert result.released_reason == "completeness_open"


def test_cli_completeness_json_and_exit_code(tmp_path: Path) -> None:
    store, _unit, path = _workspace(
        tmp_path,
        "# Chapter\n\n| A | B |\n|---|---|\n| 1 | — |\n",
    )
    runner = CliRunner()
    open_result = runner.invoke(app, ["completeness", "--workspace", str(store.dir), "--json"])
    assert open_result.exit_code == 1, open_result.output
    assert json.loads(open_result.stdout)["ok"] is False

    candidate = scan_completeness(store)["candidates"][0]
    path.write_text("# Chapter\n\n| A | B |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
    _manifest(
        store,
        [
            {
                "id": candidate["id"],
                "disposition": "fixed",
                "evidence": [str(path.relative_to(store.dir))],
            }
        ],
    )
    closed_result = runner.invoke(app, ["completeness", "--workspace", str(store.dir), "--json"])
    assert closed_result.exit_code == 0, closed_result.output
    assert json.loads(closed_result.stdout)["ok"] is True


def test_completeness_manifest_participates_in_artifacts_digest(tmp_path: Path) -> None:
    store, _unit, path = _workspace(tmp_path, "# Chapter\n\nClean body.\n")
    before = artifacts_digest(store)
    _manifest(store, [])
    assert artifacts_digest(store) != before


def test_fixed_disposition_is_rejected_while_candidate_still_exists(tmp_path: Path) -> None:
    store, _unit, path = _workspace(
        tmp_path,
        "# Chapter\n\n| A | B |\n|---|---|\n| 1 | — |\n",
    )
    candidate = scan_completeness(store)["candidates"][0]
    _manifest(
        store,
        [
            {
                "id": candidate["id"],
                "disposition": "fixed",
                "evidence": [str(path.relative_to(store.dir))],
            }
        ],
    )
    result = audit_completeness(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_COMPLETENESS_ITEM_INVALID" for f in result["findings"])
    assert result["open"] == [candidate["id"]]


def test_duplicate_manifest_ids_are_rejected(tmp_path: Path) -> None:
    store, _unit, path = _workspace(
        tmp_path,
        "# Chapter\n\n![原书插图，第 1 页](raw/media/p001-page.png)\n",
    )
    candidate = scan_completeness(store)["candidates"][0]
    item = {
        "id": candidate["id"],
        "disposition": "retained_source_image",
        "reason": "合成保留",
        "description": "合成图",
        "evidence": [str(path.relative_to(store.dir))],
    }
    _manifest(store, [item, item])
    result = audit_completeness(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_COMPLETENESS_ITEM_INVALID" for f in result["findings"])


def test_status_points_to_completeness_before_build(tmp_path: Path) -> None:
    from auto_common.config import Config

    store, _unit, _path = _workspace(
        tmp_path,
        "# Chapter\n\n| A | B |\n|---|---|\n| 1 | — |\n",
    )
    orch.preprocess(store, config=Config())
    for name in ("capabilities.md", "global.md", "todo.md"):
        (store.preprocessing_dir / name).write_text("x", encoding="utf-8")
    (store.analysis_dir / "overview.md").write_text("x", encoding="utf-8")
    data = orch.status(store)
    assert data["completeness"]["ok"] is False
    assert data["next_tasks"][0]["kind"] == "completeness"
    assert data["next_tasks"][0]["done_when"] == {"cmd": "completeness"}


def test_qa_embeds_completeness_and_blocks_release(tmp_path: Path, monkeypatch) -> None:
    from auto_common.config import Config
    from auto_epublizer.qa import completeness as completeness_module

    source = tmp_path / "book.md"
    source.write_text("# Chapter\n\nSynthetic body.\n", encoding="utf-8")
    store = orch.init(str(source), workspace_dir=str(tmp_path / "ws"))
    unit = store.load_publication().units[0]
    translation = store.translation_dir / unit.meta["rel_path"]
    translation.parent.mkdir(parents=True, exist_ok=True)
    translation.write_text("# 章\n\n合成正文。\n", encoding="utf-8")
    align = store.unit_align_path(unit.id)
    align.parent.mkdir(parents=True, exist_ok=True)
    align.write_text(
        json.dumps(
            {"seq": 1, "src": "Synthetic body.", "tgt": "合成正文。", "note": None},
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    orch.preprocess(store, config=Config())
    for name in ("capabilities.md", "global.md", "todo.md"):
        (store.preprocessing_dir / name).write_text("x", encoding="utf-8")
    review_dir = store.reviews_dir / "review-20261219T000000"
    review_dir.mkdir(parents=True, exist_ok=True)
    (review_dir / "result.json").write_text(
        json.dumps({"issue_count": 0, "g2_confirmed": 0, "termination": "clean_confirmed"}),
        encoding="utf-8",
    )
    orch.import_translations(store)
    store.set_unit_status(unit.id, "reviewed")
    epub = orch.build(store)
    monkeypatch.setattr(
        orch,
        "run_epubcheck",
        lambda *a, **k: EpubcheckResult(True, True, 0, 0, returncode=0),
    )
    monkeypatch.setattr(
        completeness_module,
        "audit_completeness",
        lambda _store: {
            "ok": False,
            "candidates": [],
            "open": ["synthetic:open"],
            "counts": {"total": 1, "open": 1},
            "findings": [
                {
                    "level": "error",
                    "code": "E_COMPLETENESS_OPEN",
                    "message": "synthetic open candidate",
                }
            ],
        },
    )
    report = orch.qa(store, epub_path=str(epub))
    assert report["completeness"]["ok"] is False
    assert report["released"] is False
    assert report["released_reason"] == "completeness_open"
