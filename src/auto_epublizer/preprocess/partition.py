# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""源分区账本（issue #62 / #58）：每一行原始文本去了哪里，逐次可追踪。

问题：``restructure`` / 抽样复核只能看「structured 里有没有这条文本」的集合判断，
同一文本出现两次、等量替换、拆分合并都无法区分；丢行与「合法剔除」也长得一样。
本模块给**只读**的分区账本：源侧每一行按 ``raw 文件摘要 + page + block + 行内 span``
取身份（不用文本集合，重复行逐次对位），逐行标注去向：

- ``body``：进入正文单元；
- ``note``：进入独立 notes 单元（``kind == "notes"``）；
- ``noise``：只有 ``catalog.csv`` 明确 ``excluded``/``absent`` 且写明理由的文本；
- ``unresolved``：没有去向的源行（真实丢行的最小判据）。

目标端多出的行（结构重建生成的标题、改写文本）单独列 ``destination_extra``，
不反过来把源行判成丢行。缺 ``structured/raw/`` 时 ``status=unknown``——没有原始
证据就不声称完整，也不按数量相等判通过。本模块不写任何文件、不改状态。
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any

from auto_common.workspace import RunStore
from auto_common.workspace.store import atomic_write_json, read_json, source_sha256

from .artifacts import read_catalog, read_repairs

_HEADING_RE = re.compile(r"^#{1,6}\s+")
_ANCHOR_RE = re.compile(r"\[\]\{#[^}]*\}")
_SPAN_ONLY_RE = re.compile(r"^:::\s*(\{[^}]*\})?\s*$")
_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_LIST_RE = re.compile(r"^[-+*]\s+")
_INLINE_CODE_RE = re.compile(r"(`+)(.*?)\1")
_ASTERISK_EMPHASIS_RE = re.compile(r"\*{1,3}(?=\S)(.+?)(?<=\S)\*{1,3}")
_UNDERSCORE_EMPHASIS_RE = re.compile(r"(?<!\w)_{1,3}(?=\S)(.+?)(?<=\S)_{1,3}(?!\w)")
_QUOTE_RE = re.compile(r"^>\s+")
_FOLIO_RE = re.compile(r"(?:[0-9]{1,5}|[ivxlcdm]{1,8})", re.I)
_TASK_FILE = "source-tasks.json"


def _optional_digest(path: Path) -> str | None:
    return source_sha256(path) if path.is_file() else None


def save_cleanup_tasks(store: RunStore, partition: dict[str, Any]) -> None:
    """保存供 status 读取的精简取证快照。"""
    units = store.load_publication().units
    structured = {}
    for unit in units:
        rel = (unit.meta or {}).get("rel_path")
        structured[unit.id] = _optional_digest(store.structured_dir / rel) if rel else None
    catalog = _optional_digest(store.preprocessing_dir / "catalog.csv")
    input_digest = hashlib.sha256(json.dumps([structured, catalog], sort_keys=True).encode())
    by_page: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in partition["entries"]:
        by_page[entry["raw_file"]].append(entry)
    rows = []
    for candidate in partition["cleanup_candidates"]:
        row = dict(candidate["missing"])
        row["reason"] = candidate["reason"]
        identity = input_digest.copy()
        identity.update(json.dumps(row, sort_keys=True, ensure_ascii=False).encode())
        row["id"] = identity.hexdigest()
        page = by_page[row["raw_file"]]
        index = next(
            i
            for i, entry in enumerate(page)
            if (entry["block"], entry["span"]) == (row["block"], row["span"])
        )
        row["context"] = [
            {key: entry[key] for key in ("block", "text", "destination")}
            for entry in page[max(0, index - 2) : index + 3]
        ]
        rows.append(row)
    atomic_write_json(
        store.preprocessing_dir / _TASK_FILE,
        {
            "schema": 1,
            "status": partition["status"],
            "reason": partition["reason"],
            "structured": structured,
            "catalog": catalog,
            "rows": rows,
        },
    )


