# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""typer CLI 命令入口：init/convert/status/build/cover/qa/preprocess/doctor/import/g0/version。"""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console

from auto_common.config import load_config
from auto_common.workspace import RunStore

from . import __version__, knowledge
from . import orchestrator as orch

app = typer.Typer(help="auto-epublizer：翻译 + 转 EPUB 的 Python CLI")
console = Console()

# 证据导出子命令组（确定性、零 token）
evidence_app = typer.Typer(help="证据导出（确定性、零 token）")
app.add_typer(evidence_app, name="evidence")
repair_app = typer.Typer(help="显式批准的精确修复（默认只读预检）")
app.add_typer(repair_app, name="repair")

# 注释结构化与绑定子命令组（N 阶段：候选盘点 / 登记 / 状态，确定性）
notes_app = typer.Typer(help="注释结构化与绑定（候选盘点 / 登记 / 状态）")
app.add_typer(notes_app, name="notes")

# 分块作业暂存（D1/D2）：导出 / 拼回 / 恢复；不新增译文权威层
chunk_app = typer.Typer(help="分块作业暂存（导出 / 拼回 / 恢复）")
app.add_typer(chunk_app, name="chunk")

# 源文实印疑误登记（D3）：只记录证据，不改写 source
errata_app = typer.Typer(help="源文实印疑误登记（proposed/confirmed/rejected）")
app.add_typer(errata_app, name="errata")

_CONFIG_PATH = "config.yaml"


def _pdf_progress(page: int, total: int) -> None:
    """PDF 逐页进度提示（stderr；每 10 页或末页一行，issue #30 §4.4）。"""
    if total and (page == total or page % 10 == 0):
        typer.echo(f"  解析 PDF {page}/{total} 页", err=True)


def _emit_plain(text: str) -> None:
    """输出纯文本（markdown/JSON 等）：绕过 rich 按终端宽度自动换行。

    rich 默认会在控制台宽度处折行并插入真实换行，破坏机器可解析正文
    （JSON、markdown 表格等）。``soft_wrap=True`` 关闭换行与裁切。
    """
    console.print(text, soft_wrap=True, markup=False, highlight=False)


def _emit_json(text: str) -> None:
    """输出机器可读 JSON：绕过 rich 按终端宽度自动换行。

    rich 默认会在控制台宽度处折行，长字段（章节标题、路径）会被插入真实换行，
    使 ``json.loads`` 失败、机器指针不可用（2026-10-05 真书实测发现）。
    ``soft_wrap=True`` 关闭换行与裁切。
    """
    _emit_plain(text)


def _command_error(exc: Exception, *, json_output: bool) -> None:
    """可预期输入错误：JSON 单一 stdout，文本错误走 stderr，均非零退出。"""
    from .preprocess.artifacts import ArtifactContractError

    error = (
        exc.to_dict()
        if isinstance(exc, ArtifactContractError)
        else {
            "code": "E_INPUT",
            "message": str(exc),
        }
    )
    if json_output:
        _emit_json(json.dumps({"error": error}, ensure_ascii=False))
    else:
        typer.echo(f"操作失败：{exc}", err=True)
    raise typer.Exit(1) from None


def _find_workspace(base: Path) -> Path:
    if (base / "publication.json").is_file():
        return base
    candidates = sorted(base.glob("*/publication.json"))
    if not candidates:
        raise typer.BadParameter(f"未找到工作区（缺少 publication.json）：{base}")
    if len(candidates) > 1:
        names = ", ".join(c.parent.name for c in candidates)
        raise typer.BadParameter(f"存在多个工作区（{names}）；请用 --workspace 指定")
    return candidates[0].parent


def _store_from(workspace: str | None, cfg, *, recovery: bool = False) -> RunStore:
    base = Path(workspace) if workspace else Path(cfg.paths.workspaces_dir)
    ws = _find_workspace(base)
    store = RunStore(ws)
    if not store.exists():
        raise typer.BadParameter(f"工作区未初始化：{ws}")
    if not recovery:
        from .align_rebuild import assert_no_pending_align
        from .safe_repair import assert_no_pending

        try:
            assert_no_pending(store)
            assert_no_pending_align(store)
        except (ValueError, OSError) as exc:
            raise typer.BadParameter(str(exc)) from None
    return store


