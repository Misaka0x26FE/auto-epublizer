# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""QA 报告汇总：G5 交付验收 = G0 静态告警 + G1–G3 审校结果 + G4 结构审计 → report.json。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .audit import AuditResult
from .epubcheck import EpubcheckResult


@dataclass
class QaResult:
    slug: str
    epub_path: str = ""
    audit: dict[str, Any] = field(default_factory=dict)
    epubcheck: dict[str, Any] = field(default_factory=dict)
    g4_audit: str = "pending"
    g4_epubcheck_errors: int = -1
    passed: bool = False
    # G5 交付验收（聚合 G0–G3）
    g0_flags: list[dict[str, Any]] = field(default_factory=list)
    g0_terminology_open: int = 0  # 术语命中告警数：真实缺陷，必须清零才能放行
    g0_terminology_exempt: int = 0  # 已按明文体例/逐处证据豁免的 advisory 数
    g0_terminology_stale: int = 0  # 逐处豁免因改稿失效的 advisory 数
    g0_structure_open: int = 0  # 标记/脚注守恒等结构违例数：真实缺陷，必须清零才能放行
    glossary_conflicts_open: int = 0  # 术语冲突未裁决数：真实缺陷，必须清零才能放行
    catalog_unresolved_open: int = 0  # 源盘点未决项数（catalog.csv 存在时才检查）
    g1_candidates: int = 0
    g2_confirmed: int = 0
    g3_patched: int = 0
    g3_termination: str = ""
    g3_rounds: int = 0
    total_sentences: int = 0
    error_rate: float = 0.0
    released: bool = False
    released_reason: str = ""  # ok | epubcheck_not_run | epubcheck_errors | audit_failed | unresolved_confirmed | provenance_incomplete
    # 溯源审计（postprocessing-spec §3.2）
    provenance_coverage: float | None = None
    coverage_missing: list[str] = field(default_factory=list)
    coverage_missing_details: list[dict[str, Any]] = field(default_factory=list)
    units_missing: int = 0
    units_order_ok: bool = True
    media_lost: int = 0
    toc_missing: list[str] = field(default_factory=list)
    toc_flat: bool = False
    inserts_missing_files: int = 0
    # 交付审计 S1：md↔align 一致性 + EPUB 呈现对账（error 级发现已在 provenance_findings）
    align_md_drift: int = 0
    # 无块边界基线的历史单元（迁移可见性，不阻断放行；有基线且不一致计入 align_md_drift）
    align_structure_unknown: list[str] = field(default_factory=list)
    # 生成式目录页（D2）独立对账/lint：advisory，不单独阻断放行
    toc_page_findings: list[str] = field(default_factory=list)
    epub_media_missing: int = 0
    epub_footnotes_missing: int = 0
    epub_coverage: float | None = None
    # 审校账本（issue #68）：跨审校有效问题集合；只按最新一份计数会漏掉旧未结项。
    # contract=none（无审校记录）时保留旧的 g2<=g3 计数兼容；
    # v2/legacy 契约下一律以账本为准（open/unknown/inconsistent 全零才放行）。
    review_contract: str = ""
    review_effective_open: int = 0
    review_unknown: int = 0
    review_inconsistent: list[str] = field(default_factory=list)
    review_findings: list[dict[str, Any]] = field(default_factory=list)
    review_issues: list[dict[str, Any]] = field(default_factory=list)
    # 语义整备（S2）：修复留痕计数（unresolved 仅 W 级提示，不阻断）
    repairs_total: int = 0
    repairs_unresolved: int = 0
    # N 阶段成品注释门：error 级发现必须清零才能放行
    notes_missing: list[str] = field(default_factory=list)
    notes_findings: list[dict[str, Any]] = field(default_factory=list)
    # 注文语言候选（C3）：适用范围内未闭合的逐条处置；not_run 同样阻断
    notes_review_applicable: bool = False
    notes_review_status: str = ""
    notes_review_open: int = 0
    notes_review_stale: int = 0
    notes_review_open_ids: list[str] = field(default_factory=list)
    # 非语义脚注形态（issue #37）：未登记 notes.json 时 `注 1.`/`[1]` 会以普通段落放行
    footnotes_not_semantic: int = 0
    footnotes_partial: int = 0
    # 源文实印疑误（#72-9）：登记只作可见证据，不自动豁免译文缺陷
    errata_total: int = 0
    errata_confirmed: int = 0
    errata_stale: int = 0
    # 制作信息详略（#72-5）：rights 级别必须真有权利字段
    software_detail: str = ""
    rights_present: bool = False
    # 译文卫生（#85/#93）：候选只作可见性，不阻断放行
    hygiene_candidates: int = 0
    hygiene_cross_page: int = 0
    # 窄屏真实渲染门（issue #109）：仅显式 --viewport 时运行；未运行不等于通过。
    viewport_checked: bool = False
    viewport_ok: bool = True
    viewport_widths: list[int] = field(default_factory=list)
    viewport_findings: list[dict[str, Any]] = field(default_factory=list)
    # 源页→structured 覆盖：缺页/重页硬阻断，块级差异只作候选。
    source_coverage: dict[str, Any] = field(default_factory=dict)
    # 源注清点：未登记／候选未处置是硬缺陷；无正证据时保持 unknown。
    note_inventory: dict[str, Any] = field(default_factory=dict)
    # 索引↔正文/页码对账：越界页码/策略冲突硬阻断，标签未命中只报候选。
    index_audit: dict[str, Any] = field(default_factory=dict)
    # 语义对齐候选：重复/照抄/数字矛盾只报候选，不替代 agent 审校。
    semantic_audit: dict[str, Any] = field(default_factory=dict)
    # 源书完整性：编号表格、图片占位、纯图片页与空单元格的 agent 处置清单。
    completeness: dict[str, Any] = field(default_factory=dict)
    # B2 报告失效证据链：生成时刻的产物摘要 + 被审计成品路径（status/ledger 据此判过期）
    artifacts_digest: str = ""
    artifacts_epub: str = ""
    provenance_findings: list[dict[str, Any]] = field(default_factory=list)
    # G0 摘要与完整明细（E2）：report.json 保总数，逐条 finding 落 JSONL 并绑定摘要
    g0_total: int = 0
    g0_summary: dict[str, dict[str, int]] = field(default_factory=dict)
    g0_detail_path: str = ""
    g0_detail_sha256: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def summarize_g0(flags: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """按 check 汇总总数/阻断/建议，报告不再依赖逐条计数。"""
    summary: dict[str, dict[str, int]] = {}
    for flag in flags:
        check = str(flag.get("check") or "unknown")
        row = summary.setdefault(check, {"total": 0, "blocking": 0, "advisory": 0})
        row["total"] += 1
        if flag.get("blocking", True):
            row["blocking"] += 1
        else:
            row["advisory"] += 1
    return summary


def generate_report(
    slug: str,
    audit: AuditResult,
    epubcheck: EpubcheckResult,
    *,
    epub_path: str = "",
    review: dict[str, Any] | None = None,
    g0_flags: list[dict[str, Any]] | None = None,
    total_sentences: int = 0,
    provenance: dict[str, Any] | None = None,
    toc_missing: list[str] | None = None,
    glossary_conflicts_open: int = 0,
    catalog_unresolved_open: int = 0,
    repairs_total: int = 0,
    repairs_unresolved: int = 0,
    notes_audit: dict[str, Any] | None = None,
    review_ledger: dict[str, Any] | None = None,
    notes_review: dict[str, Any] | None = None,
    errata: dict[str, Any] | None = None,
    software_detail: str = "",
    rights_present: bool = False,
    hygiene: dict[str, Any] | None = None,
    viewport: dict[str, Any] | None = None,
    source_coverage: dict[str, Any] | None = None,
    note_inventory: dict[str, Any] | None = None,
    index_audit: dict[str, Any] | None = None,
    semantic_audit: dict[str, Any] | None = None,
    completeness: dict[str, Any] | None = None,
) -> QaResult:
    """聚合 G0–G4 + 溯源审计生成放行报告。

    ``review`` 是最新一次审校的 result.json（g1_candidates/g2_confirmed/g3_patched/
    termination/rounds，仅作展示计数）；``review_ledger`` 是跨审校有效问题账本
    （``auto_translator.review.ledger.build_ledger`` 的 ``to_dict``），放行判定以它为准。
    ``g0_flags`` 是 G0 静态校验告警；``total_sentences`` 是全部
    align 句数（用于差错率分母）；``provenance`` 是溯源审计结果
    （qa/provenance.py）；``toc_missing`` 是 facts 源 TOC 对账缺失标题；
    ``glossary_conflicts_open`` 是术语冲突未裁决条数（glossary_conflicts.jsonl
    中 status=open）。
    """
    errors = [f for f in audit.findings if f.level == "error"]
    g4_audit = "pass" if audit.ok else "fail"
    # 进程已运行不等于校验成功：必须有实际零退出证据，且无 error/fatal。
    passed = audit.ok and epubcheck.ran and epubcheck.returncode == 0 and epubcheck.errors == 0

    rev = review or {}
    g1_candidates = int(rev.get("g1_candidates", 0) or 0)
    g2_confirmed = int(rev.get("g2_confirmed", rev.get("issue_count", 0)) or 0)
    g3_patched = int(rev.get("g3_patched", 0) or 0)
    g3_termination = str(rev.get("termination", ""))
    g3_rounds = int(rev.get("rounds", 0) or 0)
    flags = list(g0_flags or [])
    # 放行硬门只计 blocking 告警（B 组真值表）：fidelity 前向缺块/长度比/注号差集等
    # advisory 已在告警里带 blocking=False，不得计入 g0_structure_open/terminology_open。
    _STRUCT_CHECKS = (
        "align",
        "marker",
        "footnote",
        "footnote_range",
        "heading",
        "table",
        "fidelity",
        "language",
        "length",
        "length_review",
    )
    g0_terminology_open = sum(
        1 for f in flags if f.get("check") == "terminology" and f.get("blocking", True)
    )
    g0_terminology_exempt = sum(1 for f in flags if f.get("check") == "terminology_exempt")
    g0_terminology_stale = sum(1 for f in flags if f.get("check") == "terminology_exempt_stale")
    g0_structure_open = sum(
        1 for f in flags if f.get("blocking", True) and f.get("check") in _STRUCT_CHECKS
    )
    error_rate = (g2_confirmed / total_sentences) if total_sentences else 0.0
    footnotes_not_semantic = sum(
        1 for finding in audit.findings if finding.code == "E_FOOTNOTES_NOT_SEMANTIC"
    )
    footnotes_partial = sum(
        1 for finding in audit.findings if finding.code == "W_FOOTNOTES_PARTIAL"
    )

    # 溯源审计结果映射（postprocessing-spec §5 放行扩展）
    prov = provenance or {}
    coverage = prov.get("coverage")
    units_missing = len(prov.get("units_missing") or [])
    units_order_ok = bool(prov.get("units_order_ok", True))
    media_lost = len(prov.get("media_lost") or [])
    toc_flat = bool(prov.get("toc_flat"))
    prov_findings = list(prov.get("findings") or [])
    inserts_missing_files = int(prov.get("inserts_missing_files") or 0)
    # 交付审计 S1：md↔align 一致性 + EPUB 媒体/脚注/段落呈现对账
    align_md_drift = len(prov.get("align_md_drift") or [])
    align_structure_unknown = list(prov.get("align_structure_unknown") or [])
    toc_page_findings = list(prov.get("toc_page_findings") or [])
    epub_media_missing = len(prov.get("epub_media_missing") or [])
    epub_footnotes_missing = len(prov.get("epub_footnotes_missing") or [])
    epub_coverage = prov.get("epub_coverage")
    # error 级溯源发现必须清零：E_UNIT_ORDER（spine 含未知文档）、E_MEDIA_ORDER
    # （图片相对顺序错乱）、E_INSERT_BAD_SOURCE 等均为真实缺陷（与 provenance.ok 一致）
    prov_error_findings = [f for f in prov_findings if f.get("level") == "error"]
    # N 阶段成品注释门（N5）：error 级发现不得放行（无注书零对零合法 → 无发现）
    notes_findings = list((notes_audit or {}).get("findings") or [])
    notes_missing = list((notes_audit or {}).get("missing") or [])
    notes_ok = not notes_findings
    # 注文语言候选：有登记注文时必须完成逐条处置；not_run/stale 都算未闭合。
    viewport_data = viewport or {}
    viewport_checked = bool(viewport_data)
    viewport_findings = list(viewport_data.get("findings") or [])
    viewport_ok = not viewport_checked or bool(viewport_data.get("ok")) and not viewport_findings
    completeness_data = completeness or {}
    completeness_ok = not completeness_data or bool(completeness_data.get("ok"))
    review_notes = notes_review or {}
    notes_review_applicable = bool(review_notes.get("applicable"))
    notes_review_open = int(review_notes.get("open") or 0) if notes_review_applicable else 0
    notes_review_status = str(review_notes.get("status") or "")
    prov_ok = (
        (coverage is None or coverage >= 0.9999)
        and units_missing == 0
        and units_order_ok
        and media_lost == 0
        and not toc_flat
        and inserts_missing_files == 0
        and align_md_drift == 0
        and epub_media_missing == 0
        and epub_footnotes_missing == 0
        and not prov_error_findings
    )

    # 放行条件（对齐 AGENTS.md G5 + postprocessing-spec §5）：确认问题为零或全部已修订；
    # epubcheck 零 error；审计通过；溯源完整（覆盖率≈1.0、三边对账/媒体溯源零缺失、
    # 目录层级不扁平）。G0 长度比告警是 advisory，不作为放行硬条件——英→中等语言对
    # 长度比天然偏低，实测会产生大量误报（豆包实测 994 条均为误报）。
    # **G0 术语命中（terminology）是真实缺陷**：译文中缺失了术语表的源词，
    # 必须逐条核验清零才可放行（豆包实测曾把术语未命中与长度误报混为一谈而漏检）。
    # **G0 结构违例（marker/footnote/table/fidelity）与未决术语冲突同属硬门**：
    # 标记丢失=插图/脚注在成品中丢失；冲突未裁决=同一术语两种译法并存到成品。
    confirmed_resolved = g2_confirmed == 0 or g2_confirmed <= g3_patched
    # 审校账本（issue #68）：v2/legacy 契约下不再看单份计数，而看有效问题集合。
    ledger = review_ledger or {}
    review_contract = str(ledger.get("contract") or "")
    review_effective_open = int(ledger.get("open") or 0)
    review_unknown = int(ledger.get("unknown") or 0)
    review_inconsistent = [str(item) for item in ledger.get("inconsistent") or []]
    review_issues = [dict(item) for item in ledger.get("issues") or []]
    if review_contract in ("v2", "legacy"):
        confirmed_resolved = not (review_effective_open or review_unknown or review_inconsistent)
    released = (
        confirmed_resolved
        and g0_terminology_open == 0
        and g0_structure_open == 0
        and glossary_conflicts_open == 0
        and catalog_unresolved_open == 0
        and passed
        and prov_ok
        and notes_ok
        and notes_review_open == 0
        and viewport_ok
        and completeness_ok
    )
    if released:
        reason = "ok"
    elif g0_terminology_open:
        reason = "terminology_open"
    elif glossary_conflicts_open:
        reason = "glossary_conflict_open"
    elif g0_structure_open:
        reason = "structure_open"
    elif review_inconsistent:
        reason = "review_inconsistent"
    elif review_unknown:
        reason = "review_unknown"
    elif not confirmed_resolved:
        reason = "unresolved_confirmed"
    elif not notes_ok:
        reason = "notes_open"
    elif notes_review_open:
        reason = "notes_review_open"
    elif not viewport_ok:
        reason = "viewport_failed"
    elif not completeness_ok:
        reason = "completeness_open"
    elif not audit.ok:
        reason = "audit_failed"
    elif catalog_unresolved_open:
        reason = "catalog_open"
    elif not prov_ok:
        reason = "provenance_incomplete"
    elif not epubcheck.ran:
        reason = "epubcheck_not_run"
    else:
        reason = "epubcheck_errors"

    return QaResult(
        slug=slug,
        epub_path=epub_path,
        audit={
            "ok": audit.ok,
            "errors": len(errors),
            "findings": [
                {
                    "level": f.level,
                    "code": f.code,
                    "message": f.message,
                    **({"data": f.data} if f.data else {}),
                }
                for f in audit.findings
            ],
        },
        epubcheck={
            "available": epubcheck.available,
            "ran": epubcheck.ran,
            "returncode": epubcheck.returncode,
            "errors": epubcheck.errors,
            "warnings": epubcheck.warnings,
            "messages": epubcheck.messages or [],
            "diagnostics": epubcheck.diagnostics,
        },
        g4_audit=g4_audit,
        g4_epubcheck_errors=epubcheck.errors if epubcheck.ran else -1,
        passed=passed,
        g0_flags=[dict(f) for f in flags],
        g0_terminology_open=g0_terminology_open,
        g0_terminology_exempt=g0_terminology_exempt,
        g0_terminology_stale=g0_terminology_stale,
        g0_structure_open=g0_structure_open,
        glossary_conflicts_open=glossary_conflicts_open,
        catalog_unresolved_open=catalog_unresolved_open,
        g1_candidates=g1_candidates,
        g2_confirmed=g2_confirmed,
        g3_patched=g3_patched,
        g3_termination=g3_termination,
        g3_rounds=g3_rounds,
        total_sentences=total_sentences,
        error_rate=round(error_rate, 6),
        released=released,
        released_reason=reason,
        provenance_coverage=round(coverage, 6) if coverage is not None else None,
        coverage_missing=list((provenance or {}).get("coverage_missing") or []),
        coverage_missing_details=[
            dict(item) for item in (provenance or {}).get("coverage_missing_details") or []
        ],
        units_missing=units_missing,
        units_order_ok=units_order_ok,
        media_lost=media_lost,
        toc_missing=list(toc_missing or []),
        toc_flat=toc_flat,
        inserts_missing_files=inserts_missing_files,
        align_md_drift=align_md_drift,
        align_structure_unknown=align_structure_unknown,
        toc_page_findings=toc_page_findings,
        epub_media_missing=epub_media_missing,
        epub_footnotes_missing=epub_footnotes_missing,
        epub_coverage=round(epub_coverage, 6) if epub_coverage is not None else None,
        repairs_total=repairs_total,
        repairs_unresolved=repairs_unresolved,
        notes_missing=notes_missing,
        notes_findings=notes_findings,
        notes_review_applicable=notes_review_applicable,
        notes_review_status=notes_review_status,
        notes_review_open=notes_review_open,
        notes_review_stale=int(review_notes.get("stale") or 0) if notes_review_applicable else 0,
        notes_review_open_ids=list(review_notes.get("open_note_ids") or [])
        if notes_review_applicable
        else [],
        footnotes_not_semantic=footnotes_not_semantic,
        footnotes_partial=footnotes_partial,
        software_detail=software_detail,
        rights_present=rights_present,
        hygiene_candidates=int((hygiene or {}).get("candidates") or 0),
        hygiene_cross_page=int((hygiene or {}).get("cross_page") or 0),
        viewport_checked=viewport_checked,
        viewport_ok=viewport_ok,
        viewport_widths=list(viewport_data.get("widths") or []),
        viewport_findings=viewport_findings,
        source_coverage=dict(source_coverage or {}),
        note_inventory=dict(note_inventory or {}),
        index_audit=dict(index_audit or {}),
        semantic_audit=dict(semantic_audit or {}),
        completeness=dict(completeness_data),
        errata_total=int((errata or {}).get("total") or 0),
        errata_confirmed=int((errata or {}).get("confirmed") or 0),
        errata_stale=int((errata or {}).get("stale") or 0),
        g0_total=len(flags),
        g0_summary=summarize_g0(flags),
        provenance_findings=prov_findings,
        review_contract=review_contract,
        review_effective_open=review_effective_open,
        review_unknown=review_unknown,
        review_inconsistent=review_inconsistent,
        review_findings=[dict(item) for item in ledger.get("findings") or []],
        review_issues=review_issues,
    )
