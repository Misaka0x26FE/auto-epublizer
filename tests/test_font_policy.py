# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""CJK 字体统一为 Noto 简体中文字体的策略与诊断回归。"""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from auto_epublizer import fonts
from auto_epublizer.pdfdiagnostics import collect_font_samples, diagnose_pdf


def test_noto_sc_font_predicate_accepts_serif_and_sans_sc_only() -> None:
    for name in (
        "Noto Serif CJK SC Regular",
        "NotoSerifCJKsc-Regular",
        "Noto Serif SC TTF Regular",
        "Noto Sans CJK SC Bold",
        "NotoSansSC-TTF-Regular",
    ):
        assert fonts.is_noto_sc_font(name), name
    for name in (
        "Noto Serif CJK JP Regular",
        "Source Han Serif SC",
        "Songti SC",
        "SimSun",
        "WenQuanYi Zen Hei",
        "Droid Sans Fallback",
    ):
        assert not fonts.is_noto_sc_font(name), name


def test_custom_pdf_stack_gets_noto_sc_before_generic_fallback() -> None:
    assert fonts.ensure_noto_sc_fallback('"Custom Serif", serif') == (
        '"Custom Serif", "Noto Serif CJK SC TTF", "Noto Serif SC TTF", '
        '"Noto Serif CJK SC", "Noto Serif SC", serif'
    )
    assert fonts.ensure_noto_sc_fallback('"Noto Serif CJK SC", serif') == (
        '"Noto Serif CJK SC", serif'
    )


def test_explicit_non_noto_cjk_pdf_stack_is_rejected() -> None:
    for stack in ('"SimSun", serif', '"NotoSerifCJKJP-Regular", serif'):
        try:
            fonts.ensure_noto_sc_fallback(stack)
        except fonts.FontPolicyError:
            pass
        else:
            raise AssertionError(f"{stack} must not be accepted for CJK PDF text")


def test_explicit_non_noto_cover_font_is_rejected(tmp_path, monkeypatch) -> None:
    path = tmp_path / "fake-cjk.ttf"
    path.write_bytes(b"synthetic")
    monkeypatch.setattr(fonts, "_font_names", lambda _path: ["Droid Sans Fallback"])
    try:
        fonts.find_noto_sc_serif(str(path))
    except fonts.FontPolicyError:
        pass
    else:
        raise AssertionError("non-Noto cover font must be rejected")


def test_ttc_uses_sc_face_instead_of_default_jp_face() -> None:
    ttc = Path("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc")
    if not ttc.is_file():
        pytest.skip("system Noto CJK TTC not installed")
    path, family = fonts.find_noto_sc_serif(str(ttc))
    assert path.suffix == ".otf"
    assert fonts.is_noto_sc_font(family)
    assert fonts.is_noto_sc_font(fonts._font_names(path)[0])


def test_pdf_diagnostics_flags_cjk_rendered_with_non_noto_font() -> None:
    with pymupdf.open() as doc:
        page = doc.new_page(width=420, height=595)
        page.insert_text((50, 80), "中文正文。", fontsize=10.5, fontname="china-s")
        result = diagnose_pdf(
            doc,
            samples=collect_font_samples("<p>中文正文。</p>"),
            body_pt=10.5,
            note_pt=8.5,
            size_mm=(148, 210),
            margins_mm=(18, 16, 20, 16),
        )
    assert any(finding["code"] == "E_PDF_FONT_CJK_NON_NOTO" for finding in result["findings"])
