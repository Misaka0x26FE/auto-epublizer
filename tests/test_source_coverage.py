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


def test_multiple_source_lines_merge_into_longer_destination_line(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nPrefix Alpha beta gamma delta suffix.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Alpha beta\ngamma delta"
    path.write_text(json.dumps(data), encoding="utf-8")
    partition = collect_partition(store)
    assert partition["complete"] is True
    assert partition["counts"]["unresolved"] == 0
    assert partition["blocks"][0]["parts"] == [
        {"unit": unit.id, "start_line": 3, "end_line": 3, "source_lines": [1, 2]}
    ]
    assert audit_source_coverage(store)["ok"] is True


def test_adjacent_page_blocks_merge_into_longer_destination_line(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nPrefix Alpha beta gamma delta suffix.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    first = data["blocks"][0]
    first["text"] = "Alpha beta"
    data["blocks"].append({"type": "text", "text": "gamma delta", "bbox": [1, 1, 2, 2]})
    path.write_text(json.dumps(data), encoding="utf-8")
    partition = collect_partition(store)
    assert partition["complete"] is True
    assert audit_source_coverage(store)["ok"] is True


def test_page_line_merge_does_not_borrow_claimed_destination(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nAlpha beta gamma delta suffix.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"] = [
        {"type": "text", "text": "Alpha beta gamma delta suffix.", "bbox": [1, 1, 2, 2]},
        {"type": "text", "text": "Alpha beta", "bbox": [1, 3, 2, 4]},
        {"type": "text", "text": "gamma delta", "bbox": [1, 5, 2, 6]},
    ]
    path.write_text(json.dumps(data), encoding="utf-8")
    partition = collect_partition(store)
    assert partition["complete"] is False
    assert partition["counts"]["unresolved"] == 2


def test_block_line_merge_does_not_borrow_claimed_destination(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nAlpha beta gamma delta suffix.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"] = [
        {"type": "text", "text": "Alpha beta gamma delta suffix.", "bbox": [1, 1, 2, 2]},
        {
            "type": "text",
            "text": "Alpha beta\ngamma delta",
            "bbox": [1, 3, 2, 4],
        },
    ]
    path.write_text(json.dumps(data), encoding="utf-8")
    partition = collect_partition(store)
    assert partition["complete"] is False
    assert partition["counts"]["unresolved"] == 2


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


def test_greater_than_without_space_is_literal_table_content(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\n>14,000\n> quoted text\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"] = [
        {"type": "text", "text": ">14,000", "bbox": [1, 1, 2, 2]},
        {"type": "text", "text": "quoted text", "bbox": [1, 3, 2, 4]},
    ]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert collect_partition(store)["complete"] is True


def test_catalog_page_exclusion_is_scoped_to_raw_page(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=2)
    for page_no in (1, 2):
        path = store.structured_dir / "raw" / f"page-{page_no:03d}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["blocks"].append(
            {"type": "text", "text": "Map label retained only as image.", "bbox": [1, 1, 2, 2]}
        )
        path.write_text(json.dumps(data), encoding="utf-8")
    (store.preprocessing_dir / "catalog.csv").write_text(
        "item,kind,status,locator,unit_id,note\n"
        "Map labels,physical,excluded,page-001.json,,整页地图已作为图片收录\n",
        encoding="utf-8",
    )
    partition = collect_partition(store)
    assert partition["complete"] is False
    assert partition["counts"]["noise"] == 2
    assert partition["counts"]["unresolved"] == 1


def test_scoped_noise_does_not_steal_body_occurrence(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=2)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nRepeated map label.\n",
        encoding="utf-8",
    )
    for page_no in (1, 2):
        path = store.structured_dir / "raw" / f"page-{page_no:03d}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["blocks"] = [{"type": "text", "text": "Repeated map label.", "bbox": [1, 1, 2, 2]}]
        path.write_text(json.dumps(data), encoding="utf-8")
    (store.preprocessing_dir / "catalog.csv").write_text(
        "item,kind,status,locator,unit_id,note\n"
        "Map label,physical,excluded,page-001.json,,地图页文字\n",
        encoding="utf-8",
    )
    partition = collect_partition(store)
    assert partition["complete"] is True
    assert partition["counts"]["body"] == 1
    assert partition["counts"]["noise"] == 1


def test_catalog_block_exclusion_is_scoped_to_raw_block(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"] = [
        {"type": "text", "text": "Running head", "bbox": [1, 1, 2, 2]},
        {"type": "text", "text": "Real body line.", "bbox": [1, 3, 2, 4]},
    ]
    path.write_text(json.dumps(data), encoding="utf-8")
    (store.preprocessing_dir / "catalog.csv").write_text(
        "item,kind,status,locator,unit_id,note\n"
        "Running head,physical,excluded,page-001.json#block-1,,页眉块\n",
        encoding="utf-8",
    )
    partition = collect_partition(store)
    assert partition["complete"] is False
    assert partition["counts"]["noise"] == 1
    assert partition["counts"]["unresolved"] == 1


