# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""EPUB 窄屏渲染门（issue #109）：真实 Chromium 视口测量，不猜 CSS。

``qa --viewport`` 显式启用。解包到临时目录后，用一个本地 harness 逐个加载 spine
XHTML，在 320／360／390 CSS px 视口测量页面横向溢出、元素出框、表格越界与 CJK
斜体。浏览器缺失、进程失败、超时都显式失败，绝不把“未运行”写成通过。
"""

from __future__ import annotations

import html
import json
import posixpath
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

DEFAULT_WIDTHS = (320, 360, 390)
_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")


def _spine_documents(zf: zipfile.ZipFile) -> list[str]:
    container = ET.fromstring(zf.read("META-INF/container.xml"))
    opf_path = next(
        node.attrib["full-path"] for node in container.iter() if node.tag.endswith("}rootfile")
    )
    opf = ET.fromstring(zf.read(opf_path))
    items = {
        node.get("id"): epub_member(opf_path, node.get("href", ""))
        for node in opf.iter()
        if node.tag.endswith("}item")
    }
    return [
        items[node.get("idref")]
        for node in opf.iter()
        if node.tag.endswith("}itemref") and items.get(node.get("idref"))
    ]


def epub_member(owner: str, href: str) -> str:
    if not href:
        return ""
    if href.startswith("/"):
        return href.lstrip("/")
    return posixpath.normpath(posixpath.join(posixpath.dirname(owner), href))


def _safe_extract(zf: zipfile.ZipFile, dest: Path) -> None:
    root = dest.resolve()
    for info in zf.infolist():
        name = info.filename
        if name.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", name):
            raise ValueError(f"EPUB 含绝对路径成员：{name}")
        target = (dest / name).resolve()
        if not target.is_relative_to(root):
            raise ValueError(f"EPUB 成员越界：{name}")
        if ((info.external_attr >> 16) & 0xF000) == 0xA000:
            raise ValueError(f"EPUB 含符号链接成员：{name}")
        if name.endswith("/"):
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, target.open("wb") as dst:
            shutil.copyfileobj(src, dst)


def _harness(documents: list[str], width: int) -> str:
    payload = json.dumps(documents, ensure_ascii=False)
    return f"""<!doctype html>
