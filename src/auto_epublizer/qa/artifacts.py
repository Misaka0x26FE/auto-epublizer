# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""报告失效证据链（B2）：产物摘要与「旧报告不再代表当前产物」的判定。

``report.json`` 记录生成时刻的 ``artifacts_digest``（源哈希 + 每单元
structured/translation/align 内容 + 注释文件 + **全部**审校 result.json（有效的放行
判定另见 ``review_ledger``）+ 成品 EPUB 字节）
与 ``artifacts_epub``（实际被审计的成品路径）。

任何一处产物变化 → 摘要不再匹配 → ``status``/``status_all``/``ledger`` 把旧报告的
放行结论视为**过期**（降级为 ``built_not_released``，附 ``report_stale``），须重跑
``build``/``qa`` 才恢复；不靠用户记忆「qa 后别再改文件」。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from ..ingest.inserts import insert_file_exists, read_inserts


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def latest_review_result_path(store: Any) -> Path | None:
    """最新一次审校的 result.json（目录名时间戳可排序；无则 None）。

    仅用于**展示**（摘要里的 ``review_id``）；放行判定走 ``review_ledger``，
    不再假定「最新一份」代表全部历史问题（issue #68）。
    """
    reviews = store.reviews_dir
    if not reviews.is_dir():
        return None
    candidates = sorted(reviews.glob("review-*/result.json"))
    return candidates[-1] if candidates else None


def review_result_paths(store: Any) -> list[Path]:
    """全部审校 ``result.json``（按目录名排序；放行输入的全集）。"""
    reviews = store.reviews_dir
    if not reviews.is_dir():
        return []
    return sorted(reviews.glob("review-*/result.json"))


def read_review_payloads(store: Any) -> list[tuple[str, dict[str, Any]]]:
    """读取全部审校结果 → [(review_id, payload)]；坏 JSON 视为空记录。"""
    out: list[tuple[str, dict[str, Any]]] = []
    for path in review_result_paths(store):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = {}
        out.append((path.parent.name, payload if isinstance(payload, dict) else {}))
    return out


def latest_review_payload(store: Any) -> dict[str, Any] | None:
    """最新一份审校 result.json 的原始内容（只作展示计数；无则 None）。"""
    payloads = read_review_payloads(store)
    return payloads[-1][1] if payloads else None


def review_ledger(store: Any) -> Any:
    """跨审校有效问题账本（qa/status/evidence 共用的唯一判定快照）。"""
    from auto_translator.review.ledger import build_ledger, load_review_records

    return build_ledger(load_review_records(store.reviews_dir))


def review_inputs_digest(store: Any) -> dict[str, str]:
    """当前审校输入的逐单元摘要（写进 v2 ``result.json`` 的 ``inputs_digest``）。

    覆盖 structured / translation / align 三类文件的字节；另有 ``"*"`` 为全工作区摘要。
    记录写明摘要后，qa 才能判断「结案依据的输入」与「提出问题时的输入」是否同一份。
    """
    pub = store.load_publication()
    h_all = hashlib.sha256()
    out: dict[str, str] = {}
    for unit in pub.units:
        rel = (unit.meta or {}).get("rel_path") or ""
        h = hashlib.sha256()
        for kind, path in (
            ("structured", store.structured_dir / rel if rel else None),
            ("translation", store.translation_dir / rel if rel else None),
            ("align", store.unit_align_path(unit.id)),
        ):
            h.update(f"{kind}:".encode())
            if path is not None and path.is_file():
                h.update(_file_sha256(path).encode())
            h.update(b"\n")
        digest = h.hexdigest()
        out[unit.id] = digest
        h_all.update(f"{unit.id}:{digest}\n".encode())
    out["*"] = h_all.hexdigest()
    return out


