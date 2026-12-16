# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""G0 零 token 静态校验（纯函数，翻译后立即、离线、确定性）。

输入来自 ``translation/align/<id>.jsonl``、``structured/<id>.md`` 与 ``analysis/glossary.csv``。
G0 不烧 token、不出"裁决"，只出确定性告警，作为 G1 的输入线索。

**接线状态**：``g0_unit_flags``（import 与 g0 命令的唯一入口）当前执行六类检查——
align（对照表完整性）/ length（长度比，advisory）/ terminology（术语命中）/
marker（插入标记守恒）/ footnote（脚注标记守恒，含 pandoc 与数字式两种表示）/
heading（标题层级守恒，structured 与 translation 逐层计数对账）。
本模块其余函数（段落块、断字符修复、排印讹误、
标点规范化）是历史实践提炼的纯函数工具，供 agent 审校时人工比对使用，
尚未接入自动校验（后续扩展点）。

历史实践提炼（docs/quality-lessons.md + 旧真实案例）：
- 插入元素标记数量守恒（``{fig:NNN}`` 32/32）；
- 注码/脚注引用守恒（1:1）；
- h1/h2 层级数量与源文一致；
- 段落块数量 1:1（允许页断残句合并的合理差异）；
- 断字符修复（AlphaBeta→Alpha-Beta、GammaDelta→Gamma-Delta、19491955→1949-1955）；
- 排印讹误按先例修正（IDG→IDF、19487→1948）；
- 标点规范化（«»→《》、""→「」、...→…）；
- 术语命中（glossary source 出现时译文须含 target）。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from hashlib import sha256
from typing import Any

from auto_common.markdown import inline_code_chunks, markdown_chunks

from ..glossary import (
    Glossary,
    count_source_occurrences,
    count_target_occurrences,
    normalize,
    terminology_hits,
)
from ..glossary.csv_io import TerminologyExemption
from .fidelity import content_blocks, is_heading_only
from .models import G0Flag  # 数据模型归 models（C 组：消除 g0↔fidelity 双向依赖）

# 插入元素标记，如 {fig:NNN}、{table:NNN}
_MARKER_RE = re.compile(r"\{\w+:\d+\}")
_ATX_HEADING_ROW = re.compile(r"^#{1,6}[ \t]+\S")

# 近似脚注注码：**句末**标点后紧跟 1~3 位数字（排除小数如 3.14）。
# 只认句末标点（. ! ? … 。 ！ ？）；引证里的冒号/分号/逗号（如 1992:110、「；1 公顷」）
# 不是注码，否则会把统计数字误判为脚注标记而触发守恒硬缺陷。
# 另排除紧跟百分号的数字（回归 issue #3）：「。46%的机车」是统计数字而非注码。
# 中文译文的注码后可以直接跟下一句；数量短语由 _MEASURE_AFTER_RE 排除。
# 再排除**枚举号位**（回归 #8）：数字后紧跟 `.`/`)`/`）`/`、`/`]` 时是列表序号
# （「结婚礼。1. 订婚」「正文。2) 婚礼」），不是注码。
# 句末标点类还含 **CJK 闭合引号/括号**（回归 issue #29）：中文排版把句末点放在引号内、
# 闭合引号在句末点之后（『……生产。』33），注号因此紧跟 `』`/`」` 而非 `。`；只认
# `[.!?…。！？]` 会让译文侧少数十几个注码，在源侧可数偏多的单元上误报脚注不守恒。
# 这些字符在英文源侧不出现，故只放宽译文侧计数、不影响源侧。
_FOOTNOTE_REF_RE = re.compile(r"(?<!\d)[.!?…。！？』」】〕](\d{1,3})(?!\d)(?![%％])(?![.)）、\]])")

# 缩写点（回归 #8）：`стр.66` `п.5` `ст.3` `гл.2` `рис.3` `20.Х.77` 这类页码/条款引用，
# 点号属于缩写词而非句末，后随数字不是注码。
_ABBREV_BEFORE_RE = re.compile(r"([^\W\d_]{1,5}|№)\s*$", re.UNICODE)
_ABBREV_STEMS = frozenset(
    {
        "стр",
        "с",
        "п",
        "ст",
        "стp",
        "гл",
        "рис",
        "табл",
        "см",
        "ср",
        "т",
        "тт",
        "др",
        "им",
        "проф",
        "акад",
        "сб",
        "изд",
        "ред",
        "н",
        "n",
        "no",
        "p",
        "pp",
        "fig",
        "ch",
        "vol",
        "ed",
        "jan",
        "feb",
        "mar",
        "apr",
        "jun",
        "jul",
        "aug",
        "sep",
        "oct",
        "nov",
        "dec",
    }
)


# 中文词：缩写启发式不适用（CJK 无「点号缩写」；「正文。1」是真注码）
_CJK_CHARS_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")


def _is_abbrev_dot(text: str, dot_index: int) -> bool:
    """排除非 CJK 缩写点；引号、连续句末点不能作为 OCR 噪声免计证据。"""
    m = _ABBREV_BEFORE_RE.search(text[:dot_index])
    if not m:
        return False
    token = m.group(1)
    if _CJK_CHARS_RE.search(token):
        return False
    # 大写罗马数字（World War II.5）是正文词，不是缩写点；仅限 2+ 字母，
    # 避免把单字母姓名缩写 J. 的规则放松。
    if re.fullmatch(r"[IVXLCDM]{2,}", token):
        return False
    token = token.lower()
    return token in _ABBREV_STEMS or len(token) <= 2


# pandoc 脚注标记：[^label] 引用与 [^label]: 定义 统一计数
_FN_PANDOC_RE = re.compile(r"\[\^[^\]\s]+\]")
# pandoc 脚注定义行（行首 [^label]:）——与正文引用分开统计（issue #34）
_FN_PANDOC_DEF_RE = re.compile(r"(?m)^\s*\[\^[^\]\s]+\]:")

# 上标注码（issue #34）：PDF 文字层把注码排成上标时，注码紧贴前一 token，
# 前一字符是收尾标点（右括号/引号/逗号/分号/冒号）而非句末标点。
# 集合取舍：ASCII 按 issue 建议 `) . , ; : " ” ’ ]`；译文侧补**全角收尾括号**
# `）」』】〕`、**全角冒号** `：` 与**全角逗号** `，`（现场实测：`击打囚犯，39 一些监工`
# 的 `，39` 是真注码）。此正则仅供 `footnote_numbers` 集合提取（advisory 差集判据），
# 不进守恒硬门——计数式放宽会造成两侧形态不对称而误报（见 count_footnote_refs 注释）。
_FOOTNOTE_SUPER_RE = re.compile(
    r"([)\]}"
    r"”’\"'"
    r".．,，;:："
    r"）」』】〕"
    r"])(\d{1,3})(?!\d)(?![\u4e00-\u9fff%％])(?![.)）、\]])(?=\s|$)"
)

