# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""环境与能力自检（doctor）：纯只读探测，不改任何状态。

探测三件事，供 agent 在开工前判断能力边界与 ingest 路由：
1. 系统工具链（pandoc / pdftotext / tesseract / ocrmypdf / java + epubcheck jar）；
2. Python 依赖（pymupdf / rapidocr / lxml）；
3. 外部 API 与网络（MinerU key；--ping 时网络可达性）。

唯一 LLM 原则：doctor 不探测任何 LLM——理解/翻译/审校由操作 CLI 的 agent 完成。

``multimodal`` / ``search``（agent 自身是否多模态/是否有搜索工具）CLI 无法探测，
恒为 null，由 agent 自报补填（落盘 preprocessing/capabilities.md）。
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from auto_common.config import Config


@dataclass
class Capability:
    """一项能力的探测结果。"""

    name: str
    available: bool
    impact: str  # 缺失时影响什么
    hint: str = ""  # 应对建议
    detail: str = ""  # 版本/错误详情


def _probe_tool(name: str, impact: str, hint: str) -> Capability:
    found = shutil.which(name)
    return Capability(
        name=name,
        available=found is not None,
        impact=impact,
        hint=hint,
        detail=found or "",
    )


def _probe_import(module: str, name: str, impact: str, hint: str) -> Capability:
    """探测一个或多个候选模块（``rapidocr`` 新版优先，旧包回落）。"""
    candidates = [part.strip() for part in module.split("|")]
    found = next((m for m in candidates if importlib.util.find_spec(m) is not None), None)
    return Capability(
        name=name,
        available=found is not None,
        impact=impact,
        hint=hint,
        detail=found or " | ".join(candidates),
    )


def probe_epubcheck(config: Config) -> Capability:
    jar = Path(config.qc.epubcheck.jar).expanduser()
    java = shutil.which("java")
    if not jar.is_file():
        return Capability(
            name="epubcheck",
            available=False,
            impact="G4 无法跑 epubcheck，released 恒 False",
            hint="解压 https://github.com/w3c/epubcheck/releases 的完整发行包并保留 lib/，"
            f"将 jar 配置为包内 epubcheck.jar；默认路径 {config.qc.epubcheck.jar}（需 java）",
        )
    return Capability(
        name="epubcheck",
        available=java is not None,
        impact="" if java else "jar 已装但缺 java，仍无法运行",
        hint="" if java else "安装 java（apt-get install default-jre）",
        detail=str(jar),
    )


def probe_mineru() -> Capability:
    """外部解析 API MinerU：扫描件 PDF 首选解析方案（探测 MINERU_API_KEY，本地只读）。"""
    key = os.environ.get("MINERU_API_KEY", "")
    return Capability(
        name="mineru",
        available=bool(key),
        impact="无 MinerU API key：扫描件退次选方案（传统 OCR 只识别字符，"
        "换行与插图需 agent 逐页阅读兜底）",
        hint="扫描件首选 MinerU（版面分析，可识别换行/插图/表格/公式）；"
        "请询问用户是否有 API key，有则 export MINERU_API_KEY=..."
        if not key
        else "",
        detail="env MINERU_API_KEY" if key else "",
    )


def probe_cover_fonts(config: Config) -> Capability:
    """生成封面（quarto/界栏版式）的字体可用性：中文字体必需，拉丁/行书缺失仅降级。"""
    from .cover import CoverError, find_fonts

    try:
        fonts = find_fonts(
            cjk=config.cover.font_serif,
            latin=config.cover.font_latin,
            script=config.cover.imprint_font,
        )
    except CoverError as exc:
        return Capability(
            name="cover-fonts",
            available=False,
            impact="cover 命令无法生成封面（缺中文字体）",
            hint="apt-get install fonts-noto-cjk，或在配置 cover.font_serif 指定包含 SC 字面的 .otf/.ttf/.ttc",
            detail=str(exc),
        )
    face = fonts.cjk_face
    face_detail = (
        f" face={face.index if face and face.index is not None else '-'} family={face.family}"
        if face
        else ""
    )
    detail = (
        f"cjk={fonts.cjk.name}{face_detail} latin={fonts.latin.name if fonts.latin else '缺失'} "
        f"script={fonts.script.name if fonts.script else '缺失'}"
    )
    if fonts.missing:
        detail += "（缺失项按降级排版：拉丁→中文字体，行书→宋体）"
    return Capability(
        name="cover-fonts",
        available=True,
        impact="—",
        hint="想要毛笔署名：安装志莽行书（OFL）或配置 cover.imprint_font",
        detail=detail,
    )