def next_cleanup_task(store: RunStore, structured: dict[str, str | None]) -> dict[str, Any] | None:
    """只读快照，按原页摘要核对候选及其处置。"""
    path = store.preprocessing_dir / _TASK_FILE
    if not path.is_file():
        return None
    try:
        data = read_json(path)
        if not isinstance(data, dict) or data.get("schema") != 1:
            raise ValueError
        rows = data["rows"]
        if not isinstance(rows, list):
            raise ValueError
    except (OSError, ValueError, KeyError):
        return {"status": "stale", "reason": "source_tasks_unreadable"}
    if data.get("status") != "ok":
        return {"status": "unknown", "reason": data.get("reason")}
    if data.get("structured") != structured or data.get("catalog") != _optional_digest(
        store.preprocessing_dir / "catalog.csv"
    ):
        return {"status": "stale", "reason": "partition_inputs_changed"}
    handled = {
        row["candidate_id"]
        for row in (read_repairs(store) or [])
        if isinstance(row.get("candidate_id"), str)
        and row.get("evidence")
        and not row.get("unit_missing")
    }
    digests: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            return {"status": "stale", "reason": "source_tasks_unreadable"}
        name = row.get("raw_file")
        if not isinstance(name, str) or not re.fullmatch(r"page-\d+\.json", name):
            return {"status": "stale", "reason": "source_tasks_unreadable"}
        page = store.structured_dir / "raw" / name
        try:
            if name not in digests:
                digests[name] = source_sha256(page)
        except OSError:
            return {"status": "stale", "reason": name}
        if digests[name] != row.get("raw_digest"):
            return {"status": "stale", "reason": name}
        if row.get("id") not in handled:
            return {"status": "manual", **row}
    return None


def _norm(text: str) -> str:
    """身份规范化：Unicode 兼容形式、软连字符与空白；不做同义/近似匹配。"""
    normalized = unicodedata.normalize("NFKC", text or "").replace("\u00ad", "")
    return re.sub(r"\s+", "", normalized)


def _dest_text(line: str) -> str:
    """目标行去掉结构产物（标题井号、页锚点、容器行、图片）后的可见文本。"""
    text = line.strip()
    text = _HEADING_RE.sub("", text)
    text = _QUOTE_RE.sub("", text)
    text = _LIST_RE.sub("", text)
    text = _ANCHOR_RE.sub("", text)
    text = _IMAGE_RE.sub("", text)
    text = _LINK_RE.sub(r"\1", text)
    text = _INLINE_CODE_RE.sub(r"\2", text)
    text = _ASTERISK_EMPHASIS_RE.sub(r"\1", text)
    text = _UNDERSCORE_EMPHASIS_RE.sub(r"\1", text)
    return text.strip()


def _source_lines(raw: Path) -> tuple[list[dict[str, Any]], dict[str, str], str | None]:
    """读 ``structured/raw/page-*.json`` → 逐行源条目 + 页摘要；缺失返回原因。"""
    pages = sorted(raw.glob("page-*.json")) if raw.is_dir() else []
    if not pages:
        return [], {}, "raw_missing"
    items: list[dict[str, Any]] = []
    digests: dict[str, str] = {}
    for path in pages:
        payload = path.read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        digests[path.name] = digest
        try:
            data = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return [], digests, f"raw_unreadable:{path.name}"
        if not isinstance(data, dict) or not isinstance(data.get("blocks"), list):
            return [], digests, f"raw_bad_blocks:{path.name}"
        for block_index, block in enumerate(data["blocks"], start=1):
            if not isinstance(block, dict) or block.get("type") != "text":
                continue
            offset = 0
            for text in str(block.get("text") or "").splitlines(keepends=True):
                stripped = text.strip()
                start = offset + (len(text) - len(text.lstrip()))
                offset += len(text)
                if not stripped:
                    continue
                items.append(
                    {
                        "raw_file": path.name,
                        "raw_digest": digest,
                        "page": data.get("page_idx"),
                        "block": block_index,
                        "span": [start, start + len(stripped)],
                        "text": stripped,
                        "norm": _norm(stripped),
                        "font_size": block.get("font_size"),
                        "bbox": block.get("bbox"),
                    }
                )
    return items, digests, None