# 括号式注号：〔240〕/ [240]（译文侧现场把注文写成「〔240〕 注文」，方头括号包裹）
_FOOTNOTE_BRACKET_RE = re.compile(r"[〔\[](\d{1,3})[〕\]]")

_HEADING_RE = re.compile(r"^(#{1,6})[ \t]+", re.MULTILINE)

# 常见排印讹误先例（源文勘误，来自旧真实案例）
_DEFAULT_CORRECTIONS: dict[str, str] = {
    "IDG": "IDF",
    "19487": "1948",
    "67 December": "6-7 December",
}

# OUP 等版权残句特征（构建/审校时统一剔除）
_COPYRIGHT_MARKERS = (
    "All rights reserved",
    "First published",
    "Printed in",
    "Library of Congress Cataloging",
    "British Library Cataloguing",
)


def count_markers(text: str, pattern: re.Pattern[str] = _MARKER_RE) -> int:
    """统计插入元素标记（{fig:NNN} 等）数量。"""
    return len(pattern.findall(text or ""))


def markers_conserved(src: str, tgt: str, pattern: re.Pattern[str] = _MARKER_RE) -> bool:
    """标记数量守恒：源与译的标记数一致。"""
    return count_markers(src, pattern) == count_markers(tgt, pattern)


# 量词/单位白名单（回归 #22）：句末点后「数字 +（可含空格）+ 量词」是中文日期/时刻/
# 口径/计量写法（`。3 月` `。10 时` `。50 口径` `。5 年`），不是注码。源英文无此形态，
# 故只影响译文侧误报。
_MEASURE_AFTER_RE = re.compile(
    r"\s*(?:世纪|年代|公里|千米|厘米|毫米|口径|月|日|时|分|秒|年|个|条|名|吨|米|发|位|页|章|节|周|天|号|十|百|千|万|亿|兆)"
)


def _is_measure_ref(text: str, end_index: int) -> bool:
    """数字后紧跟量词/单位（中文日期、时刻、口径等）→ 非注码（回归 #22）。"""
    return bool(_MEASURE_AFTER_RE.match(text, end_index))


def _is_leader_page(text: str, number_start: int, end: int, *, toc_like: bool = False) -> bool:
    """长点引导线后的行尾页码；宽松形态只在目录/索引单元启用。

    4+ 点状字形在任何单元都足够像目录引导线（正文罕见）；3 点引导线与
    罗马章节号（``XII.551``）只用于 toc/index，否则会把正文里的
    ``He hesitated ...1`` / ``World War II.5`` 误豁免成目录页码。
    """
    prefix = text[text.rfind("\n", 0, number_start) + 1 : number_start]
    if not re.match(r"[ \t]*(?:\r?\n|$)", text[end:]):
        return False
    tail = r"[ \t]*$" if text[number_start : number_start + 1] == "[" else "$"
    if re.search(r"[.．·…]{4,}" + tail, prefix):
        return True
    if not toc_like:
        return False
    if re.search(r"(?<=\s)[.．·…]{3,}" + tail, prefix):
        return True
    return bool(re.search(r"\b[IVXLCDM]{1,7}[.．][ \t]*$", prefix))


def count_footnote_refs(text: str, *, toc_like: bool = False) -> int:
    """统计句末注码（脚注引用）数量（PDF 文字层数字式注码）。

    排除三类误报：① 缩写点后的数字（现场报告 #8）——``(стр.66)`` ``на стр.168``
    ``с.859`` ``гл.2`` ``20.Х.77`` 属页码/条款引用；② 枚举号位——``结婚礼。1. 订婚``
    的 ``1`` 后紧跟 `.`/`)`/`）`/`、`，是列表序号；③ 量词/单位前的数字（回归 #19）——
    ``。3 月`` ``。10 时`` ``。50 口径`` 是日期/时刻/口径写法。

    守恒门（``footnote``）保持本口径不变：它要求**译文侧不少于源侧**，计数式放宽
    会引入形态不对称（issue #34 实测：真实书源侧 +283 / 译文侧 +155，产出 133 条
    负余量误报）。上标/括号等更宽的形态由 :func:`footnote_numbers` 与
    ``footnote_suspect`` advisory 检查负责，待 N 阶段身份契约落地后再进硬门。
    """
    text = text or ""
    return sum(
        1
        for m in _FOOTNOTE_REF_RE.finditer(text)
        if not _is_abbrev_dot(text, m.start())
        and not _is_measure_ref(text, m.end())
        and not _is_leader_page(text, m.start(1), m.end(), toc_like=toc_like)
    )


def _sentence_end_numbers(text: str, *, toc_like: bool = False) -> set[int]:
    """仅句末式注号（与 ``count_footnote_refs`` 同口径），用于判定上标盲区。"""
    out: set[int] = set()
    for m in _FOOTNOTE_REF_RE.finditer(text or ""):
        if (
            not _is_abbrev_dot(text, m.start())
            and not _is_measure_ref(text, m.end())
            and not _is_leader_page(text, m.start(1), m.end(), toc_like=toc_like)
        ):
            out.add(int(m.group(1)))
    return out


