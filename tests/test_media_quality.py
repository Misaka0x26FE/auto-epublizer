# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""issue #110：成品媒体色彩/位深/ICC 硬门（合成夹具，不依赖真实书籍）。"""

from __future__ import annotations

import struct
import zipfile
import zlib
from pathlib import Path

import pymupdf as fitz
import pytest

from auto_common.workspace import Publication, PublicationMeta
from auto_epublizer.build import build_epub
from auto_epublizer.build.html import render_document
from auto_epublizer.qa import audit_epub
from auto_epublizer.qa.media import audit_media_colorspace, inspect_image


def _epub(tmp_path: Path, name: str, data: bytes) -> Path:
    pub = Publication(slug="book", meta=PublicationMeta(title="Book", language="en"))
    return build_epub(
        pub,
        [{"id": "ch01", "kind": "chapter", "region": "body", "title": "Book"}],
        [
            (
                "ch01.xhtml",
                render_document("Book", f"# Book\n\n![figure](raw/media/{name})\n", lang="en"),
            )
        ],
        lang="en",
        modified="2026-01-01T00:00:00Z",
        out_path=tmp_path / "book.epub",
        media_files=[(f"media/{name}", data)],
    )


def _cmyk_jpeg() -> bytes:
    pix = fitz.Pixmap(fitz.csCMYK, fitz.IRect(0, 0, 8, 8))
    pix.clear_with(128)
    return pix.tobytes("jpeg")


def _png16() -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 16, 0, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\x00\x00\x00"))
        + chunk(b"IEND", b"")
    )


def test_cmyk_jpeg_is_rejected_by_product_audit(tmp_path: Path) -> None:
    epub = _epub(tmp_path, "cmyk.jpg", _cmyk_jpeg())
    findings = audit_epub(epub).findings
    assert any(f.code == "E_MEDIA_COLORSPACE" and "cmyk.jpg" in f.message for f in findings)
    assert not audit_media_colorspace(epub)["ok"]


def test_16bit_png_is_rejected_by_product_audit(tmp_path: Path) -> None:
    epub = _epub(tmp_path, "sixteen.png", _png16())
    assert any(f.code == "E_MEDIA_BIT_DEPTH" for f in audit_epub(epub).findings)


def test_clean_8bit_rgb_png_passes_media_gate(tmp_path: Path) -> None:
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 8, 8))
    pix.clear_with(0xFFFFFF)
    epub = _epub(tmp_path, "clean.png", pix.tobytes("png"))
    assert audit_media_colorspace(epub) == {"ok": True, "images_scanned": 1, "findings": []}
    assert not [f for f in audit_epub(epub).findings if f.code.startswith("E_MEDIA_")]


def test_icc_channel_mismatch_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    jpeg = fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, 8, 8)).tobytes("jpeg")

    class Pixmap:
        colorspace = type("Colorspace", (), {"n": 1, "name": "DeviceGray"})()
        alpha = False
        n = 1

    monkeypatch.setattr("auto_epublizer.qa.media.fitz.Pixmap", lambda data: Pixmap())
    profile = bytearray(132)
    profile[12:16] = b"mntr"
    profile[16:20] = b"RGB "
    profile[36:40] = b"acsp"
    payload = b"ICC_PROFILE\x00\x01\x01" + bytes(profile)
    segment = b"\xff\xe2" + struct.pack(">H", len(payload) + 2) + payload
    broken = jpeg[:2] + segment + jpeg[2:]
    findings = inspect_image(broken, ".jpg")
    assert any(f["code"] == "E_MEDIA_ICC" and "分量不符" in f["message"] for f in findings)


def _srgb_profile(description: str = "sRGB IEC61966-2.1") -> bytes:
    payload = (
        b"desc"
        + b"\x00" * 4
        + struct.pack(">I", len(description) + 1)
        + description.encode("ascii")
        + b"\x00"
    )
    profile = bytearray(144 + len(payload))
    struct.pack_into(">I", profile, 0, len(profile))
    profile[12:16] = b"mntr"
    profile[16:20] = b"RGB "
    profile[20:24] = b"XYZ "
    profile[36:40] = b"acsp"
    struct.pack_into(">I", profile, 128, 1)
    profile[132:136] = b"desc"
    struct.pack_into(">II", profile, 136, 144, len(payload))
    profile[144:] = payload
    return bytes(profile)