def _destination_lines(store: RunStore) -> list[dict[str, Any]]:
    """按发布顺序读全部 structured 单元 → 目标行（含单元与行号）。"""
    pub = store.load_publication()
    items: list[dict[str, Any]] = []
    for unit in pub.units:
        rel = str((unit.meta or {}).get("rel_path") or "")
        path = store.structured_dir / rel if rel else None
        if path is None or not path.is_file():
            continue
        kind = "note" if unit.kind == "notes" else "body"
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            visible = _dest_text(line)
            norm = _norm(visible)
            if not norm:
                continue
            items.append(
                {
                    "unit": unit.id,
                    "kind": kind,
                    "line": line_no,
                    "text": visible,
                    "norm": norm,
                }
            )
    return items


def _noise_rules(store: RunStore) -> tuple[set[str], set[str], set[tuple[str, int]]]:
    """返回 catalog 批准的精确文本、raw 页与 raw 块作用域噪声。"""
    rows = read_catalog(store) or []
    texts: set[str] = set()
    pages: set[str] = set()
    blocks: set[tuple[str, int]] = set()
    for row in rows:
        if (
            row.get("status") not in ("excluded", "absent")
            or not str(row.get("note") or "").strip()
        ):
            continue
        item = _norm(str(row.get("item") or ""))
        if item:
            texts.add(item)
        for token in re.split(r"[|,]\s*", str(row.get("locator") or "")):
            if re.fullmatch(r"page-\d+\.json", token):
                pages.add(token)
            match = re.fullmatch(r"(page-\d+\.json)#block-(\d+)", token)
            if match:
                blocks.add((match.group(1), int(match.group(2))))
    return texts, pages, blocks


