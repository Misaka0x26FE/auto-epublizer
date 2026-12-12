# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""P1 索引对账：越界页码硬阻断，标签未命中只报候选。"""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz

from auto_epublizer import orchestrator as orch
from auto_epublizer.qa.index_audit import audit_index


def _index_workspace(tmp_path: Path, line: str):
    source = tmp_path / "book.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), f"Index\n\n{line}")
    doc.save(source)
    doc.close()
    store = orch.init(str(source), workspace_dir=str(tmp_path / "ws"))
    pub = store.load_publication()
    pub.units[0].kind = "index"
    pub.units[0].title = "Index"
    store.replace_units(pub.units)
    (store.preprocessing_dir / "page_numbers.csv").write_text(
        "unit,policy,reason,evidence\nch01,product,合成索引使用当前产品页序,源 PDF 页序\n",
        encoding="utf-8",
    )
    return store


def test_out_of_range_index_page_is_hard_failure(tmp_path: Path) -> None:
    result = audit_index(_index_workspace(tmp_path, "Alice, 999"))
    assert result["ok"] is False
    assert any(f["code"] == "E_INDEX_PAGE_RANGE" for f in result["findings"])


def test_unmatched_index_label_is_advisory(tmp_path: Path) -> None:
    result = audit_index(_index_workspace(tmp_path, "Alice, 1"))
    assert result["ok"] is True
    assert any(f["code"] == "W_INDEX_LABEL_UNMATCHED" for f in result["findings"])


def test_index_with_page_refs_requires_declared_policy(tmp_path: Path) -> None:
    store = _index_workspace(tmp_path, "Alice, 1")
    (store.preprocessing_dir / "page_numbers.csv").unlink()
    result = audit_index(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_INDEX_PAGE_POLICY_MISSING" for f in result["findings"])


def test_original_pagination_is_not_compared_to_pdf_page_count(tmp_path: Path) -> None:
    store = _index_workspace(tmp_path, "Alice, 999")
    (store.preprocessing_dir / "page_numbers.csv").write_text(
        "unit,policy,reason,evidence\nch01,original,保留原书印刷页码,版权页 ISBN 版次\n",
        encoding="utf-8",
    )
    result = audit_index(store)
    assert result["ok"] is True
    assert any(f["code"] == "W_INDEX_PAGE_ORIGINAL_UNMAPPED" for f in result["findings"])


def test_index_none_policy_with_page_refs_is_hard_failure(tmp_path: Path) -> None:
    store = _index_workspace(tmp_path, "Alice, 1")
    (store.preprocessing_dir / "page_numbers.csv").write_text(
        "unit,policy,reason,evidence\nch01,none,合成索引不保留页码,\n",
        encoding="utf-8",
    )
    result = audit_index(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_INDEX_PAGE_POLICY" for f in result["findings"])