def _srgb_mluc_profile() -> bytes:
    text = "sRGB IEC61966-2.1".encode("utf-16-be")
    payload = (
        b"mluc"
        + b"\x00" * 4
        + struct.pack(">I", 1)
        + b"enUS"
        + struct.pack(">II", len(text), 28)
        + text
    )
    profile = bytearray(144 + len(payload))
    struct.pack_into(">I", profile, 0, len(profile))
    profile[12:16] = b"mntr"
    profile[16:20] = b"RGB "
    profile[20:24] = b"XYZ "
    profile[36:40] = b"acsp"
    struct.pack_into(">I", profile, 128, 1)
    profile[132:136] = b"mluc"
    struct.pack_into(">II", profile, 136, 144, len(payload))
    profile[144:] = payload
    return bytes(profile)


def _png_with_icc(profile: bytes) -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
        + chunk(b"iCCP", b"profile\x00\x00" + zlib.compress(profile))
        + chunk(b"IDAT", zlib.compress(b"\x00\x00\x00"))
        + chunk(b"IEND", b"")
    )


def test_valid_srgb_png_icc_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    class Pixmap:
        colorspace = type("Colorspace", (), {"n": 3, "name": "DeviceRGB"})()
        alpha = False
        n = 3

    monkeypatch.setattr("auto_epublizer.qa.media.fitz.Pixmap", lambda data: Pixmap())
    assert inspect_image(_png_with_icc(_srgb_profile()), ".png") == []


def test_valid_srgb_mluc_png_icc_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    class Pixmap:
        colorspace = type("Colorspace", (), {"n": 3, "name": "DeviceRGB"})()
        alpha = False
        n = 3

    monkeypatch.setattr("auto_epublizer.qa.media.fitz.Pixmap", lambda data: Pixmap())
    assert inspect_image(_png_with_icc(_srgb_mluc_profile()), ".png") == []


def test_valid_non_srgb_png_icc_is_rejected_without_malformed_claim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Pixmap:
        colorspace = type("Colorspace", (), {"n": 3, "name": "DeviceRGB"})()
        alpha = False
        n = 3

    monkeypatch.setattr("auto_epublizer.qa.media.fitz.Pixmap", lambda data: Pixmap())
    findings = inspect_image(_png_with_icc(_srgb_profile("Adobe RGB")), ".png")
    assert [item["code"] for item in findings] == ["E_MEDIA_ICC"]
    assert "不是可识别的 sRGB" in findings[0]["message"]


def test_malformed_png_icc_chunk_is_rejected() -> None:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
        + chunk(b"iCCP", b"profile\x00\x00not-zlib")
        + chunk(b"IDAT", zlib.compress(b"\x00\x00\x00"))
        + chunk(b"IEND", b"")
    )
    assert any(f["code"] == "E_MEDIA_ICC" for f in inspect_image(png, ".png"))


def test_incomplete_jpeg_icc_sequence_is_rejected() -> None:
    jpeg = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 1, 1)).tobytes("jpeg")
    payload = b"ICC_PROFILE\x00\x01\x02" + b"partial"
    segment = b"\xff\xe2" + struct.pack(">H", len(payload) + 2) + payload
    broken = jpeg[:2] + segment + jpeg[2:]
    assert any(f["code"] == "E_MEDIA_ICC" for f in inspect_image(broken, ".jpg"))


def test_unsupported_raster_decode_is_warning_not_hard_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    epub = tmp_path / "book.epub"
    with zipfile.ZipFile(epub, "w") as archive:
        archive.writestr("OEBPS/image.gif", b"GIF89a")

    def denied(data: bytes):
        raise RuntimeError("synthetic unsupported decoder")

    monkeypatch.setattr("auto_epublizer.qa.media.fitz.Pixmap", denied)
    result = audit_media_colorspace(epub)
    assert result["ok"] is True
    assert [item["code"] for item in result["findings"]] == ["W_MEDIA_DECODE_UNSUPPORTED"]


def test_media_gate_scans_every_packaged_image(tmp_path: Path) -> None:
    path = tmp_path / "two.epub"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("OEBPS/media/a.jpg", _cmyk_jpeg())
        zf.writestr("OEBPS/media/b.png", _png16())
    result = audit_media_colorspace(path)
    assert result["images_scanned"] == 2
    assert {f["code"] for f in result["findings"]} == {
        "E_MEDIA_COLORSPACE",
        "E_MEDIA_BIT_DEPTH",
    }
