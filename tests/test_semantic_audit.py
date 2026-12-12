# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""P1 语义对齐候选：重复目标、源译照抄、数字矛盾必须可定位。"""

from __future__ import annotations

import json
from pathlib import Path

from auto_epublizer import orchestrator as orch
from auto_epublizer.qa.semantic import audit_semantic_alignment


def _workspace(tmp_path: Path, rows: list[dict]):
    source = tmp_path / "book.md"
    source.write_text("# Chapter\n\nSource body.\n", encoding="utf-8")
    store = orch.init(str(source), workspace_dir=str(tmp_path / "ws"))
    path = store.unit_align_path("ch01")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8"
    )
    return store


def test_duplicate_target_for_different_sources_is_reported(tmp_path: Path) -> None:
    store = _workspace(
        tmp_path,
        [
            {
                "seq": 1,
                "src": "First source sentence is long enough.",
                "tgt": "同一个足够长的目标句子用于测试。",
            },
            {
                "seq": 2,
                "src": "Second source sentence differs.",
                "tgt": "同一个足够长的目标句子用于测试。",
            },
        ],
    )
    result = audit_semantic_alignment(store)
    assert any(f["code"] == "W_ALIGN_DUPLICATE_TARGET" for f in result["findings"])


def test_identical_long_source_target_is_reported(tmp_path: Path) -> None:
    text = "This long paragraph is copied without translation and should be visible."
    store = _workspace(tmp_path, [{"seq": 1, "src": text, "tgt": text}])
    result = audit_semantic_alignment(store)
    assert any(f["code"] == "W_ALIGN_IDENTICAL" for f in result["findings"])


def test_missing_source_number_is_reported(tmp_path: Path) -> None:
    store = _workspace(
        tmp_path,
        [{"seq": 1, "src": "There were 125 soldiers in 1945.", "tgt": "有许多士兵。"}],
    )
    result = audit_semantic_alignment(store)
    assert any(f["code"] == "W_ALIGN_NUMBER_MISMATCH" for f in result["findings"])


def test_malformed_align_is_reported_as_hard_failure(tmp_path: Path) -> None:
    store = _workspace(tmp_path, [])
    store.unit_align_path("ch01").write_text("not-json\n", encoding="utf-8")
    result = audit_semantic_alignment(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_ALIGN_INVALID" for f in result["findings"])


def test_number_candidates_are_aggregated_per_unit(tmp_path: Path) -> None:
    rows = [
        {"seq": index, "src": f"There were {index} soldiers in 1945.", "tgt": "有许多士兵。"}
        for index in range(1, 26)
    ]
    result = audit_semantic_alignment(_workspace(tmp_path, rows))
    matches = [f for f in result["findings"] if f["code"] == "W_ALIGN_NUMBER_MISMATCH"]
    assert len(matches) == 1
    assert matches[0]["data"]["total"] == 25
    assert len(matches[0]["data"]["samples"]) == 20


def test_ragged_markdown_table_is_hard_failure(tmp_path: Path) -> None:
    store = _workspace(tmp_path, [])
    unit = store.load_publication().units[0]
    (store.structured_dir / unit.meta["rel_path"]).write_text(
        "# Chapter\n\n| A | B |\n| --- | --- |\n| 1 | 2 | 3 |\n",
        encoding="utf-8",
    )
    result = audit_semantic_alignment(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_TABLE_RAGGED" for f in result["findings"])