def probe_network(timeout: float = 5.0) -> Capability:
    """外部网络可达性（--ping 才执行；多 host 任一可达即判有网络）。"""
    import httpx

    for url in ("https://www.baidu.com", "https://github.com"):
        try:
            httpx.get(url, timeout=timeout)
            return Capability(name="network", available=True, impact="", detail=url)
        except Exception:  # noqa: BLE001
            continue
    return Capability(
        name="network",
        available=False,
        impact="外部网络不可达：无网络检索/外部 API 兜底",
        hint="如需背景知识补齐，请用户提供参考信息（references/user/）",
    )


def _url_host(url: str) -> str:
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def probe_lock_registry(
    lock_path: str | Path | None = None, env: dict[str, str] | None = None
) -> Capability:
    """检查 ``uv.lock`` 的 registry 与当前 ``UV_INDEX_URL`` 是否同源。

    只比较主机名，绝不打印完整 URL（可能含认证信息）。不同源通常表现为
    ``uv sync --locked`` 明明没改依赖却失败；提示重新生成 lock 或清掉镜像变量。
    """
    path = Path(lock_path) if lock_path is not None else Path("uv.lock")
    environ = env if env is not None else os.environ
    index = environ.get("UV_INDEX_URL") or environ.get("UV_DEFAULT_INDEX") or ""
    if not path.is_file():
        return Capability(
            name="lock-registry",
            available=True,
            impact="无法核对 uv.lock 与本机镜像源是否同源",
            hint="在仓库根目录运行 doctor，或忽略（不影响构建）",
            detail=f"未找到 {path}",
        )
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return Capability("lock-registry", False, "无法读取 uv.lock", "检查文件权限", str(exc))
    hosts = {_url_host(url) for url in re.findall(r'url\s*=\s*"([^"]+)"', text) if _url_host(url)}
    if not index:
        return Capability(
            name="lock-registry",
            available=True,
            impact="未设置 UV_INDEX_URL；lock 使用其自带 registry",
            detail="lock: " + ("、".join(sorted(hosts)) or "无外部 registry"),
        )
    index_host = _url_host(index)
    if not index_host:
        return Capability(
            name="lock-registry",
            available=True,
            impact="索引是本地/无主机 URL，无法与 lock 外部 registry 比较",
            detail="env: 本地索引",
        )
    if index_host not in hosts:
        return Capability(
            name="lock-registry",
            available=False,
            impact="uv sync --locked 可能因 registry 不同源而失败",
            hint="unset UV_INDEX_URL 后重试，或用当前镜像重新生成 uv.lock",
            detail=f"lock: {'、'.join(sorted(hosts)) or '无'}；env: {index_host}",
        )
    return Capability(
        name="lock-registry",
        available=True,
        impact="lock 与当前索引同源",
        detail=f"lock: {'、'.join(sorted(hosts)) or '无'}；env: {index_host}",
    )


def collect_capabilities(config: Config, *, ping: bool = False) -> list[Capability]:
    """收集全部能力探测结果（纯只读）。"""
    caps: list[Capability] = [
        _probe_tool(
            "pandoc",
            "EPUB/DOCX/HTML 输入无法直接处理",
            "apt-get install pandoc，或先把文件转为 PDF/TXT/MD",
        ),
        _probe_tool(
            "pdftotext",
            "PDF 文字层备用提取缺失（主路径为 pymupdf）",
            "apt-get install poppler-utils",
        ),
        _probe_tool(
            "tesseract",
            "扫描 PDF 无离线 OCR 备选（主路径为 rapidocr）",
            "apt-get install tesseract-ocr",
        ),
        _probe_tool(
            "ocrmypdf",
            "扫描 PDF 无传统 OCR 文字层重建（tesseract 之上的首选）",
            "pip install ocrmypdf（依赖 tesseract）",
        ),
        _probe_import("pymupdf", "pymupdf", "PDF 文字层按页切片不可用", "uv sync（自带依赖）"),
        _probe_import(
            "rapidocr|rapidocr_onnxruntime",
            "rapidocr",
            "扫描 PDF 无法离线 OCR",
            "uv sync --extra ocr",
        ),
        _probe_import("lxml", "lxml", "HTML 预处理能力受限", "uv sync（自带依赖）"),
        probe_epubcheck(config),
        probe_cover_fonts(config),
        probe_mineru(),
        probe_lock_registry(),
    ]
    if ping:
        caps.append(probe_network())
    return caps


def capabilities_summary(caps: list[Capability]) -> dict[str, Any]:
    """能力报告（JSON 可序列化）；multimodal/search 留 null 由 agent 自报。"""
    return {
        "capabilities": {
            c.name: {
                "available": c.available,
                "impact": c.impact,
                "hint": c.hint,
                "detail": c.detail,
            }
            for c in caps
        },
        "multimodal": None,  # agent 自报：能否看图（决定扫描 PDF 视觉兜底）
        "search": None,  # agent 自报：是否有网络搜索工具（决定背景知识补齐路由）
    }