def footnote_numbers(text: str, *, toc_like: bool = False) -> set[int]:
    """提取文本里的**注号集合**（句末式 ∪ 上标式 ∪ 括号式），用于缺失核证（issue #34）。

    与 :func:`count_footnote_refs` 的区别：本函数只服务于 ``footnote_suspect``
    advisory 检查（集合差集：源侧有而译文侧没有的注号），**不参与守恒硬门**。
    接受更宽的形态（``(X)14``、``organigram:46``、``，23``、``〔240〕``），
    因为差集判据对「多识别」有容忍度（译文侧多识别只会少报，不会误报），
    而「少识别」正是要修的问题。

    受约束判据（负对照见 tests/test_review.py）：紧贴收尾标点（``)"'.”’,;:：）」』】〕``）、
    数字后接空白或行尾、``.``/``,`` 前一位不得是数字（小数/千分位）、复用缩写点与
    量词排除；括号式 ``〔N〕``/``[N]``；首位为 0 的数字串（``000`` 千分位/占位）丢弃。
    """
    text = text or ""
    out: set[int] = set()
    for m in _FOOTNOTE_REF_RE.finditer(text):
        if (
            not _is_abbrev_dot(text, m.start())
            and not _is_measure_ref(text, m.end())
            and not _is_leader_page(text, m.start(1), m.end(), toc_like=toc_like)
        ):
            out.add(int(m.group(1)))
    for m in _FOOTNOTE_SUPER_RE.finditer(text):
        if _is_leader_page(text, m.start(2), m.end(), toc_like=toc_like):
            continue
        punct_pos = m.start(1)
        punct = m.group(1)
        if punct in ".．,," and punct_pos > 0 and text[punct_pos - 1].isdigit():
            continue  # 小数（3.14）或千分位（125,000）
        if punct == "." and _is_abbrev_dot(text, punct_pos):
            continue  # 缩写点（стр.66 / рис.3）
        if _is_measure_ref(text, m.end(2)):
            continue  # 量词/单位（5 年）
        token = m.group(2)
        if token.startswith("0"):
            continue  # 前导零（’000 千分位刻度）不是注号
        out.add(int(token))
    for m in _FOOTNOTE_BRACKET_RE.finditer(text):
        if _is_leader_page(text, m.start(), m.end(), toc_like=toc_like):
            continue
        token = m.group(1)
        if token.startswith("0"):
            continue  # 000 之类占位/千分位残片
        out.add(int(token))
    return out


_BACKNOTE_LINE_RE = re.compile(
    r"(?m)^[ \t]*(?:\[\^(\d{1,3})\]:|(\d{1,3})(?=[ \t.、)．]|\\\.)|[〔[](\d{1,3})[〕\]])"
)


def backnote_numbers(text: str) -> set[int]:
    """提取 back-notes 单元的注号集合（行首编号段、pandoc 定义、行首括号号）。

    集中排版的注文常以 ``14 Author…`` / ``14. Author…`` 开头，正文句末正则看不见；
    只认注文行首，避免把注文正文提到的年份/数字当成注号。本函数仅在
    ``unit_kind=notes`` 的全集交叉校验中使用，不放开普通正文计数门。
    """
    out: set[int] = set()
    for match in _BACKNOTE_LINE_RE.finditer(text or ""):
        token = match.group(1) or match.group(2) or match.group(3)
        if token and not token.startswith("0"):
            out.add(int(token))
    return out


def count_footnote_defs(text: str) -> int:
    """统计 pandoc 脚注**定义**行数（``[^label]: 文本``）——与正文引用分开统计。"""
    return len(_FN_PANDOC_DEF_RE.findall(text or ""))


def count_footnote_marks(text: str) -> int:
    """统计明确的 pandoc 引用和定义；普通上标可能是数学指数，不抵扣注释。"""
    return len(_FN_PANDOC_RE.findall(text or ""))


def count_heading_levels(text: str) -> dict[int, int]:
    """统计各标题层级（h1~h6）数量。"""
    levels: dict[int, int] = {}
    for kind, chunk in markdown_chunks(text or ""):
        if kind == "text":
            for match in _HEADING_RE.finditer(chunk):
                level = len(match.group(1))
                levels[level] = levels.get(level, 0) + 1
    return levels


def count_paragraph_blocks(text: str) -> int:
    """统计段落块数量（按空行分隔）。"""
    parts = re.split(r"\n\s*\n", (text or "").strip("\n"))
    return len([p for p in parts if p.strip()])


# ── 语言一致性（T12-1）───────────────────────────────────────────────────
# 源译文**逐字相同**＝原文没被翻译。判据只看**正文行**：标题、图注、链接、
# 注码定位行、页码等页面家具按体例保留原文，不在本门内。
LANGUAGE_MIN_CHARS = 20  # 归一化后短于该长度的行不判（单字母页眉、页码、短题）
_MARKDOWN_LINK_ONLY = re.compile(r"^\s*!?\[[^\]]*\]\([^)]*\)\s*$")
# 页面家具行：Pandoc 围栏、属性锚点、图片、链接、注标记行
_FURNITURE_LINE = re.compile(
    r"^\s*(?:::.*|\[\]\{[^}]*\}|\[!?\[[^\]]*\]\([^)]*\)\]|\!\[[^\]]*\]\([^)]*\)"
    r"|\[[^\]]*\]\([^)]*\))$"
)
# 行首的属性锚点（`[]{#id}`）——判页面家具前先剥掉
_ANCHOR_PREFIX = re.compile(r"\[\]\{[^}]*\}")
_HEADING_LINE = re.compile(r"^\s{0,3}#{1,6}\s")
_IMAGE_ONLY = re.compile(r"^\s*!?\[[^\]]*\]\([^)]*\)\s*$")
_NOTE_MARKER = re.compile(r"\[\^[^\]\s]+\]")
_CJK = re.compile(r"[㐀-鿿豈-﫿]")


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _language_prose(src: str) -> str:
    """去除独立家具和代码，不因内嵌标记丢弃正文。"""
    prose: list[str] = []
    for kind, chunk in markdown_chunks(src or ""):
        if kind != "text":
            continue  # 代码是必须保真的字面量，不是待译正文
        chunk = "".join(part for code, part in inline_code_chunks(chunk) if not code)
        for line in chunk.splitlines():
            if _HEADING_LINE.match(line):
                continue  # 只剔除标题行，不豁免同块的后续正文
            line = _NOTE_MARKER.sub("", _ANCHOR_PREFIX.sub("", line)).strip()
            if line and not _FURNITURE_LINE.fullmatch(line):
                prose.append(line)
    return "\n".join(prose)


def language_identical(src: str, tgt: str, *, target_language: str = "zh-CN") -> bool:
    """原样复制的待核证信号；不是语义漏译证明，默认目标语言为中文。"""
    s = _norm_ws(src)
    if not s or s != _norm_ws(tgt) or len(s) < LANGUAGE_MIN_CHARS:
        return False
    prose = _language_prose(src)
    if target_language.lower().startswith("zh"):
        # 家具中的汉字不能豁免正文；少量汉字同样不能掩盖整段未译的外语。
        letters = [c for c in prose if c.isalpha()]
        cjk = len(_CJK.findall(prose))
        if letters and cjk / len(letters) >= 0.5:
            return False
    # 纯页码/页眉类（无字母的短行）不在门内
    return any(char.isalpha() for char in prose)


