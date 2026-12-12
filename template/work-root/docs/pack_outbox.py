#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""仅打包真实 CLI 当前放行的指定工作区；不计算第二套 QA 状态。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# 版本说明唯一内置入口：版本号 → (MAJOR/MINOR/PATCH, 一句理由)。工作根可在本文件
# 顶部维护自己的表，也可用 --version-note 显式补充；缺条目时拒绝 --apply/打包。
VERSION_NOTES: dict[str, tuple[str, str]] = {}
_SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
_VERSION_LEVELS = {"MAJOR", "MINOR", "PATCH"}


def _version_notes(values: list[str]) -> dict[str, tuple[str, str]]:
    notes = dict(VERSION_NOTES)
    for raw in values:
        if "=" not in raw or ":" not in raw:
            raise ValueError("--version-note 格式必须是 VERSION=LEVEL:理由")
        version, tail = raw.split("=", 1)
        level, reason = tail.split(":", 1)
        version, level, reason = version.strip(), level.strip().upper(), reason.strip()
        if not _SEMVER.fullmatch(version):
            raise ValueError(f"版本号必须是 SemVer：{version!r}")
        if level not in _VERSION_LEVELS or not reason:
            raise ValueError("版本说明必须包含 MAJOR/MINOR/PATCH 与非空理由")
        notes[version] = (level, reason)
    return notes


def _batch_version(batch: str, explicit: str) -> str:
    if explicit.strip():
        version = explicit.strip()
    else:
        match = re.search(r"-v(\d+\.\d+\.\d+)$", batch)
        version = match.group(1) if match else ""
    if version and not _SEMVER.fullmatch(version):
        raise ValueError(f"交付版本必须是 SemVer（vMAJOR.MINOR.PATCH）：{version!r}")
    return version


def _markdown_cells(line: str) -> list[str]:
    return [
        cell.strip().replace(r"\|", "|") for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))
    ]


def _mentioned_units(cell: str, known: set[str]) -> set[str]:
    """按完整 ID 边界匹配，并展开 ch05–ch09 这类连续单元范围。"""
    found = {
        unit
        for unit in known
        if re.search(rf"(?<![A-Za-z0-9_-]){re.escape(unit)}(?![A-Za-z0-9_-])", cell)
    }
    for match in re.finditer(
        r"([A-Za-z][A-Za-z0-9_-]*?)(\d+)\s*[–—-]\s*([A-Za-z][A-Za-z0-9_-]*?)(\d+)", cell
    ):
        left_prefix, left, right_prefix, right = match.groups()
        if left_prefix != right_prefix:
            continue
        start, end = int(left), int(right)
        if 0 <= end - start <= 1000:
            found.update(
                unit
                for unit in known
                if re.fullmatch(rf"{re.escape(left_prefix)}(\d+)", unit)
                and start
                <= int(re.fullmatch(rf"{re.escape(left_prefix)}(\d+)", unit).group(1))
                <= end
            )
    return found


def _reading_rows(text: str, units: list[str]) -> tuple[list[dict[str, object]], list[str]]:
    """解析实际阅读表；每行必须有单元、位置/数量证据与发现/处置记录。"""
    lines = text.splitlines()
    known = set(units)
    header_index = None
    unit_col = position_col = disposition_col = None
    for index, line in enumerate(lines):
        if not line.lstrip().startswith("|"):
            continue
        cells = _markdown_cells(line)
        unit_matches = [i for i, cell in enumerate(cells) if "单元" in cell]
        position_matches = [
            i
            for i, cell in enumerate(cells)
            if any(word in cell for word in ("位置", "范围", "块号", "行号", "页码"))
        ]
        disposition_matches = [
            i
            for i, cell in enumerate(cells)
            if any(word in cell for word in ("发现", "处置", "结果", "结论"))
        ]
        if unit_matches and position_matches and disposition_matches:
            header_index, unit_col, position_col, disposition_col = (
                index,
                unit_matches[0],
                position_matches[0],
                disposition_matches[-1],
            )
            break
    if header_index is None or unit_col is None or position_col is None or disposition_col is None:
        raise ValueError("阅读记录缺可识别表格（需单元、位置/范围、发现与处置列）")

    rows: list[dict[str, object]] = []
    covered: set[str] = set()
    for line in lines[header_index + 1 :]:
        if not line.lstrip().startswith("|"):
            if rows:
                break
            continue
        cells = _markdown_cells(line)
        if len(cells) <= max(unit_col, position_col, disposition_col):
            continue
        if all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            continue
        mentioned = _mentioned_units(cells[unit_col], known)
        if not mentioned:
            continue
        evidence = (
            cells[position_col:disposition_col]
            if disposition_col > position_col
            else [cells[position_col]]
        )
        if not any(re.search(r"\d", cell) for cell in evidence):
            continue
        if not cells[disposition_col].strip() or cells[disposition_col].strip() == "—":
            continue
        covered.update(mentioned)
        rows.append({"line": len(rows) + 1, "units": sorted(mentioned), "cells": evidence})
    return rows, [unit for unit in units if unit not in covered]


