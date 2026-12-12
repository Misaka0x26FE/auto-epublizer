# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""源页→structured 覆盖审计（零 token）：缺页/重页硬阻断，块级差异只报候选。

页级证据回答“源 PDF 每一页是否都进入 raw”；块级归一化包含检查回答“raw 中实质
文本块是否仍能在 structured 找到”。页眉清洗、注文分离、表格转写会造成合法差异，
因此块级不自动改写、不冒充语义漏译，只给可定位候选供 agent 回源核证。
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from typing import Any

import pymupdf as fitz

from auto_common.workspace import RunStore

from ..preprocess.partition import collect_partition


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _ocr_reasons(text: str) -> list[str]:
    reasons: list[str] = []
    if "\ufffd" in text:
        reasons.append("replacement_char")
    if re.search(r"[\ue000-\uf8ff]", text):
        reasons.append("private_use")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text):
        reasons.append("control_char")
    return reasons


def _raw_pages(store: RunStore) -> tuple[list[dict[str, Any]], list[str]]:
    pages: list[dict[str, Any]] = []
    errors: list[str] = []
    for path in sorted((store.structured_dir / "raw").glob("page-*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("blocks"), list):
                raise ValueError("缺 blocks 数组")
            page_idx = data.get("page_idx")
            if type(page_idx) is not int or page_idx < 1:
                raise ValueError("page_idx 必须为正整数")
            pages.append({"file": path.name, "page": page_idx, "blocks": data["blocks"]})
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{path.name}: {exc}")
    return pages, errors


def audit_source_coverage(store: RunStore) -> dict[str, Any]:
    """返回页级硬缺陷与块级候选；不修改任何工作区文件。"""
    pub = store.load_publication()
    source = store.dir / pub.meta.source
    findings: list[dict[str, Any]] = []
    expected_source_sha = str(pub.meta.source_sha256 or "")
    if not source.is_file():
        findings.append(
            {
                "level": "error",
                "code": "E_SOURCE_MISSING",
                "message": f"源文件缺失：{pub.meta.source}",
            }
        )
    elif not source.resolve().is_relative_to(store.dir.resolve()):
        findings.append(
            {
                "level": "error",
                "code": "E_SOURCE_PATH",
                "message": f"源文件路径越出工作区：{pub.meta.source}",
            }
        )
    elif not re.fullmatch(r"[0-9a-fA-F]{64}", expected_source_sha):
        findings.append(
            {
                "level": "error",
                "code": "E_SOURCE_IDENTITY_MISSING",
                "message": "publication.json 缺合法 source_sha256，不能核证源件身份",
            }
        )
    else:
        try:
            with source.open("rb") as stream:
                actual_source_sha = hashlib.file_digest(stream, "sha256").hexdigest()
        except OSError as exc:
            findings.append(
                {
                    "level": "error",
                    "code": "E_SOURCE_UNREADABLE",
                    "message": f"源文件不可读：{pub.meta.source}：{exc}",
                }
            )
        else:
            if actual_source_sha != expected_source_sha.lower():
                findings.append(
                    {
                        "level": "error",
                        "code": "E_SOURCE_SHA_MISMATCH",
                        "message": (
                            f"源文件 SHA256 与 publication.json 不一致：{pub.meta.source}；"
                            "须恢复登记字节或重新预处理"
                        ),
                        "data": {"expected": expected_source_sha, "actual": actual_source_sha},
                    }
                )
    pages, parse_errors = _raw_pages(store)
    for error in parse_errors:
        findings.append({"level": "error", "code": "E_SOURCE_RAW_INVALID", "message": error})

    source_pages: int | None = None
    if source.is_file() and source.suffix.lower() == ".pdf":
        try:
            with fitz.open(source) as doc:
                source_pages = doc.page_count
        except Exception as exc:  # noqa: BLE001
            findings.append(
                {"level": "error", "code": "E_SOURCE_PDF_UNREADABLE", "message": str(exc)}
            )
        if not pages:
            findings.append(
                {
                    "level": "error",
                    "code": "E_SOURCE_PAGE_EVIDENCE_MISSING",
                    "message": "PDF 源缺少 structured/raw/page-*.json，无法证明每页已进入结构层",
                }
            )

    indices = [page.get("page") for page in pages if isinstance(page.get("page"), int)]
    index_counts = Counter(indices)
    duplicates = sorted(index for index, count in index_counts.items() if count > 1)
    if duplicates:
        findings.append(
            {
                "level": "error",
                "code": "E_SOURCE_PAGE_DUPLICATE",
                "message": f"raw 页号重复：{duplicates}",
                "data": {"pages": duplicates},
            }
        )
    if source_pages is not None and indices:
        expected = set(range(1, source_pages + 1))
        actual = set(indices)
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        if missing or extra:
            findings.append(
                {
                    "level": "error",
                    "code": "E_SOURCE_PAGE_GAP",
                    "message": f"源 PDF {source_pages} 页与 raw 页清单不一致：缺 {missing}，越界 {extra}",
                    "data": {"missing": missing, "unexpected": extra},
                }
            )

    structured_parts: list[str] = []
    for unit in pub.units:
        rel = str((unit.meta or {}).get("rel_path") or "")
        path = store.structured_dir / rel if rel else None
        if path is not None and path.is_file():
            structured_parts.append(path.read_text(encoding="utf-8", errors="replace"))
    structured_norm = _norm("\n".join(structured_parts))

    # 逐行分区账本按出现次序对位，能把“源行有、structured 无”与“已批准的页眉/
    # 页码噪声”分开。只有 catalog 明确 excluded/absent 且写理由的文本算 noise；
    # 其余 unresolved 是未解释缺口，必须阻断，不能只发 advisory。
    partition: dict[str, Any] | None = None
    reflowed_count = 0
    hard_unresolved = 0
    if pages:
        try:
            partition = collect_partition(store)
        except (OSError, ValueError) as exc:
            findings.append(
                {
                    "level": "error",
                    "code": "E_SOURCE_PARTITION_INVALID",
                    "message": f"源行分区账本不可用：{exc}",
                }
            )
        else:
            reflowed_count = sum(
                1 for row in (partition.get("entries") or []) if row.get("reflowed")
            )
            if partition.get("status") == "unknown":
                findings.append(
                    {
                        "level": "error",
                        "code": "E_SOURCE_PARTITION_UNKNOWN",
                        "message": f"源行分区证据缺失：{partition.get('reason')}",
                    }
                )
            elif not partition.get("complete"):
                entries = list(partition.get("entries") or [])
                claimed = Counter(
                    str(row.get("norm") or _norm(str(row.get("text") or "")))
                    for row in entries
                    if row.get("destination") in {"body", "note"}
                )
                source_norms = {
                    str(row.get("norm") or _norm(str(row.get("text") or "")))
                    for row in entries
                    if row.get("destination") == "unresolved"
                }
                available = {
                    norm: structured_norm.count(norm) - claimed.get(norm, 0)
                    for norm in source_norms
                }
                unresolved: list[dict[str, Any]] = []
                for row in entries:
                    if row.get("destination") != "unresolved":
                        continue
                    norm = str(row.get("norm") or _norm(str(row.get("text") or "")))
                    # structured 允许跨源行重排（两行并一行/拆行）。按剩余出现次数
                    # 消费，既认可合法 reflow，也不让“源文重复两次、目标只有一次”
                    # 被集合包含检查放行。
                    if norm and available.get(norm, 0) > 0:
                        available[norm] -= 1
                        reflowed_count += 1
                        continue
                    unresolved.append(
                        {key: row.get(key) for key in ("raw_file", "page", "block", "span", "text")}
                    )
                hard_unresolved = len(unresolved)
                if unresolved:
                    findings.append(
                        {
                            "level": "error",
                            "code": "E_SOURCE_PARTITION_UNRESOLVED",
                            "message": (
                                f"{len(unresolved)} 行源文本未进入 structured，且未在 catalog.csv "
                                "登记为有理由的 excluded/absent；须回源补齐或明确裁决"
                            ),
                            "data": {"rows": unresolved[:50], "total": len(unresolved)},
                        }
                    )

    unmatched: list[dict[str, Any]] = []
    ocr_suspects: list[dict[str, Any]] = []
    duplicate_pages: list[dict[str, Any]] = []
    seen_text: dict[str, int] = {}
    for page in pages:
        page_no = page.get("page")
        page_text = _norm(
            "\n".join(
                str(block.get("text") or "")
                for block in page["blocks"]
                if isinstance(block, dict) and block.get("type") not in {"image", "formula"}
            )
        )
        if len(page_text) >= 80:
            if page_text in seen_text:
                duplicate_pages.append(
                    {"page": page_no, "first_page": seen_text[page_text], "file": page["file"]}
                )
            else:
                seen_text[page_text] = page_no
        for index, block in enumerate(page["blocks"], start=1):
            if not isinstance(block, dict) or block.get("type") in {"image", "formula"}:
                continue
            raw_text = str(block.get("text") or "")
            reasons = _ocr_reasons(raw_text)
            if reasons:
                ocr_suspects.append(
                    {
                        "page": page_no,
                        "block": index,
                        "file": page["file"],
                        "reasons": reasons,
                        "head": raw_text[:80],
                    }
                )
            text = _norm(raw_text)
            if len(text) < 40 or text in structured_norm:
                continue
            unmatched.append(
                {
                    "page": page_no,
                    "block": index,
                    "file": page["file"],
                    "head": text[:80],
                    "chars": len(text),
                }
            )
    if ocr_suspects:
        findings.append(
            {
                "level": "warning",
                "code": "W_OCR_SUSPECT",
                "message": f"{len(ocr_suspects)} 个 raw 文本块含替换字/私用区/控制字符（候选，须回源核证）",
                "data": {"blocks": ocr_suspects[:50], "total": len(ocr_suspects)},
            }
        )
    if duplicate_pages:
        findings.append(
            {
                "level": "warning",
                "code": "W_SOURCE_DUPLICATE_PAGE",
                "message": f"raw 发现 {len(duplicate_pages)} 组重复页文本（候选，须回源核证）",
                "data": {"pages": duplicate_pages[:20]},
            }
        )
    if unmatched:
        findings.append(
            {
                "level": "warning",
                "code": "W_SOURCE_BLOCK_UNMATCHED",
                "message": f"{len(unmatched)} 个 raw 实质文本块未在 structured 归一化文本中找到（候选）",
                "data": {"blocks": unmatched[:50], "total": len(unmatched)},
            }
        )
    return {
        "ok": not any(item["level"] == "error" for item in findings),
        "source_pages": source_pages,
        "raw_pages": len(pages),
        "partition": (
            {
                "status": partition.get("status"),
                "complete": partition.get("complete"),
                "source_lines": partition.get("source_lines"),
                "counts": partition.get("counts"),
                "reflowed_lines": reflowed_count,
                "hard_unresolved": hard_unresolved,
            }
            if partition is not None
            else None
        ),
        "findings": findings,
    }
