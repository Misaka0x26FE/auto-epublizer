# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""源注完整性门：有源注证据却未登记／候选未处置时，禁止零对零放行。"""

from __future__ import annotations

import json
from typing import Any

from auto_common.workspace import RunStore

from ..notes import (
    extract_candidates,
    read_notes_json,
    validate_candidates,
    validate_candidates_vs_graph,
)
from ..preprocess.note_inventory import collect_note_inventory


def _candidate_rows(store: RunStore) -> list[dict[str, Any]] | None:
    path = store.preprocessing_dir / "note_candidates.jsonl"
    if not path.is_file():
        return None
    rows: list[dict[str, Any]] = []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"note_candidates.jsonl 第 {lineno} 行不是合法 JSON：{exc}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"note_candidates.jsonl 第 {lineno} 行不是对象")
        rows.append(row)
    return rows


def audit_note_inventory(store: RunStore) -> dict[str, Any]:
    """返回源注清点硬缺陷；无正证据时保持 unknown，不冒充“已核证无注”。"""
    findings: list[dict[str, Any]] = []
    source_path = store.structured_dir / "notes.json"
    source: dict[str, Any] | None = None
    if source_path.is_file():
        try:
            source = read_notes_json(source_path)
        except (OSError, ValueError) as exc:
            findings.append(
                {"level": "error", "code": "E_NOTES_REGISTRY_INVALID", "message": str(exc)}
            )
        else:
            inventory = str(source.get("inventory") or "")
            if inventory == "unverified":
                findings.append(
                    {
                        "level": "error",
                        "code": "E_NOTES_INVENTORY_UNVERIFIED",
                        "message": "structured/notes.json 的 inventory=unverified，源注集合尚未核证",
                    }
                )

    rows: list[dict[str, Any]] | None = None
    try:
        rows = _candidate_rows(store)
    except (OSError, ValueError) as exc:
        findings.append(
            {"level": "error", "code": "E_NOTE_CANDIDATES_INVALID", "message": str(exc)}
        )
    if rows is not None:
        candidate_ids = [str(row.get("candidate_id") or "") for row in rows]
        if any(not candidate_id for candidate_id in candidate_ids) or len(
            set(candidate_ids)
        ) != len(candidate_ids):
            findings.append(
                {
                    "level": "error",
                    "code": "E_NOTE_CANDIDATES_INVALID",
                    "message": "note_candidates.jsonl 含空 candidate_id 或重复 candidate_id",
                }
            )
        for error in validate_candidates(rows):
            findings.append(
                {"level": "error", "code": "E_NOTE_CANDIDATES_UNDISPOSED", "message": error}
            )
        if source is not None:
            for error in validate_candidates_vs_graph(rows, source):
                findings.append(
                    {"level": "error", "code": "E_NOTE_CANDIDATE_GRAPH", "message": error}
                )

    pub = store.load_publication()
    md_by_unit: dict[str, str] = {}
    for unit in pub.units:
        rel = str((unit.meta or {}).get("rel_path") or "")
        path = store.structured_dir / rel if rel else None
        if path is not None and path.is_file():
            md_by_unit[unit.id] = path.read_text(encoding="utf-8", errors="replace")
    expected_candidates = extract_candidates(md_by_unit)
    strong = [
        candidate
        for candidate in expected_candidates
        if candidate.get("kind") in {"pandoc_ref", "definition"}
    ]
    candidate_notes = [row for row in (rows or []) if row.get("disposition") == "note"]
    try:
        inventory = collect_note_inventory(store)
    except (OSError, ValueError) as exc:
        inventory = {}
        findings.append(
            {
                "level": "error",
                "code": "E_NOTE_INVENTORY_INVALID",
                "message": f"源注清点证据不可用：{exc}",
            }
        )
    raw_labels = int(inventory.get("counts", {}).get("labeled_notes") or 0)

    # 候选文件不是“有就信”：当前 structured 重新提取的每个候选都必须在文件中有
    # 对应身份，否则删掉几行就能让未处置检查空绿。raw 注号证据同样要求清点文件。
    if rows is None and (expected_candidates or raw_labels):
        findings.append(
            {
                "level": "error",
                "code": "E_NOTE_CANDIDATES_MISSING",
                "message": (
                    f"源件有注文证据但缺 preprocessing/note_candidates.jsonl："
                    f"当前候选 {len(expected_candidates)}、raw 注号 {raw_labels}"
                ),
            }
        )
    elif rows is not None:
        present = {str(row.get("candidate_id") or "") for row in rows}
        missing = [
            str(candidate.get("candidate_id") or "")
            for candidate in expected_candidates
            if str(candidate.get("candidate_id") or "") not in present
        ]
        if missing:
            findings.append(
                {
                    "level": "error",
                    "code": "E_NOTE_CANDIDATES_INCOMPLETE",
                    "message": f"注文候选清点缺 {len(missing)} 个当前候选，须重跑 notes candidates",
                    "data": {"candidate_ids": missing[:50], "total": len(missing)},
                }
            )

    if source is None and (strong or candidate_notes or raw_labels):
        findings.append(
            {
                "level": "error",
                "code": "E_SOURCE_NOTES_UNREGISTERED",
                "message": (
                    f"源件存在注文证据但缺 structured/notes.json："
                    f"高置信候选 {len(strong)}、已裁决 note 候选 {len(candidate_notes)}、"
                    f"raw 注号 {raw_labels}；必须先清点并登记，不能零对零通过"
                ),
                "data": {
                    "strong_candidates": len(strong),
                    "note_candidates": len(candidate_notes),
                    "raw_labels": raw_labels,
                },
            }
        )
    return {
        "ok": not any(item["level"] == "error" for item in findings),
        "registered": source is not None,
        "candidate_rows": len(rows) if rows is not None else None,
        "findings": findings,
    }
