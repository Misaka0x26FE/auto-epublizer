# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""构建期保守兼容性契约：不增加单书 QA 步骤，而是在打包前阻断不兼容产物。"""

from __future__ import annotations

import inspect
import zipfile
from pathlib import Path

import pytest

from auto_common.workspace import Publication, PublicationMeta
from auto_epublizer.build import build_epub
from auto_epublizer.build.compatibility import find_compatibility_issues
from auto_epublizer.build.html import render_document
from auto_epublizer.cli import qa


def _build(
    tmp_path: Path,
    markdown: str,
    *,
    media_files: list[tuple[str, bytes]] | None = None,
    name: str = "book.epub",
) -> Path:
    pub = Publication(slug="book", meta=PublicationMeta(title="Book", language="zh-CN"))
    return build_epub(
        pub,
        [{"id": "ch01", "kind": "chapter", "region": "body", "title": "Book"}],
        [("ch01.xhtml", render_document("Book", markdown, lang="zh-CN"))],
        lang="zh-CN",
        modified="2026-01-01T00:00:00Z",
        out_path=tmp_path / name,
        media_files=media_files,
    )


def test_default_build_stays_conservative(tmp_path: Path) -> None:
    out = _build(tmp_path, "# Book\n\n普通正文、表格与[注释](#fn-1)。\n")
    with zipfile.ZipFile(out) as zf:
        css = zf.read("OEBPS/style.css").decode("utf-8")
        documents = [
            (name, zf.read(name).decode("utf-8"))
            for name in zf.namelist()
            if name.endswith(".xhtml")
        ]
    assert find_compatibility_issues(documents, css=css) == []
    assert "@font-face" not in css
    assert "font-family" not in css
    assert "display: grid" not in css and "display: flex" not in css
    assert all("<script" not in document.lower() for _name, document in documents)


def test_book_qa_has_no_compatibility_command_or_report_step() -> None:
    parameters = inspect.signature(qa).parameters
    assert "compat" not in parameters
    assert "compatibility" not in parameters
    assert "viewport" in parameters


def test_build_rejects_script(tmp_path: Path) -> None:
    markdown = "# Book\n\n```{=html}\n<script>alert(1)</script>\n```\n"
    with pytest.raises(ValueError, match="E_COMPAT_SCRIPT") as excinfo:
        _build(tmp_path, markdown)
    assert "ch01.xhtml" in str(excinfo.value)
    assert not (tmp_path / "book.epub").exists()


def test_build_rejects_inline_event_handler(tmp_path: Path) -> None:
    markdown = '# Book\n\n```{=html}\n<p onclick="alert(1)">text</p>\n```\n'
    with pytest.raises(ValueError, match="E_COMPAT_EVENT") as excinfo:
        _build(tmp_path, markdown)
    assert "onclick" in str(excinfo.value)


def test_build_rejects_remote_resource(tmp_path: Path) -> None:
    markdown = '# Book\n\n```{=html}\n<img src="https://example.com/x.png" alt="x"/>\n```\n'
    with pytest.raises(ValueError, match="E_COMPAT_REMOTE_RESOURCE") as excinfo:
        _build(tmp_path, markdown)
    assert "https://example.com/x.png" in str(excinfo.value)


def test_build_rejects_active_embed(tmp_path: Path) -> None:
    markdown = '# Book\n\n```{=html}\n<iframe src="ch01.xhtml"></iframe>\n```\n'
    with pytest.raises(ValueError, match="E_COMPAT_ACTIVE_CONTENT") as excinfo:
        _build(tmp_path, markdown)
    assert "iframe" in str(excinfo.value)


def test_build_rejects_advanced_css(tmp_path: Path) -> None:
    markdown = "# Book\n\n```{=html}\n<style>p { display: grid; }</style>\n```\n"
    with pytest.raises(ValueError, match="E_COMPAT_CSS_LAYOUT") as excinfo:
        _build(tmp_path, markdown)
    assert "display: grid" in str(excinfo.value)


def test_build_rejects_css_at_rules_and_urls(tmp_path: Path) -> None:
    markdown = "# Book\n\n```{=html}\n<style>@import url(https://example.com/x.css);</style>\n```\n"
    with pytest.raises(ValueError, match="E_COMPAT_CSS_AT_RULE") as excinfo:
        _build(tmp_path, markdown)
    assert "@import" in str(excinfo.value)


def test_build_rejects_embedded_fonts(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="E_COMPAT_FONT_RESOURCE") as excinfo:
        _build(tmp_path, "# Book\n\n正文。\n", media_files=[("media/book.woff2", b"font")])
    assert "media/book.woff2" in str(excinfo.value)
