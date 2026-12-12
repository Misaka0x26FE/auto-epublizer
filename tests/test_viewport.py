# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""issue #109：真实 Chromium 窄屏渲染门与放行接线。"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from auto_common.workspace import Publication, PublicationMeta
from auto_epublizer.build import build_epub
from auto_epublizer.build.html import render_document
from auto_epublizer.qa import AuditResult, EpubcheckResult, generate_report
from auto_epublizer.qa.viewport import audit_viewport


def _epub(tmp_path: Path, markdown: str) -> Path:
    pub = Publication(slug="book", meta=PublicationMeta(title="Book", language="zh-CN"))
    return build_epub(
        pub,
        [{"id": "ch01", "kind": "chapter", "region": "body", "title": "Book"}],
        [("ch01.xhtml", render_document("Book", markdown, lang="zh-CN"))],
        lang="zh-CN",
        modified="2026-01-01T00:00:00Z",
        out_path=tmp_path / "book.epub",
    )


@pytest.mark.skipif(
    not (shutil.which("chromium") or shutil.which("chromium-browser")),
    reason="需要 Chromium/Chrome",
)
def test_viewport_clean_epub_passes(tmp_path: Path) -> None:
    result = audit_viewport(
        _epub(tmp_path, "# Book\n\n普通正文与[链接](https://example.com)。\n"), widths=(320,)
    )
    assert result["ok"], result["findings"]
    assert result["documents_scanned"] >= 1


@pytest.mark.skipif(
    not (shutil.which("chromium") or shutil.which("chromium-browser")),
    reason="需要 Chromium/Chrome",
)
def test_viewport_detects_wide_table_and_cjk_italic(tmp_path: Path) -> None:
    markdown = '# Book\n\n*中文强调*\n\n```{=html}\n<div style="width:2000px">wide</div>\n```\n'
    result = audit_viewport(_epub(tmp_path, markdown), widths=(320,))
    codes = {item["code"] for item in result["findings"]}
    assert "E_VIEWPORT_CJK_EM" in codes
    assert "E_VIEWPORT_OVERFLOW" in codes or "E_VIEWPORT_TABLE" in codes


def test_viewport_missing_browser_is_not_a_pass(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="浏览器"):
        audit_viewport(_epub(tmp_path, "# Book\n\nBody.\n"), chromium="/absent/chromium")


def test_viewport_invalid_epub_is_an_explicit_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    invalid = tmp_path / "invalid.epub"
    invalid.write_bytes(b"not a zip")
    monkeypatch.setattr("auto_epublizer.qa.viewport.shutil.which", lambda name: "/fake/chromium")
    with pytest.raises(RuntimeError, match="无法读取 EPUB"):
        audit_viewport(invalid, widths=(320,))


def test_viewport_findings_block_release() -> None:
    report = generate_report(
        "book",
        AuditResult(ok=True),
        EpubcheckResult(available=True, ran=True, errors=0, warnings=0, returncode=0),
        viewport={
            "ok": False,
            "widths": [320],
            "findings": [{"code": "E_VIEWPORT_OVERFLOW", "message": "overflow"}],
        },
    )
    assert report.viewport_checked is True
    assert report.viewport_ok is False
    assert report.released is False
    assert report.released_reason == "viewport_failed"
