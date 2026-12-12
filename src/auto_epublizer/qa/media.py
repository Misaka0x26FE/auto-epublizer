# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""EPUB 图片交付质量门：解码、色彩空间、位深与 ICC（零 token、离线）。

只检查成品包内实际字节，因此 EPUB／DOCX／PDF 等所有来源类型都覆盖。PDF 抽取
侧的 Indexed／CMYK／绘制期 alpha 处理见 ``ingest.images``；这里是最后一道与来源
无关的硬门，防止“流程通过但阅读器显示不一致”的媒体进入交付件。
"""

from __future__ import annotations

import struct
import zipfile
import zlib
from pathlib import Path
from typing import Any

import pymupdf as fitz

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".avif"}
_ICC_PREFIX = b"ICC_PROFILE\x00"


def _jpeg_icc(data: bytes) -> list[bytes]:
    if not data.startswith(b"\xff\xd8"):
        return []
    chunks: dict[int, bytes] = {}
    total = 0
    saw_icc = False
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            break
        marker = data[pos + 1]
        pos += 2
        if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
            continue
        if pos + 2 > len(data):
            break
        length = struct.unpack_from(">H", data, pos)[0]
        if length < 2 or pos + length > len(data):
            break
        payload = data[pos + 2 : pos + length]
        if marker == 0xE2 and payload.startswith(_ICC_PREFIX):
            saw_icc = True
            if len(payload) >= 14:
                seq, count = payload[12], payload[13]
                chunks[seq] = payload[14:]
                total = count
        pos += length
        if marker == 0xDA:
            break
    if not saw_icc:
        return []
    if not chunks or total <= 0 or set(chunks) != set(range(1, total + 1)):
        return [b""]
    return [b"".join(chunks[index] for index in range(1, total + 1))]


def _png_icc(data: bytes) -> list[bytes]:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return []
    pos = 8
    while pos + 12 <= len(data):
        length = struct.unpack_from(">I", data, pos)[0]
        kind = data[pos + 4 : pos + 8]
        payload = data[pos + 8 : pos + 8 + length]
        if kind == b"iCCP":
            if pos + 12 + length > len(data):
                return [b""]
            try:
                compressed = payload.split(b"\x00", 2)[2]
                return [zlib.decompress(compressed)]
            except (IndexError, zlib.error):
                return [b""]
        pos += length + 12
        if kind == b"IEND":
            break
    return []


def _bit_depth(data: bytes, suffix: str) -> int:
    if suffix == ".png" and len(data) > 25 and data.startswith(b"\x89PNG"):
        return int(data[24])
    if suffix in {".jpg", ".jpeg"} and data.startswith(b"\xff\xd8"):
        pos = 2
        sof = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
        while pos + 4 <= len(data):
            if data[pos] != 0xFF:
                break
            marker = data[pos + 1]
            pos += 2
            if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
                continue
            if pos + 2 > len(data):
                break
            length = struct.unpack_from(">H", data, pos)[0]
            if length < 2 or pos + length > len(data):
                break
            if marker in sof:
                return int(data[pos + 2])
            pos += length
            if marker == 0xDA:
                break
    return 8


def _icc_description(profile: bytes) -> str:
    if len(profile) < 132 or profile[36:40] != b"acsp":
        return ""
    count = struct.unpack_from(">I", profile, 128)[0]
    for index in range(count):
        pos = 132 + index * 12
        if pos + 12 > len(profile):
            break
        tag = profile[pos : pos + 4]
        offset, length = struct.unpack_from(">II", profile, pos + 4)
        if tag not in {b"desc", b"mluc"} or offset + length > len(profile):
            continue
        payload = profile[offset : offset + length]
        try:
            if tag == b"desc" and len(payload) >= 12:
                size = struct.unpack_from(">I", payload, 8)[0]
                return payload[12 : 12 + size].decode("ascii", "ignore").strip("\x00")
            if tag == b"mluc" and len(payload) >= 12:
                records = struct.unpack_from(">I", payload, 8)[0]
                for rec in range(records):
                    rec_pos = 12 + rec * 12
                    if rec_pos + 12 > len(payload):
                        break
                    text_offset, text_length = struct.unpack_from(">II", payload, rec_pos + 4)
                    text = payload[text_offset : text_offset + text_length]
                    if text:
                        return text.decode("utf-16-be", "ignore").strip("\x00")
        except (IndexError, struct.error, UnicodeDecodeError):
            continue
    return ""


def _icc_is_srgb(profile: bytes) -> bool:
    description = _icc_description(profile).casefold()
    return "srgb" in description or "iec61966" in description or "iec 61966" in description


def inspect_image(data: bytes, suffix: str) -> list[dict[str, Any]]:
    """返回单张图片的硬缺陷列表；空列表表示通过。"""
    suffix = suffix.lower()
    findings: list[dict[str, Any]] = []
    profiles = _png_icc(data) if suffix == ".png" else _jpeg_icc(data)
    profile_channels: list[int] = []
    for profile in profiles:
        if len(profile) < 132 or profile[36:40] != b"acsp":
            findings.append({"code": "E_MEDIA_ICC", "message": "内嵌 ICC profile 畸形"})
            continue
        declared = profile[16:20].decode("ascii", "ignore")
        expected = {"RGB ": 3, "GRAY": 1, "CMYK": 4}.get(declared)
        if expected is not None:
            profile_channels.append(expected)
        if not _icc_is_srgb(profile):
            findings.append(
                {
                    "code": "E_MEDIA_ICC",
                    "message": "内嵌 ICC 不是可识别的 sRGB IEC61966 profile，须转换到 sRGB",
                }
            )

    try:
        pix = fitz.Pixmap(data)
    except Exception as exc:  # noqa: BLE001  PyMuPDF 对损坏件抛多种异常
        code = (
            "W_MEDIA_DECODE_UNSUPPORTED"
            if suffix in {".webp", ".avif", ".gif", ".bmp"}
            else "E_MEDIA_DECODE"
        )
        findings.append({"code": code, "message": f"图片无法解码：{exc}"})
        return findings

    components = int(pix.colorspace.n) if pix.colorspace is not None else int(pix.n)
    alpha = bool(pix.alpha) or int(pix.n) == components + 1
    colorspace = str(pix.colorspace.name) if pix.colorspace is not None else ""
    if "CMYK" in colorspace.upper() or (components == 4 and not alpha):
        findings.append(
            {
                "code": "E_MEDIA_COLORSPACE",
                "message": f"图片为 CMYK／四分量（{colorspace or 'unknown'}），须转为 sRGB",
            }
        )
    depth = _bit_depth(data, suffix)
    if depth > 8:
        findings.append(
            {"code": "E_MEDIA_BIT_DEPTH", "message": f"图片位深为 {depth} bit，须转为 8 bit"}
        )
    for expected in profile_channels:
        if expected != components:
            findings.append(
                {
                    "code": "E_MEDIA_ICC",
                    "message": f"ICC 声明 {expected} 分量与图片 {components} 分量不符",
                }
            )
    return findings


def audit_media_colorspace(epub: str | Path) -> dict[str, Any]:
    """解包扫描全部图片成员；任何解码/色彩/位深/ICC 硬缺陷都使 ``ok=False``。"""
    findings: list[dict[str, Any]] = []
    scanned = 0
    try:
        with zipfile.ZipFile(epub) as zf:
            for name in sorted(zf.namelist()):
                suffix = Path(name).suffix.lower()
                if suffix not in _IMAGE_SUFFIXES:
                    continue
                scanned += 1
                for item in inspect_image(zf.read(name), suffix):
                    findings.append({"file": name, **item})
    except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
        return {
            "ok": False,
            "images_scanned": scanned,
            "findings": [{"file": "", "code": "E_MEDIA_DECODE", "message": str(exc)}],
        }
    return {
        "ok": not any(str(item.get("code", "")).startswith("E_") for item in findings),
        "images_scanned": scanned,
        "findings": findings,
    }