# ── 交付审计（S1.1）：translation md ↔ align tgt 全文一致性 ────────────────

# 标题行（h1/h2：build 的 h1 来自 publication title，不在 align 行内）
_HEADING_LINE = re.compile(r"(?m)^ {0,3}#{1,6}[ \t]+.*$")
# 脚注定义前缀（[^label]:）
_FN_DEF_PREFIX = re.compile(r"\[\^[^\]]+\]:")


def _drift_norm(text: str) -> str:
    """仅归一化正文语法；围栏及行内代码中的标题/脚注都是受保护的字面内容。"""
    parts: list[str] = []
    for kind, chunk in markdown_chunks(text or ""):
        if kind != "text":
            parts.append(chunk)
            continue
        for is_code, part in inline_code_chunks(_HEADING_LINE.sub("", chunk)):
            if not is_code:
                part = _FN_DEF_PREFIX.sub("", part)
                part = _FN_PANDOC_RE.sub("", part)
                part = _MARKER_RE.sub("", part)
            parts.append(part)
    return re.sub(r"\s+", "", "".join(parts))


def _strip_def_blocks(text: str) -> str:
    """整段剔除脚注定义块（定义行 + 其非空续行）——align 不含定义行时的容错模式。"""
    out: list[str] = []
    for kind, chunk in markdown_chunks(text or ""):
        if kind != "text":
            out.append(chunk)
            continue
        in_def = False
        for line in chunk.splitlines(keepends=True):
            if _FN_DEF_PREFIX.match(line.lstrip()):
                in_def = True
                continue
            if in_def:
                if line.strip():
                    continue
                in_def = False
            out.append(line)
    return "".join(out)


def _align_compare_input(
    md_text: str, rows: list[dict[str, Any]], title: str | None
) -> tuple[str, list[dict[str, Any]]]:
    """漂移比对与块身份推导共用同一输入：标题容错行、脚注定义整块容错。"""
    ordered = sorted(rows, key=lambda r: int(r.get("seq") or 0))
    if title:
        tn = _drift_norm(title)
        if tn:
            for idx, r in enumerate(ordered):
                if tn in (
                    _drift_norm(str(r.get("tgt") or "")),
                    _drift_norm(str(r.get("src") or "")),
                ):
                    ordered.pop(idx)
                    break
    ordered = [
        row
        for row in ordered
        if not any(
            _ATX_HEADING_ROW.match(str(row.get(side) or "").lstrip()) is not None
            for side in ("src", "tgt")
        )
    ]
    align_has_defs = any(_FN_DEF_PREFIX.match(str(r.get("tgt") or "").lstrip()) for r in ordered)
    return (md_text if align_has_defs else _strip_def_blocks(md_text)), ordered


def align_block_spans(
    md_text: str, rows: list[dict[str, Any]], *, title: str | None = None
) -> tuple[list[dict[str, Any]], list[str]]:
    """按漂移比对的同一输入推导块区间（import 登记基线用）。"""
    from .blocks import block_spans

    md_input, ordered = _align_compare_input(md_text, rows, title)
    return block_spans(md_input, ordered)


def align_structure_status(
    md_text: str,
    rows: list[dict[str, Any]],
    baseline: str | None,
    *,
    title: str | None = None,
) -> tuple[str, str | None]:
    """块边界身份对账（B2）：``ok`` / ``changed`` / ``unknown``。

    全文归一化相等时块仍可能被合并、拆分或换块；有登记基线就必须比对基线。
    无基线（历史工作区）或块↔句映射有歧义时返回 ``unknown``，不推测曾经有几段。
    """
    from .blocks import block_spans, structure_digest

    md_input, ordered = _align_compare_input(md_text, rows, title)
    spans, issues = block_spans(md_input, ordered)
    if issues:
        return "unknown", "块身份无法确定：" + "；".join(issues[:3])
    if not baseline:
        return "unknown", None
    current = structure_digest(spans)
    if current == baseline:
        return "ok", None
    return (
        "changed",
        f"块边界与登记基线不一致（当前 {len(spans)} 块；"
        f"基线 {baseline[:12]} / 当前 {current[:12]}；拆并句后须 import 重新登记）",
    )


def md_align_drift(
    md_text: str, rows: list[dict[str, Any]], *, title: str | None = None
) -> list[str]:
    """translation md ↔ align tgt 全文一致性（交付审计 S1.1，纯函数）。

    ``translation/<rel>.md`` 是 build 的输入，``align/<id>.jsonl`` 是 import 校验的
    基准，二者由同一翻译动作产生：归一化（去标题行/脚注定义/标记/空白）后应完全
    一致。不一致 = 一侧缺内容——真实案例：md 丢 38 处图片引用段与部分脚注，align
    完整，工具守恒（align 级）全过，缺陷直达成品。

    容错：``title`` 非空时剔除与单元标题对应的一条 align 行（align 常含标题行，
    而 md 的标题由 build 从单元 title 渲染）；align 不含脚注定义行时，md 侧定义块
    整段忽略（「align 只收句级正文」的约定）；align 含定义行时严格比对定义文本。

    返回差异摘要列表（空列表 = 一致）。只描述「哪侧缺内容」，不改文本。块边界
    变化由 :func:`align_structure_status` 按登记基线另查（全文相等时本函数无告警）。
    """
    md_input, ordered = _align_compare_input(md_text, rows, title)
    md_norm = _drift_norm(md_input)
    # 按行拼接（而不是无分隔 `"".join`）：`_HEADING_LINE` 是逐行正则，若拼接串里没有
    # 换行，位于串首的 `## ` 标题行会把**整串**吃掉 → 误报「align 0 字符」并阻断
    # import（回归 #8：单元内首段是 `## ` 小标题时必现）。
    tgt_norm = _drift_norm("\n".join(str(r.get("tgt") or "") for r in ordered))
    if md_norm == tgt_norm:
        return []
    missing_in_md = [
        str(r.get("seq"))
        for r in ordered
        if _drift_norm(str(r.get("tgt") or ""))
        and _drift_norm(str(r.get("tgt") or "")) not in md_norm
    ]
    md_blocks = content_blocks(md_input)
    missing_in_align = [
        b[:40] for b in md_blocks if _drift_norm(b) and _drift_norm(b) not in tgt_norm
    ]
    parts = [
        f"translation md 与 align tgt 不一致（md {len(md_norm)} 字符 / align {len(tgt_norm)} 字符）"
    ]
    if missing_in_md:
        parts.append(
            f"align 有而 md 缺 {len(missing_in_md)} 处（seq={','.join(missing_in_md[:8])}）"
        )
    if missing_in_align:
        parts.append(
            f"md 有而 align 缺 {len(missing_in_align)} 处（{'；'.join(missing_in_align[:3])}）"
        )
    if not missing_in_md and not missing_in_align:
        parts.append("差异为顺序或重复（非缺内容），请以 align 为准核对")
    return ["；".join(parts)]


