# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""构建期保守 EPUB 兼容性契约。

这里只验证**即将写盘的构建产物**，不是单书 QA 命令，也不产生兼容性报告。
目标是让默认 EPUB 在老旧阅读器中退化为完整、可读、可导航的流式内容：
活动内容、远程资源、嵌入字体与高风险 CSS 在打包前直接阻断。
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

_FONT_SUFFIXES = {".woff", ".woff2", ".ttf", ".otf"}
_ACTIVE_TAGS = {
    "iframe",
    "object",
    "embed",
    "applet",
    "form",
    "input",
    "button",
    "select",
    "textarea",
    "audio",
    "video",
    "source",
    "track",
}
_RESOURCE_TAGS = {
    "img",
    "script",
    "link",
    "iframe",
    "object",
    "embed",
    "source",
    "track",
    "video",
    "audio",
    "image",
    "use",
    "feimage",
}
_RESOURCE_ATTRS = {"src", "href", "poster", "data"}
_CSS_AT_RULE = re.compile(r"@[a-zA-Z-]+")
_CSS_URL = re.compile(r"\burl\s*\(", re.IGNORECASE)
_CSS_UNSAFE = re.compile(r"\b(?:expression|javascript|vbscript)\s*[:(]", re.IGNORECASE)
_CSS_LAYOUT = re.compile(
    r"(?:"
    r"display\s*:\s*(?:inline-)?(?:grid|flex)\b|"
    r"position\s*:\s*fixed\b|"
    r"(?:min-|max-)?(?:width|height)\s*:[^;{}]*\b\d+(?:\.\d+)?(?:vw|vh|vmin|vmax)\b|"
    r"(?:^|[;{])\s*--[\w-]+\s*:|"
    r"\bvar\s*\(\s*--"
    r")",
    re.IGNORECASE,
)
_CSS_FONT = re.compile(r"\bfont-(?:family|size)\s*:", re.IGNORECASE)
_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


@dataclass(frozen=True, slots=True)
class CompatibilityFinding:
    """一条构建期兼容性阻断项。"""

    code: str
    message: str
    location: str

    def __str__(self) -> str:
        return f"{self.code} {self.location}: {self.message}"


def _local_name(name: str) -> str:
    return name.rsplit("}", 1)[-1].lower()


def _css_findings(css: str, location: str) -> list[CompatibilityFinding]:
    cleaned = _CSS_COMMENT.sub("", css)
    findings: list[CompatibilityFinding] = []
    if match := _CSS_AT_RULE.search(cleaned):
        findings.append(
            CompatibilityFinding(
                "E_COMPAT_CSS_AT_RULE",
                f"保守兼容性档不使用 CSS at-rule：{match.group(0)}",
                location,
            )
        )
    if match := _CSS_URL.search(cleaned):
        findings.append(
            CompatibilityFinding(
                "E_COMPAT_CSS_URL",
                f"保守兼容性档不在 CSS 中加载资源：{match.group(0)}",
                location,
            )
        )
    if match := _CSS_UNSAFE.search(cleaned):
        findings.append(
            CompatibilityFinding(
                "E_COMPAT_CSS_UNSAFE",
                f"CSS 含活动内容：{match.group(0)}",
                location,
            )
        )
    if match := _CSS_LAYOUT.search(cleaned):
        findings.append(
            CompatibilityFinding(
                "E_COMPAT_CSS_LAYOUT",
                f"CSS 使用老旧阅读器支持不一致的布局：{match.group(0)}",
                location,
            )
        )
    if match := _CSS_FONT.search(cleaned):
        findings.append(
            CompatibilityFinding(
                "E_COMPAT_FONT",
                f"EPUB 不设置字体族或字号：{match.group(0)}",
                location,
            )
        )
    return findings


def _resource_findings(tag: str, value: str, location: str) -> list[CompatibilityFinding]:
    stripped = value.strip()
    lowered = stripped.lower()
    if lowered.startswith("//"):
        return [
            CompatibilityFinding(
                "E_COMPAT_REMOTE_RESOURCE",
                f"<{tag}> 引用协议相对远程资源：{stripped}",
                location,
            )
        ]
    try:
        scheme = urlsplit(stripped).scheme.lower()
    except ValueError:
        scheme = ""
    if scheme in {"http", "https"}:
        return [
            CompatibilityFinding(
                "E_COMPAT_REMOTE_RESOURCE",
                f"<{tag}> 引用远程资源：{stripped}",
                location,
            )
        ]
    if scheme in {"data", "javascript", "vbscript", "file"}:
        return [
            CompatibilityFinding(
                "E_COMPAT_UNSAFE_RESOURCE",
                f"<{tag}> 引用非包内安全资源：{stripped}",
                location,
            )
        ]
    return []


def find_compatibility_issues(
    documents: Sequence[tuple[str, str]],
    *,
    css: str,
    media_files: Sequence[tuple[str, bytes]] = (),
) -> list[CompatibilityFinding]:
    """返回构建产物的保守兼容性阻断项；空列表代表通过。"""
    findings = _css_findings(css, "OEBPS/style.css")
    for member, document in documents:
        try:
            root = ET.fromstring(document)
        except ET.ParseError as exc:
            findings.append(
                CompatibilityFinding(
                    "E_COMPAT_XHTML",
                    f"最终 XHTML 无法解析：{exc}",
                    member,
                )
            )
            continue
        for element in root.iter():
            tag = _local_name(element.tag)
            location = f"{member} <{tag}>"
            if tag == "script":
                findings.append(
                    CompatibilityFinding(
                        "E_COMPAT_SCRIPT",
                        "保守兼容性档不包含脚本",
                        location,
                    )
                )
            elif tag in _ACTIVE_TAGS:
                findings.append(
                    CompatibilityFinding(
                        "E_COMPAT_ACTIVE_CONTENT",
                        f"保守兼容性档不使用活动嵌入元素：{tag}",
                        location,
                    )
                )
            for raw_name, value in element.attrib.items():
                name = _local_name(raw_name)
                if name.startswith("on"):
                    findings.append(
                        CompatibilityFinding(
                            "E_COMPAT_EVENT",
                            f"保守兼容性档不使用事件处理器：{raw_name}",
                            location,
                        )
                    )
                if name == "style":
                    findings.extend(_css_findings(value, f"{location} style"))
                if tag in _RESOURCE_TAGS and name in _RESOURCE_ATTRS:
                    findings.extend(_resource_findings(tag, value, location))
            if tag == "style":
                findings.extend(_css_findings(element.text or "", location))
    for member, _data in media_files:
        if Path(member).suffix.lower() in _FONT_SUFFIXES:
            findings.append(
                CompatibilityFinding(
                    "E_COMPAT_FONT_RESOURCE",
                    "EPUB 不打包字体文件，字体由阅读器决定",
                    member,
                )
            )
    return findings


def ensure_compatible(
    documents: Sequence[tuple[str, str]],
    *,
    css: str,
    media_files: Sequence[tuple[str, bytes]] = (),
) -> None:
    """构建写盘前执行；发现项以 ``ValueError`` 一次性给出定位。"""
    findings = find_compatibility_issues(documents, css=css, media_files=media_files)
    if findings:
        raise ValueError("EPUB 保守兼容性检查失败：\n" + "\n".join(map(str, findings)))