def _reading_log(workspace: Path, epub: Path, *, allow_missing: bool) -> dict[str, object]:
    """按 mtime 选最新阅读记录，并核对单元覆盖、位置行与阅读晚于最终改动。"""
    reviews = workspace / "reviews"
    candidates = [
        path
        for path in [*reviews.glob("review-*/reading-log.md"), reviews / "reading-log.md"]
        if path.is_file()
    ]
    candidates.sort(key=lambda path: (path.stat().st_mtime_ns, str(path)))
    if not candidates:
        if allow_missing:
            return {"status": "waived", "path": "", "units": [], "rows": 0}
        raise ValueError(f"缺实际阅读记录：{workspace}（reviews/**/reading-log.md）")
    selected = candidates[-1]
    text = selected.read_text(encoding="utf-8")
    publication = json.loads((workspace / "publication.json").read_text(encoding="utf-8"))
    units = [str(unit.get("id")) for unit in publication.get("units") or [] if unit.get("id")]
    rows, missing = _reading_rows(text, units)
    inputs = [epub]
    for name in ("structured", "translation"):
        base = workspace / name
        if base.is_dir():
            inputs.extend(path for path in base.rglob("*") if path.is_file())
    latest_input = max((path.stat().st_mtime_ns for path in inputs), default=0)
    if missing:
        raise ValueError(f"阅读记录未覆盖单元：{selected}：缺 {missing}")
    if not rows:
        raise ValueError(f"阅读记录缺位置/句数与发现/处置证据：{selected}")
    if selected.stat().st_mtime_ns < latest_input:
        raise ValueError(f"阅读记录早于最终译文/结构/成品改动：{selected}")
    return {
        "status": "ok",
        "path": str(selected.relative_to(workspace)),
        "units": units,
        "rows": len(rows),
        "mtime_ns": selected.stat().st_mtime_ns,
        "inputs_mtime_ns": latest_input,
    }


def _declares_version(text: str, version: str) -> bool:
    if not version:
        return True
    return bool(re.search(rf"(?<!\d)v?{re.escape(version)}(?!\d)", text, re.I))


def _delivery_evidence(
    workspace: Path, *, source_sha256: str, epub_sha256: str, version: str
) -> dict[str, object]:
    """交付审计与 README 必须绑定当前源/成品字节和版本，不能只证明副本复制成功。"""
    if not re.fullmatch(r"[0-9a-fA-F]{64}", source_sha256):
        raise ValueError("源 SHA256 为空或格式非法，拒绝打包")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", epub_sha256):
        raise ValueError("EPUB SHA256 为空或格式非法，拒绝打包")
    audits = sorted(
        (path for path in (workspace / "reviews").glob("delivery-*.md") if path.is_file()),
        key=lambda path: (path.stat().st_mtime_ns, str(path)),
    )
    if not audits:
        raise ValueError(f"缺交付审计：{workspace}（reviews/delivery-*.md）")
    audit = audits[-1]
    audit_text = audit.read_text(encoding="utf-8")
    if source_sha256 not in audit_text or epub_sha256 not in audit_text:
        raise ValueError(f"交付审计未绑定当前源/EPUB SHA256：{audit}")
    if not _declares_version(audit_text, version):
        raise ValueError(f"交付审计未声明当前版本 {version or '（未定）'}：{audit}")

    readme = workspace / "README.md"
    if not readme.is_file():
        raise ValueError(f"缺工作区 README.md：{workspace}")
    readme_text = readme.read_text(encoding="utf-8")
    if source_sha256 not in readme_text:
        raise ValueError(f"README.md 未绑定当前源 SHA256：{readme}")
    if not _declares_version(readme_text, version):
        raise ValueError(f"README.md 未声明当前版本 {version or '（未定）'}：{readme}")
    return {
        "audit": str(audit.relative_to(workspace)),
        "audit_sha256": digest(audit),
        "readme": "README.md",
        "readme_sha256": digest(readme),
        "source_sha256": source_sha256,
        "epub_sha256": epub_sha256,
        "version": version,
    }


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inspect(workspace: Path, cli: str) -> tuple[Path, str, bytes]:
    result = subprocess.run(
        [cli, "status", "--workspace", str(workspace), "--json"],
        check=True,
        capture_output=True,
        text=True,
    )
    status = json.loads(result.stdout)
    current = status["report"]
    if not (
        current.get("released") is True
        and current.get("stale") is False
        and current.get("reason") == "ok"
    ):
        raise ValueError(f"未获当前放行（含过期报告）：{workspace}：{current}")
    report_bytes = (workspace / "report.json").read_bytes()
    report = json.loads(report_bytes)
    if report.get("released") is not True or report.get("released_reason") != "ok":
        raise ValueError(f"报告在检查期间改变或未放行：{workspace}")
    artifact = report.get("artifacts_epub")
    if not isinstance(artifact, str) or not artifact:
        raise ValueError(f"报告缺少精确 artifacts_epub：{workspace}")
    source = Path(artifact)
    if not source.is_absolute():
        source = workspace / source
    source = source.resolve(strict=True)
    if not source.is_file() or source.suffix.lower() != ".epub":
        raise ValueError(f"报告产物不是 EPUB 文件：{source}")
    return source, digest(source), report_bytes