def length_ratio(src: str, tgt: str) -> float:
    """译文/源文长度比；空源文返回 0。"""
    s = len((src or "").strip())
    if s == 0:
        return 0.0
    return len((tgt or "").strip()) / s


# 长度比检查的源文长度下限（字符数）：短源行上比值是纯噪声（issue #39）。
# 现场：zh 目标、en 源，`Chapter One`→`第一章`（0.27）、`A Note on Suicide`→
# `自杀论札记`（0.29）等合法短标题距阈值仅 0.01 即翻转判定；289 条告警全部误报。
# 真漏译仍由两条硬信号兜住：译文为空（不看源长）与长源行比值过低。
MIN_SRC_CHARS = 20


def repair_missing_hyphens(text: str) -> str:
    """修复缺失的连字符/连接号（AlphaBeta→Alpha-Beta、19491955→1949-1955 等）。

    规则：两个字母之间、或相邻两段 4 位年份之间缺连字符时补上。
    """
    out = text or ""
    # 字母-字母：AlphaBeta / GammaDelta
    out = re.sub(r"(?<=[a-z])(?=[A-Z][a-z])", "-", out)
    # 年份粘连：19491955 → 1949-1955
    out = re.sub(r"(?<=\d{4})(?=\d{4})", "-", out)
    return out


def apply_corrections(text: str, corrections: dict[str, str] | None = None) -> str:
    """按先例修正排印讹误（IDG→IDF 等），返回 (修正后文本, 命中的修正项)。"""
    mapping = {**(_DEFAULT_CORRECTIONS if corrections is None else corrections)}
    out = text or ""
    for wrong, right in mapping.items():
        out = out.replace(wrong, right)
    return out


def detect_corrections(
    text: str, corrections: dict[str, str] | None = None
) -> list[tuple[str, str]]:
    """检测文本命中的已知排印讹误（源文勘误线索；纯函数，不改文本）。"""
    mapping = {**(_DEFAULT_CORRECTIONS if corrections is None else corrections)}
    return [(wrong, right) for wrong, right in mapping.items() if wrong in (text or "")]


