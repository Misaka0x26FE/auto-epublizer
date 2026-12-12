# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""审校（QC G0–G3）：G0 零 token 校验 + agent 手写审校产物的 schema/常量契约。

G1–G3 的语义审校由操作 CLI 的 agent 完成：agent 按 G0–G3 语义自行审校，
写 ``reviews/review-<ts>/``（issues/patches/summary/result.json），qa 从 result.json
读 g1/g2/g3 计数与收敛状态。本包只提供：
- g0：确定性静态校验（import/g0 命令使用）；
- models：Issue/Patch schema（agent 产出物的数据契约）；
- convergence：TERMINATION_* 常量与收敛状态机（agent 判定收敛的参照）。
"""

from __future__ import annotations

from .blocks import block_spans, boundary_digest, structure_digest
from .convergence import ConvergenceResult, ConvergenceState, advance, summarize
from .fidelity import all_lines, content_blocks, fidelity_flags, is_heading_only, norm_text
from .g0 import (
    MIN_SRC_CHARS,
    align_block_spans,
    align_structure_status,
    annotate_correction_notes,
    apply_corrections,
    backnote_numbers,
    check_alignment,
    count_footnote_defs,
    count_footnote_marks,
    count_footnote_refs,
    count_heading_levels,
    count_markers,
    count_paragraph_blocks,
    detect_corrections,
    footnote_numbers,
    g0_unit_flags,
    length_ratio,
    markers_conserved,
    md_align_drift,
    normalize_punctuation,
    parse_md_tables,
    repair_missing_hyphens,
    strip_copyright_boilerplate,
    table_shape_flags,
)
from .models import G0Flag, Issue, Patch

__all__ = [
    "ConvergenceResult",
    "ConvergenceState",
    "G0Flag",
    "Issue",
    "MIN_SRC_CHARS",
    "Patch",
    "advance",
    "align_block_spans",
    "align_structure_status",
    "all_lines",
    "annotate_correction_notes",
    "apply_corrections",
    "backnote_numbers",
    "block_spans",
    "boundary_digest",
    "check_alignment",
    "content_blocks",
    "count_footnote_defs",
    "count_footnote_marks",
    "count_footnote_refs",
    "count_heading_levels",
    "count_markers",
    "count_paragraph_blocks",
    "detect_corrections",
    "fidelity_flags",
    "footnote_numbers",
    "g0_unit_flags",
    "is_heading_only",
    "length_ratio",
    "markers_conserved",
    "md_align_drift",
    "norm_text",
    "normalize_punctuation",
    "parse_md_tables",
    "repair_missing_hyphens",
    "strip_copyright_boilerplate",
    "structure_digest",
    "summarize",
    "table_shape_flags",
]
