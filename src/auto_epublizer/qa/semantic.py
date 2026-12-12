# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""语义对齐候选审计（P1）：重复、照抄与数字矛盾只报可定位候选。

块数、src fidelity 与字符串接缝都不能证明源译语义绑定。这里补三类低成本、可
负向测试的信号：同一目标对应不同源、源译长段逐字相同、源数字在目标中消失。
它们可能来自合法重复句、引文或数字转写，故一律 advisory，交 agent 回源裁决。
"""

from __future__ import annotations

import re
from typing import Any

from auto_common.markdown import markdown_chunks
from auto_common.workspace import RunStore
from auto_translator.translation.align import read_align

_NUMBER = re.compile(r"(?<!\w)\d+(?:[.,]\d+)*(?!\w)")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _column_count(line: str) -> int:
    body = line.strip().strip("|")
    return len(_UNESCAPED_PIPE.split(body)) if body else 0


def _ragged_tables(markdown: str) -> list[dict[str, Any]]:
    """返回行宽与表头不一致的管道表格；围栏代码与转义管道不算。"""
    text = "\n".join(chunk for kind, chunk in markdown_chunks(markdown) if kind == "text")
    lines = text.splitlines()
    found: list[dict[str, Any]] = []
    table_count = 0
    index = 0
    while index < len(lines):
        if "|" not in lines[index]:
            index += 1
            continue
        start = index
        block: list[str] = []
        while index < len(lines) and "|" in lines[index] and lines[index].strip():
            block.append(lines[index])
            index += 1
        if len(block) < 2 or not _TABLE_SEP.match(block[1]):
            continue
        table_count += 1
        expected = _column_count(block[0])
        for row, line in enumerate(block[2:], start=3):
            actual = _column_count(line)
            if actual != expected:
                found.append(
                    {
                        "table": table_count,
                        "row": row,
                        "expected_columns": expected,
                        "actual_columns": actual,
                        "text": line[:120],
                    }
                )
        if start == index:
            index += 1
    return found


def audit_semantic_alignment(store: RunStore) -> dict[str, Any]:
    pub = store.load_publication()
    findings: list[dict[str, Any]] = []
    candidate_groups: dict[tuple[str, str], dict[str, Any]] = {}

    def warn(code: str, unit_id: str, detail: dict[str, Any]) -> None:
        """按单元聚合 advisory，避免数万条行级候选淹没报告。"""
        key = (code, unit_id)
        group = candidate_groups.setdefault(
            key,
            {
                "level": "warning",
                "code": code,
                "message": f"{unit_id} 有 {code} 候选",
                "data": {"unit": unit_id, "total": 0, "samples": []},
            },
        )
        group["data"]["total"] += 1
        if len(group["data"]["samples"]) < 20:
            group["data"]["samples"].append(detail)

    for unit in pub.units:
        rel = str((unit.meta or {}).get("rel_path") or "")
        for layer, base in (
            ("structured", store.structured_dir),
            ("translation", store.translation_dir),
        ):
            md_path = base / rel if rel else None
            if md_path is None or not md_path.is_file():
                continue
            for table in _ragged_tables(md_path.read_text(encoding="utf-8", errors="replace")):
                findings.append(
                    {
                        "level": "error",
                        "code": "E_TABLE_RAGGED",
                        "message": (
                            f"{unit.id} {layer} 第 {table['table']} 张表第 {table['row']} 行 "
                            f"列数 {table['actual_columns']} 与表头 {table['expected_columns']} 不一致"
                        ),
                        "data": {"unit": unit.id, "layer": layer, **table},
                    }
                )
        path = store.unit_align_path(unit.id)
        if not path.is_file():
            continue
        try:
            rows = read_align(path)
        except (OSError, ValueError) as exc:
            findings.append(
                {
                    "level": "error",
                    "code": "E_ALIGN_INVALID",
                    "message": f"{unit.id} align 不可读：{exc}",
                    "data": {"unit": unit.id},
                }
            )
            continue
        targets: dict[str, list[dict[str, Any]]] = {}
        sources: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            src = _norm(str(row.get("src") or ""))
            tgt = _norm(str(row.get("tgt") or ""))
            if len(tgt) >= 12:
                targets.setdefault(tgt, []).append(row)
            if len(src) >= 12:
                sources.setdefault(src, []).append(row)
            if len(src) >= 40 and src == tgt:
                warn(
                    "W_ALIGN_IDENTICAL",
                    unit.id,
                    {"seq": row.get("seq"), "head": src[:80]},
                )
            source_numbers = {
                token.replace(",", ".") for token in _NUMBER.findall(str(row.get("src") or ""))
            }
            target_numbers = {
                token.replace(",", ".") for token in _NUMBER.findall(str(row.get("tgt") or ""))
            }
            missing_numbers = sorted(source_numbers - target_numbers)
            if source_numbers and missing_numbers:
                warn(
                    "W_ALIGN_NUMBER_MISMATCH",
                    unit.id,
                    {
                        "seq": row.get("seq"),
                        "missing": missing_numbers,
                        "source_numbers": sorted(source_numbers),
                        "target_numbers": sorted(target_numbers),
                    },
                )
        for text, group in targets.items():
            source_variants = {_norm(str(row.get("src") or "")) for row in group}
            if len(source_variants) > 1:
                warn(
                    "W_ALIGN_DUPLICATE_TARGET",
                    unit.id,
                    {"seqs": [row.get("seq") for row in group], "head": text[:80]},
                )
        for text, group in sources.items():
            target_variants = {_norm(str(row.get("tgt") or "")) for row in group}
            if len(target_variants) > 1:
                warn(
                    "W_ALIGN_DUPLICATE_SOURCE",
                    unit.id,
                    {"seqs": [row.get("seq") for row in group], "head": text[:80]},
                )
    findings.extend(candidate_groups[key] for key in sorted(candidate_groups))
    return {
        "ok": not any(item["level"] == "error" for item in findings),
        "findings": findings,
    }