def annotate_correction_notes(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按句 src 命中的勘误先例给 align 行补 note 前缀（``corr:wrong→right``）。

    留痕源错修正：溯源时区分「译错」与「源错按先例修正」。不改 src/tgt 文本。
    """
    out: list[dict[str, Any]] = []
    for row in rows:
        hits = detect_corrections(row.get("src") or "")
        if hits:
            prefix = "corr:" + ",".join(f"{w}→{r}" for w, r in hits)
            note = row.get("note")
            row = {**row, "note": f"{prefix};{note}" if note else prefix}
        out.append(row)
    return out


def strip_copyright_boilerplate(lines: list[str]) -> list[str]:
    """剔除版权残句（从含版权特征的连续块开始截断到末尾）。"""
    text = "\n".join(lines)
    for marker in _COPYRIGHT_MARKERS:
        idx = text.find(marker)
        if idx != -1:
            # 截断自该版权块起始行
            head = text[:idx].rstrip("\n")
            return head.split("\n") if head else []
    return lines


def normalize_punctuation(text: str, lang: str = "zh-CN") -> str:
    """标点规范化：«»→《》、""→「」、...→…（纯函数，目标语言为中文时）。"""
    t = (text or "").replace("«", "《").replace("»", "》").replace("...", "…")
    if lang not in ("zh-CN", "zh-TW", "ja"):
        return t
    out: list[str] = []
    open_stack: list[str] = []
    for ch in t:
        if ch == '"':
            if open_stack:
                out.append(open_stack.pop())
            else:
                open_stack.append("」")
                out.append("「")
        else:
            out.append(ch)
    while open_stack:
        out.append(open_stack.pop())
    return "".join(out)


def check_alignment(rows: list[dict[str, Any]]) -> list[G0Flag]:
    """对照表完整性：seq 连续 1..N 无缺号无重复、每行 src/tgt 非空。"""
    flags: list[G0Flag] = []
    seqs = [r.get("seq") for r in rows]
    if not seqs:
        flags.append(G0Flag("align", "对照表为空"))
        return flags
    if seqs != list(range(1, len(rows) + 1)):
        flags.append(G0Flag("align", "seq 不连续", {"seqs": seqs}))
    empty_src = [r["seq"] for r in rows if not (r.get("src") or "").strip()]
    empty_tgt = [r["seq"] for r in rows if not (r.get("tgt") or "").strip()]
    if empty_src:
        flags.append(G0Flag("align", "存在空原文", {"seq": empty_src}))
    if empty_tgt:
        flags.append(G0Flag("align", "存在空译文", {"seq": empty_tgt}))
    return flags


def g0_unit_flags(
    rows: list[dict[str, Any]],
    glossary: Glossary,
    *,
    too_short: float = 0.30,
    too_long: float = 3.0,
    min_src_chars: int = MIN_SRC_CHARS,
    structured_md: str | None = None,
    translation_md: str | None = None,
    exempt_sources: Mapping[str, str] | None = None,
    exemptions: Sequence[TerminologyExemption] | None = None,
    unit_id: str = "",
    language_exempt: Sequence[tuple[Any, str]] | None = None,
    target_language: str = "zh-CN",
    source_language: str = "auto",
    registered_note_numbers: set[int] | None = None,
    registered_note_refs: Mapping[int, str] | None = None,
    unit_kind: str = "",
) -> list[G0Flag]:
    """对一个单元执行全部 G0 检查，返回告警列表。

    检查项：align（对照表完整性）/ length（长度比，advisory）/ language（语言
    一致性，**硬缺陷**）/ terminology（术语命中）/ marker（插入标记守恒）/
    footnote（脚注标记守恒）/ heading（标题层级守恒）。守恒类做**单元级总量比对**
    而非行级——拆句/并句会把标记挪到相邻行，总量守恒恰好对应「一个都不能丢」
    且不误报。

    ``length`` 的**短源保护**（issue #39）：源文去空白后不足 ``min_src_chars`` 个
    字符时不做比值判定（含上界），因为短行上比值不携带信息（1 个字符的差就能翻转
    判定）。两条真正重要的信号不受影响：**译文为空**（不看源长）与**长源行**的
    比值越界。告警 data 带 ``src_len``/``tgt_len`` 长度上下文，便于 agent 复核。

    ``language``（T12-1）：源译文**归一化后逐字相同**＝原文没被翻译 → **硬缺陷**
    （import 阻断）。只对**正文行**成立（标题/图注/链接/注码定位行/页码等页面
    家具按体例保留原文，不在本门内）；``language_exempt`` 是**可核证的人工豁免**
    （``preprocessing/style_exemptions.csv``：``unit,pattern,style_ref,reason``，
    pattern 为正则，空 = 整单元），命中时降为 advisory ``language_exempt``
    **照样报出**，不阻断放行也不从报告里消失。

    ``footnote``（issue #34）：**守恒门保持句末式口径**（译文侧不得少于源侧）；
    告警 data 分开给出 ``*_refs``（正文引用）与 ``*_defs``（pandoc 定义行）与
    ``*_marks``（pandoc 标记总数），丢引用还是丢定义可见。更宽的注码形态
    （``(X)14``、``organigram:46``、``，23``、``〔240〕``）由 **advisory**
    ``footnote_suspect`` 以**集合差集**报出（源侧有而译文侧没有的注号 + 行级样本），
    供 agent 逐条核证——计数式放宽会在真实书造成形态不对称误报（实测 133 条负余量），
    故不进计数硬门。已登记注号另由 ``footnote_range`` 阻断：普通单元查上标盲区，
    ``unit_kind=notes`` 查 back-notes 登记注号全集；无登记时保持 advisory。

    ``structured_md`` 非空时追加**源保真（fidelity）双向检查**（见 fidelity.py）：
    前向缺块=advisory、反向 src 失配=硬缺陷（import 阻断）。
    ``structured_md`` 与 ``translation_md`` 同时给出时执行**标题守恒**（issue #12）：
    逐层（h1~h6）计数对账——丢标题/换级（``##``→``###``）/补标题均报
    ``heading``（真实缺陷：目录节点在成品中丢失或错位）。

    ``exempt_sources`` 是**本单元**的术语门豁免表 ``{术语 source: 理由}``，来自
    ``preprocessing/terminology_exemptions.csv``（见
    ``glossary.csv_io.load_terminology_exemptions``）：文献著录体例内按体例保留
    德文时，命中降为 advisory ``terminology_exempt`` **照样报出**，
    不阻断放行也不从报告里消失。
    """
    toc_like = unit_kind in {"toc", "index"}

    exempt_sources = exempt_sources or {}
    exemption_rows = list(exemptions or [])
    language_exempt = list(language_exempt or [])
    heading_only = not rows and is_heading_only(structured_md) and is_heading_only(translation_md)
    flags = [] if heading_only else list(check_alignment(rows))
    sum_marker_src = sum_marker_tgt = 0
    sum_fn_src = sum_fn_tgt = 0
    # 引用与定义分开累计（issue #34）：refs=正文注码（句末式∪上标式），defs=pandoc
    # 定义行，marks=pandoc 标记总数（引用+定义）。守恒比较仍用 refs+marks（拆句只挪
    # 位置不改总量），但告警 data 带分解，丢的是引用还是定义一眼可见。
    fn = {
        "src_refs": 0,
        "tgt_refs": 0,
        "src_defs": 0,
        "tgt_defs": 0,
        "src_marks": 0,
        "tgt_marks": 0,
    }
    # 注号集合（issue #34）：单元级并集 + 行级样本，用于 footnote_suspect 差集 advisory
    fn_numbers_src: set[int] = set()
    fn_numbers_tgt: set[int] = set()
    row_numbers: list[tuple[Any, set[int], set[int]]] = []
    for r in rows:
        src = r.get("src") or ""
        tgt = r.get("tgt") or ""
        seq = r.get("seq")
        src_len = len(src.strip())
        tgt_len = len(tgt.strip())
        if not tgt.strip():
            flags.append(
                G0Flag(
                    "length",
                    "译文为空",
                    {"seq": seq, "src_len": src_len, "tgt_len": 0},
                )
            )
        elif src_len >= min_src_chars:
            ratio = length_ratio(src, tgt)
            context = {"seq": seq, "src_len": src_len, "tgt_len": tgt_len}
            if ratio < too_short:
                flags.append(
                    G0Flag(
                        "length",
                        "长度比过低（疑漏译）",
                        {**context, "ratio": ratio},
                        blocking=False,
                    )
                )
            elif ratio > too_long:
                flags.append(
                    G0Flag(
                        "length",
                        "长度比过高（疑失控）",
                        {**context, "ratio": ratio},
                        blocking=False,
                    )
                )
        # 独立于 0.30 比值告警的严重短译待核证门：长正文仅剩极少字母/汉字。
        # 不声称语义漏译；代码/标题家具不在范围，整单元空正则不能豁免此门。
        source_letters = sum(c.isalpha() for c in _language_prose(src))
        target_letters = sum(c.isalpha() for c in _language_prose(tgt))
        if source_letters >= 80 and tgt.strip() and target_letters <= 4:
            evidence = next(
                (
                    why
                    for pattern, why in language_exempt
                    if pattern.pattern and pattern.search(src)
                ),
                "",
            )
            flags.append(
                G0Flag(
                    "length_review_exempt" if evidence else "length_review",
                    f"长正文译文极短，须回源核证{('：' + evidence) if evidence else ''}",
                    {
                        "seq": seq,
                        "src_letters": source_letters,
                        "tgt_letters": target_letters,
                        "reason": evidence,
                    },
                    blocking=not bool(evidence),
                )
            )
        for hit in terminology_hits(src, tgt, glossary):
            legacy_rows = [
                row
                for row in exemption_rows
                if row.unit == unit_id and row.source == hit.source and not row.located
            ]
            if legacy_rows:
                flags.append(
                    G0Flag(
                        "terminology_exempt",
                        f"术语 {hit.source} 已按体例豁免（{hit.expected}）：{legacy_rows[0].reason}",
                        {
                            "seq": seq,
                            "note_id": r.get("note_id"),
                            "source": hit.source,
                            "expected": hit.expected,
                            "reason": legacy_rows[0].reason,
                            "scope": "unit",
                        },
                        blocking=False,
                    )
                )
                continue
            legacy = exempt_sources.get(hit.source)
            if legacy:
                # 按单元豁免（文献著录体例内保留德文，改译文也放行不了）：
                # 降为 advisory **照样报出**，不阻断放行也不从报告里消失。
                flags.append(
                    G0Flag(
                        "terminology_exempt",
                        f"术语 {hit.source} 已按体例豁免（{hit.expected}）：{legacy}",
                        {
                            "seq": seq,
                            "note_id": r.get("note_id"),
                            "source": hit.source,
                            "expected": hit.expected,
                            "reason": legacy,
                            "scope": "unit",
                        },
                        blocking=False,
                    )
                )
                continue
            digest = sha256(normalize(src).encode("utf-8")).hexdigest()
            relevant = [
                row
                for row in exemption_rows
                if row.unit == unit_id
                and row.source == hit.source
                and (row.seq is None or row.seq == seq)
                and (row.note_id is None or row.note_id == r.get("note_id"))
            ]
            stale = [row for row in relevant if row.text_sha256 and row.text_sha256 != digest]
            matched = [row for row in relevant if row not in stale]
            if stale:
                flags.append(
                    G0Flag(
                        "terminology_exempt_stale",
                        f"术语 {hit.source} 的逐处例外已因源文改动失效：{stale[0].reason}",
                        {
                            "seq": seq,
                            "note_id": r.get("note_id"),
                            "source": hit.source,
                            "expected": hit.expected,
                            "reason": stale[0].reason,
                            "exempted_sha256": stale[0].text_sha256,
                            "actual_sha256": digest,
                        },
                        blocking=False,
                    )
                )
            if matched:
                source_count = count_source_occurrences(src, hit.source)
                target_count = count_target_occurrences(tgt, hit.expected)
                applied = min(len(matched), source_count)
                missing = max(0, source_count - target_count - applied)
                context = {
                    "seq": seq,
                    "note_id": r.get("note_id"),
                    "source": hit.source,
                    "expected": hit.expected,
                    "reason": matched[0].reason,
                    "scope": "occurrence",
                    "occurrence": matched[0].occurrence,
                    "source_occurrences": source_count,
                    "target_occurrences": target_count,
                    "exempted_occurrences": applied,
                    "missing_occurrences": missing,
                }
                if missing == 0:
                    flags.append(
                        G0Flag(
                            "terminology_exempt",
                            f"术语 {hit.source} 的指定出现已按体例豁免（{hit.expected}）："
                            f"{matched[0].reason}",
                            context,
                            blocking=False,
                        )
                    )
                    continue
                flags.append(
                    G0Flag(
                        "terminology",
                        f"术语 {hit.source} 仍有 {missing} 处译文缺失 {hit.expected}"
                        f"（已豁免 {applied}/{source_count} 处）",
                        context,
                    )
                )
                continue
            source_count = count_source_occurrences(src, hit.source)
            target_count = count_target_occurrences(tgt, hit.expected)
            flags.append(
                G0Flag(
                    "terminology",
                    f"术语 {hit.source} 译文缺失 {hit.expected}",
                    {
                        "seq": seq,
                        "note_id": r.get("note_id"),
                        "source": hit.source,
                        "expected": hit.expected,
                        "source_occurrences": source_count,
                        "target_occurrences": target_count,
                        "missing_occurrences": max(0, source_count - target_count),
                    },
                )
            )
        same_language = (
            source_language.lower().split("-")[0] == target_language.lower().split("-")[0]
        )
        if not same_language and language_identical(src, tgt, target_language=target_language):
            reason = ""
            for pattern, why in language_exempt:
                if pattern.search(src or ""):
                    reason = why
                    break
            if reason:
                flags.append(
                    G0Flag(
                        "language_exempt",
                        f"译文与源文逐字相同，已按体例豁免：{reason}",
                        {"seq": seq, "reason": reason, "head": (src or "")[:80]},
                        blocking=False,
                    )
                )
            elif unit_kind == "bibliography":
                # 书目条目常按体例保留原文；只报 advisory，正文散文仍硬错误（#83 P6）。
                flags.append(
                    G0Flag(
                        "bibliography_identical",
                        "书目条目与源文逐字相同（advisory，需核对是否应保留原文）",
                        {"seq": seq, "head": (src or "")[:80]},
                        blocking=False,
                    )
                )
            else:
                flags.append(
                    G0Flag(
                        "language",
                        "译文与源文逐字相同（疑漏译）",
                        {"seq": seq, "head": (src or "")[:80], "src_len": src_len},
                    )
                )
        sum_marker_src += count_markers(src)
        sum_marker_tgt += count_markers(tgt)
        src_marks = count_footnote_marks(src)
        tgt_marks = count_footnote_marks(tgt)
        src_refs = count_footnote_refs(src, toc_like=toc_like)
        tgt_refs = count_footnote_refs(tgt, toc_like=toc_like)
        fn["src_refs"] += src_refs
        fn["tgt_refs"] += tgt_refs
        fn["src_defs"] += count_footnote_defs(src)
        fn["tgt_defs"] += count_footnote_defs(tgt)
        fn["src_marks"] += src_marks
        fn["tgt_marks"] += tgt_marks
        sum_fn_src += src_refs + src_marks
        sum_fn_tgt += tgt_refs + tgt_marks
        # 注号集合（issue #34）：advisory 差集判据用，不进守恒门
        src_row_nums = footnote_numbers(src, toc_like=toc_like)
        tgt_row_nums = footnote_numbers(tgt, toc_like=toc_like)
        fn_numbers_src |= src_row_nums
        fn_numbers_tgt |= tgt_row_nums
        row_numbers.append((seq, src_row_nums, tgt_row_nums))
    if sum_marker_src != sum_marker_tgt:
        flags.append(
            G0Flag(
                "marker",
                "插入标记数量不守恒",
                {"src": sum_marker_src, "tgt": sum_marker_tgt},
            )
        )
    # 只在**译文侧少于源文侧**时判违例（= 有注号丢失）。
    # 源侧计数受缩写启发式影响（`_is_abbrev_dot` 把点前 ≤2 字母的词当作缩写点，
    # 故 `…供职于 OT.24` / `…党卫队 SS.23` 的注号在源侧**不可见**），而该启发式对
    # CJK 句末的「。」明确豁免（`_is_abbrev_dot` 的 CJK 分支），于是**同一个注号在英文/
    # 德文侧数不到、在中文译文侧数得到**。逐字忠实的译文因此必然「多于」源侧，
    # 用 `!=` 比较会把忠实译文判成违例，并把 ``g0_structure_open`` 顶到非 0 而阻断
    # 放行（``qa/report.py`` 的 released 硬门）。现场：builders-of-the-third-reich
    # 正文 739 个注号，源侧只数到 629（110 个紧跟 `OT.`/`SS.`），中文侧 739 全中。
    # 译文侧**多于**源侧不是缺陷（既没丢注号，也不改内容），故不报。
    if sum_fn_tgt < sum_fn_src:
        flags.append(
            G0Flag(
                "footnote",
                "脚注标记数量不守恒"
                + ("（目录/索引单元，降为 advisory）" if unit_kind in {"toc", "index"} else ""),
                {"src": sum_fn_src, "tgt": sum_fn_tgt, **fn},
                blocking=unit_kind not in {"toc", "index"},
            )
        )
    # issue #34：注号集合差集（源侧有而译文侧没有）——advisory，供 agent 逐条核证。
    # 不做阻断：形态差异（译文用另一种排法）也可能落入差集；真实丢失由 N 阶段的
    # ref_id 身份契约阻断。差集只报「源侧真实出现过的注号」，故信号量小可核。
    missing_numbers = sorted(fn_numbers_src - fn_numbers_tgt)
    if missing_numbers:
        samples: list[dict[str, Any]] = []
        for seq, src_nums, tgt_nums in row_numbers:
            for n in missing_numbers:
                if len(samples) >= 8:
                    break
                if n in src_nums and n not in tgt_nums:
                    samples.append({"seq": seq, "number": n})
        flags.append(
            G0Flag(
                "footnote_suspect",
                f"译文疑似缺少源侧注号 {len(missing_numbers)} 个"
                f"（{'/'.join(str(n) for n in missing_numbers[:12])}"
                f"{'…' if len(missing_numbers) > 12 else ''}）"
                "：集合差集判据，须逐条核证（可能是排法差异，也可能是真丢失）",
                {"numbers": missing_numbers, "samples": samples},
                blocking=False,
            )
        )
    # issue #34 受限硬门：已登记注文的注号若在源侧只以上标形态出现，句末正则不可见；
    # back-notes 单元则做「登记注号 ∩ 源注文行首编号」对译注编号的全集差集。
    # 只有译文数字形态和语义标记都找不到时才阻断（无登记时保持 advisory）。
    if registered_note_numbers and structured_md is not None and translation_md is not None:
        if unit_kind == "notes":
            expected = backnote_numbers(structured_md) & set(registered_note_numbers)
            target_numbers = backnote_numbers(translation_md)
            reason = "back-notes 注号全集交叉校验"
        else:
            expected = (
                fn_numbers_src - _sentence_end_numbers(structured_md, toc_like=toc_like)
            ) & set(registered_note_numbers)
            target_numbers = fn_numbers_tgt
            reason = "源侧上标记号在译文中不可见"
        # 语义 noteref（`[^ref-…]`）已经是合法注文载体：只有“数字形态和标记形态
        # 都找不到”才算丢失，避免把已正确语义化的注文误报为缺失。
        markers = set(re.findall(r"\[\^([^\]]+)\]", translation_md or ""))
        lost = sorted(
            n
            for n in expected - target_numbers
            if not ((registered_note_refs or {}).get(n) in markers or str(n) in markers)
        )
        if lost:
            flags.append(
                G0Flag(
                    "footnote_range",
                    f"已登记注文缺失（{reason}）："
                    + "/".join(str(n) for n in lost[:12])
                    + ("（目录/索引单元，降为 advisory）" if unit_kind in {"toc", "index"} else ""),
                    {"numbers": lost, "registered": len(registered_note_numbers)},
                    blocking=unit_kind not in {"toc", "index"},
                )
            )
    if structured_md is not None and translation_md is not None:
        src_levels = count_heading_levels(structured_md)
        tgt_levels = count_heading_levels(translation_md)
        if src_levels != tgt_levels:
            flags.append(
                G0Flag(
                    "heading",
                    "标题层级数量不守恒",
                    {"src": src_levels, "tgt": tgt_levels},
                )
            )
    if structured_md is not None:
        from .fidelity import fidelity_flags

        flags.extend(fidelity_flags(structured_md, rows))
    return flags


# ── 表格形状守恒（S4.2；学 epub-builder table.Validate 的不变量，不学其交换格式）──

# md 分隔行：| --- | :---: | ...
_SEP_LINE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")

# 非转义管道符（\| 是字面竖线，不计列）
_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")


def _count_cols(line: str) -> int:
    """统计一行表格的列数（剥首尾 | 后按非转义 | 切分）。"""
    body = (line or "").strip().strip("|")
    if not body:
        return 0
    return len(_UNESCAPED_PIPE.split(body))


def parse_md_tables(md: str) -> list[dict[str, int]]:
    """解析 md 管道表格 → ``[{"rows": R, "cols": C}]``（按出现顺序）。

    表 = ≥2 个连续「含 | 的非空行」且第 2 行是分隔行；行数含表头与分隔行；
    跳过 ``` 围栏内的行；转义管道 ``\\|`` 不计列。
    """
    tables: list[dict[str, int]] = []
    lines = (md or "").splitlines()
    in_fence = False
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            in_fence = not in_fence
            i += 1
            continue
        if not in_fence and "|" in line:
            block: list[str] = []
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                block.append(lines[i])
                i += 1
            if len(block) >= 2 and _SEP_LINE.match(block[1]):
                tables.append({"rows": len(block), "cols": _count_cols(block[0])})
            continue
        i += 1
    return tables


def table_shape_flags(src_md: str, tgt_md: str) -> list[G0Flag]:
    """表格形状守恒：表数一致、逐表 rows/cols 一致；差异即硬缺陷级 flag。"""
    flags: list[G0Flag] = []
    src_tables = parse_md_tables(src_md)
    tgt_tables = parse_md_tables(tgt_md)
    if len(src_tables) != len(tgt_tables):
        flags.append(
            G0Flag(
                "table",
                "表格数量不守恒",
                {"src": len(src_tables), "tgt": len(tgt_tables)},
            )
        )
        return flags
    for i, (s, t) in enumerate(zip(src_tables, tgt_tables, strict=False), start=1):
        if s != t:
            flags.append(
                G0Flag(
                    "table",
                    "表格形状不守恒",
                    {
                        "index": i,
                        "src": f"{s['rows']}x{s['cols']}",
                        "tgt": f"{t['rows']}x{t['cols']}",
                    },
                )
            )
    return flags
