# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""Noto Simplified Chinese font policy shared by covers and print PDFs."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

from fontTools.ttLib import TTCollection, TTFont

FONT_DIRS = (
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    "~/.local/share/fonts",
    "~/.fonts",
    "/System/Library/Fonts",
    "/Library/Fonts",
    "C:/Windows/Fonts",
)
NOTO_SC_SERIF_FAMILIES = ("Noto Serif CJK SC", "Noto Serif SC", "Noto Serif SC TTF")
NOTO_SC_SANS_FAMILIES = ("Noto Sans CJK SC", "Noto Sans SC", "Noto Sans SC TTF")
_NOTO_SC_TOKENS = (
    "notoserifcjksc",
    "notoserifsc",
    "notosanscjksc",
    "notosanssc",
)
_NON_SC_CJK = re.compile(
    r"(?:source\s*han|songti|simsun|simhei|wenquanyi|droid\s*sans\s*fallback|"
    r"noto\s+(?:serif|sans)\s+cjk\s+(?:jp|kr|tc|hk)|"
    r"noto(?:serif|sans)cjk(?:jp|kr|tc|hk))",
    re.IGNORECASE,
)


class FontPolicyError(ValueError):
    """CJK 字体不是 Noto 简体中文字体，或系统缺少可用字体。"""


def is_noto_sc_font(name: str) -> bool:
    """字体族名是否属于 Noto Sans/Serif CJK SC（含 SC TTF 变体）。"""
    compact = re.sub(r"[^a-z0-9]+", "", (name or "").casefold())
    return any(token in compact for token in _NOTO_SC_TOKENS)


def _font_names(path: Path) -> list[str]:
    """读取单字体或 TTC 全部面的族名/全名/PostScript 名。"""
    try:
        if path.suffix.lower() in {".ttc", ".otc"}:
            collection = TTCollection(str(path), lazy=True)
            fonts = collection.fonts
        else:
            fonts = [TTFont(str(path), lazy=True)]
        names: list[str] = []
        for font in fonts:
            table = font["name"]
            values = {
                table.getDebugName(name_id)
                for name_id in (1, 4, 6, 16, 17)
                if table.getDebugName(name_id)
            }
            names.append(" ".join(sorted(values)))
        return names
    except Exception as exc:  # noqa: BLE001 - 损坏字体统一转成用户可预期错误
        raise FontPolicyError(f"无法读取字体文件：{path}（{exc}）") from exc


def _select_sc_face(path: Path) -> tuple[int, str]:
    names = _font_names(path)
    candidates = [(index, name) for index, name in enumerate(names) if is_noto_sc_font(name)]
    if not candidates:
        raise FontPolicyError(
            f"CJK 字体必须是 Noto Sans/Serif CJK SC：{path}（检测到：{' / '.join(names)}）"
        )
    candidates.sort(key=lambda item: ("bold" in item[1].casefold(), item[0]))
    return candidates[0]


def _cache_dir() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    return base / "auto-epublizer" / "fonts"


def _extract_sc_face(path: Path, index: int) -> Path:
    """把 TTC 的 SC 面缓存成独立 OTF，供 PyMuPDF 按真实 SC 字形嵌入。"""
    stat = path.stat()
    key = hashlib.sha256(f"{path}\0{stat.st_size}\0{stat.st_mtime_ns}".encode()).hexdigest()[:16]
    target = _cache_dir() / f"NotoSC-{key}.otf"
    if target.is_file():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    collection = TTCollection(str(path), lazy=True)
    temp = target.with_suffix(".tmp")
    collection.fonts[index].save(str(temp))
    os.replace(temp, target)
    return target


def _ensure_sc_face(path: Path) -> tuple[Path, str]:
    index, name = _select_sc_face(path)
    if path.suffix.lower() in {".ttc", ".otc"}:
        return _extract_sc_face(path, index), name
    return path, name


def _fc_match(family: str) -> Path | None:
    exe = shutil.which("fc-match")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "-f", "%{file}\n%{family}", family],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    first, _, families = out.stdout.partition("\n")
    path = Path(first.strip())
    if not path.is_file():
        return None
    wanted = family.replace(" ", "").casefold()
    actual = families.replace(" ", "").casefold()
    return path if wanted in actual else None


def find_noto_sc_serif(explicit: str = "") -> tuple[Path, str]:
    """返回可安全嵌入的 Noto Serif SC 文件与实际字体族名。"""
    if explicit:
        path = Path(os.path.expanduser(explicit))
        if not path.is_file():
            raise FontPolicyError(f"字体文件不存在：{explicit}")
        return _ensure_sc_face(path)

    needles = (
        "NotoSerifSC",
        "NotoSerifCJKsc",
        "NotoSerifCJK-Regular",
        "NotoSerifCJK",
    )
    for raw in FONT_DIRS:
        root = Path(os.path.expanduser(raw))
        if not root.is_dir():
            continue
        for dirpath, _dirnames, filenames in os.walk(root):
            for name in sorted(filenames):
                path = Path(dirpath) / name
                if path.suffix.lower() not in {".ttf", ".otf", ".ttc", ".otc"}:
                    continue
                stem = path.stem.casefold()
                if any(bad in stem for bad in ("bold", "italic", "oblique", "black", "light")):
                    continue
                if not any(needle.casefold() in stem for needle in needles):
                    continue
                try:
                    return _ensure_sc_face(path)
                except (FontPolicyError, OSError):
                    continue
    for family in NOTO_SC_SERIF_FAMILIES:
        path = _fc_match(family)
        if path is None:
            continue
        try:
            return _ensure_sc_face(path)
        except (FontPolicyError, OSError):
            continue
    raise FontPolicyError(
        "找不到 Noto Serif CJK SC；安装 fonts-noto-cjk，或配置 cover.font_serif "
        "指向 Noto Serif SC / Noto Serif CJK SC 的 .ttf/.otf/.ttc 文件"
    )


def ensure_noto_sc_fallback(font_stack: str) -> str:
    """给自定义 PDF 字体栈补 Noto SC 回落；显式非 Noto CJK 族直接拒绝。"""
    stack = (font_stack or "").strip()
    if not stack:
        return (
            '"Nimbus Roman", "Liberation Serif", "DejaVu Serif", '
            '"Noto Serif CJK SC TTF", "Noto Serif SC TTF", '
            '"Noto Serif CJK SC", "Noto Serif SC"'
        )
    if _NON_SC_CJK.search(stack):
        raise FontPolicyError(f"PDF 字体栈含非 Noto 简体中文字体：{stack}")
    if any(is_noto_sc_font(part) for part in stack.split(",")):
        return stack
    fallback = '"Noto Serif CJK SC TTF", "Noto Serif SC TTF", "Noto Serif CJK SC", "Noto Serif SC"'
    generic = re.search(r",\s*(?:serif|sans-serif|monospace)\s*$", stack, re.IGNORECASE)
    if generic:
        return f"{stack[: generic.start()]}, {fallback}{stack[generic.start() :]}"
    return f"{stack}, {fallback}"
