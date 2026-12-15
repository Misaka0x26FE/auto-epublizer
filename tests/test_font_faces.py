# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""TTC/OTC 字面选择回归：默认字面不得悄悄变成 JP。"""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTCollection, TTFont

from auto_epublizer.font_faces import FontFaceError, font_buffer, inspect_font


def _build_font(path: Path, family: str, postscript_name: str) -> None:
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder([".notdef", "A"])
    builder.setupCharacterMap({65: "A"})
    glyphs = {}
    for glyph_name in (".notdef", "A"):
        pen = TTGlyphPen(None)
        glyphs[glyph_name] = pen.glyph()
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics({".notdef": (500, 0), "A": (500, 0)})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable(
        {"familyName": family, "styleName": "Regular", "psName": postscript_name}
    )
    builder.setupOS2()
    builder.setupPost()
    builder.setupMaxp()
    builder.save(path)


def _build_ttc(path: Path, faces: list[tuple[str, str]]) -> None:
    fonts: list[TTFont] = []
    for index, (family, postscript_name) in enumerate(faces):
        font_path = path.with_name(f"face-{index}.ttf")
        _build_font(font_path, family, postscript_name)
        fonts.append(TTFont(font_path))
    collection = TTCollection()
    collection.fonts = fonts
    collection.save(path)


def test_ttc_selects_sc_face_by_name_instead_of_default_index(tmp_path: Path) -> None:
    path = tmp_path / "NotoSerifCJK-Regular.ttc"
    _build_ttc(
        path,
        [
            ("Noto Serif CJK JP", "NotoSerifCJKjp-Regular"),
            ("Noto Serif CJK SC", "NotoSerifCJKsc-Regular"),
            ("Noto Serif CJK KR", "NotoSerifCJKkr-Regular"),
        ],
    )

    face = inspect_font(path, locale="SC")
    assert face.index == 1
    assert face.family == "Noto Serif CJK SC"

    buffer = font_buffer(path, locale="SC")
    assert buffer is not None
    assert pymupdf.Font(fontbuffer=buffer).name == "Noto Serif CJK SC Regular"


def test_ttc_without_sc_face_is_an_explicit_error(tmp_path: Path) -> None:
    path = tmp_path / "NotoSerifCJK-Regular.ttc"
    _build_ttc(path, [("Noto Serif CJK JP", "NotoSerifCJKjp-Regular")])

    with pytest.raises(FontFaceError, match="SC 字面"):
        inspect_font(path, locale="SC")


def test_invalid_font_is_an_explicit_error(tmp_path: Path) -> None:
    path = tmp_path / "broken.ttf"
    path.write_bytes(b"not a font")

    with pytest.raises(FontFaceError, match="不可读"):
        inspect_font(path, locale="SC")


def test_single_ttf_sc_face_has_no_collection_index(tmp_path: Path) -> None:
    path = tmp_path / "NotoSerifSC-Regular.ttf"
    _build_font(path, "Noto Serif SC", "NotoSerifSC-Regular")

    face = inspect_font(path, locale="SC")
    assert face.index is None
    assert face.family == "Noto Serif SC"
    assert font_buffer(path, locale="SC") is None
