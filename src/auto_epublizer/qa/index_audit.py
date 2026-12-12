# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""索引↔正文/页码对账（P1）：硬错误与可定位候选分离，不自动改索引。"""

from __future__ import annotations

import re
from typing import Any

from auto_common.workspace import RunStore

from ..preprocess.artifacts import read_page_number_policies
from ..preprocess.index_evidence import collect_index_evidence


def _norm(text: str) -> str:
    return re.sub(r"[\W_]+", "", (text or "").casefold())


def audit_index(store: RunStore) -> dict[str, Any]:
    pub = store.load_publication()
    index_units = [unit for unit in pub.units if unit.kind == "index"]
    if not index_units:
        return {"ok": True, "applicable": False, "units": 0, "findings": []}
    findings: list[dict[str, Any]] = []
    try:
        evidence = collect_index_evidence(store)
    except (OSError, ValueError) as exc:
        return {
            "ok": False,
            "applicable": True,
            "units": len(index_units),
            "findings": [
                {"level": "error", "code": "E_INDEX_EVIDENCE", "message": f"索引证据不可用：{exc}"}
            ],
        }

    body_parts: list[str] = []
    for unit in pub.units:
        if unit.kind == "index":
            continue
        rel = str((unit.meta or {}).get("rel_path") or "")
        if not rel:
            continue
        translated = store.translation_dir / rel
        structured = store.structured_dir / rel
        path = translated if translated.is_file() else structured
        if path.is_file():
            body_parts.append(path.read_text(encoding="utf-8", errors="replace"))
    body_norm = _norm("\n".join(body_parts))
    try:
        policies = read_page_number_policies(store)
    except (OSError, ValueError) as exc:
        return {
            "ok": False,
            "applicable": True,
            "units": len(index_units),
            "findings": [{"level": "error", "code": "E_INDEX_PAGE_POLICY", "message": str(exc)}],
        }

    for unit in index_units:
        unit_rows = [row for row in evidence["units"] if row["unit"] == unit.id]
        has_page_refs = any(
            entry.get("page_refs") for row in unit_rows for entry in row.get("entries") or []
        )
        if unit.id not in policies:
            findings.append(
                {
                    "level": "error" if has_page_refs else "warning",
                    "code": "E_INDEX_PAGE_POLICY_MISSING"
                    if has_page_refs
                    else "W_INDEX_PAGE_POLICY_MISSING",
                    "message": f"索引单元 {unit.id} 未声明页码口径（preprocessing/page_numbers.csv）",
                }
            )
        elif policies[unit.id]["policy"] == "none" and has_page_refs:
            findings.append(
                {
                    "level": "error",
                    "code": "E_INDEX_PAGE_POLICY",
                    "message": f"索引单元 {unit.id} 声明 policy=none，但条目含页码引用",
                }
            )

    for row in evidence["units"]:
        unit_id = str(row.get("unit") or "")
        if row.get("status") == "missing_markdown":
            findings.append(
                {
                    "level": "error",
                    "code": "E_INDEX_MISSING",
                    "message": f"索引单元缺 Markdown：{unit_id}",
                }
            )
            continue
        if row.get("orphan_page_refs"):
            original_policy = policies.get(unit_id, {}).get("policy") == "original"
            findings.append(
                {
                    "level": "warning" if original_policy else "error",
                    "code": "W_INDEX_PAGE_ORIGINAL_UNMAPPED"
                    if original_policy
                    else "E_INDEX_PAGE_RANGE",
                    "message": (
                        f"索引 {unit_id} 的原书印刷页码超出源 PDF 页数（不按固定偏移换算，须回版权页/版次核证）"
                        if original_policy
                        else f"索引 {unit_id} 有 {len(row['orphan_page_refs'])} 个越界页码引用"
                    ),
                    "data": {"refs": row["orphan_page_refs"][:20]},
                }
            )
        if row.get("unresolved_lines"):
            findings.append(
                {
                    "level": "warning",
                    "code": "W_INDEX_UNRESOLVED",
                    "message": f"索引 {unit_id} 有 {len(row['unresolved_lines'])} 行无法解析页码",
                    "data": {"lines": row["unresolved_lines"][:20]},
                }
            )
        if row.get("duplicate_labels"):
            findings.append(
                {
                    "level": "warning",
                    "code": "W_INDEX_DUPLICATE_LABEL",
                    "message": f"索引 {unit_id} 有 {len(row['duplicate_labels'])} 个重复条目标签",
                    "data": {"labels": row["duplicate_labels"][:20]},
                }
            )
        unmatched = []
        for entry in row.get("entries") or []:
            label = _norm(str(entry.get("label") or ""))
            if len(label) >= 2 and label not in body_norm:
                unmatched.append({"line": entry.get("line"), "label": entry.get("label")})
        if unmatched:
            findings.append(
                {
                    "level": "warning",
                    "code": "W_INDEX_LABEL_UNMATCHED",
                    "message": f"索引 {unit_id} 有 {len(unmatched)} 个条目标签未在正文归一化文本中找到（候选）",
                    "data": {"entries": unmatched[:50], "total": len(unmatched)},
                }
            )
    return {
        "ok": not any(item["level"] == "error" for item in findings),
        "applicable": True,
        "units": len(index_units),
        "findings": findings,
    }