def _resolve_epub_path(store: Any, epub_path: str | Path | None) -> Path:
    """成品路径归一（P2：相对路径相对 ``store.dir`` 解析，外部路径存绝对）。

    评审复现：QA 保存相对 EPUB 路径后，切换 cwd 会让**未变的产物**被误判 stale。
    规则：工作区内的路径一律用相对 ``store.dir`` 的规范形式参与摘要；工作区外的
    成品用规范化绝对路径（摘要只吃内容，路径字符串仅用于定位文件）。
    """
    if not epub_path:
        return store.output_dir / f"{store.load_publication().slug}.epub"
    p = Path(epub_path)
    if not p.is_absolute():
        p = store.dir / p
    return p


def artifacts_digest(store: Any, *, epub_path: str | Path | None = None) -> str:
    """当前产物集合的内容摘要（确定性；与 report.json 里记录的值比对判定过期）。

    覆盖**全部放行输入**（P1 漏门修复）：按 publication **发布顺序**（不再按 id 排序，
    排序会抹去单元顺序）编码单元发布描述 + structured/translation/align 内容 + 注释
    文件 + 放行输入的预处理产物（`catalog.csv`/`repairs.jsonl`/术语豁免表）
    + 最新审校 result.json + 实际源件字节 + 成品字节。插入资源与溯源审计共用
    「解析后仍在 raw 内且为文件」判据；仅换 symlink 目标造成资源越界也会使报告过期，
    且不探测越界文件存在性。
    """
    pub = store.load_publication()
    h = hashlib.sha256()
    # 源/目标语言改变 G0；出版元数据改变 OPF 与制作页，均为当前成品身份输入。
    h.update(
        json.dumps(pub.meta.model_dump(mode="json"), ensure_ascii=False, sort_keys=True).encode()
    )
    h.update(b"\n")
    h.update(f"src:{pub.meta.source_sha256}\n".encode())
    # 实际源身份：文件字节哈希（meta 声明与磁盘不一致时摘要必然不同）
    src_rel = str(getattr(pub.meta, "source", "") or "")
    src_path = store.dir / src_rel if src_rel else None
    h.update(b"srcfile:")
    if src_path is not None and src_path.is_file():
        h.update(_file_sha256(src_path).encode())
    h.update(b"\n")
    for unit in pub.units:  # 发布顺序，不排序
        meta = unit.meta or {}
        rel = meta.get("rel_path") or ""
        h.update(
            f"unit:{unit.id}:{meta.get('region', '')}:{unit.kind}:"
            f"{meta.get('level', '')}:{rel}:{unit.title}:{meta.get('nav', True)}\n".encode()
        )
        pairs: list[tuple[str, Path | None]] = [
            ("structured", store.structured_dir / rel if rel else None),
            ("translation", store.translation_dir / rel if rel else None),
            ("align", store.unit_align_path(unit.id)),
        ]
        for kind, path in pairs:
            h.update(f"{unit.id}:{kind}:".encode())
            if path is not None and path.is_file():
                h.update(_file_sha256(path).encode())
            h.update(b"\n")
    # 放行硬门输入（F2）：注释契约、源盘点/整备、术语表与冲突账本——
    # 漏一项就会出现「摘要未变但重跑 qa 变 released=False」的假有效报告。
    for extra in (
        "structured/notes.json",
        "translation/notes.json",
        "preprocessing/catalog.csv",
        "preprocessing/repairs.jsonl",
        "preprocessing/facts.json",
        "preprocessing/terminology_exemptions.csv",
        "preprocessing/style_exemptions.csv",
        "preprocessing/note-review.json",
        "preprocessing/media-map.json",
        "preprocessing/completeness.json",
        "analysis/style.md",
        "analysis/glossary.csv",
        "analysis/glossary_conflicts.jsonl",
    ):
        path = store.dir / extra
        h.update(f"{extra}:".encode())
        if path.is_file():
            h.update(_file_sha256(path).encode())
        h.update(b"\n")
    # 按书样式：路径来自最近一次成功构建的登记，字节取当前文件（改样式即过期）。
    css_rel = str(getattr(getattr(pub, "config", None), "css", "") or "")
    h.update(b"book_css:")
    h.update(css_rel.encode())
    if css_rel:
        css_path = store.dir / css_rel
        h.update(b":")
        if css_path.is_file():
            h.update(_file_sha256(css_path).encode())
        else:
            h.update(b"missing")
    h.update(b"\n")
    # 注释登记绑定状态（登记摘要决定成品注释门与译注要求，F2）
    h.update(b"notes_summary:")
    h.update(json.dumps(getattr(pub, "notes", None), ensure_ascii=False, sort_keys=True).encode())
    h.update(b"\n")
    # inserts：坏记录仍计入字节摘要；资源判据复用生产模型及溯源审计规则。
    raw_dir = store.structured_dir / "raw"
    inserts_dir = raw_dir / "inserts"
    if inserts_dir.is_dir():
        for ins in sorted(inserts_dir.glob("*.json")):
            h.update(f"insert:{ins.name}:".encode())
            h.update(_file_sha256(ins).encode())
            h.update(b"\n")
        for record in read_inserts(raw_dir):
            if record.file:
                exists = insert_file_exists(raw_dir, record.file)
                h.update(f"insertfile:{record.id}:".encode())
                h.update(b"1\n" if exists else b"0\n")
    review_paths = review_result_paths(store)
    h.update(b"review:")
    # 摘要**全部**审校记录（issue #68）：只摘要最新一份时，改动更早的未结项不会使
    # 报告过期，等于允许「旧问题被静默改写」。文件名参与摘要，改名也算变化。
    for path in review_paths:
        h.update(f"{path.parent.name}:".encode())
        h.update(_file_sha256(path).encode())
        h.update(b"\n")
    h.update(b"\n")
    epub = _resolve_epub_path(store, epub_path)
    h.update(b"epub:")
    if epub.is_file():
        h.update(_file_sha256(epub).encode())
    h.update(b"\n")
    return h.hexdigest()


