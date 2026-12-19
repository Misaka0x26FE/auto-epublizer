"""#32：多工作区总览 status --all + ledger 台账。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from auto_epublizer import orchestrator as orch
from auto_epublizer.cli import app

runner = CliRunner()


def _two_workspaces(tmp_path: Path) -> Path:
    base = tmp_path / "work"
    for name, title in [("alpha", "Alpha"), ("beta", "Beta")]:
        src = tmp_path / f"{name}.md"
        src.write_text(f"# Chapter {title}\n\nBody text here.\n", encoding="utf-8")
        orch.init(str(src), workspace_dir=str(base))
    return base


def test_status_all_lists_workspaces(tmp_path: Path) -> None:
    base = _two_workspaces(tmp_path)
    rows = orch.status_all(base)
    assert {r["slug"] for r in rows} == {"alpha", "beta"}
    assert all(r["progress"] == "preprocessing" for r in rows)  # 无 report.json
    assert all(r["units_total"] == 1 for r in rows)


def test_status_all_nested_layout_and_schema_filter(tmp_path: Path) -> None:
    """R0：支持真实嵌套布局 <base>/<slug>/book/，并跳过其它工具 schema 的工作区。"""
    base = tmp_path / "work"
    src = tmp_path / "book.md"
    src.write_text("# Chapter\n\nBody text.\n", encoding="utf-8")
    orch.init(str(src), workspace_dir=str(base / "real-book"))  # → base/real-book/book/

    foreign = base / "other-tool" / "book"
    foreign.mkdir(parents=True)
    (foreign / "publication.json").write_text(
        json.dumps({"schema_version": "epub-builder/v1alpha1"}), encoding="utf-8"
    )

    rows = orch.status_all(base)
    assert [r["slug"] for r in rows] == ["real-book"]  # 嵌套发现 + schema 过滤


def test_cli_status_all_json(tmp_path: Path) -> None:
    base = _two_workspaces(tmp_path)
    result = runner.invoke(app, ["status", "--all", "--json", "--workspace", str(base)])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert len(data) == 2


def test_status_all_retains_workspace_with_contract_error(tmp_path: Path) -> None:
    base = _two_workspaces(tmp_path)
    (base / "alpha/preprocessing/catalog.csv").write_text(
        "item,kind,status,locator,unit_id,note\nX,bad,included,p1,ch01,\n", encoding="utf-8"
    )

    result = runner.invoke(app, ["status", "--all", "--json", "--workspace", str(base)])

    assert result.exit_code != 0
    rows = json.loads(result.stdout)
    assert len(rows) == 2
    bad = next(r for r in rows if r["slug"] == "alpha")
    assert bad["error"]["code"] == "E_ARTIFACT_CONTRACT"
    assert bad["released"] is False


def test_status_all_does_not_hide_unreadable_publication(tmp_path: Path) -> None:
    base = _two_workspaces(tmp_path)
    (base / "alpha/publication.json").write_text("{", encoding="utf-8")
    result = runner.invoke(app, ["status", "--all", "--json", "--workspace", str(base)])
    assert result.exit_code != 0
    rows = json.loads(result.stdout)
    assert len(rows) == 2
    assert next(r for r in rows if r["slug"] == "alpha")["error"]["code"] == "E_INPUT"


def _scaffold_publication(path: Path) -> None:
    """写一份与 CLI 自带 template/publication.json 同形的脚手架（未 init 的工作区）。"""
    from auto_common.workspace.models import SCHEMA_VERSION

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "slug": "sample-volume-example",
                "meta": {"title": "Sample Volume"},
                "units": [{"id": "ch01", "status": "split"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_status_all_skips_tool_tree_template(tmp_path: Path) -> None:
    """回归（issue #33）：工作根内的 CLI 仓库副本（含 template/）不得扫成工作区。"""
    base = _two_workspaces(tmp_path)
    tool = base / "auto-epublizer"  # AGENTS.md 记载的工作根布局：<work-root>/auto-epublizer/
    (tool / "src" / "auto_epublizer").mkdir(parents=True)
    (tool / "pyproject.toml").write_text('[project]\nname = "auto-epublizer"\n', encoding="utf-8")
    _scaffold_publication(tool / "template" / "publication.json")

    rows = orch.status_all(base)
    assert {r["slug"] for r in rows} == {"alpha", "beta"}  # 工具模板被排除
    assert all(r["units_total"] == 1 for r in rows)  # 单元数不因脚手架虚增


