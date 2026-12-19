# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""QA：解包逐项审计 + epubcheck 集成 + 质量报告。

- 解包逐项审计：mimetype 首位未压缩、container 指向 OPF、manifest/spine 一致、
  nav 链接可解析、lang 正确、脚注双向跳转（占位）；
- epubcheck：本地 jar 校验，零 error 放行（测试中跳过/可配置）；
- 产出 report.json。
"""

from __future__ import annotations

from .artifacts import (
    artifacts_digest,
    latest_review_payload,
    latest_review_result_path,
    report_state,
    review_inputs_digest,
    review_ledger,
)
from .audit import AuditFinding, AuditResult, audit_epub
from .completeness import audit_completeness, scan_completeness
from .epubcheck import EpubcheckResult, run_epubcheck
from .notes_audit import NotesAuditResult, audit_notes_epub
from .provenance import ProvenanceResult, audit_provenance
from .report import QaResult, generate_report, summarize_g0

__all__ = [
    "AuditFinding",
    "AuditResult",
    "EpubcheckResult",
    "NotesAuditResult",
    "ProvenanceResult",
    "QaResult",
    "artifacts_digest",
    "audit_epub",
    "audit_completeness",
    "audit_notes_epub",
    "audit_provenance",
    "generate_report",
    "summarize_g0",
    "latest_review_result_path",
    "latest_review_payload",
    "report_state",
    "review_inputs_digest",
    "review_ledger",
    "run_epubcheck",
    "scan_completeness",
]
