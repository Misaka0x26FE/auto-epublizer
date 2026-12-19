# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""源书完整性候选扫描与 agent 处置清单校验（确定性、零 token）。

扫描器只回答“哪些位置需要回源核证”，不判断语义，也不改写正文。候选必须由 agent 在
``preprocessing/completeness.json`` 中逐项处置；未处置候选是 QA 硬缺陷。
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from auto_common.markdown import fence_info
from auto_common.workspace import RunStore

_SCHEMA_VERSION = 1
_DISPOSITIONS = {"fixed", "retained_source_image", "legitimate", "false_positive"}
_KINDS = {
    "table_placeholder_cell",
    "image_placeholder",
    "image_only_page",
    "source_table_unmatched",
    "caption_without_table",
}
_PLACEHOLDER_CELLS = {"", "-", "--", "—", "–", "−", "…", "..."}
_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
_IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_PLACEHOLDER_ALT = re.compile(
    r"^(?:原书(?:插图|图片|扫描)|扫描(?:页|图)|待(?:补|译|录)|TODO|"
    r"(?:source|scan(?:ned)?)\s+(?:image|page)|image|figure|illustration|placeholder)\b",
    re.IGNORECASE,
)
_CAPTION = re.compile(
    r"^\s*(?:table|tab\.?|表)\s*([A-Z]?\d+[A-Z]?)\s*[.:：]?\s*(.*)$",
    re.IGNORECASE,
)
_TABLE_LIST_HEADING = re.compile(
    r"(?:list\s+of\s+tables|table\s+of\s+tables|表格目录|图表目录|目录\s*$)",
    re.IGNORECASE,
)


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _text_lines(markdown: str) -> list[tuple[int, str]]:
    """返回带原始行号的非围栏文本行；代码中的占位符不参与扫描。"""
    rows: list[tuple[int, str]] = []
    fence: str | None = None
    for lineno, line in enumerate(markdown.splitlines(), start=1):
        if fence is not None:
            stripped = line.lstrip(" ")
            if (
                len(line) - len(stripped) <= 3
                and stripped.startswith(fence)
                and set(stripped) <= {fence[0]}
            ):
                fence = None
            continue
        opening = fence_info(line)
        if opening is not None:
            fence = opening[0]
            continue
        rows.append((lineno, line))
    return rows


def _cells(line: str) -> list[str]:
    body = line.strip().strip("|")
    return [cell.strip() for cell in _UNESCAPED_PIPE.split(body)] if body else []


def _is_separator(cells: list[str]) -> bool:
    return bool(cells) and all(cell and re.fullmatch(r":?-{3,}:?", cell) for cell in cells)


def _table_starts(lines: list[tuple[int, str]]) -> list[int]:
    starts: list[int] = []
    for index in range(len(lines) - 1):
        if "|" not in lines[index][1] or "|" not in lines[index + 1][1]:
            continue
        if _is_separator(_cells(lines[index + 1][1])):
            starts.append(lines[index][0])
    return starts


def _markdown_files(store: RunStore, layer: str) -> list[tuple[str, Path]]:
    base = store.structured_dir if layer == "structured" else store.translation_dir
    if not base.is_dir():
        return []
    out: list[tuple[str, Path]] = []
    for path in sorted(base.rglob("*.md")):
        rel = path.relative_to(base)
        if "raw" in rel.parts:
            continue
        out.append((path.relative_to(store.dir).as_posix(), path))
    return out


def _candidate(kind: str, locator: str, **data: Any) -> dict[str, Any]:
    return {"id": f"{kind}:{locator}", "kind": kind, **data}


