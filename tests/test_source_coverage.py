# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""P0 源页覆盖门：缺页/重页/缺 raw 证据必须失败，块级差异只报候选。"""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf as fitz

from auto_epublizer import orchestrator as orch
from auto_epublizer.preprocess.partition import collect_partition
from auto_epublizer.qa.source_coverage import audit_source_coverage


def _pdf_workspace(tmp_path: Path, pages: int = 2):
    source = tmp_path / "book.pdf"
    doc = fitz.open()
    for index in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {index + 1} body text.")
    doc.save(source)
    doc.close()
    return orch.init(str(source), workspace_dir=str(tmp_path / "ws"))


def test_missing_raw_page_is_hard_failure(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path)
    (store.structured_dir / "raw" / "page-002.json").unlink()
    result = audit_source_coverage(store)
    assert result["ok"] is False
    assert any(
        f["code"] == "E_SOURCE_PAGE_GAP" and f["data"]["missing"] == [2] for f in result["findings"]
    )


def test_missing_all_raw_evidence_is_hard_failure(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path)
    for path in (store.structured_dir / "raw").glob("page-*.json"):
        path.unlink()
    result = audit_source_coverage(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_SOURCE_PAGE_EVIDENCE_MISSING" for f in result["findings"])


def test_duplicate_raw_page_number_is_hard_failure(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path)
    path = store.structured_dir / "raw" / "page-002.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["page_idx"] = 1
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_SOURCE_PAGE_DUPLICATE" for f in result["findings"])


def test_unmatched_block_is_advisory_not_semantic_verdict(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"].append(
        {
            "type": "text",
            "text": "This substantial source block exists only in raw evidence.",
            "bbox": [1, 1, 2, 2],
        }
    )
    path.write_text(json.dumps(data), encoding="utf-8")
    (store.preprocessing_dir / "catalog.csv").write_text(
        "item,kind,status,locator,unit_id,note\n"
        "This substantial source block exists only in raw evidence.,physical,excluded,page 1,,合成噪声样本\n",
        encoding="utf-8",
    )
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert any(f["code"] == "W_SOURCE_BLOCK_UNMATCHED" for f in result["findings"])


def test_lost_source_line_is_hard_failure(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] += "\nLost source line."
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_SOURCE_PARTITION_UNRESOLVED" for f in result["findings"])


def test_changed_source_bytes_are_hard_failure(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    source = store.dir / store.load_publication().meta.source
    source.write_bytes(source.read_bytes() + b"changed")
    result = audit_source_coverage(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_SOURCE_SHA_MISMATCH" for f in result["findings"])


def test_missing_source_file_is_hard_failure(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    (store.dir / store.load_publication().meta.source).unlink()
    result = audit_source_coverage(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_SOURCE_MISSING" for f in result["findings"])


def test_invalid_raw_page_index_is_hard_failure(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["page_idx"] = "1"
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_SOURCE_RAW_INVALID" for f in result["findings"])


def test_reflowed_source_lines_are_not_false_losses(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nAlpha line. Beta line.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Alpha line.\nBeta line."
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert result["partition"]["reflowed_lines"] == 2
    partition = collect_partition(store)
    assert partition["complete"] is True
    assert partition["counts"]["unresolved"] == 0


def test_source_line_split_across_destination_lines_is_reflowed(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nAlpha line.\nBeta line.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Alpha line. Beta line."
    path.write_text(json.dumps(data), encoding="utf-8")
    partition = collect_partition(store)
    assert partition["complete"] is True
    assert partition["counts"]["body"] == 1
    assert partition["counts"]["unresolved"] == 0
    assert partition["blocks"][0]["parts"] == [
        {"unit": unit.id, "start_line": 3, "end_line": 4, "source_lines": [1]}
    ]
    assert audit_source_coverage(store)["ok"] is True


def test_source_line_split_after_short_destination_line_is_reflowed(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nAlpha\nbeta gamma\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Alpha beta gamma"
    path.write_text(json.dumps(data), encoding="utf-8")
    partition = collect_partition(store)
    assert partition["complete"] is True
    assert partition["blocks"][0]["parts"] == [
        {"unit": unit.id, "start_line": 3, "end_line": 4, "source_lines": [1]}
    ]


def test_block_reflow_accepts_removed_discretionary_line_end_hyphen(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nThe preeminent political force continued.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "The pre-\neminent political force continued."
    path.write_text(json.dumps(data), encoding="utf-8")
    partition = collect_partition(store)
    assert partition["complete"] is True
    assert partition["counts"]["unresolved"] == 0
    assert audit_source_coverage(store)["ok"] is True


def test_block_reflow_does_not_drop_hyphen_before_uppercase(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nThe AngloSaxon tradition continued.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "The Anglo-\nSaxon tradition continued."
    path.write_text(json.dumps(data), encoding="utf-8")
    assert collect_partition(store)["complete"] is False


def test_unicode_compatibility_and_soft_hyphen_are_identity_normalizations(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\noffice ﬁle co­operate\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "office file cooperate"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert collect_partition(store)["complete"] is True
    assert audit_source_coverage(store)["ok"] is True


def test_duplicate_source_line_cannot_borrow_the_claimed_occurrence(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nRepeat.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Repeat.\nRepeat."
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_SOURCE_PARTITION_UNRESOLVED" for f in result["findings"])


def test_ocr_replacement_character_is_located_as_advisory(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    line = "OCR bad \ufffd text."
    unit = store.load_publication().units[0]
    structured = store.structured_dir / unit.meta["rel_path"]
    structured.write_text(
        structured.read_text(encoding="utf-8") + "\n" + line + "\n", encoding="utf-8"
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"].append({"type": "text", "text": line, "bbox": [1, 1, 2, 2]})
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert any(f["code"] == "W_OCR_SUSPECT" for f in result["findings"])


def test_catalog_approved_noise_is_not_a_lost_line(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] += "\nPrinted running head"
    path.write_text(json.dumps(data), encoding="utf-8")
    (store.preprocessing_dir / "catalog.csv").write_text(
        "item,kind,status,locator,unit_id,note\n"
        "Printed running head,physical,excluded,page 1,,印刷页眉\n",
        encoding="utf-8",
    )
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert result["partition"]["counts"]["noise"] == 1