def _cleanup_candidates(
    entries: list[dict[str, Any]], destinations: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """定位页首清洗附近的待核文本，以及字号突出的未匹配短块。"""
    by_page: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in entries:
        by_page[row["raw_file"]].append(row)
    repeated_heads = Counter(rows[0]["norm"] for rows in by_page.values())
    destination_texts = {row["norm"] for row in destinations}
    out = []
    for rows in by_page.values():
        head = rows[0]
        head_removed = head["destination"] == "noise" or (
            head["destination"] == "unresolved" and repeated_heads[head["norm"]] >= 2
        )
        sizes = Counter()
        block_sizes = Counter(row["block"] for row in rows)
        for row in rows:
            size = row["font_size"]
            if isinstance(size, (int, float)) and size > 0:
                sizes[round(size, 1)] += len(row["text"])
        body_size = sizes.most_common(1)[0][0] if sizes else None
        for index, row in enumerate(rows):
            if row["destination"] != "unresolved":
                continue
            size, text = row["font_size"], row["text"]
            after_head = index == 1 and head_removed and row["norm"] != head["norm"]
            if after_head and row["block"] == head["block"] and _FOLIO_RE.fullmatch(text):
                continue
            heading = (
                body_size is not None
                and isinstance(size, (int, float))
                and size >= body_size * 1.15
                and block_sizes[row["block"]] == 1
                and 4 <= len(text) <= 120
                and any(char.isalpha() for char in text)
                and not (index == 0 and head_removed)
            )
            if not (after_head or heading):
                continue
            # 已接合的原始折行常不再逐行匹配。仅用相邻原行的精确拼接排除候选。
            if any(
                "".join(item["norm"] for item in rows[start:end]) in destination_texts
                for start in range(max(0, index - 3), index + 1)
                for end in range(index + 1, min(len(rows), start + 4) + 1)
                if end - start > 1
            ):
                continue
            out.append(
                {
                    "status": "manual",
                    "missing": row,
                    "head": head if after_head else None,
                    "reason": "after_page_head" if after_head else "prominent_short_block",
                    "body_font_size": body_size,
                }
            )
    return out


def _joins_with_discretionary_hyphen(left: str, right: str) -> bool:
    """仅把行末连字符后接小写字母视为可选断词；大写边界保持精确匹配。"""
    return bool(
        re.search(r"[^\W\d_]-$", left.strip(), re.UNICODE)
        and re.match(r"[^\W\d_]", right.strip(), re.UNICODE)
        and right.strip()[0].islower()
    )


def _claim_reflowed_blocks(
    entries: list[dict[str, Any]],
    destinations: list[dict[str, Any]],
    claimed: set[int],
    counts: dict[str, int],
) -> None:
    """把同一原块内拆/合的源行按完整目标行区间对位；重复出现逐次消费。"""
    by_block: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for entry in entries:
        if entry["destination"] == "unresolved":
            by_block[(entry["raw_file"], entry["block"])].append(entry)

    destination_runs: list[dict[str, Any]] = []
    for unit in dict.fromkeys(item["unit"] for item in destinations):
        indices = [index for index, item in enumerate(destinations) if item["unit"] == unit]
        run: list[int] = []
        for index in indices:
            if index in claimed:
                if run:
                    destination_runs.append({"unit": unit, "indices": run})
                    run = []
                continue
            if run:
                previous = destinations[run[-1]]
                current = destinations[index]
                if current["line"] != previous["line"] + 1:
                    destination_runs.append({"unit": unit, "indices": run})
                    run = []
            run.append(index)
        if run:
            destination_runs.append({"unit": unit, "indices": run})

    runs_by_line_prefix: dict[str, set[int]] = defaultdict(set)
    for run_index, destination_run in enumerate(destination_runs):
        text = "".join(destinations[index]["norm"] for index in destination_run["indices"])
        offset = 0
        for index in destination_run["indices"]:
            prefix = text[offset : offset + 8]
            if prefix:
                runs_by_line_prefix[prefix].add(run_index)
            offset += len(destinations[index]["norm"])

    for rows in by_block.values():
        runs: list[list[dict[str, Any]]] = []
        current: list[dict[str, Any]] = []
        for row in rows:
            if row["destination"] == "unresolved":
                current.append(row)
            elif current:
                runs.append(current)
                current = []
        if current:
            runs.append(current)
        for source_run in runs:
            norm_parts = [row["norm"] for row in source_run]
            norm = "".join(norm_parts)
            pattern_parts: list[str] = []
            discretionary = False
            first_discretionary_at: int | None = None
            offset = 0
            for index, part in enumerate(norm_parts):
                if index + 1 < len(source_run) and _joins_with_discretionary_hyphen(
                    source_run[index]["text"], source_run[index + 1]["text"]
                ):
                    pattern_parts.append(re.escape(part.removesuffix("-")))
                    pattern_parts.append("-?")
                    discretionary = True
                    if first_discretionary_at is None:
                        first_discretionary_at = offset + len(part.removesuffix("-"))
                else:
                    pattern_parts.append(re.escape(part))
                offset += len(part)
            pattern = re.compile("".join(pattern_parts)) if discretionary else None
            matches: list[tuple[int, list[int], dict[str, Any]]] = []
            if (
                len(norm) >= 8
                and len(norm_parts[0]) >= 8
                and (first_discretionary_at is None or first_discretionary_at >= 8)
            ):
                candidate_runs = [
                    destination_runs[index] for index in runs_by_line_prefix.get(norm[:8], set())
                ]
            else:
                candidate_runs = destination_runs
            for destination_run in candidate_runs:
                available = [index for index in destination_run["indices"] if index not in claimed]
                contiguous: list[list[int]] = []
                for index in available:
                    if (
                        contiguous
                        and destinations[index]["line"]
                        == destinations[contiguous[-1][-1]]["line"] + 1
                    ):
                        contiguous[-1].append(index)
                    else:
                        contiguous.append([index])
                for indices in contiguous:
                    text = "".join(destinations[index]["norm"] for index in indices)
                    spans: set[tuple[int, int]] = set()
                    position = text.find(norm)
                    while position != -1:
                        spans.add((position, position + len(norm)))
                        position = text.find(norm, position + 1)
                    if pattern is not None:
                        spans.update(match.span() for match in pattern.finditer(text))
                    for position, end in sorted(spans):
                        offset = 0
                        touched: list[int] = []
                        bounds: dict[int, tuple[int, int]] = {}
                        for index in indices:
                            item = destinations[index]
                            item_end = offset + len(item["norm"])
                            if position < item_end and end > offset:
                                touched.append(index)
                                bounds[index] = (offset, item_end)
                            offset = item_end
                        if touched:
                            first, last = touched[0], touched[-1]
                            if position == bounds[first][0] and end == bounds[last][1]:
                                matches.append((first, touched, destinations[first]))
            if not matches:
                if len(source_run) >= 2 and len(norm) >= 12:
                    partial = [
                        (index, item)
                        for index, item in enumerate(destinations)
                        if index not in claimed and norm in item["norm"]
                    ]
                    if len(partial) == 1:
                        destination_index, destination = partial[0]
                        claimed.add(destination_index)
                        for row in source_run:
                            row["destination"] = destination["kind"]
                            row["unit"] = destination["unit"]
                            row["line"] = destination["line"]
                            row["end_line"] = destination["line"]
                            row["reflowed"] = True
                            counts["unresolved"] -= 1
                            counts[destination["kind"]] += 1
                continue
            _first, touched, destination = min(matches, key=lambda match: match[0])
            for index in touched:
                claimed.add(index)
            for row in source_run:
                row["destination"] = destination["kind"]
                row["unit"] = destination["unit"]
                row["line"] = destination["line"]
                row["end_line"] = destinations[touched[-1]]["line"]
                row["reflowed"] = True
                counts["unresolved"] -= 1
                counts[destination["kind"]] += 1


def _claim_page_line_merges(
    entries: list[dict[str, Any]],
    destinations: list[dict[str, Any]],
    claimed: set[int],
    counts: dict[str, int],
) -> None:
    """同页相邻源块被并入单一目标行时，按完整原文唯一包含关系对位。"""
    by_page: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in entries:
        by_page[entry["raw_file"]].append(entry)
    for rows in by_page.values():
        runs: list[list[dict[str, Any]]] = []
        current: list[dict[str, Any]] = []
        for row in rows:
            if row["destination"] == "unresolved":
                current.append(row)
            elif current:
                runs.append(current)
                current = []
        if current:
            runs.append(current)
        for source_run in runs:
            if len(source_run) < 2:
                continue
            norm = "".join(row["norm"] for row in source_run)
            if len(norm) < 12:
                continue
            matches = [
                (index, item)
                for index, item in enumerate(destinations)
                if index not in claimed and norm in item["norm"]
            ]
            if len(matches) != 1:
                continue
            destination_index, destination = matches[0]
            claimed.add(destination_index)
            for row in source_run:
                row["destination"] = destination["kind"]
                row["unit"] = destination["unit"]
                row["line"] = destination["line"]
                row["end_line"] = destination["line"]
                row["reflowed"] = True
                counts["unresolved"] -= 1
                counts[destination["kind"]] += 1


def collect_partition(store: RunStore) -> dict[str, Any]:
    """逐行分区账本；默认只读，任务快照由调用方显式保存。"""
    source, digests, reason = _source_lines(store.structured_dir / "raw")
    destinations = _destination_lines(store)
    noise, noise_pages, noise_blocks = _noise_rules(store)
    if reason is not None:
        return {
            "status": "unknown",
            "reason": reason,
            "source_lines": len(source),
            "pages": digests,
            "entries": [],
            "destination_extra": [],
            "duplicates": [],
            "cleanup_candidates": [],
            "counts": {},
            "complete": False,
        }

    # 同文多次出现：按目标出现次序先进先出对位（不合并成集合，也不取第一次猜）。
    queues: dict[str, deque[int]] = defaultdict(deque)
    for index, item in enumerate(destinations):
        queues[item["norm"]].append(index)
    claimed: set[int] = set()
    entries: list[dict[str, Any]] = []
    counts = {"body": 0, "note": 0, "noise": 0, "unresolved": 0}
    for item in source:
        destination: dict[str, Any] | None = None
        scoped_noise = (
            item["raw_file"] in noise_pages or (item["raw_file"], item["block"]) in noise_blocks
        )
        queue = queues.get(item["norm"])
        if scoped_noise:
            counts["noise"] += 1
        elif queue:
            index = queue.popleft()
            destination = destinations[index]
            claimed.add(index)
            counts[destination["kind"]] += 1
        elif item["norm"] in noise:
            counts["noise"] += 1
        else:
            counts["unresolved"] += 1
        entries.append(
            {
                "raw_file": item["raw_file"],
                "raw_digest": item["raw_digest"],
                "page": item["page"],
                "block": item["block"],
                "span": item["span"],
                "text": item["text"],
                "norm": item["norm"],
                "font_size": item["font_size"],
                "bbox": item["bbox"],
                "destination": (
                    destination["kind"]
                    if destination
                    else ("noise" if scoped_noise or item["norm"] in noise else "unresolved")
                ),
                **(
                    {"unit": destination["unit"], "line": destination["line"]}
                    if destination
                    else {}
                ),
            }
        )

    _claim_reflowed_blocks(entries, destinations, claimed, counts)
    _claim_page_line_merges(entries, destinations, claimed, counts)

    # 跨块拆合：按块给出「源行 → 目标行区间」，coverage 只统计有去向的行。
    by_block: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for entry in entries:
        by_block[(entry["raw_file"], entry["block"])].append(entry)
    blocks: list[dict[str, Any]] = []
    for (raw_file, block), rows in sorted(by_block.items()):
        matched = [row for row in rows if "unit" in row]
        parts: list[dict[str, Any]] = []
        last_reflowed = False
        for position, row in enumerate(rows, start=1):
            if "unit" not in row:
                last_reflowed = False
                continue
            last = parts[-1] if parts else None
            end_line = row.get("end_line", row["line"])
            if (
                last is not None
                and last["unit"] == row["unit"]
                and (
                    row["line"] == last["end_line"] + 1
                    or (row["line"] == last["end_line"] and row.get("reflowed") and last_reflowed)
                )
            ):
                last["end_line"] = max(last["end_line"], end_line)
                last["source_lines"].append(position)
            else:
                parts.append(
                    {
                        "unit": row["unit"],
                        "start_line": row["line"],
                        "end_line": end_line,
                        "source_lines": [position],
                    }
                )
            last_reflowed = bool(row.get("reflowed"))
        blocks.append(
            {
                "raw_file": raw_file,
                "block": block,
                "lines": len(rows),
                "coverage": round(len(matched) / len(rows), 6) if rows else 0.0,
                "parts": parts,
                "unresolved": [
                    row["text"]
                    for row in rows
                    if "unit" not in row and row["destination"] != "noise"
                ],
            }
        )

    extras = [
        {
            "unit": item["unit"],
            "line": item["line"],
            "text": item["text"],
        }
        for index, item in enumerate(destinations)
        if index not in claimed
    ]

    seen: dict[str, int] = defaultdict(int)
    for item in source:
        seen[item["norm"]] += 1
    duplicates = [
        {
            "text": next(item["text"] for item in source if item["norm"] == norm),
            "occurrences": count,
            "destinations": [
                {"unit": row["unit"], "line": row["line"]}
                for row in entries
                if "unit" in row and row["norm"] == norm
            ],
        }
        for norm, count in seen.items()
        if count > 1
    ]

    return {
        "status": "ok",
        "reason": None,
        "source_lines": len(source),
        "pages": digests,
        "counts": counts,
        "blocks": blocks,
        "entries": entries,
        "destination_extra": extras,
        "duplicates": duplicates,
        "cleanup_candidates": _cleanup_candidates(entries, destinations),
        "complete": counts["unresolved"] == 0,
    }