<meta charset="utf-8">
<title>AEP viewport audit</title>
<body><script>
const documents = {payload};
const width = {width};
const cjk = /[\\u3400-\\u4dbf\\u4e00-\\u9fff\\u3040-\\u30ff\\uac00-\\ud7af]/;
const results = [];
function measure(frame, member) {{
  const doc = frame.contentDocument;
  const win = frame.contentWindow;
  const root = doc.documentElement;
  const client = root.clientWidth;
  const findings = [];
  if (root.scrollWidth > client + 1) {{
    findings.push({{code: 'E_VIEWPORT_OVERFLOW', message: `page scrollWidth=${{root.scrollWidth}} clientWidth=${{client}}`}});
  }}
  for (const el of doc.body.querySelectorAll('*')) {{
    const tag = el.tagName.toLowerCase();
    if (['script', 'style', 'head'].includes(tag)) continue;
    const style = win.getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || el.getClientRects().length === 0) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    if (rect.left < -1 || rect.right > client + 1) {{
      findings.push({{code: 'E_VIEWPORT_OVERFLOW', message: `${{tag}} out of viewport`, tag, class: el.className || '', left: rect.left, right: rect.right, client, text: (el.textContent || '').trim().slice(0, 80)}});
    }}
    if (el.matches('table.data') && rect.right > client + 1) {{
      findings.push({{code: 'E_VIEWPORT_TABLE', message: 'table.data exceeds viewport', left: rect.left, right: rect.right, client}});
    }}
  }}
  for (const el of doc.body.querySelectorAll('em, i')) {{
    if (cjk.test(el.textContent || '')) {{
      findings.push({{code: 'E_VIEWPORT_CJK_EM', message: 'CJK text uses italic emphasis', tag: el.tagName.toLowerCase(), text: (el.textContent || '').trim().slice(0, 80)}});
    }}
  }}
  return {{member, client, scrollWidth: root.scrollWidth, findings}};
}}
async function run() {{
  for (const member of documents) {{
    const frame = document.createElement('iframe');
    frame.style.width = width + 'px';
    frame.style.height = '900px';
    frame.style.border = '0';
    frame.src = encodeURI(member);
    document.body.appendChild(frame);
    await new Promise((resolve) => {{
      frame.onload = () => setTimeout(resolve, 80);
      frame.onerror = () => resolve(null);
    }});
    try {{
      results.push(measure(frame, member));
    }} catch (error) {{
      results.push({{member, findings: [{{code: 'E_VIEWPORT_LOAD', message: String(error)}}]}});
    }}
    frame.remove();
  }}
  const pre = document.createElement('pre');
  pre.id = 'aep-viewport-result';
  pre.textContent = JSON.stringify(results);
  document.body.replaceChildren(pre);
}}
document.addEventListener('DOMContentLoaded', run);
</script>"""


def audit_viewport(
    epub: str | Path,
    *,
    widths: tuple[int, ...] = DEFAULT_WIDTHS,
    chromium: str | None = None,
    timeout: int = 180,
) -> dict[str, Any]:
    """真实渲染并返回视口发现；缺浏览器/失败抛 ``RuntimeError``。"""
    if not widths or any(type(width) is not int or not 240 <= width <= 1024 for width in widths):
        raise ValueError("viewport widths 必须是 240–1024 的整数")
    browser = chromium or shutil.which("chromium") or shutil.which("chromium-browser")
    if not browser:
        raise RuntimeError("未找到 Chromium/Chrome，不能执行 viewport 渲染门")
    findings: list[dict[str, Any]] = []
    documents_scanned = 0
    with tempfile.TemporaryDirectory(prefix="aep-viewport-") as temporary:
        root = Path(temporary)
        try:
            with zipfile.ZipFile(epub) as zf:
                _safe_extract(zf, root)
                documents = _spine_documents(zf)
        except (
            OSError,
            KeyError,
            StopIteration,
            zipfile.BadZipFile,
            ET.ParseError,
            ValueError,
        ) as exc:
            raise RuntimeError(f"viewport 无法读取 EPUB：{exc}") from exc
        if not documents:
            raise RuntimeError("viewport 无法执行：EPUB spine 没有 XHTML 文档")
        for width in widths:
            harness = root / "__aep_viewport__.html"
            harness.write_text(_harness(documents, width), encoding="utf-8")
            try:
                proc = subprocess.run(
                    [
                        browser,
                        "--headless=new",
                        "--no-sandbox",
                        "--disable-gpu",
                        "--allow-file-access-from-files",
                        "--virtual-time-budget=15000",
                        f"--window-size={width},900",
                        "--dump-dom",
                        harness.as_uri(),
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                    timeout=timeout,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise RuntimeError(f"viewport 浏览器执行失败（{width}px）：{exc}") from exc
            if proc.returncode != 0:
                raise RuntimeError(
                    f"viewport 浏览器退出 {proc.returncode}（{width}px）：{proc.stderr[-500:]}"
                )
            match = re.search(r'<pre id="aep-viewport-result">(.*?)</pre>', proc.stdout, re.DOTALL)
            if not match:
                raise RuntimeError(f"viewport harness 未产出结果（{width}px）")
            try:
                rows = json.loads(html.unescape(match.group(1)))
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"viewport harness 结果不是 JSON（{width}px）：{exc}") from exc
            if not isinstance(rows, list):
                raise RuntimeError(f"viewport harness 结果不是数组（{width}px）")
            for row in rows:
                if not isinstance(row, dict):
                    continue
                documents_scanned += 1
                for item in row.get("findings") or []:
                    findings.append({"width": width, "member": row.get("member", ""), **item})
    return {
        "ok": not findings,
        "widths": list(widths),
        "documents_scanned": documents_scanned,
        "findings": findings,
    }