@app.command()
def init(
    input: str = typer.Argument(..., help="源文件路径"),
    reference: list[str] | None = typer.Option(None, "--reference", help="参考材料（可多次）"),
    original: str | None = typer.Option(
        None, "--original", help="交付原件归档到 references/user/（issue #30 §4.6）"
    ),
    progress: bool = typer.Option(False, "--progress", help="长任务（PDF 逐页）进度到 stderr"),
    target: str | None = typer.Option(None, "--target", help="目标语言（ISO 639-1）"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区根目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """初始化工作区：source/ + publication.json + 四层结构拆分。"""
    cfg = load_config(config or _CONFIG_PATH)
    try:
        store = orch.init(
            input,
            config=cfg,
            target_language=target,
            references=reference,
            workspace_dir=workspace or cfg.paths.workspaces_dir,
            original=original,
            progress=_pdf_progress if progress else None,
        )
    except (ValueError, OSError) as e:
        raise typer.Exit(f"初始化失败：{e}") from None
    pub = store.load_publication()
    console.print(f"[green]工作区已初始化：[/green]{store.dir}")
    console.print(f"  书名：{pub.meta.title}")
    console.print(f"  目标语言：{pub.meta.target_language}")


@app.command()
def convert(
    input: str | None = typer.Argument(None, help="源文件路径（省略则在工作区内转换）"),
    output: str | None = typer.Option(None, "-o", "--output", help="输出 EPUB 路径"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    theme: str | None = typer.Option(None, "--theme", help="排版主题（standard/compact/spacious）"),
    nav_depth: int | None = typer.Option(
        None, "--nav-depth", help="目录最大嵌套深度（1–6，默认取配置 output.nav_depth）"
    ),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """仅转换（不翻译）：归一化 + 结构 + EPUB + QA。"""
    cfg = load_config(config or _CONFIG_PATH)
    try:
        if input:
            store = orch.init(
                input, config=cfg, workspace_dir=workspace or cfg.paths.workspaces_dir
            )
        else:
            store = _store_from(workspace, cfg)
        out = orch.convert(
            store,
            output=output,
            theme=theme or cfg.output.theme,
            nav_depth=nav_depth,
            config=cfg,
        )
        console.print(f"[green]EPUB 已生成：[/green]{out}")
        report = orch.qa(store, epub_path=str(out))
        console.print(
            f"  G4 审计：{report['g4_audit']}；epubcheck errors：{report['g4_epubcheck_errors']}"
        )
    except (ValueError, OSError, orch.OrchestrationError) as e:
        raise typer.Exit(f"转换失败：{e}") from None


@app.command()
def status(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    all_workspaces: bool = typer.Option(
        False, "--all", help="总览 base 目录下所有工作区（多工作区台账，issue #32）"
    ),
    only: list[str] | None = typer.Option(
        None,
        "--only",
        help="只扫描指定工作区（相对 base 的路径或绝对路径，可重复；隐含 --all）",
    ),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """查看工作区进度 / 状态机（--all 全量总览，--only 定向扫描）。"""
    try:
        cfg = load_config(config or _CONFIG_PATH)
        if all_workspaces or only:
            rows = orch.status_all(workspace or cfg.paths.workspaces_dir, only=only)
        else:
            store = _store_from(workspace, cfg)
            data = orch.status(store, config=cfg)
    except (ValueError, OSError, typer.BadParameter) as exc:
        _command_error(exc, json_output=json_output)
    if all_workspaces or only:
        if json_output:
            _emit_json(json.dumps(rows, ensure_ascii=False, indent=2))
            if any(r.get("error") for r in rows):
                raise typer.Exit(1)
            return
        console.print(f"工作区总览：{len(rows)} 个（base={workspace or cfg.paths.workspaces_dir}）")
        for r in rows:
            console.print(
                f"  {r['progress']:18s} {r['slug']:32s} 单元 {r['units_total']:4d}  {r['title']}"
            )
            if r.get("error"):
                typer.echo(r["error"]["message"], err=True)
        if any(r.get("error") for r in rows):
            raise typer.Exit(1)
        return
    if json_output:
        _emit_json(json.dumps(data, ensure_ascii=False, indent=2))
        return
    console.print(f"工作区：{store.dir}")
    console.print(f"  书名：{data['title']}（{data['slug']}）")
    console.print(f"  目标语言：{data['target_language']}")
    console.print(f"  单元数：{data['units_total']}")
    for u in data["units"]:
        console.print(f"    {u['id']:24s} {u['kind']:10s} {u['status']}")
    if data.get("stale"):
        console.print("  [yellow]⚠ 有产物未登记（translation/align 存在但状态未推进）：[/yellow]")
        for s in data["stale"]:
            console.print(f"    {s['id']}（当前 {s['status']}）→ 运行 auto-epublizer import 登记")
    next_tasks = data.get("next_tasks") or []
    if next_tasks:
        head = next_tasks[0]
        scope = f" {head['unit']}" if head.get("unit") else ""
        console.print(f"  下一步：[cyan]{head['kind']}[/cyan]{scope} — {head['hint']}")


@app.command()
def ledger(
    workspace: str | None = typer.Option(
        None, "--workspace", help="工作区根目录（缺省取 config.paths.workspaces_dir）"
    ),
    only: list[str] | None = typer.Option(
        None,
        "--only",
        help="只扫描指定工作区（相对 base 的路径或绝对路径，可重复）",
    ),
    output: str | None = typer.Option(None, "-o", "--output", help="写入文件（缺省 stdout）"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
    json_output: bool = typer.Option(False, "--json", help="输出结构化台账 JSON"),
) -> None:
    """输出跨书台账 markdown（issue #32）：机器可重算字段 + 待 agent 填的领域/摘要；--only 定向扫描。"""
    try:
        cfg = load_config(config or _CONFIG_PATH)
        rows = orch.status_all(workspace or cfg.paths.workspaces_dir, only=only)
        text = (
            json.dumps(rows, ensure_ascii=False, indent=2)
            if json_output
            else orch.render_ledger(rows)
        )
        if output:
            Path(output).write_text(text, encoding="utf-8")
    except (ValueError, OSError, typer.BadParameter) as exc:
        _command_error(exc, json_output=json_output)
    if json_output:
        _emit_json(text)
        if any(r.get("error") for r in rows):
            raise typer.Exit(1)
        return
    if output:
        console.print(f"[green]台账已写入：[/green]{output}（{len(rows)} 个工作区）")
    else:
        # markdown 表格每条记录必须保持一行：走纯文本输出，不经 Rich 折行（issue #33）
        _emit_plain(text)
    if any(r.get("error") for r in rows):
        for row in rows:
            if row.get("error"):
                typer.echo(f"{row['slug']}：{row['error']['message']}", err=True)
        raise typer.Exit(1)


@app.command()
def work_root(
    directory: str = typer.Argument(..., help="目标目录（将在此生成标准长期工作区）"),
    force: bool = typer.Option(False, "--force", help="覆盖已存在的同名文件"),
    dry_run: bool = typer.Option(False, "--dry-run", help="只逐项预览将新建/跳过的文件，不写盘"),
) -> None:
    """生成标准长期多书工作区骨架（inbox/sources/workspaces/docs/references + 规范/配置/说明）。"""
    from .workroot import WorkRootError, create_work_root

    try:
        result = create_work_root(directory, force=force, dry_run=dry_run)
    except WorkRootError as e:
        raise typer.Exit(f"生成失败：{e}") from None
    prefix = "[yellow]预演（未写盘）：[/yellow]" if dry_run else "[green]长期工作区已生成：[/green]"
    console.print(f"{prefix}{result['dir']}")
    console.print(f"  新建 {len(result['created'])} 项；跳过 {len(result['skipped'])} 项")
    missing = result.get("missing") or []
    if result.get("mature"):
        console.print(
            f"  [yellow]已是成熟工作根：缺项 {len(missing)} 项只报告，未自动补齐"
            "（确需补齐用 --force）[/yellow]"
        )
        for item in missing:
            console.print(f"  ! {item}")
    if dry_run:
        for item in result["created"]:
            console.print(f"  + {item}")
        for item in result["skipped"]:
            console.print(f"  = {item}")
        return
    console.print(f"  各组件功能与用法见 {result['dir']}/README.md（下一步把待处理源放入 inbox/）")


@repair_app.command("apply")
def repair_apply_cmd(
    plan: str = typer.Argument(..., help="逐项批准的精确替换 JSON 计划"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    apply: bool = typer.Option(False, "--apply", help="实际写入；默认只读 dry-run"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """整组预检后才可写入；不自动推进出版状态。"""
    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        data = orch.repair_apply(
            store, json.loads(Path(plan).read_text(encoding="utf-8")), apply=apply
        )
    except (ValueError, OSError) as exc:
        console.print(f"修复失败：{exc}")
        raise typer.Exit(1) from None
    _emit_json(json.dumps(data, ensure_ascii=False, indent=2))


@repair_app.command("recover")
def repair_recover_cmd(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """显式回滚未决修复；他人新改动一律拒绝覆盖。"""
    store = _store_from(workspace, load_config(config or _CONFIG_PATH), recovery=True)
    try:
        data = orch.repair_recover(store)
    except (ValueError, OSError) as exc:
        console.print(f"恢复失败：{exc}")
        raise typer.Exit(1) from None
    _emit_json(json.dumps(data, ensure_ascii=False, indent=2))
    if data.get("status") == "incomplete":
        raise typer.Exit(1)


@evidence_app.command("layout")
def evidence_layout_cmd(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    json_output: bool = typer.Option(False, "--json", help="输出只读版面候选 JSON"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """只读导出栏/缩进/段落边界候选（C2）；不改源文或结构。"""
    try:
        store = _store_from(workspace, load_config(config or _CONFIG_PATH))
        data = orch.layout_candidates(store)
    except (ValueError, OSError) as exc:
        raise typer.Exit(f"版面证据读取失败：{exc}") from None
    if json_output:
        _emit_json(json.dumps(data, ensure_ascii=False, indent=2))
        return
    console.print(
        f"版面候选：{data['page_count']} 页，未知 {len(data['unknown_pages'])} 页，"
        f"块类型 {data['counts']}；只读，须人工核证"
    )


@evidence_app.command("toc")
def evidence_toc_cmd(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    json_output: bool = typer.Option(False, "--json", help="输出只读目录来源模型 JSON"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """只读导出目录结构视图与原版目录行去向（D1）。"""
    try:
        store = _store_from(workspace, load_config(config or _CONFIG_PATH))
        data = orch.toc_model(store)
    except (ValueError, OSError) as exc:
        raise typer.Exit(f"目录模型读取失败：{exc}") from None
    if json_output:
        _emit_json(json.dumps(data, ensure_ascii=False, indent=2))
        return
    console.print(
        f"目录模型：{len(data['nodes'])} 个节点，原版条目 "
        f"{sum(len(item['entries']) for item in data['original'])} 条，"
        f"未决 {len(data['unresolved'])} 条；只读，须人工核证"
    )


@evidence_app.command("source")
def evidence_source_cmd(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    note_id: list[str] | None = typer.Option(
        None, "--note-id", help="只输出指定 note_id 的证据，可重复；不缩小未选注的范围"
    ),
    json_output: bool = typer.Option(False, "--json", help="输出只读源证据 JSON"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """保留原始页/栏/块和源 TOC；只给候选，不自动合并或删改。"""
    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        data = orch.source_evidence(store, note_ids=note_id)
    except (ValueError, OSError, orch.OrchestrationError) as exc:
        raise typer.Exit(f"源证据读取失败：{exc}") from None
    if json_output:
        _emit_json(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        registered = data["note_evidence"]
        inventory = data.get("note_inventory") or {}
        console.print(
            f"源证据：{len(data['blocks'])} 块，{len(data['note_candidates'])} 注释候选；"
            f"源注候选块 {inventory.get('counts', {}).get('note_like_blocks', 0)}，"
            f"跨页注尾候选 {len(data.get('note_tail_pairs') or [])}；"
            f"已注册注文 {registered.get('selected', 0)}/{registered.get('total', 0)} 条；须人工核证"
        )


@evidence_app.command("toc-diff")
def evidence_toc_diff_cmd(
    epub: str | None = typer.Option(None, "--epub", help="EPUB 路径（缺省 output/<slug>.epub）"),
    output: str | None = typer.Option(
        None, "-o", "--output", help="输出路径（缺省 preprocessing/toc-diff.json）"
    ),
    json_output: bool = typer.Option(False, "--json", help="只读目录 diff JSON"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """印刷目录 ↔ EPUB nav 逐项对账（#58d）：只报匹配与单边证据。"""
    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        data = orch.toc_diff(store, epub=epub, output=output)
    except (ValueError, OSError, orch.OrchestrationError) as exc:
        raise typer.Exit(f"目录 diff 失败：{exc}") from None
    if json_output:
        _emit_json(json.dumps({k: v for k, v in data.items() if k != "path"}, ensure_ascii=False))
        return
    if data["status"] != "ok":
        console.print(f"目录 diff 未知：{data['reason']}；只读，不生成目录")
        raise typer.Exit(1)
    counts = data["counts"]
    console.print(
        f"目录 diff：印刷 {counts['printed']} 条，nav {counts['nav']} 条；"
        f"匹配 {counts['matched']}，仅印刷 {counts['printed_only']}，"
        f"仅 nav {counts['nav_only']}，歧义 {counts['ambiguous']}，"
        f"href 缺失 {counts['href_missing']}；只读，须人工核证"
    )


@evidence_app.command("index")
def evidence_index_cmd(
    output: str | None = typer.Option(
        None, "-o", "--output", help="输出路径（缺省 preprocessing/index-evidence.json）"
    ),
    json_output: bool = typer.Option(False, "--json", help="只读索引证据 JSON"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """逐条索引证据（#58/#57）：条目、页码引用、源页定位与孤页候选。"""
    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        data = orch.index_evidence(store, output=output)
    except (ValueError, OSError, orch.OrchestrationError) as exc:
        raise typer.Exit(f"索引证据导出失败：{exc}") from None
    if json_output:
        _emit_json(json.dumps({k: v for k, v in data.items() if k != "path"}, ensure_ascii=False))
        return
    entries = sum(unit.get("entry_count", 0) for unit in data["units"])
    orphans = sum(len(unit.get("orphan_page_refs") or []) for unit in data["units"])
    console.print(
        f"索引证据：{len(data['units'])} 个索引单元，{entries} 条；"
        f"孤页候选 {orphans} 条；来源 {data['source_kind']}；只读，须人工核证"
    )


@evidence_app.command("page-numbers")
def evidence_page_numbers_cmd(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    json_output: bool = typer.Option(False, "--json", help="只读页码策略证据 JSON"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """只读声明目录/索引页码策略；重复目录只报候选，不改源件。"""
    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        data = orch.page_number_evidence(store)
    except (ValueError, OSError, orch.OrchestrationError) as exc:
        raise typer.Exit(f"页码策略读取失败：{exc}") from None
    if json_output:
        _emit_json(json.dumps(data, ensure_ascii=False, indent=2))
        return
    console.print(
        f"页码策略：{len(data['units'])} 个目录/索引单元，"
        f"重复目录候选 {len(data['duplicate_toc_candidates'])} 组；仅声明，不改源件"
    )


@evidence_app.command("report")
def evidence_report_cmd(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    epub: str | None = typer.Option(None, "--epub", help="显式待核成品"),
    external_source: str | None = typer.Option(
        None, "--external-source", help="显式外部源件；未给出记 unknown"
    ),
    copy: list[str] | None = typer.Option(None, "--copy", help="预期副本，逐件核字节，可重复"),
    json_output: bool = typer.Option(False, "--json", help="只读 JSON 证据（不运行 QA）"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """重做只读证据：pass/fail/unknown/manual；不等于语义验收。"""
    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        data = orch.quality_evidence(
            store, epub_path=epub, external_source=external_source, copies=copy
        )
    except (ValueError, OSError, orch.OrchestrationError) as exc:
        raise typer.Exit(f"证据读取失败：{exc}") from None
    if json_output:
        _emit_json(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        for item in data["checks"]:
            console.print(f"{item['status']} {item['id']}：{item['scope']}")
    if any(item["status"] == "fail" for item in data["checks"]):
        raise typer.Exit(1)


@evidence_app.command("breaks")
def evidence_breaks_cmd(
    output: str | None = typer.Option(
        None, "-o", "--output", help="输出路径（缺省 preprocessing/breaks.jsonl）"
    ),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """导出相邻页边界证据，供 agent 裁定跨页断段（issue #14）。"""
    cfg = load_config(config or _CONFIG_PATH)
    store = _store_from(workspace, cfg)
    try:
        result = orch.evidence_breaks(store, output=output)
    except (ValueError, OSError, orch.OrchestrationError) as e:
        raise typer.Exit(f"证据导出失败：{e}") from None
    console.print(
        f"[green]页边界证据已生成：[/green]{result['path']}"
        f"（{result['breaks']} 条，候选 {result['candidates']}）"
    )


@evidence_app.command("notes")
def evidence_notes_cmd(
    unit: str | None = typer.Option(None, "--unit", help="只读查看指定单元的旧数字注码证据"),
    note_id: list[str] | None = typer.Option(
        None, "--note-id", help="只导出指定 note_id（可重复）；缺省导出全部登记注文"
    ),
    output: str | None = typer.Option(
        None, "-o", "--output", help="输出路径（缺省 preprocessing/notes-evidence.json）"
    ),
    json_output: bool = typer.Option(False, "--json", help="输出只读 JSON（含逐条定位）"),
    render: bool = typer.Option(False, "--render", help="按需渲染注文局部裁剪图（显式写入）"),
    dpi: int = typer.Option(150, "--dpi", help="裁剪图分辨率（36–600，默认 150）"),
    max_crops: int = typer.Option(200, "--max-crops", help="单次最多渲染张数（默认 200）"),
    mark_reviewed: list[str] | None = typer.Option(
        None, "--mark-reviewed", help="登记指定 note_id 已审阅，可重复"
    ),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """逐条注文源页证据（C1）：定位到页/块/几何框；--render 才生成裁剪图。"""
    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        if unit is not None:
            if note_id or output or render or mark_reviewed:
                raise ValueError("--unit 不可与登记注文的导出或裁剪选项合用")
            from .preprocess.source_evidence import collect_note_anchors

            anchors = collect_note_anchors(store, unit)
            _emit_json(json.dumps(anchors, ensure_ascii=False, indent=2))
            return
        data = orch.evidence_notes(
            store,
            note_ids=note_id,
            output=output,
            render=render,
            dpi=dpi,
            max_crops=max_crops,
            mark_reviewed=mark_reviewed,
        )
    except (ValueError, OSError, orch.OrchestrationError) as exc:
        raise typer.Exit(f"注文证据导出失败：{exc}") from None
    if json_output:
        _emit_json(json.dumps({k: v for k, v in data.items() if k != "path"}, ensure_ascii=False))
    else:
        if not data["registered"]:
            console.print("未登记注释：structured/notes.json 不存在（先运行 notes register）")
            raise typer.Exit(1)
        coverage = "、".join(f"{k}={v}" for k, v in sorted(data["coverage"].items())) or "无"
        console.print(
            f"[green]注文证据已生成：[/green]{data['path']}（{data['selected']}/{data['total']} 条）"
        )
        console.print(f"  定位状态：{coverage}")
        if data.get("render"):
            counts = data["render"]["counts"] or {}
            console.print(
                f"  裁剪图：rendered={counts.get('rendered', 0)}"
                f" reused={counts.get('reused', 0)}"
                f" deferred={counts.get('deferred', 0)}"
                f" reviewed={counts.get('reviewed', 0)}"
            )
        if data["missing_note_ids"]:
            console.print(
                f"  [yellow]请求的 note_id 不存在：[/yellow]{'、'.join(data['missing_note_ids'])}"
            )
    if data["missing_note_ids"]:
        raise typer.Exit(1)


@evidence_app.command("table")
def evidence_table_cmd(
    expected: Path = typer.Argument(..., help="人工核过的单表 XHTML 基准"),
    epub: Path = typer.Option(..., "--epub", help="待核成品"),
    member: str = typer.Option(..., "--member", help="表格所在的 EPUB 成员路径"),
    number: int = typer.Option(1, "--table", min=1, help="成员内的表格序号"),
) -> None:
    """只读逐格核对 EPUB 表格，输出 JSON。"""
    from xml.etree.ElementTree import ParseError
    from zipfile import BadZipFile

    from .table_evidence import compare_table

    try:
        result = compare_table(expected, epub, member, number)
    except (ValueError, OSError, ParseError, BadZipFile) as exc:
        raise typer.Exit(f"表格核对失败：{exc}") from None
    _emit_json(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] == "fail":
        raise typer.Exit(1)


@evidence_app.command("partition")
def evidence_partition_cmd(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    json_output: bool = typer.Option(False, "--json", help="输出只读分区账本 JSON"),
    save_tasks: bool = typer.Option(False, "--save-tasks", help="保存供 status 读取的清洗候选"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """源行分区账本（#62/#58）：逐行去向、重复对位、跨块区间；默认只读。"""
    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        data = orch.source_partition(store, save_tasks=save_tasks)
    except (ValueError, OSError, orch.OrchestrationError) as exc:
        raise typer.Exit(f"分区账本读取失败：{exc}") from None
    if json_output:
        _emit_json(json.dumps(data, ensure_ascii=False, indent=2))
    elif data["status"] != "ok":
        console.print(f"分区账本不可用：{data['reason']}（缺原始证据时不判完整）")
        raise typer.Exit(1)
    else:
        counts = data["counts"]
        console.print(
            f"源分区：{data['source_lines']} 行 → 正文 {counts['body']}、注文 {counts['note']}、"
            f"已批准噪声 {counts['noise']}、未决 {counts['unresolved']}；"
            f"目标端多出 {len(data['destination_extra'])} 行，"
            f"清洗待核候选 {len(data['cleanup_candidates'])} 条"
        )
    if data["status"] == "ok" and data["counts"]["unresolved"]:
        raise typer.Exit(1)


@notes_app.command("candidates")
def notes_candidates_cmd(
    output: str | None = typer.Option(
        None, "-o", "--output", help="输出路径（缺省 preprocessing/note_candidates.jsonl）"
    ),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """导出注释候选（零 token；只读取结构化正文，重跑保留已有处置）。"""
    cfg = load_config(config or _CONFIG_PATH)
    store = _store_from(workspace, cfg)
    try:
        result = orch.notes_candidates(store, output=output)
    except (ValueError, OSError, orch.OrchestrationError) as e:
        raise typer.Exit(f"注释候选导出失败：{e}") from None
    kinds = "、".join(f"{k}={v}" for k, v in sorted(result["by_kind"].items()))
    console.print(f"[green]注释候选已导出：[/green]{result['candidates']} 条（{kinds}）")
    console.print(
        f"  写入 {result['path']}；保留已有处置 {result['dispositions_kept']} 条；"
        "逐条核证后写 disposition=note|not_note"
    )


@notes_app.command("register")
def notes_register_cmd(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """登记 structured/notes.json（分离登记门：契约校验 + 摘要写 publication.json）。"""
    cfg = load_config(config or _CONFIG_PATH)
    store = _store_from(workspace, cfg)
    try:
        result = orch.register_notes(store)
    except (ValueError, OSError, orch.OrchestrationError) as e:
        raise typer.Exit(f"注释登记失败：{e}") from None
    s = result["summary"]
    console.print(
        f"[green]注释已登记：[/green]注文 {s['notes']} 条 / 引用 {s['references']} 条 / "
        f"作用域 {s['scopes']} 个（inventory={s['inventory']}）"
    )


@notes_app.command("review")
def notes_review_cmd(
    json_output: bool = typer.Option(False, "--json", help="输出候选与处置 JSON"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """生成注文语言候选（C2）：源译相同/目标缺失/无目标文字，逐条待 agent 处置。

    只写 ``preprocessing/note-review.json``，不修改 notes.json；处置绑定源/目标摘要，
    译文一变即失效重开。``disposition`` 取 ``translated`` 或 ``retain_original``，
    两者都必须写 ``reason``；未闭合候选由 QA 阻断放行。
    """
    from .note_review import write_review

    cfg = load_config(config or _CONFIG_PATH)
    store = _store_from(workspace, cfg)
    try:
        payload, path = write_review(store)
    except (ValueError, OSError, orch.OrchestrationError) as exc:
        raise typer.Exit(f"注文候选生成失败：{exc}") from None
    candidates = [e for e in payload["entries"] if e["signals"]]
    open_count = sum(1 for e in candidates if not e.get("disposition"))
    if json_output:
        _emit_json(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    console.print(
        f"[green]注文候选已生成：[/green]{path}（注文 {len(payload['entries'])} 条，"
        f"候选 {len(candidates)} 条，未处置 {open_count} 条）"
    )
    for entry in candidates[:10]:
        signals = "、".join(entry["signals"])
        state = entry.get("disposition") or "未处置"
        console.print(f"  {entry['note_id']}：{signals} → {state}")
    if len(candidates) > 10:
        console.print(f"  …其余 {len(candidates) - 10} 条见文件")
    if payload["unknown_note_ids"]:
        console.print(
            f"  [yellow]处置引用了不存在的 note_id：[/yellow]{'、'.join(payload['unknown_note_ids'])}"
        )


@notes_app.command("status")
def notes_status_cmd(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """注释登记状态（只读）：摘要 / 失效 / 候选处置进度。"""
    cfg = load_config(config or _CONFIG_PATH)
    store = _store_from(workspace, cfg)
    try:
        data = orch.notes_status(store)
    except (ValueError, OSError, orch.OrchestrationError) as e:
        raise typer.Exit(f"注释状态读取失败：{e}") from None
    if json_output:
        _emit_json(json.dumps(data, ensure_ascii=False, indent=2))
        return
    reg = data.get("registered")
    if reg:
        console.print(
            f"已登记：注文 {reg.get('notes')} 条 / 引用 {reg.get('references')} 条"
            f"（inventory={reg.get('inventory')}）"
            + ("[red]；摘要已失效（源注文已变更）[/red]" if data["stale"] else "")
        )
    else:
        console.print("未登记（publication.json.notes 为空）")
    cand = data["candidates"]
    if cand["exists"]:
        console.print(
            f"候选：{cand['total']} 条，未决 {cand['pending']} 条"
            + ("[yellow]（须逐条核证处置）[/yellow]" if cand["pending"] else "")
        )
    src = data["source_notes"]
    console.print(f"源注文：{'有' if src['exists'] else '无'}（{src['path']}）")
    tgt = data["translation_notes"]
    console.print(f"译注：{'有' if tgt['exists'] else '无'}（{tgt['path']}）")
    review = data.get("review") or {}
    if review.get("applicable"):
        console.print(
            f"语言核验：{review.get('status')}，未闭合 {review.get('open', 0)} 条"
            + ("[yellow]（先运行 notes review 并逐条处置）[/yellow]" if review.get("open") else "")
        )


@app.command()
def build(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    output: str | None = typer.Option(None, "-o", "--output", help="输出 EPUB 路径"),
    theme: str | None = typer.Option(None, "--theme", help="排版主题（standard/compact/spacious）"),
    nav_depth: int | None = typer.Option(
        None, "--nav-depth", help="目录最大嵌套深度（1–6，默认取配置 output.nav_depth）"
    ),
    toc_page: bool | None = typer.Option(
        None, "--toc-page/--no-toc-page", help="生成可点击目录页（覆盖配置 output.toc_page）"
    ),
    css: str | None = typer.Option(
        None, "--css", help="按书样式 CSS（工作区内相对路径，覆盖配置 output.css）"
    ),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
    json_output: bool = typer.Option(False, "--json", help="输出成品路径与源文回退单元 JSON"),
) -> None:
    """从译文（缺省回退源文）封装 EPUB。"""
    try:
        cfg = load_config(config or _CONFIG_PATH)
        if toc_page is not None:
            cfg.output.toc_page = toc_page
        if css is not None:
            cfg.output.css = css
        store = _store_from(workspace, cfg)
        out = orch.build(
            store,
            output=output,
            theme=theme or cfg.output.theme,
            nav_depth=nav_depth,
            config=cfg,
        )
        st = orch.status(store)
    except (ValueError, OSError, typer.BadParameter) as e:
        _command_error(e, json_output=json_output)
    # 源文回退提示（现场报告 #8）：build 对缺译单元回退源文，且不再推进其状态——
    # 这里显式告知源文回退，避免 operator 误以为所有单元都已有译文。
    missing = [u["id"] for u in st["units"] if not u["has_translation"]]
    if json_output:
        _emit_json(
            json.dumps(
                {
                    "epub": str(out),
                    "fallback_units": missing,
                    "producer": f"auto-epublizer@{__version__}",
                },
                ensure_ascii=False,
            )
        )
        return
    if missing:
        shown = "、".join(missing[:8]) + ("…" if len(missing) > 8 else "")
        console.print(
            f"[yellow]⚠ {len(missing)} 个单元缺译文，已按源文打包（状态未推进 built）：{shown}[/yellow]"
        )
    # 来源可识别（#40 §5.2）：build 日志固定带工具与许可证行（不出网、不做部署识别）
    console.print(
        f"[green]EPUB 已生成：[/green]{out}"
        f"[dim]（auto-epublizer {__version__}，AGPL-3.0-only；"
        f"https://github.com/Misaka0x26FE/auto-epublizer）[/dim]"
    )


@app.command()
def cover(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    out: str | None = typer.Option(None, "-o", "--out", help="额外导出 PNG 路径（登记仍在工作区）"),
    style: str | None = typer.Option(
        None,
        "--style",
        "--template",
        help="版式：quarto（界栏，默认）或 hanze-academic（汉译学术本）；旧版 magadan 已停用",
    ),
    palette: str | None = typer.Option(
        None,
        "--palette",
        help="配色：quarto 取 ink/oxblood/forest/indigo/aubergine/slate/rust/paper；"
        "hanze 取 ochre/forest/moss/ink/navy/plum",
    ),
    accent: str | None = typer.Option(
        None, "--accent", help="hanze 主色（#RRGGBB），覆盖 --palette 的主色"
    ),
    motif: str | None = typer.Option(
        None, "--motif", help="hanze 意象区：none（默认）/globe（经纬网地球）/arch（尖拱窗）"
    ),
    series: str | None = typer.Option(
        None, "--series", help="hanze 丛书行（英文小字，如 STUDIES IN … · 229）"
    ),
    subtitle: str | None = typer.Option(None, "--subtitle", help="中文副题（元数据里没有时补）"),
    publisher_line: str | None = typer.Option(
        None, "--publisher-line", help="hanze 出版行（缺省取 publisher · date）"
    ),
    note_line: str | None = typer.Option(
        None, "--note-line", help="hanze 免责行（如「内部研究译本　不公开分发」）"
    ),
    credit_role: str | None = typer.Option(
        None, "--credit-role", help="署名后缀（默认「译」；给空串则只写署名）"
    ),
    fmt: str | None = typer.Option(
        None, "--format", help="输出格式：png/jpeg（hanze 默认 jpeg q92，其余 png）"
    ),
    imprint: str | None = typer.Option(None, "--imprint", help="底部署名（空串=不画署名）"),
    size: str | None = typer.Option(None, "--size", help="开本（a5/32k/b5/16k）"),
    dpi: int | None = typer.Option(None, "--dpi", help="位图分辨率（72–1200，默认 300）"),
    pdf_out: bool = typer.Option(False, "--pdf", help="同时输出印刷用 PDF"),
    remove: bool = typer.Option(False, "--remove", help="撤销生成封面（源封面不受影响）"),
    json_out: bool = typer.Option(False, "--json", help="机器可读输出"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """生成书封（quarto/界栏 或 hanze-academic/汉译学术本；构建时自动写 cover-image）。"""
    cfg = load_config(config or _CONFIG_PATH)
    store = _store_from(workspace, cfg)
    if remove:
        try:
            result = orch.delete_cover(store)
        except (ValueError, OSError, orch.OrchestrationError) as exc:
            raise typer.Exit(f"撤销封面失败：{exc}") from None
        if json_out:
            _emit_json(json.dumps(result, ensure_ascii=False))
        else:
            console.print("[green]已撤销生成封面[/green]（源封面未受影响）")
        return
    try:
        record = orch.generate_cover(
            store,
            out=out,
            style=style,
            palette=palette,
            imprint=imprint,
            size=size,
            dpi=dpi,
            pdf=pdf_out,
            config=cfg,
            overrides={
                k: v
                for k, v in {
                    "accent": accent,
                    "motif": motif,
                    "series": series,
                    "subtitle": subtitle,
                    "publisher_line": publisher_line,
                    "note_line": note_line,
                    "credit_role": credit_role,
                }.items()
                if v is not None
            },
            fmt=fmt,
        )
    except (ValueError, OSError, orch.OrchestrationError) as exc:
        raise typer.Exit(f"封面生成失败：{exc}") from None
    if json_out:
        _emit_json(json.dumps(record, ensure_ascii=False))
        return
    size_mm = record["size_mm"]
    console.print(
        f"[green]封面已生成：[/green]{store.dir / record['file']}"
        f"[dim]（{size_mm[0]}×{size_mm[1]} mm，{record['dpi']} dpi，"
        f"{record.get('style', '')}/{record['palette']}，{record.get('format', 'png')}）[/dim]"
    )
    if record.get("pdf"):
        console.print(f"[green]印刷 PDF：[/green]{store.dir / record['pdf']}")
    if record.get("export"):
        console.print(f"[green]已另存：[/green]{record['export']}")
    missing = record.get("fonts", {}).get("missing") or []
    if "script" in missing:
        console.print(
            "[yellow]⚠ 未找到行书字库，署名已降级为宋体。[/yellow]"
            "[dim]想要毛笔署名：安装志莽行书（OFL）或用 cover --imprint_font 指向 .ttf[/dim]"
        )
    if "latin" in missing:
        console.print("[yellow]⚠ 未找到拉丁衬线字体，原文书名已用中文字体排。[/yellow]")
    if record.get("source_cover") == "confirmed":
        console.print(
            "[yellow]⚠ 这本书已有确认的源封面（preprocessing/cover.json）："
            "build 会用源封面，生成件只留在工作区备查。[/yellow]"
        )
    else:
        console.print(
            "[dim]提示：build 会把这份封面写成 cover-image；之后若确认了源封面，源封面优先。[/dim]"
        )


@app.command()
def pdf(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    epub: str | None = typer.Option(
        None, "--epub", help="待排版的 EPUB 路径（缺省取 output/<slug>.epub）"
    ),
    output: str | None = typer.Option(
        None, "-o", "--output", help="输出 PDF 路径（缺省 output/<slug>.pdf）"
    ),
    size: str = typer.Option("a5", "--size", help="开本：a5（大 32 开，缺省）/32k/b5/16k"),
    body_pt: float = typer.Option(10.5, "--body-pt", help="正文字号（pt；五号 = 10.5）"),
    note_pt: float = typer.Option(8.5, "--note-pt", help="注文字号（pt；小五 = 8.5）"),
    line_height: float = typer.Option(1.55, "--line-height", help="行距（倍数）"),
    font_stack: str | None = typer.Option(
        None, "--font-stack", help="CSS 字体栈（缺省取 config.pdf.font_stack / AEP_PDF_FONT）"
    ),
    print_css: str | None = typer.Option(
        None, "--print-css", help="追加的印刷 CSS 文件（缺省取 config.pdf.print_css）"
    ),
    no_bookmarks: bool = typer.Option(False, "--no-bookmarks", help="不写 PDF 书签"),
    strict: bool = typer.Option(
        False, "--strict", help="实测字号偏差超过5%、纸张或版心溢出时失败并保留旧 PDF"
    ),
    json_out: bool = typer.Option(False, "--json", help="机器可读输出"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """把已构建的 EPUB 排成印刷版 PDF（派生件：不入 qa 摘要、不替代 EPUB）。"""
    from . import pdfexport

    def _fail(message: str) -> None:
        if json_out:
            _emit_json(json.dumps({"error": message}, ensure_ascii=False))
            raise typer.Exit(1)
        raise typer.Exit(f"排版失败：{message}")

    cfg = load_config(config or _CONFIG_PATH)
    store = _store_from(workspace, cfg)
    slug = store.load_publication().slug
    source = Path(epub) if epub else store.output_dir / f"{slug}.epub"
    if not source.is_file():
        _fail(f"未找到 EPUB：{source}")
    target = Path(output) if output else store.output_dir / f"{slug}.pdf"
    if size.lower() not in pdfexport.SIZES:
        _fail(f"未知开本：{size}（可选 {', '.join(pdfexport.SIZES)}）")
    css_value = print_css if print_css is not None else cfg.pdf.print_css
    css_text = ""
    if css_value:
        css_path = Path(css_value)
        if not css_path.is_absolute():
            css_path = store.dir / css_path
        try:
            css_text = css_path.read_text(encoding="utf-8")
        except OSError as exc:
            _fail(f"print.css 读取失败：{css_path}（{exc}）")
            return
    style = pdfexport.PrintStyle(
        size=size,
        body_pt=body_pt,
        note_pt=note_pt,
        line_height=line_height,
        font_stack=font_stack if font_stack is not None else cfg.pdf.font_stack,
        print_css=css_text,
    )
    try:
        result = pdfexport.render(source, target, style, bookmarks=not no_bookmarks, strict=strict)
    except (ValueError, RuntimeError, OSError) as exc:
        _fail(str(exc))
        return
    payload = {
        "pdf": str(result.out),
        "pages": result.pages,
        "sections": result.sections,
        "bookmarks": result.bookmarks,
        "size_mm": list(result.size_mm),
        "notes": list(result.notes),
        "diagnostics": result.diagnostics,
        "toc": result.toc,
        "metadata": result.metadata,
        "artifact": result.artifact,
    }
    if json_out:
        _emit_json(json.dumps(payload, ensure_ascii=False))
        return
    console.print(
        f"[green]PDF 已生成：[/green]{result.out}"
        f"（{result.pages} 页，{result.sections} 区段，{result.bookmarks} 条书签）"
    )
    for note in result.notes[:5]:
        console.print(f"[yellow]⚠ {note}[/yellow]")


@app.command(name="pdf-verify")
def pdf_verify(
    pdf: str = typer.Option(..., "--pdf", help="待核对的派生 PDF 路径"),
    json_output: bool = typer.Option(False, "--json", help="机器可读输出"),
) -> None:
    """按 PDF 旁的派生清单核对源 EPUB/PDF 字节；PDF 不进入 EPUB QA 摘要。"""
    from . import pdfexport

    verdict = pdfexport.verify_pdf_artifact(Path(pdf))
    if json_output:
        _emit_json(json.dumps(verdict, ensure_ascii=False, indent=2))
    else:
        for check in verdict["checks"]:
            status = "OK" if check["ok"] else "FAIL"
            console.print(f"  [{('green' if check['ok'] else 'red')}]{status}[/] {check['name']}")
        if verdict.get("error"):
            console.print(f"[red]{verdict['error']}[/red]")
    if not verdict["ok"]:
        raise typer.Exit(1)


@app.command()
def completeness(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
    json_output: bool = typer.Option(False, "--json", help="输出完整性候选与处置清单 JSON"),
) -> None:
    """扫描源书完整性候选并校验 preprocessing/completeness.json（零 token）。"""
    from .qa.completeness import audit_completeness

    try:
        cfg = load_config(config or _CONFIG_PATH)
        store = _store_from(workspace, cfg)
        result = audit_completeness(store)
    except (ValueError, OSError, RuntimeError, typer.BadParameter) as e:
        _command_error(e, json_output=json_output)
    if json_output:
        _emit_json(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        counts = result["counts"]
        console.print(
            f"  完整性候选：{counts.get('total', 0)}；未闭合：{counts.get('open', 0)}；"
            f"已修复：{counts.get('fixed', 0)}；保留："
            f"{counts.get('retained_source_image', 0) + counts.get('legitimate', 0) + counts.get('false_positive', 0)}"
        )
        for finding in result["findings"]:
            console.print(f"  {finding['code']}：{finding['message']}")
    if not result["ok"]:
        raise typer.Exit(1)


@app.command()
def qa(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    epub: str | None = typer.Option(None, "--epub", help="待检 EPUB 路径"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
    viewport: bool = typer.Option(False, "--viewport", help="启用 Chromium 窄屏渲染门"),
    viewport_widths: str | None = typer.Option(
        None, "--viewport-widths", help="视口宽度（逗号分隔；缺省 320,360,390）"
    ),
    json_output: bool = typer.Option(False, "--json", help="输出与 report.json 同口径的放行 JSON"),
) -> None:
    """结构审计 + epubcheck（写 report.json，聚合 G0–G5 放行判定）。"""
    try:
        cfg = load_config(config or _CONFIG_PATH)
        store = _store_from(workspace, cfg)
        widths = None
        if viewport_widths:
            try:
                widths = tuple(int(item.strip()) for item in viewport_widths.split(","))
            except ValueError:
                raise ValueError("--viewport-widths 必须是逗号分隔整数") from None
        report = orch.qa(
            store, epub_path=epub, config=cfg, viewport=viewport, viewport_widths=widths
        )
    except (ValueError, OSError, RuntimeError, typer.BadParameter) as e:
        _command_error(e, json_output=json_output)
    if json_output:
        _emit_json(json.dumps(report, ensure_ascii=False, indent=2))
        return
    console.print(
        f"  G4 审计：{report['g4_audit']}；epubcheck errors：{report['g4_epubcheck_errors']}；"
        f"passed：{report['passed']}"
    )
    console.print(
        f"  G0 告警：{len(report['g0_flags'])}；G1 候选：{report['g1_candidates']}；"
        f"G2 确认：{report['g2_confirmed']}（已修订 {report['g3_patched']}）；"
        f"差错率：{report['error_rate']}"
    )
    console.print(
        f"  硬门：术语命中 {report['g0_terminology_open']}；"
        f"结构违例 {report.get('g0_structure_open', 0)}；"
        f"术语冲突未裁决 {report.get('glossary_conflicts_open', 0)}；"
        f"完整性未闭合 {((report.get('completeness') or {}).get('counts') or {}).get('open', 0)}"
    )
    if report["released"]:
        console.print("  G5 放行：是")
    else:
        # 放行失败时把原因打出来：只显示「否」会让人去翻 report.json（现场报告 #8）。
        console.print(
            f"  G5 放行：[red]否[/red]（原因：{report.get('released_reason') or '未知'}）"
        )
    for finding in report.get("review_findings") or []:
        typer.echo(f"  {finding['code']}：{finding['path']}：{finding['message']}")
    missing = report.get("coverage_missing") or []
    if missing:
        typer.echo(f"  逐段覆盖率 {report.get('provenance_coverage')}（缺 {len(missing)} 段）：")
        previews = {
            f"{item['unit']}:{item['block']}": item["preview"]
            for item in report.get("coverage_missing_details") or []
        }
        for location in missing[:5]:
            typer.echo(f"    {location}：{previews.get(location, '')}")
    unknown = report.get("align_structure_unknown") or []
    if unknown:
        typer.echo(
            f"  块边界基线未知 {len(unknown)} 单元（历史工作区，未阻断）：" + "、".join(unknown[:8])
        )
    toc_findings = report.get("toc_page_findings") or []
    if toc_findings:
        typer.echo(f"  目录页对账（advisory）{len(toc_findings)} 条：")
        for finding in toc_findings[:5]:
            typer.echo(f"    {finding}")


@app.command()
def preprocess(
    input: str | None = typer.Argument(
        None, help="源文件路径（新书：init + facts；省略则刷新已有工作区的 facts）"
    ),
    reference: list[str] | None = typer.Option(None, "--reference", help="参考材料（可多次）"),
    original: str | None = typer.Option(
        None, "--original", help="交付原件归档到 references/user/（issue #30 §4.6）"
    ),
    progress: bool = typer.Option(False, "--progress", help="长任务（PDF 逐页）进度到 stderr"),
    target: str | None = typer.Option(None, "--target", help="目标语言（ISO 639-1）"),
    force: bool = typer.Option(
        False, "--force", help="原地重建 structured/ 与 facts（误中断恢复，issue #30 §4.2）"
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="与 --force 同用：只预览重建差异与清洗台账，不写盘"
    ),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区根目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """预处理事实收集（零 token）：嗅探/元数据/TOC/体检/规模 → preprocessing/facts.*。

    产出 facts.md 内含 agent 待办清单：方案决策（plan.md）、全局理解（global.md）、
    章节理解（units/）、术语预提取（terms.csv）、风险标注（risks.md）、汇总（report.md）。
    ``--force``（省略 input）：从 source/ 原地重建 structured/ 与 facts，单元状态重置为
    split（已有译文变 stale）。``--dry-run`` 只预演重建差异，不写盘、不改状态。
    """
    cfg = load_config(config or _CONFIG_PATH)
    try:
        if dry_run:
            if not force:
                raise typer.Exit("--dry-run 只能与 --force 同用（预览原地重建）")
            store = _store_from(workspace, cfg)
            preview = orch.rebuild(
                store, config=cfg, progress=_pdf_progress if progress else None, dry_run=True
            )
            counts = preview["counts"]
            console.print(
                "[yellow]预演（未写盘）：[/yellow]"
                f"新建 {counts['new']} / 变更 {counts['changed']} / 未变 {counts['unchanged']}"
            )
            for row in preview["units"]:
                if row["status"] == "unchanged":
                    continue
                console.print(
                    f"  [{row['status']}] {row['rel_path']} "
                    f"删除 {len(row['removed'])} / 候选 {len(row['candidates'])}"
                )
            return
        if force:
            store = _store_from(workspace, cfg)
            console.print(
                "[yellow]注意：原地重建会清空 structured/（含人工核证的 notes.json、raw/inserts）；"
                "如需保留请先备份[/yellow]"
            )
            result = orch.rebuild(store, config=cfg, progress=_pdf_progress if progress else None)
            console.print(
                "[yellow]已原地重建 structured/ 与 facts（单元状态重置为 split）[/yellow]"
            )
        else:
            if input:
                store = orch.init(
                    input,
                    config=cfg,
                    target_language=target,
                    references=reference,
                    workspace_dir=workspace or cfg.paths.workspaces_dir,
                    original=original,
                    progress=_pdf_progress if progress else None,
                )
            else:
                store = _store_from(workspace, cfg)
            result = orch.preprocess(store, config=cfg)
    except (ValueError, OSError, orch.OrchestrationError) as e:
        raise typer.Exit(f"预处理失败：{e}") from None
    facts = result["facts"]
    src = facts["source"]
    console.print(f"[green]预处理事实已生成：[/green]{result['facts_md']}")
    console.print(
        f"  类型={src.get('kind')} 单元={facts['structure']['totals']['units']} "
        f"词={facts['structure']['totals']['words']} 句={facts['structure']['totals']['sentences']}"
    )
    for s in facts["suggestions"]:
        console.print(f"  [yellow]提示：{s}[/yellow]")
    console.print(
        "  [dim]下一步：按 facts.md 的 agent 待办依次撰写 plan/global/units/terms/risks/report[/dim]"
    )


def _parse_generation_tools(raw: str | None) -> list[dict[str, str | None]] | None:
    """解析 ``--generation-tools`` 的 JSON 数组；坏输入明确报错，不静默忽略。

    每项须为 JSON 对象，字段值为字符串或 null（``name``/``version``/``task``/``url``/
    ``license``；缺键容忍）。``[]`` 表示明确未使用生成模型；未传选项返回 None（不动）。
    """
    if raw is None:
        return None
    from auto_common.workspace.models import validate_generation_tools

    try:
        data = json.loads(raw)
    except ValueError as e:
        raise ValueError(f"--generation-tools 不是合法 JSON：{e}") from None
    if not isinstance(data, list):
        raise ValueError("--generation-tools 必须是 JSON 数组")
    try:
        return validate_generation_tools(data)
    except ValueError as exc:
        raise ValueError(f"--generation-tools：{exc}") from None


@app.command()
def meta(
    title: str | None = typer.Option(
        None, "--title", help="书名（译名用 --title，源名不动则不传）"
    ),
    creator: str | None = typer.Option(None, "--creator", help="原作者"),
    translator: str | None = typer.Option(
        None,
        "--translator",
        help="译者（agent 自报框架名，如 OpenCode/DouBao；用户指定名优先；空串清空）",
    ),
    publisher: str | None = typer.Option(None, "--publisher", help="出版社"),
    date: str | None = typer.Option(None, "--date", help="出版日期"),
    rights: str | None = typer.Option(None, "--rights", help="版权/许可声明"),
    generation_tools: str | None = typer.Option(
        None,
        "--generation-tools",
        help=(
            "生成模型（LLM）署名：JSON 数组，每项 "
            '{"name":…,"version":…,"task":…,"url":…,"license":…}；[]=明确未使用生成模型'
        ),
    ),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """更新 DC 元数据（元数据核对与译者署名的写入口）。"""
    cfg = load_config(config or _CONFIG_PATH)
    store = _store_from(workspace, cfg)
    try:
        result = orch.set_meta(
            store,
            title=title,
            creator=creator,
            translator=translator,
            publisher=publisher,
            date=date,
            rights=rights,
            generation_tools=_parse_generation_tools(generation_tools),
        )
    except (ValueError, OSError, orch.OrchestrationError) as e:
        raise typer.Exit(f"元数据更新失败：{e}") from None
    console.print(f"[green]元数据已更新：[/green]{', '.join(result['updated'])}")


@app.command()
def doctor(
    json_output: bool = typer.Option(False, "--json", help="输出 JSON 能力报告"),
    ping: bool = typer.Option(False, "--ping", help="实际请求外部站点验证网络连通性（有超时风险）"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """环境与能力自检：工具链 / Python 依赖 / 外部解析 API 与网络（纯只读）。"""
    from .doctor import capabilities_summary, collect_capabilities

    cfg = load_config(config or _CONFIG_PATH)
    caps = collect_capabilities(cfg, ping=ping)
    if json_output:
        _emit_json(json.dumps(capabilities_summary(caps), ensure_ascii=False, indent=2))
        return
    ok_mark = "[green]✓[/green]"
    miss_mark = "[red]✗[/red]"
    for c in caps:
        mark = ok_mark if c.available else miss_mark
        console.print(f"  {mark} {c.name:18s} {c.detail or ('可用' if c.available else '缺失')}")
        if not c.available:
            if c.impact:
                console.print(f"      影响：{c.impact}")
            if c.hint:
                console.print(f"      应对：{c.hint}")
    console.print(
        "  [dim]multimodal（能否看图）与 search（有无搜索工具）CLI 无法探测，"
        "由 agent 自行判定并落盘 preprocessing/capabilities.md[/dim]"
    )


@app.command("import")
def import_cmd(
    unit: str | None = typer.Option(None, "--unit", help="只导入指定单元（缺省全部）"),
    terms: str | None = typer.Option(
        None, "--terms", help="导入 agent 提取的新术语提案（CSV，含 source/target/type 列）"
    ),
    reviewed: bool = typer.Option(
        False, "--reviewed", help="把已对齐（aligned）单元推进为 reviewed（审校通过后的登记）"
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help="对 reviewed/built 单元重跑阻断校验（交付后修订译文的重登记入口，issue #13）",
    ),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
    json_output: bool = typer.Option(False, "--json", help="输出导入、跳过、失败与告警 JSON"),
) -> None:
    """登记 agent 手写的 translation/ + align/（校验 + 推进状态 + 术语冲突外置）。"""
    try:
        cfg = load_config(config or _CONFIG_PATH)
        store = _store_from(workspace, cfg)
        result = orch.import_translations(
            store,
            unit_id=unit,
            terms_path=terms,
            mark_reviewed=reviewed,
            force=force,
            config=cfg,
        )
    except (ValueError, OSError, typer.BadParameter) as e:
        _command_error(e, json_output=json_output)
    if json_output:
        _emit_json(json.dumps(result, ensure_ascii=False, indent=2))
        if result["failed"]:
            raise typer.Exit(1)
        return
    if result["reviewed"]:
        console.print(
            f"[green]审校通过已登记：[/green]{len(result['reviewed'])} 个单元推进为 reviewed"
        )
    if result.get("revalidated"):
        console.print(
            f"[green]重校验通过（保持原状态）：[/green]{len(result['revalidated'])} 个单元"
        )
    for item in result["failed"]:
        console.print(f"[red]✗ {item['unit']}[/red]")
        for err in item["errors"]:
            console.print(f"    {err}")
    pending = result.get("pending") or []
    if pending:
        # 未译单元单列：它们是「待译」，不是「失败」（现场报告 #8）
        ids = "、".join(p["unit"] for p in pending)
        console.print(f"[dim]待译 {len(pending)} 个单元（尚无译文/对照表）：{ids}[/dim]")
    # 硬缺陷类（术语命中/标记/脚注守恒等）：红色 ✗；advisory（长度比等）：黄色 ⚠
    _HARD_CHECKS = {"terminology", "marker", "footnote", "table", "fidelity"}
    for w in result["warnings"][:20]:
        hard = bool(w.get("blocking", w["check"] in _HARD_CHECKS))
        color = "[red]" if hard else "[yellow]"
        mark = "✗" if hard else "⚠"
        console.print(
            f"{color}{mark} {w['unit']} {w['check']}：{w['message']}[/{color.strip('[]')}]"
        )
    if len(result["warnings"]) > 20:
        console.print(f"  … 共 {len(result['warnings'])} 条告警")
    n_term = sum(
        1 for w in result["warnings"] if bool(w.get("blocking", w["check"] in _HARD_CHECKS))
    )
    if n_term:
        console.print(
            f"[red]其中硬缺陷 {n_term} 条（术语命中/标记/脚注守恒等，真实缺陷），"
            f"须逐条核验清零后才能放行[/red]"
        )
    for item in result["skipped_details"]:
        console.print(f"[dim]- {item['unit']}：跳过（{item['reason']}）；{item['next']}[/dim]")
    # 注文语言候选在 import 阶段提前提示，不等最终 QA 才阻断
    from .note_review import summarize as summarize_note_review

    review = summarize_note_review(store)
    if review.get("applicable") and review.get("open"):
        console.print(
            f"[yellow]注文语言核验：{review.get('status')}，未闭合 {review['open']} 条；"
            "运行 notes review 并逐条处置（否则 qa 会以 notes_review_open 阻断）[/yellow]"
        )
    # 术语提案（--terms）：显式坏输入已在上游报错；这里让「空结果」可见（issue #36）
    terms_info = result.get("terms")
    if terms_info is not None:
        counts = terms_info["status_counts"]
        console.print(
            "术语落盘状态（analysis/glossary.csv）："
            + "、".join(f"{k}={v}" for k, v in counts.items())
        )
        if terms_info["proposed"]:
            extra = (
                f"；跳过 {terms_info['skipped']} 条（缺 source/target）"
                if terms_info.get("skipped")
                else ""
            )
            console.print(
                f"[green]术语提案已导入：[/green]{terms_info['proposed']} 条"
                f"（来源 {terms_info['path']}）{extra}"
            )
        else:
            console.print(
                f"[yellow]⚠ 术语提案 0 条：{terms_info['path']} 无有效数据行"
                "（需含 source/target 列与内容）[/yellow]"
            )
    # 术语冲突：本次新增 / 当前待裁决分开报（issue #35）——历史 resolved 不要求重裁
    new_conflicts = result.get("conflicts_new") or 0
    open_conflicts = result.get("conflicts_open") or 0
    if new_conflicts:
        console.print(
            f"[yellow]术语冲突 本次新增 {new_conflicts} 条已外置到 "
            f"analysis/glossary_conflicts.jsonl（当前待裁决 {open_conflicts} 条），"
            f"请裁决后写回 glossary.csv[/yellow]"
        )
    elif open_conflicts:
        console.print(
            f"[yellow]术语冲突 待裁决 {open_conflicts} 条（本批无新增；含历史未裁决记录，"
            f"已裁决的无需重裁），请裁决后写回 glossary.csv[/yellow]"
        )
    terms_suffix = f" 术语={terms_info['proposed']}" if terms_info is not None else ""
    console.print(
        f"[green]导入完成：[/green]单元={len(result['imported'])} "
        f"待译={len(result.get('pending') or [])} 失败={len(result['failed'])} "
        f"告警={len(result['warnings'])}{terms_suffix}"
    )
    if result["failed"]:
        # 失败必须反映到退出码：否则 agent/CI 只看 exit=0 会把阻断当成成功
        raise typer.Exit(f"导入失败：{len(result['failed'])} 个单元未通过校验（见上）")


@app.command()
def restructure(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """登记 agent 重建的单元结构（preprocessing/structure.csv → publication.json）。"""
    cfg = load_config(config or _CONFIG_PATH)
    store = _store_from(workspace, cfg)
    try:
        result = orch.restructure(store)
    except (ValueError, OSError, orch.OrchestrationError) as e:
        raise typer.Exit(f"结构登记失败：{e}") from None
    console.print(
        f"[green]结构已登记：[/green]{result['units']} 个单元"
        f"（新增 {len(result['added'])}、回退重译 {len(result['reset'])}、消失 {len(result['removed'])}）"
    )
    if result["reset"]:
        console.print(f"  需重译：{'、'.join(result['reset'])}")
    if result["added"]:
        console.print(f"  新增：{'、'.join(result['added'])}")
    if result["removed"]:
        console.print(f"  消失（旧 translation/align 产物可清理）：{'、'.join(result['removed'])}")


@app.command()
def g0(
    unit: str | None = typer.Option(None, "--unit", help="只校验指定单元（缺省全部）"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
    json_output: bool = typer.Option(False, "--json", help="输出静态校验结果 JSON"),
) -> None:
    """G0 零 token 静态校验（翻译/导入后立即跑，不必等到 qa）。"""
    try:
        cfg = load_config(config or _CONFIG_PATH)
        store = _store_from(workspace, cfg)
        result = orch.g0_check(store, unit_id=unit, config=cfg)
    except (ValueError, OSError, typer.BadParameter) as e:
        _command_error(e, json_output=json_output)
    if json_output:
        _emit_json(json.dumps(result, ensure_ascii=False, indent=2))
        return
    # 硬缺陷类（术语命中/标记/脚注守恒等）红色 ✗，须逐条核验；其余 advisory 黄色 ⚠
    _HARD_CHECKS = {"terminology", "marker", "footnote", "table", "fidelity"}
    n_hard = 0
    for f in result["flags"]:
        if bool(f.get("blocking", f["check"] in _HARD_CHECKS)):
            n_hard += 1
            console.print(f"[red]✗ {f['unit']} {f['check']}：{f['message']}[/red]")
        else:
            console.print(f"[yellow]⚠ {f['unit']} {f['check']}：{f['message']}[/yellow]")
    console.print(
        f"G0 完成：校验 {len(result['checked_units'])} 单元，告警 {len(result['flags'])} 条"
        f"（其中硬缺陷 {n_hard} 条——术语命中/标记/脚注守恒等真实缺陷，须逐条核验清零；"
        f"其余为 advisory）"
    )


@app.command("align-apply")
def align_apply(
    plan: str | None = typer.Argument(None, help="对照表重建计划 JSON 路径（--recover 时省略）"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
    apply: bool = typer.Option(False, "--apply", help="实际写入（缺省只读预检）"),
    recover: bool = typer.Option(False, "--recover", help="恢复中断/未完成的重对齐事务"),
) -> None:
    """应用对照表重建计划（B4）：默认 dry-run，写入失败回滚；--recover 显式恢复。"""
    try:
        store = _store_from(workspace, load_config(config or _CONFIG_PATH), recovery=recover)
        if recover:
            from .align_rebuild import recover_align_rebuild

            result = recover_align_rebuild(store)
        else:
            if not plan:
                raise ValueError("缺少对照表重建计划；仅 --recover 可省略")
            data = json.loads(Path(plan).read_text(encoding="utf-8"))
            result = orch.apply_align_rebuild(store, data, apply=apply)
    except (ValueError, OSError, json.JSONDecodeError, typer.BadParameter) as e:
        _command_error(e, json_output=True)
    _emit_json(json.dumps(result, ensure_ascii=False, indent=2))
    if recover and result.get("status") == "incomplete":
        raise typer.Exit(1)


@app.command()
def hygiene(
    unit: str | None = typer.Option(None, "--unit", help="只扫描指定单元（缺省全部）"),
    review: bool = typer.Option(
        False, "--review", help="附上逐条处置骨架与 hygiene-review.jsonl 汇总"
    ),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """只读卫生扫描（C1）：输出候选 JSON，不改任何文本。"""
    try:
        store = _store_from(workspace, load_config(config or _CONFIG_PATH))
        result = orch.hygiene_scan(store, unit_id=unit)
        if review:
            from .hygiene_review import collect, summarize

            try:
                collected = collect(store, unit_id=unit)
            except ValueError as exc:
                result["review"] = {
                    "status": "invalid",
                    "reason": str(exc),
                    "total": 0,
                    "open": 0,
                    "stale": 0,
                }
            else:
                result["review"] = summarize(store, unit_id=unit, collected=collected)
                result["review"]["entries"] = collected["entries"]
    except (ValueError, OSError, typer.BadParameter) as e:
        _command_error(e, json_output=True)
    _emit_json(json.dumps(result, ensure_ascii=False, indent=2))


@app.command("archive")
def archive_cmd(
    outbox: str = typer.Argument(..., help="outbox 根目录"),
    docs: str | None = typer.Option(
        None, "--docs", help="待改链接的 docs 目录（默认 outbox 同级 docs）"
    ),
    gitignore: str | None = typer.Option(
        None, "--gitignore", help=".gitignore 路径（默认 outbox 同级）"
    ),
    apply: bool = typer.Option(False, "--apply", help="实际移动/改写（缺省只读预览）"),
    recover: bool = typer.Option(False, "--recover", help="恢复未完成归档事务"),
    unversioned: str = typer.Option(
        "hold",
        "--unversioned",
        help="缺版本批次策略：hold（只列未决，默认）| archive（显式移入 .archive）",
    ),
    version_map: str | None = typer.Option(
        None, "--version-map", help="批次名→版本的 JSON 文件（只补缺版本）"
    ),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON"),
) -> None:
    """旧批次归档（F1 预览 / F2 显式事务）：按 MANIFEST 身份/版本分组。"""
    try:
        from . import archive as archive_mod

        mapping = None
        if version_map:
            raw = json.loads(Path(version_map).read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("version-map 顶层必须是对象：{批次名: 版本}")
            mapping = {str(k): str(v) for k, v in raw.items()}
        if recover:
            data = archive_mod.recover_archive(outbox)
        else:
            data = archive_mod.apply_archive_transaction(
                outbox,
                docs_dir=docs,
                gitignore=gitignore,
                unversioned=unversioned,
                version_map=mapping,
                apply=apply,
            )
    except (ValueError, OSError) as exc:
        raise typer.Exit(f"归档失败：{exc}") from None
    if json_output:
        _emit_json(json.dumps(data, ensure_ascii=False, indent=2))
        return
    if data.get("status") in {"applied", "up_to_date", "recovered", "nothing_to_recover"}:
        console.print(
            f"归档：{data.get('status')}；移动 {len(data.get('moved') or [])}，"
            f"链接文件 {data.get('link_files', 0)}（修 {data.get('link_occurrences', 0)} 处），忽略规则 "
            f"{'已更新' if data.get('gitignore_changed') else '无变化'}"
        )
        return
    console.print(
        f"归档预览：顶层 {data['current_total']} / 已归档 {data['archived_total']}；"
        f"保留 {len(data['keep'])}，待归档 {len(data['moves'])}，"
        f"冲突 {len(data['conflicts'])}，未决 {len(data['unresolved'])}，"
        f"链接文件 {len(data['link_edits'])}；只读，未移动任何文件"
    )


@app.command()
def version() -> None:
    """显示版本。"""
    console.print(f"auto-epublizer {__version__}")


@app.command("align-propose")
def align_propose(
    unit: str | None = typer.Option(None, "--unit", help="只处理指定单元（缺省全部）"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """只读生成对照表重建提案（B3）：默认 JSON 输出，不写任何正式文件。"""
    try:
        store = _store_from(workspace, load_config(config or _CONFIG_PATH))
        pub = store.load_publication()
        from auto_translator.translation.align import read_align
        from auto_translator.translation.align_proposal import propose_alignment

        proposals = []
        for entry in pub.units:
            if unit and entry.id != unit:
                continue
            rel = (entry.meta or {}).get("rel_path")
            if not rel:
                continue
            src = store.structured_dir / str(rel)
            tgt = store.translation_dir / str(rel)
            if not src.is_file() or not tgt.is_file():
                continue
            proposals.append(
                {
                    "unit": entry.id,
                    **propose_alignment(
                        src.read_text(encoding="utf-8"),
                        tgt.read_text(encoding="utf-8"),
                        read_align(store.unit_align_path(entry.id)),
                    ),
                }
            )
    except (ValueError, OSError, typer.BadParameter) as e:
        _command_error(e, json_output=True)
    _emit_json(
        json.dumps(
            {"workspace": str(store.dir), "writes": False, "units": proposals},
            ensure_ascii=False,
            indent=2,
        )
    )


# ── 统一术语库/知识库（跨工作区持久化 + git 持续维护）────────────────────────

knowledge_app = typer.Typer(help="统一术语库/知识库：跨工作区持久化 + git 持续维护")
app.add_typer(knowledge_app, name="knowledge")


@knowledge_app.command("path")
def knowledge_path(
    directory: str | None = typer.Option(None, "--dir", help="统一库目录（覆盖环境变量/配置）"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """打印解析后的统一库目录与覆盖来源。"""
    cfg = load_config(config or _CONFIG_PATH)
    store_dir = knowledge.resolve_store_dir(cfg, override=directory)
    console.print(str(store_dir))
    console.print(
        f"  [dim]存在：{'是' if store_dir.is_dir() else '否'}；"
        f"git：{'是' if knowledge.is_git_repo(store_dir) else '否'}[/dim]"
    )


@knowledge_app.command("init")
def knowledge_init_cmd(
    directory: str | None = typer.Option(None, "--dir", help="统一库目录（覆盖环境变量/配置）"),
    remote: str | None = typer.Option(
        None,
        "--remote",
        help="git 远端 URL（缺省用已固化的公共知识库 auto-epublizer-knowledge；自建库/fork 用本项覆盖）",
    ),
    push: bool = typer.Option(False, "--push", help="初始化后立即推送（需凭据/网络）"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """创建统一库骨架 + git init + 首次提交（可选配置远端并首推）。"""
    cfg = load_config(config or _CONFIG_PATH)
    store_dir = knowledge.resolve_store_dir(cfg, override=directory)
    remote_url = knowledge.resolve_remote(cfg, override=remote)
    try:
        result = knowledge.knowledge_init(store_dir, remote=remote_url, push=push)
    except OSError as e:
        raise typer.Exit(f"统一库初始化失败：{e}") from None
    console.print(f"[green]统一库已就绪：[/green]{result['store']}")
    console.print(
        f"  git：{'已初始化' if result['initialized'] else '不可用'}；"
        f"首次提交：{'是' if result['committed'] else result['message']}"
    )
    if result["remote"]:
        console.print(f"  远端：{result['remote']}")
    if result["pushed"]:
        ok = result["pushed"]["ok"]
        color = "green" if ok else "yellow"
        console.print(f"  [{color}]推送：{result['pushed']['message']}[/{color}]")


@knowledge_app.command("import")
def knowledge_import_cmd(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    src_lang: str | None = typer.Option(
        None, "--src-lang", help="源语言（meta.language 为 auto 未回写时必填，如 en/ru/ja）"
    ),
    tgt_lang: str | None = typer.Option(None, "--tgt-lang", help="目标语言（缺省取 publication）"),
    no_commit: bool = typer.Option(False, "--no-commit", help="只写文件，不自动 git 提交"),
    directory: str | None = typer.Option(None, "--dir", help="统一库目录（覆盖环境变量/配置）"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """工作区 glossary.csv → 统一库（合并 + 跨书冲突外置 + 自动提交）。"""
    cfg = load_config(config or _CONFIG_PATH)
    store = _store_from(workspace, cfg)
    store_dir = knowledge.resolve_store_dir(cfg, override=directory)
    try:
        result = knowledge.knowledge_import(
            store_dir, store, src_lang=src_lang, tgt_lang=tgt_lang, commit=not no_commit
        )
    except (ValueError, OSError) as e:
        raise typer.Exit(f"合并失败：{e}") from None
    console.print(
        f"[green]已合并进统一库：[/green]《{result['book']}》"
        f"（{result['src_lang']}→{result['tgt_lang']}）"
    )
    console.print(
        f"  读取 {result['merged']} 条；新增 {result['added']}、更新 {result['updated']}、"
        f"跨书冲突 {result['conflicts']}"
    )
    if result["committed"]:
        console.print("  git：已提交")
    else:
        console.print(f"  git：[dim]{result['commit_message']}[/dim]")
    if result["conflicts"]:
        console.print(
            f"[yellow]  跨书冲突已外置到 {store_dir / 'conflicts.jsonl'}，"
            f"请裁决后编辑 terminology.csv[/yellow]"
        )


@knowledge_app.command("import-csv")
def knowledge_import_csv_cmd(
    csv_path: str = typer.Argument(
        ..., help="术语 CSV 路径（旧案例 category,source,target,note 或标准格式）"
    ),
    src_lang: str = typer.Option(..., "--src-lang", help="源语言（如 en/ru/es）"),
    book: str = typer.Option(..., "--book", help="来源书名/slug（写入溯源列）"),
    tgt_lang: str = typer.Option("zh-CN", "--tgt-lang", help="目标语言"),
    status: str | None = typer.Option(
        None, "--status", help="强制覆盖条目态（seed/confirmed）；缺省沿用 CSV 的 status"
    ),
    no_commit: bool = typer.Option(False, "--no-commit", help="只写文件，不自动 git 提交"),
    directory: str | None = typer.Option(None, "--dir", help="统一库目录（覆盖环境变量/配置）"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """把任意术语 CSV 导入统一库（历史项目不是工作区时的确定性入口）。"""
    cfg = load_config(config or _CONFIG_PATH)
    store_dir = knowledge.resolve_store_dir(cfg, override=directory)
    try:
        result = knowledge.knowledge_import_file(
            store_dir,
            csv_path,
            src_lang=src_lang,
            tgt_lang=tgt_lang,
            book=book,
            status=status,
            commit=not no_commit,
        )
    except (ValueError, OSError) as e:
        raise typer.Exit(f"导入失败：{e}") from None
    console.print(
        f"[green]已导入统一库：[/green]《{result['book']}》"
        f"（{result['src_lang']}→{result['tgt_lang']}）"
    )
    console.print(
        f"  读取 {result['merged']} 条；新增 {result['added']}、更新 {result['updated']}、"
        f"跨书冲突 {result['conflicts']}"
    )
    if result["committed"]:
        console.print("  git：已提交")
    else:
        console.print(f"  git：[dim]{result['commit_message']}[/dim]")


@knowledge_app.command("export")
def knowledge_export_cmd(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    src_lang: str | None = typer.Option(
        None, "--src-lang", help="源语言（meta.language 为 auto 未回写时必填，如 en/ru/ja）"
    ),
    tgt_lang: str | None = typer.Option(None, "--tgt-lang", help="目标语言（缺省取 publication）"),
    include_pending: bool = typer.Option(
        False, "--include-pending", help="同时导出 seed/candidate 态（默认仅 confirmed）"
    ),
    force: bool = typer.Option(False, "--force", help="覆盖已有内容的 preprocessing/terms.csv"),
    directory: str | None = typer.Option(None, "--dir", help="统一库目录（覆盖环境变量/配置）"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """统一库同语对术语 → 工作区 preprocessing/terms.csv（agent 审阅后 import --terms）。"""
    cfg = load_config(config or _CONFIG_PATH)
    store = _store_from(workspace, cfg)
    store_dir = knowledge.resolve_store_dir(cfg, override=directory)
    try:
        result = knowledge.knowledge_export(
            store_dir,
            store,
            src_lang=src_lang,
            tgt_lang=tgt_lang,
            include_pending=include_pending,
            force=force,
        )
    except (ValueError, OSError) as e:
        raise typer.Exit(f"导出失败：{e}") from None
    if result["written"]:
        console.print(
            f"[green]已导出：[/green]{result['count']} 条 → {result['target']}"
            f"（{result['src_lang']}→{result['tgt_lang']}）"
        )
        console.print("  [dim]请审阅增删后运行 import --terms preprocessing/terms.csv[/dim]")
    else:
        console.print(f"[yellow]未写入：[/yellow]{result['reason']}（匹配 {result['count']} 条）")


@knowledge_app.command("status")
def knowledge_status_cmd(
    directory: str | None = typer.Option(None, "--dir", help="统一库目录（覆盖环境变量/配置）"),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """统一库统计 + git 状态（只读）。"""
    cfg = load_config(config or _CONFIG_PATH)
    store_dir = knowledge.resolve_store_dir(cfg, override=directory)
    data = knowledge.knowledge_status(store_dir)
    if json_output:
        _emit_json(json.dumps(data, ensure_ascii=False, indent=2))
        return
    console.print(f"统一库：{data['store']}（存在：{'是' if data['exists'] else '否'}）")
    stats = data["stats"]
    console.print(
        f"  术语 {stats['total']} 条；未裁决 {stats['unresolved']} 个键；"
        f"冲突账本 {stats['conflicts_ledger']} 条"
    )
    if stats["by_lang"]:
        pairs = "、".join(f"{k} {v}" for k, v in sorted(stats["by_lang"].items()))
        console.print(f"  语对：{pairs}")
    if stats["books"]:
        console.print(f"  来源书：{len(stats['books'])} 本")
    if data["knowledge_files"]:
        console.print(f"  知识库：{len(data['knowledge_files'])} 篇")
    git = data["git"]
    if git.get("repo"):
        console.print(
            f"  git：{'有未提交改动' if git['dirty'] else '干净'}；"
            f"远端 {git['remote'] or '（未配置）'}；最近提交 {git['last_commit'] or '（无）'}"
        )
    else:
        console.print("  git：[dim]尚未初始化（运行 knowledge init）[/dim]")


@knowledge_app.command("push")
def knowledge_push_cmd(
    directory: str | None = typer.Option(None, "--dir", help="统一库目录（覆盖环境变量/配置）"),
    remote: str | None = typer.Option(None, "--remote", help="远端名或 URL（缺省 origin）"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """推送统一库到远端（跨设备同步；需网络与凭据）。"""
    cfg = load_config(config or _CONFIG_PATH)
    store_dir = knowledge.resolve_store_dir(cfg, override=directory)
    remote_url = knowledge.resolve_remote(cfg, override=remote) or "origin"
    result = knowledge.knowledge_push(store_dir, remote=remote_url)
    if result["pushed"]:
        console.print(f"[green]已推送：[/green]{result['store']} → {result['remote']}")
    else:
        console.print(f"[yellow]推送未完成：[/yellow]{result['message']}")


@chunk_app.command("export")
def chunk_export_cmd(
    unit: list[str] | None = typer.Option(None, "--unit", help="只导出指定单元（可重复）"),
    max_chars: int = typer.Option(4000, "--max-chars", help="每块目标字符数（至少 200）"),
    explicit: bool = typer.Option(False, "--explicit", help="导出带源区间的单份译稿模板"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """把单元正文切成作业暂存分块（不覆盖已有分块/译文）。"""
    from .chunks import export_chunks

    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        result = export_chunks(store, unit_ids=unit, max_chars=max_chars, explicit=explicit)
    except (ValueError, OSError) as exc:
        raise typer.Exit(f"分块导出失败：{exc}") from None
    total = sum(item["chunks"] for item in result["units"])
    console.print(f"[green]分块已导出：[/green]{total} 块 → {result['root']}")
    for item in result["units"][:10]:
        console.print(f"  {item['unit']}：{item['chunks']} 块")
    if len(result["units"]) > 10:
        console.print(f"  …其余 {len(result['units']) - 10} 个单元")


@chunk_app.command("reset")
def chunk_reset_cmd(
    unit: str = typer.Argument(..., help="单元 ID（源文变更后归档旧分块）"),
    apply: bool = typer.Option(False, "--apply", help="实际移动；默认只预览"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """归档某单元旧分块（不删除已译作业，移到 .stale-<摘要> 目录）。"""
    from .chunks import reset_unit

    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        result = reset_unit(store, unit, apply=apply)
    except (ValueError, OSError) as exc:
        raise typer.Exit(f"分块重置失败：{exc}") from None
    state = "已归档" if result["apply"] else "预览（未移动）"
    console.print(f"[green]{state}：[/green]{result['source']} → {result['target']}")


@chunk_app.command("assemble")
def chunk_assemble_cmd(
    unit: str = typer.Argument(..., help="单元 ID（如 ch01）"),
    apply: bool = typer.Option(False, "--apply", help="预检通过后写入 translation/align"),
    force: bool = typer.Option(False, "--force", help="正式译文已变更时仍覆盖（先备份）"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """拼回译文分块：默认只预检；--apply 事务写入并在失败时恢复。"""
    from .chunks import assemble_unit

    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        result = assemble_unit(store, unit, apply=apply, force=force)
    except (ValueError, OSError) as exc:
        raise typer.Exit(f"分块拼回失败：{exc}") from None
    state = "已写入" if result["applied"] else "预检通过（未写盘）"
    console.print(
        f"[green]{state}：[/green]{result['unit']}（{result['chunks']} 块 / "
        f"{result['blocks']} 段 / align {result['align_rows']} 行）"
    )
    if not result["applied"]:
        console.print(f"  目标：{result['translation']}；确认无误后加 --apply")


@chunk_app.command("recover")
def chunk_recover_cmd(
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """恢复未完成的拼回事务（pending 日志）。"""
    from .chunks import recover_chunks

    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        result = recover_chunks(store)
    except (ValueError, OSError) as exc:
        raise typer.Exit(f"分块恢复失败：{exc}") from None
    if result["restored"]:
        console.print(f"[green]已恢复：[/green]{'、'.join(result['restored'])}")
    else:
        console.print("没有待恢复的分块事务")
    if result.get("errors"):
        for error in result["errors"]:
            console.print(f"[red]坏日志：[/red]{error}")
        raise typer.Exit(1)


@chunk_app.command("import-tr")
def chunk_import_tr_cmd(
    source: str = typer.Option(..., "--source", help="旧 .tr 根目录（含 <unit>/NNN.zh.md）"),
    apply: bool = typer.Option(False, "--apply", help="实际复制；默认只预检"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """显式导入旧 .tr 译文分块（要求分块索引已存在且数量一致）。"""
    from .chunks import import_tr

    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        result = import_tr(store, source, apply=apply)
    except (ValueError, OSError) as exc:
        raise typer.Exit(f".tr 导入失败：{exc}") from None
    state = "已导入" if result["apply"] else "预检通过（未写盘）"
    console.print(f"[green]{state}：[/green]{result['files']} 个文件")
    overwrites = [row for row in result["units"] if row["overwrites"]]
    if overwrites:
        console.print(f"  [yellow]将覆盖已有译文分块 {len(overwrites)} 个[/yellow]")


@errata_app.command("import")
def errata_import_cmd(
    file: str = typer.Argument(
        ..., help="errata JSONL（每行一条：unit/locator/source_text/reading/evidence/status）"
    ),
    apply: bool = typer.Option(False, "--apply", help="校验通过后写入 preprocessing/errata.jsonl"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """登记源文实印疑误：默认只预检，不改写 source。"""
    from .errata import register_errata

    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    source = Path(file)
    if not source.is_file():
        raise typer.Exit(f"errata 文件不存在：{source}")
    rows = []
    for number, line in enumerate(source.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise typer.Exit(f"errata 第 {number} 行不是合法 JSON：{exc}") from None
    try:
        result = register_errata(store, rows, apply=apply)
    except (ValueError, OSError) as exc:
        raise typer.Exit(f"errata 登记失败：{exc}") from None
    if result.errors:
        for error in result.errors:
            console.print(f"[red]{error}[/red]")
        raise typer.Exit(1)
    state = "已登记" if apply else "预检通过（未写盘）"
    console.print(f"[green]{state}：[/green]{len(result.entries)} 条 → {result.path}")


@errata_app.command("status")
def errata_status_cmd(
    json_output: bool = typer.Option(False, "--json", help="输出 JSON"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
) -> None:
    """只读查看已登记 errata 与摘要。"""
    from .errata import read_errata

    store = _store_from(workspace, load_config(config or _CONFIG_PATH))
    try:
        rows, digest = read_errata(store)
    except (OSError, ValueError) as exc:
        raise typer.Exit(f"errata 读取失败：{exc}") from None
    counts = {
        status: sum(1 for r in rows if r.get("status") == status)
        for status in ("proposed", "confirmed", "rejected")
    }
    current_sha = store.load_publication().meta.source_sha256
    stale = sum(1 for row in rows if row.get("source_sha256") != current_sha)
    if json_output:
        _emit_json(
            json.dumps(
                {"total": len(rows), "counts": counts, "stale": stale, "sha256": digest},
                ensure_ascii=False,
            )
        )
        return
    console.print(
        f"errata：{len(rows)} 条（proposed={counts['proposed']} / "
        f"confirmed={counts['confirmed']} / rejected={counts['rejected']}）"
        + (f"；[yellow]源文已变更，{stale} 条待复核[/yellow]" if stale else "")
    )
    if digest:
        console.print(f"  摘要 {digest[:16]}…")


@app.command("align-rebaseline")
def align_rebaseline(
    unit: list[str] | None = typer.Option(None, "--unit", help="只处理指定单元（可重复）"),
    workspace: str | None = typer.Option(None, "--workspace", help="工作区目录"),
    config: str | None = typer.Option(None, "--config", help="配置文件路径"),
    apply: bool = typer.Option(False, "--apply", help="实际写入（缺省只读预检）"),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON"),
) -> None:
    """按当前 md/align 重登记块边界基线，不改 align 行（#88）。"""
    try:
        store = _store_from(workspace, load_config(config or _CONFIG_PATH))
        result = orch.align_rebaseline(store, unit_ids=unit, apply=apply)
    except (ValueError, OSError) as exc:
        _command_error(exc, json_output=json_output)
    if json_output:
        _emit_json(json.dumps(result, ensure_ascii=False, indent=2))
        return
    state = "已写入" if result["writes"] else "预检（未写盘）"
    console.print(f"align 基线{state}：{len(result['changed'])} 个单元变化")
    for item in result["units"][:10]:
        if item["changed"]:
            console.print(f"  {item['unit']}：{item['blocks']} 块 / {item['align_rows']} 行")


def main() -> None:
    app()