def book_identity(workspace: Path) -> dict:
    """工作区的批次身份：书名/来源摘要/report 绑定；版本由调用方显式给出。"""
    publication = json.loads((workspace / "publication.json").read_text(encoding="utf-8"))
    meta = publication.get("meta") or {}
    return {
        "book": str(meta.get("title") or publication.get("slug") or "").strip(),
        "source": str(meta.get("source") or ""),
        "source_sha256": str(meta.get("source_sha256") or ""),
        "version": str(meta.get("version") or "").strip(),
    }


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="整批预检、复制并校验已放行 EPUB；从不覆盖旧批次。"
    )
    parser.add_argument(
        "workspaces", nargs="+", type=Path, help="本批全部工作区目录（包含 publication.json）"
    )
    parser.add_argument("--outbox", type=Path, default=root / "outbox", help="交付根目录")
    parser.add_argument("--batch", required=True, help="新批次名（单个目录名）")
    parser.add_argument("--cli", default="auto-epublizer", help="真实 auto-epublizer 可执行路径")
    parser.add_argument(
        "--version",
        default="",
        help="本批交付版本（SemVer；缺省取批次名 -vX.Y.Z 或各工作区 meta.version）",
    )
    parser.add_argument(
        "--version-note",
        action="append",
        default=[],
        help="版本说明 VERSION=MAJOR|MINOR|PATCH:理由（可重复）",
    )
    parser.add_argument(
        "--allow-missing-reading",
        action="store_true",
        help="显式豁免旧批次缺阅读记录；默认缺记录即拒绝打包",
    )
    args = parser.parse_args()
    try:
        if (
            not args.batch
            or args.batch in {".", ".."}
            or Path(args.batch).name != args.batch
            or "\\" in args.batch
        ):
            raise ValueError("批次名必须是单个目录名")
        batch = args.outbox.resolve() / args.batch
        archived = args.outbox.resolve() / ".archive" / args.batch
        if archived.exists() or archived.is_symlink():
            raise ValueError(f"同名批次已归档，拒绝新建：{archived}")
        if batch.exists() or batch.is_symlink():
            state = (
                "完整批次，拒绝覆盖（未复制）"
                if (batch / "MANIFEST.md").is_file()
                else "中断/旧批次，拒绝覆盖（未复制）"
            )
            raise ValueError(f"{state}：{batch}")
        workspaces = [p.resolve(strict=True) for p in args.workspaces]
        if len(set(workspaces)) != len(workspaces):
            raise ValueError("工作区重复；整批未复制")
        entries = [(ws, *inspect(ws, args.cli)) for ws in workspaces]
        names = [source.name.casefold() for _, source, _, _ in entries]
        if len(set(names)) != len(names):
            raise ValueError("产物文件名冲突；请先在工作区解决命名，整批未复制")
        batch_version = _batch_version(args.batch, args.version)
        version_notes = _version_notes(args.version_note)
        identities: dict[Path, dict] = {}
        versions: dict[Path, str] = {}
        reading: dict[Path, dict[str, object]] = {}
        delivery: dict[Path, dict[str, object]] = {}
        for ws, source, expected, _report_bytes in entries:
            identity = book_identity(ws)
            version = batch_version or str(identity.get("version") or "").strip()
            if version.startswith("v"):
                version = version[1:]
            if version and not _SEMVER.fullmatch(version):
                raise ValueError(f"工作区交付版本必须是 SemVer：{ws}：{version!r}")
            if version and version not in version_notes:
                raise ValueError(
                    f"版本 {version} 缺 VERSION_NOTES/--version-note 说明；拒绝打包：{ws}"
                )
            identities[ws] = identity
            versions[ws] = version
            delivery[ws] = _delivery_evidence(
                ws,
                source_sha256=str(identity.get("source_sha256") or ""),
                epub_sha256=expected,
                version=version,
            )
            reading[ws] = _reading_log(ws, source, allow_missing=bool(args.allow_missing_reading))
        # 整批预检完成后才创建目录；异常保留无 MANIFEST 的现场，绝不冒充完整批次。
        batch.mkdir(parents=True, exist_ok=False)
        epubs = batch / "epub"
        epubs.mkdir()
        for _, source, _, _ in entries:
            with source.open("rb") as src, (epubs / source.name).open("xb") as dest:
                shutil.copyfileobj(src, dest)
        for ws, source, expected, report_bytes in entries:
            if digest(epubs / source.name) != expected or digest(source) != expected:
                raise ValueError(f"复制后 SHA256 不一致：{source}；批次未完成")
            if inspect(ws, args.cli) != (source, expected, report_bytes):
                raise ValueError(f"复制期间状态/报告/产物变化：{ws}；批次未完成")
        books = []
        lines = ["# 交付清单", "", "全部文件经真实 status 当前放行与复制后 SHA256 核对。", ""]
        for ws, source, expected, report_bytes in entries:
            identity = identities[ws]
            version = versions[ws]
            level, reason = version_notes.get(version, ("", ""))
            books.append(
                {
                    "book": identity["book"],
                    "version": version,
                    "version_level": level,
                    "version_reason": reason,
                    "reading": reading[ws],
                    "delivery": delivery[ws],
                    "workspace": str(ws),
                    "source": identity["source"],
                    "source_sha256": identity["source_sha256"],
                    "artifacts": [
                        {
                            "path": "epub/" + source.name,
                            "sha256": expected,
                            "bytes": (epubs / source.name).stat().st_size,
                        }
                    ],
                    "report": {
                        "sha256": hashlib.sha256(report_bytes).hexdigest(),
                        "released": True,
                        "released_reason": "ok",
                    },
                    "pdf": None,
                }
            )
            lines.extend(
                [
                    "| 字段 | 值 |",
                    "| --- | --- |",
                    f"| 书名 | {identity['book']} |",
                    f"| 版本 | {version or '未定'} |",
                    f"| 版本级别 | {level or '—'} |",
                    f"| 版本说明 | {reason or '—'} |",
                    f"| 实际阅读 | {reading[ws]['status']}（{reading[ws]['path'] or '—'}） |",
                    f"| 交付审计 | {delivery[ws]['audit']} |",
                    f"| README | {delivery[ws]['readme']} |",
                    "",
                    f"- 文件：{json.dumps('epub/' + source.name, ensure_ascii=False)}",
                    f"  - 工作区：{json.dumps(str(ws), ensure_ascii=False)}",
                    f"  - 报告产物：{json.dumps(str(source), ensure_ascii=False)}",
                    f"  - SHA256：`{expected}`",
                    "",
                ]
            )
        manifest = {
            "schema_version": "auto-epublizer/batch/v1",
            "batch": args.batch,
            "books": books,
        }
        # 机器清单先落盘，MANIFEST.md 最后作为完成标记：中途失败只会留下未完成批次。
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=batch, prefix=".batch-", suffix=".tmp", delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        temporary.replace(batch / "batch.json")
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=batch, prefix=".MANIFEST-", suffix=".tmp", delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write("\n".join(lines) + "\n")
        temporary.replace(batch / "MANIFEST.md")
        print(f"已完整复制并校验 {len(entries)} 件：{batch}")
        return 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        detail = exc.stderr if isinstance(exc, subprocess.CalledProcessError) else str(exc)
        print(f"打包失败：{detail}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