def _scan_markdown(
    store: RunStore,
) -> tuple[list[dict[str, Any]], dict[str, set[str]], dict[str, set[str]]]:
    candidates: list[dict[str, Any]] = []
    matched: dict[str, set[str]] = {"structured": set(), "translation": set()}
    seen_captions: dict[str, set[str]] = {"structured": set(), "translation": set()}
    for layer in ("structured", "translation"):
        for rel, path in _markdown_files(store, layer):
            markdown = path.read_text(encoding="utf-8", errors="replace")
            lines = _text_lines(markdown)
            starts = _table_starts(lines)
            table_blocks = _table_blocks(lines)
            # 表格占位/空单元格：只检查真正的管道表格，围栏与分隔行不计。
            index = 0
            while index < len(lines):
                if "|" not in lines[index][1]:
                    index += 1
                    continue
                block_start = index
                block: list[tuple[int, str]] = []
                while index < len(lines) and "|" in lines[index][1] and lines[index][1].strip():
                    block.append(lines[index])
                    index += 1
                if len(block) < 2 or not _is_separator(_cells(block[1][1])):
                    continue
                expected = len(_cells(block[0][1]))
                for lineno, line in block[2:]:
                    cells = _cells(line)
                    for column, cell in enumerate(cells, start=1):
                        if cell.strip().casefold() in _PLACEHOLDER_CELLS:
                            candidates.append(
                                _candidate(
                                    "table_placeholder_cell",
                                    f"{layer}:{rel}:{lineno}:{column}",
                                    layer=layer,
                                    path=rel,
                                    line=lineno,
                                    column=column,
                                    expected_columns=expected,
                                    text=line[:180],
                                )
                            )
                if block_start == index:
                    index += 1
            # 图片占位：泛化图注或整页扫描路径都需要 agent 明确处置。
            for lineno, line in lines:
                for match in _IMAGE.finditer(line):
                    alt, target = match.group(1), match.group(2)
                    if _PLACEHOLDER_ALT.search(alt.strip()) or re.search(
                        r"p\d+-page\.png$", target
                    ):
                        candidates.append(
                            _candidate(
                                "image_placeholder",
                                f"{layer}:{rel}:{lineno}:{_norm(target)}",
                                layer=layer,
                                path=rel,
                                line=lineno,
                                alt=alt,
                                target=target,
                            )
                        )
            # 编号表题：只有邻近 Markdown 表格才算自动匹配；孤立表题是硬候选。
            for lineno, line in lines:
                match = _CAPTION.match(line)
                if not match:
                    continue
                number = match.group(1).upper()
                if number in seen_captions[layer]:
                    continue
                seen_captions[layer].add(number)
                nearby = any(lineno - 3 <= start <= lineno + 10 for start in starts)
                in_table = any(block[0][0] <= lineno <= block[-1][0] for block in table_blocks)
                if nearby and not in_table:
                    matched[layer].add(number)
                    continue
                candidates.append(
                    _candidate(
                        "caption_without_table",
                        f"{layer}:{rel}:{lineno}:{number}",
                        layer=layer,
                        path=rel,
                        line=lineno,
                        number=number,
                        text=line[:180],
                    )
                )
    return candidates, matched, seen_captions


def _table_blocks(lines: list[tuple[int, str]]) -> list[list[tuple[int, str]]]:
    blocks: list[list[tuple[int, str]]] = []
    index = 0
    while index < len(lines):
        if "|" not in lines[index][1]:
            index += 1
            continue
        block: list[tuple[int, str]] = []
        while index < len(lines) and "|" in lines[index][1] and lines[index][1].strip():
            block.append(lines[index])
            index += 1
        if len(block) >= 2 and _is_separator(_cells(block[1][1])):
            blocks.append(block)
    return blocks


def _referenced_page_numbers(store: RunStore) -> set[int]:
    """返回 structured/translation 中仍被引用的源页号。

    纯图片 raw 页只是证据层；若其内容已重建为文字/表格且不再被成品引用，
    就不应继续作为未处置候选阻断放行。
    """
    pages: set[int] = set()
    for layer in ("structured", "translation"):
        for _rel, path in _markdown_files(store, layer):
            markdown = path.read_text(encoding="utf-8", errors="replace")
            for match in _IMAGE.finditer(markdown):
                page = re.search(r"p(\d+)-(?:page|img\d+)\.png$", match.group(2))
                if page:
                    pages.add(int(page.group(1)))
    return pages