def test_structured_list_and_emphasis_markup_are_not_source_content(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\n- *1885–1994*\n- `Alpha beta`\n- [Linked source](https://example.test)\n- _Underscore source_\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"] = [
        {"type": "text", "text": "1885–1994", "bbox": [1, 1, 2, 2]},
        {"type": "text", "text": "Alpha beta", "bbox": [1, 3, 2, 4]},
        {"type": "text", "text": "Linked source", "bbox": [1, 5, 2, 6]},
        {"type": "text", "text": "Underscore source", "bbox": [1, 7, 2, 8]},
    ]
    path.write_text(json.dumps(data), encoding="utf-8")
    partition = collect_partition(store)
    assert partition["complete"] is True
    assert audit_source_coverage(store)["ok"] is True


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


def test_footnote_anchor_and_raw_note_number_are_structural(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nAlpha scale.[^ref-1] By contrast.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Alpha scale.1 By contrast."
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert result["partition"]["hard_unresolved"] == 0


def test_source_note_number_stripping_preserves_decimal(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nValue 4.1 billion under the Agreement.[^ref-1]\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Value 4.1 billion under the Agreement.97"
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert result["partition"]["hard_unresolved"] == 0


def test_source_note_number_after_year_is_structural(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nIn 1924.[^ref-1] The result followed.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "In 1924.7 The result followed."
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert result["partition"]["hard_unresolved"] == 0


def test_source_note_number_after_quote_is_structural(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nUnder the circumstances',[^ref-1] this followed.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Under the circumstances',89 this followed."
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert result["partition"]["hard_unresolved"] == 0


def test_numeric_note_variant_does_not_hide_real_decimal(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nMG 34. Significantly, value 4.1 billion remained.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "MG 34.18 Significantly, value 4.1 billion remained."
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert result["partition"]["hard_unresolved"] == 0


def test_comma_quantity_is_not_treated_as_note_number(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nBy the end of May, 30 per cent of the aircraft remained.\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "By the end of May, 30 per cent of the aircraft remained."
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert result["partition"]["hard_unresolved"] == 0


def test_table_pipes_and_thousands_separators_are_structural(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\n| Value |\n| --- |\n| 2494 |\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Value\n2,494"
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert result["partition"]["hard_unresolved"] == 0


def test_notes_json_source_text_covers_note_pages(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nBody.\n",
        encoding="utf-8",
    )
    (store.structured_dir / "notes.json").write_text(
        json.dumps({"notes": [{"source_label": "1", "source_markdown": "Note source text."}]}),
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Body.\n1 Note source text."
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert result["partition"]["hard_unresolved"] == 0


def test_note_page_context_accepts_verified_ocr_variant(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nBody.\n",
        encoding="utf-8",
    )
    (store.structured_dir / "notes.json").write_text(
        json.dumps({"notes": [{"source_label": "1", "source_markdown": "Deutschland source."}]}),
        encoding="utf-8",
    )
    (store.preprocessing_dir / "catalog.csv").write_text(
        "item,kind,status,locator,unit_id,note\nNotes,footnote,physical,page-001.json,,注文页\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Body.\n1 Deutscbland source."
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert result["partition"]["hard_unresolved"] == 0


def test_discretionary_hyphen_prefix_can_cross_page_boundary(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=2)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nThe preeminent force continued.\n",
        encoding="utf-8",
    )
    first = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(first.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "The pre-"
    first.write_text(json.dumps(data), encoding="utf-8")
    second = store.structured_dir / "raw" / "page-002.json"
    data = json.loads(second.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "eminent force continued."
    second.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is True
    assert result["partition"]["hard_unresolved"] == 0


def test_coverage_normalization_does_not_hide_changed_number(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nValue 2494\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Value 2495"
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_SOURCE_PARTITION_UNRESOLVED" for f in result["findings"])


def test_coverage_normalization_does_not_hide_changed_decimal(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nValue 4.1 billion\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Value 4.2 billion"
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_SOURCE_PARTITION_UNRESOLVED" for f in result["findings"])


def test_coverage_normalization_preserves_decimal_comma(tmp_path: Path) -> None:
    store = _pdf_workspace(tmp_path, pages=1)
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Book\n\nValue 4,1 billion\n",
        encoding="utf-8",
    )
    path = store.structured_dir / "raw" / "page-001.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0]["text"] = "Value 4,2 billion"
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit_source_coverage(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_SOURCE_PARTITION_UNRESOLVED" for f in result["findings"])