def test_status_all_keeps_plain_template_named_workspace(tmp_path: Path) -> None:
    """不误伤：名字含 template 但不属于工具树的目录仍按原行为扫描（避免过度过滤）。"""
    base = _two_workspaces(tmp_path)
    _scaffold_publication(base / "loose" / "template" / "publication.json")
    rows = orch.status_all(base)
    assert "sample-volume-example" in {r["slug"] for r in rows}


def test_cli_ledger_stdout_not_wrapped_by_rich(tmp_path: Path) -> None:
    """回归（issue #33）：ledger stdout 曾按终端宽度折行，打散 markdown 表格。"""
    base = tmp_path / "work"
    title = "一部标题非常非常长的书" * 6  # 远超 80 列：修复前 Rich 会插入真实换行
    src = tmp_path / "long.md"
    src.write_text(f"# {title}\n\n正文。\n", encoding="utf-8")
    store = orch.init(str(src), workspace_dir=str(base))
    orch.set_meta(store, title=title)

    result = runner.invoke(app, ["ledger", "--workspace", str(base)])
    assert result.exit_code == 0, result.output
    title_lines = [ln for ln in result.output.splitlines() if title in ln]
    assert len(title_lines) == 1  # 标题完整落在同一行内，未被拆行
    assert title_lines[0].startswith("| ") and title_lines[0].rstrip().endswith("|")


def test_cli_ledger_file_output_single_line_rows(tmp_path: Path) -> None:
    """-o 写文件同样保持「一条记录一行」（issue #33 缺陷 1 的文件侧契约）。"""
    base = _two_workspaces(tmp_path)
    out = tmp_path / "ledger.md"
    result = runner.invoke(app, ["ledger", "--workspace", str(base), "-o", str(out)])
    assert result.exit_code == 0, result.output
    text = out.read_text(encoding="utf-8")
    for slug in ("alpha", "beta"):
        rows = [ln for ln in text.splitlines() if ln.startswith(f"| {slug} ")]
        assert len(rows) == 1, text
        assert rows[0].rstrip().endswith("|")


def test_status_all_only_scans_selected_workspace(tmp_path: Path) -> None:
    """定向扫描：未选工作区即使损坏也不能被读取或影响结果。"""
    base = _two_workspaces(tmp_path)
    (base / "beta/publication.json").write_text("{", encoding="utf-8")

    rows = orch.status_all(base, only=["alpha"])

    assert [r["slug"] for r in rows] == ["alpha"]
    assert "error" not in rows[0]


def test_status_all_only_accepts_workspace_path(tmp_path: Path) -> None:
    """--only 可直接给工作区目录，兼容 <base>/<slug>/ 与 <base>/<slug>/book/。"""
    base = _two_workspaces(tmp_path)

    rows = orch.status_all(base, only=[str(base / "alpha")])

    assert [r["slug"] for r in rows] == ["alpha"]


def test_status_all_only_unknown_workspace_is_error(tmp_path: Path) -> None:
    """显式选择器拼错时fail loudly，不静默返回空台账。"""
    base = _two_workspaces(tmp_path)

    with pytest.raises(ValueError, match="未找到工作区"):
        orch.status_all(base, only=["missing"])


def test_status_all_only_keeps_selected_bad_workspace_error(tmp_path: Path) -> None:
    """定向扫描不隐藏被选工作区自身的输入错误。"""
    base = _two_workspaces(tmp_path)
    (base / "beta/publication.json").write_text("{", encoding="utf-8")

    rows = orch.status_all(base, only=["beta"])

    assert [r["slug"] for r in rows] == ["beta"]
    assert rows[0]["error"]["code"] == "E_INPUT"


def test_cli_status_only_json_without_all(tmp_path: Path) -> None:
    """status --only 隐含多区总览模式，但只读指定工作区。"""
    base = _two_workspaces(tmp_path)

    result = runner.invoke(app, ["status", "--only", "alpha", "--json", "--workspace", str(base)])

    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert [r["slug"] for r in data] == ["alpha"]


def test_cli_status_only_unknown_is_structured_error(tmp_path: Path) -> None:
    base = _two_workspaces(tmp_path)

    result = runner.invoke(app, ["status", "--only", "missing", "--json", "--workspace", str(base)])

    assert result.exit_code == 1
    assert json.loads(result.stdout)["error"]["code"] == "E_INPUT"


def test_cli_ledger_only_repeatable(tmp_path: Path) -> None:
    """ledger --only 可重复，一次只生成选定著作的机器行。"""
    base = _two_workspaces(tmp_path)

    result = runner.invoke(
        app,
        [
            "ledger",
            "--only",
            "alpha",
            "--only",
            str(base / "beta"),
            "--json",
            "--workspace",
            str(base),
        ],
    )

    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert [r["slug"] for r in data] == ["alpha", "beta"]
