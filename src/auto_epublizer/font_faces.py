# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""字体集合（TTC/OTC）字面选择与单字面提取。

PyMuPDF 的 ``Font(fontfile=...)`` 对 TTC 只读取默认字面；Noto CJK 的默认字面是
JP，而不是中文封面需要的 SC。这里按字体名称表定位目标语言字面，并把该字面提取成
独立字体缓冲，供渲染器加载。字面索引由名称表决定，不依赖 TTC 的固定排列。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from fontTools.ttLib import TTCollection, TTFont, TTLibError

_COLLECTION_SUFFIXES = {".ttc", ".otc"}


class FontFaceError(ValueError):
    """字体集合缺少目标语言字面，或字体名称表不可读。"""


@dataclass(frozen=True)
class FontFace:
    """字体集合中的一个字面；普通单字体文件的 ``index`` 为 ``None``。"""

    index: int | None
    family: str
    postscript_name: str


def _compact(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def font_name_matches(actual: str, expected: str) -> bool:
    """运行时字体名是否包含预期家族名（忽略大小写、空格与样式后缀）。"""
    return bool(expected.strip()) and _compact(expected) in _compact(actual)


def _matches_locale(face: FontFace, locale: str) -> bool:
    token = locale.casefold()
    for value in (face.family, face.postscript_name):
        compact = _compact(value)
        if compact.endswith(token) or f"cjk{token}" in compact or f"serif{token}" in compact:
            return True
        if re.search(rf"(?:^|[^a-z]){re.escape(token)}(?:$|[^a-z])", value, re.I):
            return True
    return False


def _read_name(font: TTFont, name_id: int) -> str:
    if "name" not in font:
        return ""
    values: list[str] = []
    for record in font["name"].names:
        if record.nameID != name_id:
            continue
        try:
            value = record.toUnicode().strip()
        except (UnicodeError, ValueError):
            continue
        if value and value not in values:
            values.append(value)
    return values[0] if values else ""


def _face_from_font(font: TTFont, index: int | None) -> FontFace:
    return FontFace(
        index=index,
        family=_read_name(font, 1),
        postscript_name=_read_name(font, 6),
    )


@lru_cache(maxsize=32)
def inspect_font(path: Path, *, locale: str = "") -> FontFace:
    """读取字体名称表；TTC/OTC 默认选首个匹配 ``locale`` 的字面。"""
    if path.suffix.lower() in _COLLECTION_SUFFIXES:
        try:
            collection = TTCollection(str(path), lazy=True)
        except (OSError, TTLibError) as exc:
            raise FontFaceError(f"字体集合 {path.name} 不可读：{exc}") from None
        try:
            matches: list[FontFace] = []
            for index, font in enumerate(collection.fonts):
                face = _face_from_font(font, index)
                if not locale or _matches_locale(face, locale):
                    matches.append(face)
            if not matches:
                raise FontFaceError(f"字体集合 {path.name} 中未找到 {locale} 字面")
            return matches[0]
        finally:
            for font in collection.fonts:
                font.close()
            collection.close()

    try:
        font = TTFont(str(path), lazy=True)
    except (OSError, TTLibError) as exc:
        raise FontFaceError(f"字体 {path.name} 不可读：{exc}") from None
    try:
        face = _face_from_font(font, None)
    finally:
        font.close()
    if locale and not _matches_locale(face, locale):
        raise FontFaceError(f"字体 {path.name} 不是 {locale} 字面")
    return face


@lru_cache(maxsize=4)
def font_buffer(path: Path, *, locale: str = "") -> bytes | None:
    """返回 TTC/OTC 目标字面的独立字体字节；普通字体返回 ``None``。

    返回 ``None`` 时调用方应继续用原文件路径加载。提取结果按路径与语言缓存，避免
    同一次封面排版反复复制数 MB 的字体数据。
    """
    face = inspect_font(path, locale=locale)
    if face.index is None:
        return None
    try:
        collection = TTCollection(str(path), lazy=True)
    except (OSError, TTLibError) as exc:
        raise FontFaceError(f"字体集合 {path.name} 不可读：{exc}") from None
    try:
        output = BytesIO()
        collection.fonts[face.index].save(output)
        return output.getvalue()
    finally:
        for font in collection.fonts:
            font.close()
        collection.close()
