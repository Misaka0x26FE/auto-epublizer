# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""P0 源注清点门：未登记注文与未处置候选不得零对零放行。"""

from __future__ import annotations

import json
from pathlib import Path

from auto_epublizer import orchestrator as orch
from auto_epublizer.notes import extract_candidates
from auto_epublizer.qa.note_inventory_gate import audit_note_inventory


def _workspace(tmp_path: Path, markdown: str = "# Chapter\n\nBody text.\n"):
    source = tmp_path / "book.md"
    source.write_text(markdown, encoding="utf-8")
    return orch.init(str(source), workspace_dir=str(tmp_path / "ws"))


def test_source_footnote_without_registry_is_hard_failure(tmp_path: Path) -> None:
    store = _workspace(tmp_path, "# Chapter\n\nBody text.[^1]\n\n[^1]: Source note.\n")
    result = audit_note_inventory(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_SOURCE_NOTES_UNREGISTERED" for f in result["findings"])


def test_undisposed_candidate_file_is_hard_failure(tmp_path: Path) -> None:
    store = _workspace(tmp_path)
    path = store.preprocessing_dir / "note_candidates.jsonl"
    path.write_text(
        json.dumps({"candidate_id": "c-1", "kind": "marker", "disposition": None}) + "\n"
    )
    result = audit_note_inventory(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_NOTE_CANDIDATES_UNDISPOSED" for f in result["findings"])


def test_explicit_none_inventory_without_positive_evidence_passes(tmp_path: Path) -> None:
    store = _workspace(tmp_path)
    pub = store.load_publication()
    (store.structured_dir / "notes.json").write_text(
        json.dumps(
            {
                "schema_version": "1",
                "source_sha256": pub.meta.source_sha256,
                "inventory": "none",
                "notes": [],
                "references": [],
            }
        ),
        encoding="utf-8",
    )
    result = audit_note_inventory(store)
    assert result["ok"] is True
    assert result["registered"] is True


def _present_registry(store) -> None:
    pub = store.load_publication()
    (store.structured_dir / "notes.json").write_text(
        json.dumps(
            {
                "schema_version": "1",
                "source_sha256": pub.meta.source_sha256,
                "inventory": "present",
                "notes": [
                    {
                        "note_id": "n-000001",
                        "scope_id": "ch01",
                        "source_label": "1",
                        "note_type": "footnote",
                        "source_markdown": "Source note.",
                        "source_locations": [{"kind": "page", "page": 1}],
                        "status": "verified",
                    }
                ],
                "references": [
                    {
                        "ref_id": "ref-000001",
                        "note_id": "n-000001",
                        "unit": "ch01",
                        "scope_id": "ch01",
                        "label_text": "1",
                        "status": "verified",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )


def test_registered_notes_still_require_candidate_inventory(tmp_path: Path) -> None:
    store = _workspace(tmp_path, "# Chapter\n\nBody text.[^1]\n\n[^1]: Source note.\n")
    _present_registry(store)
    result = audit_note_inventory(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_NOTE_CANDIDATES_MISSING" for f in result["findings"])


def test_duplicate_candidate_ids_are_rejected(tmp_path: Path) -> None:
    store = _workspace(tmp_path)
    path = store.preprocessing_dir / "note_candidates.jsonl"
    row = {"candidate_id": "c-dup", "kind": "marker", "disposition": "not_note"}
    path.write_text(json.dumps(row) + "\n" + json.dumps(row) + "\n", encoding="utf-8")
    result = audit_note_inventory(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_NOTE_CANDIDATES_INVALID" for f in result["findings"])


def test_candidate_file_cannot_omit_current_candidates(tmp_path: Path) -> None:
    markdown = "# Chapter\n\nBody text.[^1]\n\n[^1]: Source note.\n"
    store = _workspace(tmp_path, markdown)
    _present_registry(store)
    unit = store.load_publication().units[0]
    candidates = extract_candidates({unit.id: markdown})
    assert len(candidates) >= 2
    (store.preprocessing_dir / "note_candidates.jsonl").write_text(
        json.dumps({**candidates[0], "disposition": "not_note"}) + "\n",
        encoding="utf-8",
    )
    result = audit_note_inventory(store)
    assert result["ok"] is False
    assert any(f["code"] == "E_NOTE_CANDIDATES_INCOMPLETE" for f in result["findings"])
