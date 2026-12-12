# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""issue #110：派生 PDF 缺旁路清单或与当前 EPUB 不一致时必须阻断。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from auto_common.config import Config
from auto_epublizer import orchestrator as orch
from auto_epublizer.pdfexport import verify_pdf_artifact
from auto_epublizer.qa import EpubcheckResult


def test_stale_pdf_blocks_qa(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "book.md"
    source.write_text("# Chapter\n\nBody.\n", encoding="utf-8")
    store = orch.init(str(source), workspace_dir=str(tmp_path / "ws"))
    epub = orch.build(store)
    (store.output_dir / "book.pdf").write_bytes(b"old derived pdf")
    monkeypatch.setattr(
        orch,
        "run_epubcheck",
        lambda *args, **kwargs: EpubcheckResult(
            available=True, ran=True, errors=0, warnings=0, returncode=0
        ),
    )
    cfg = Config()
    report = orch.qa(store, epub_path=str(epub), config=cfg)
    assert report["g4_audit"] == "fail"
    assert any(finding["code"] == "E_PDF_STALE" for finding in report["audit"]["findings"])


def test_orphaned_pdf_manifest_blocks_qa(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "book.md"
    source.write_text("# Chapter\n\nBody.\n", encoding="utf-8")
    store = orch.init(str(source), workspace_dir=str(tmp_path / "ws"))
    epub = orch.build(store)
    (store.output_dir / "book.pdf.manifest.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        orch,
        "run_epubcheck",
        lambda *args, **kwargs: EpubcheckResult(
            available=True, ran=True, errors=0, warnings=0, returncode=0
        ),
    )
    report = orch.qa(store, epub_path=str(epub), config=Config())
    assert any(finding["code"] == "E_PDF_STALE" for finding in report["audit"]["findings"])


def test_pdf_verify_reports_inaccessible_source_instead_of_crashing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf = tmp_path / "book.pdf"
    data = b"%PDF-1.4\n"
    pdf.write_bytes(data)
    epub = tmp_path / "book.epub"
    epub.write_bytes(b"epub")
    manifest = {
        "schema": "auto-epublizer/pdf-artifact/v1",
        "pdf": {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "pages": 1},
        "epub": {
            "path": str(epub),
            "sha256": hashlib.sha256(epub.read_bytes()).hexdigest(),
            "bytes": epub.stat().st_size,
        },
    }
    pdf.with_suffix(".pdf.manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def denied(path: Path) -> str:
        raise PermissionError("synthetic denied source")

    monkeypatch.setattr("auto_epublizer.pdfexport.source_sha256", denied)
    result = verify_pdf_artifact(pdf)
    assert result["ok"] is False
    assert any(check["name"] == "epub_readable" and not check["ok"] for check in result["checks"])