def report_state(store: Any) -> dict[str, Any]:
    """读取现有 report.json 并判定是否过期（只读；无报告返回 released=None）。"""
    path = store.report_path
    if not path.is_file():
        return {"exists": False, "released": None, "stale": False, "reason": None}
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"exists": True, "released": None, "stale": True, "reason": "report_unreadable"}
    if not isinstance(report, dict):
        return {"exists": True, "released": None, "stale": True, "reason": "report_unreadable"}
    released = report.get("released")
    recorded = str(report.get("artifacts_digest") or "")
    if recorded and not released:
        epub = report.get("artifacts_epub") or None
        if artifacts_digest(store, epub_path=epub) != recorded:
            return {
                "exists": True,
                "released": released,
                "stale": True,
                "reason": "artifacts_changed",
            }
    if not released:
        return {
            "exists": True,
            "released": released,
            "stale": False,
            "reason": report.get("released_reason"),
        }
    if not recorded:
        # 旧格式报告（无摘要）：无法证明仍对应当前产物 → 视为过期（保守）
        return {"exists": True, "released": released, "stale": True, "reason": "digest_missing"}
    checker = report.get("epubcheck")
    if not (
        isinstance(checker, dict)
        and checker.get("ran") is True
        and checker.get("returncode") == 0
        and checker.get("errors") == 0
    ):
        return {
            "exists": True,
            "released": released,
            "stale": True,
            "reason": "epubcheck_unverified",
        }
    epub = report.get("artifacts_epub") or None
    current = artifacts_digest(store, epub_path=epub)
    if current != recorded:
        return {"exists": True, "released": released, "stale": True, "reason": "artifacts_changed"}
    return {
        "exists": True,
        "released": released,
        "stale": False,
        "reason": report.get("released_reason"),
        "artifacts_digest": recorded,
    }


def delivery_record_current(store: Any, digest: str) -> bool:
    """查找明确验收通过且绑定当前报告产物的交付记录。"""
    if not digest:
        return False
    for path in store.reviews_dir.glob("delivery-*.md"):
        try:
            lines = set(path.read_text(encoding="utf-8").splitlines())
        except (OSError, ValueError):
            continue
        if {f"- artifacts_digest: `{digest}`", "- delivery_result: pass"} <= lines:
            return True
    return False