def _scan_raw(store: RunStore, matched: dict[str, set[str]]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    translation_present = any(
        path.is_file() for _rel, path in _markdown_files(store, "translation")
    )
    raw_dir = store.structured_dir / "raw"
    for path in sorted(raw_dir.glob("page-*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue  # 原始页契约由 source_coverage 负责，此处不重复判错。
        if not isinstance(payload, dict) or not isinstance(payload.get("blocks"), list):
            continue
        blocks = [block for block in payload["blocks"] if isinstance(block, dict)]
        text = "\n".join(
            str(block.get("text") or "") for block in blocks if block.get("type") == "text"
        )
        has_image = any(block.get("type") == "image" for block in blocks)
        if has_image and len(_norm(text)) < 20:
            candidates.append(
                _candidate(
                    "image_only_page",
                    f"raw:{path.name}",
                    layer="raw",
                    path=path.relative_to(store.dir).as_posix(),
                    page=payload.get("page_idx"),
                )
            )
        if _TABLE_LIST_HEADING.search(text):
            continue
        numbers: set[str] = set()
        for line in text.splitlines():
            match = _CAPTION.match(line)
            if match:
                numbers.add(match.group(1).upper())
        for number in sorted(numbers):
            if number in matched["structured"] and (
                not translation_present or number in matched["translation"]
            ):
                continue
            candidates.append(
                _candidate(
                    "source_table_unmatched",
                    f"raw:{path.name}:{number}",
                    layer="raw",
                    path=path.relative_to(store.dir).as_posix(),
                    page=payload.get("page_idx"),
                    number=number,
                )
            )
    return candidates


def scan_completeness(store: RunStore) -> dict[str, Any]:
    """重新扫描当前产物，返回稳定 ID 的候选；不读取或信任旧清单。"""
    markdown_candidates, matched, _seen = _scan_markdown(store)
    candidates = markdown_candidates + _scan_raw(store, matched)
    candidates.sort(key=lambda item: item["id"])
    counts = Counter(item["kind"] for item in candidates)
    return {
        "ok": not candidates,
        "candidates": candidates,
        "counts": {"total": len(candidates), "by_kind": dict(sorted(counts.items()))},
    }


def _evidence_path(store: RunStore, raw: str) -> tuple[Path | None, int | None, str | None]:
    text = raw.strip()
    if not text or Path(text).is_absolute():
        return None, None, "证据必须是工作区相对文件路径"
    line: int | None = None
    match = re.fullmatch(r"(.+):(\d+)", text)
    if match:
        text, line = match.group(1), int(match.group(2))
    path = Path(text)
    if ".." in path.parts:
        return None, line, "证据路径不得越出工作区"
    resolved = (store.dir / path).resolve()
    if not resolved.is_relative_to(store.dir.resolve()):
        return None, line, "证据路径不得越出工作区"
    if not resolved.is_file():
        return None, line, "证据文件不存在"
    if line is not None:
        try:
            line_count = len(resolved.read_text(encoding="utf-8", errors="replace").splitlines())
        except OSError as exc:
            return None, line, f"证据文件不可读：{exc}"
        if line < 1 or line > line_count:
            return None, line, "证据行号越界"
    return resolved, line, None


def _read_manifest(store: RunStore) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    path = store.preprocessing_dir / "completeness.json"
    if not path.is_file():
        return None, []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, [
            {"level": "error", "code": "E_COMPLETENESS_MANIFEST_INVALID", "message": str(exc)}
        ]
    if not isinstance(payload, dict):
        return None, [
            {
                "level": "error",
                "code": "E_COMPLETENESS_MANIFEST_INVALID",
                "message": "清单必须是 JSON 对象",
            }
        ]
    return payload, []


def audit_completeness(store: RunStore) -> dict[str, Any]:
    """校验 agent 清单；任何未处置当前候选或失效证据都阻断放行。"""
    scan = scan_completeness(store)
    candidates = scan["candidates"]
    by_id = {item["id"]: item for item in candidates}
    referenced_pages = _referenced_page_numbers(store)
    findings: list[dict[str, Any]] = []
    manifest, manifest_findings = _read_manifest(store)
    findings.extend(manifest_findings)
    if manifest is None:
        if candidates and not manifest_findings:
            findings.append(
                {
                    "level": "error",
                    "code": "E_COMPLETENESS_MANIFEST_MISSING",
                    "message": f"源书完整性有 {len(candidates)} 个候选，但缺 preprocessing/completeness.json",
                }
            )
        return {
            "ok": not findings,
            "manifest": False,
            "candidates": candidates,
            "open": [item["id"] for item in candidates],
            "counts": {**scan["counts"], "open": len(candidates)},
            "findings": findings,
        }

    pub = store.load_publication()
    expected_source = str(pub.meta.source_sha256 or "").lower()
    actual_source = str(manifest.get("source_sha256") or "").lower()
    if manifest.get("schema_version") != _SCHEMA_VERSION:
        findings.append(
            {
                "level": "error",
                "code": "E_COMPLETENESS_MANIFEST_INVALID",
                "message": f"completeness.json schema_version 必须为 {_SCHEMA_VERSION}",
            }
        )
    if not expected_source or actual_source != expected_source:
        findings.append(
            {
                "level": "error",
                "code": "E_COMPLETENESS_SOURCE_STALE",
                "message": "completeness.json 的 source_sha256 与当前源件登记不一致",
            }
        )
    items = manifest.get("items")
    if not isinstance(items, list):
        findings.append(
            {
                "level": "error",
                "code": "E_COMPLETENESS_MANIFEST_INVALID",
                "message": "items 必须是数组",
            }
        )
        items = []

    seen: set[str] = set()
    disposed: set[str] = set()
    fixed = retained = legitimate = false_positive = 0
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            findings.append(
                {
                    "level": "error",
                    "code": "E_COMPLETENESS_ITEM_INVALID",
                    "message": f"items[{index}] 必须是对象",
                }
            )
            continue
        item_id = str(item.get("id") or "")
        disposition = str(item.get("disposition") or "")
        kind = item_id.split(":", 1)[0]
        if not item_id or item_id in seen:
            findings.append(
                {
                    "level": "error",
                    "code": "E_COMPLETENESS_ITEM_INVALID",
                    "message": f"items[{index}] 的 id 为空或重复",
                }
            )
            continue
        seen.add(item_id)
        if kind not in _KINDS or disposition not in _DISPOSITIONS:
            findings.append(
                {
                    "level": "error",
                    "code": "E_COMPLETENESS_ITEM_INVALID",
                    "message": f"{item_id} 的候选类型或处置方式不合法",
                }
            )
            continue
        evidence = item.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            findings.append(
                {
                    "level": "error",
                    "code": "E_COMPLETENESS_EVIDENCE",
                    "message": f"{item_id} 缺 evidence 文件清单",
                }
            )
            continue
        evidence_ok = True
        for raw in evidence:
            if not isinstance(raw, str):
                evidence_ok = False
                findings.append(
                    {
                        "level": "error",
                        "code": "E_COMPLETENESS_EVIDENCE",
                        "message": f"{item_id} 的 evidence 必须全是路径字符串",
                    }
                )
                continue
            _path, _line, error = _evidence_path(store, raw)
            if error:
                evidence_ok = False
                findings.append(
                    {
                        "level": "error",
                        "code": "E_COMPLETENESS_EVIDENCE",
                        "message": f"{item_id}: {error}（{raw}）",
                    }
                )
        if not evidence_ok:
            continue
        if disposition != "fixed":
            reason = str(item.get("reason") or "").strip()
            if not reason:
                findings.append(
                    {
                        "level": "error",
                        "code": "E_COMPLETENESS_ITEM_INVALID",
                        "message": f"{item_id} 的非 fixed 处置必须写 reason",
                    }
                )
                continue
            if (
                disposition == "retained_source_image"
                and not str(item.get("description") or "").strip()
            ):
                findings.append(
                    {
                        "level": "error",
                        "code": "E_COMPLETENESS_ITEM_INVALID",
                        "message": f"{item_id} 保留源图必须写 description",
                    }
                )
                continue
        current = by_id.get(item_id)
        if current is None:
            if disposition == "fixed":
                fixed += 1
                continue
            findings.append(
                {
                    "level": "error",
                    "code": "E_COMPLETENESS_ITEM_UNKNOWN",
                    "message": f"{item_id} 已不在当前候选中，不能标记为 {disposition}",
                }
            )
            continue
        if disposition == "fixed":
            if current["kind"] == "image_only_page" and current.get("page") not in referenced_pages:
                disposed.add(item_id)
                fixed += 1
                continue
            findings.append(
                {
                    "level": "error",
                    "code": "E_COMPLETENESS_ITEM_INVALID",
                    "message": f"{item_id} 仍存在，不能标记 fixed；须先修复候选",
                }
            )
            continue
        disposed.add(item_id)
        if disposition == "retained_source_image":
            retained += 1
        elif disposition == "legitimate":
            legitimate += 1
        else:
            false_positive += 1

    open_items = [item for item in candidates if item["id"] not in disposed]
    if open_items:
        findings.append(
            {
                "level": "error",
                "code": "E_COMPLETENESS_OPEN",
                "message": f"{len(open_items)} 个源书完整性候选尚未有效处置",
                "data": {"ids": [item["id"] for item in open_items[:50]], "total": len(open_items)},
            }
        )
    if retained or legitimate or false_positive:
        findings.append(
            {
                "level": "warning",
                "code": "W_COMPLETENESS_RETAINED",
                "message": f"完整性清单保留 {retained} 张源图、{legitimate} 个合法空格、{false_positive} 个误报（均已登记理由与证据）",
            }
        )
    return {
        "ok": not any(item["level"] == "error" for item in findings),
        "manifest": True,
        "candidates": candidates,
        "open": [item["id"] for item in open_items],
        "counts": {
            **scan["counts"],
            "open": len(open_items),
            "fixed": fixed,
            "retained_source_image": retained,
            "legitimate": legitimate,
            "false_positive": false_positive,
        },
        "findings": findings,
    }
