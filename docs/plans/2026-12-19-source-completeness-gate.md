# 源书完整性门禁（2026-12-19）

状态：已完成（`295e9fd` / `a300c7a`；PR #117）

## 问题

现有 `qa` 能核对 structured、translation、align 与 EPUB 的内部一致性，但不能单独证明源书中的
编号表格、图片页、空单元格和漏行已经全部进入成品。现场曾出现整页表格只以占位扫描图保留、
而机械门禁全绿的情况。修复必须同时满足：

1. CLI 保持确定性、零 token，不引入 LLM API；
2. 语义裁决仍由 agent 完成，但裁决必须落成可校验清单；
3. 未处置候选必须阻断放行，不能只发 warning；
4. 测试只使用合成 fixture，不包含真实书名、正文、路径或用户数据。

## 设计

新增 `preprocessing/completeness.json`（agent 维护）与 `auto-epublizer completeness` 命令。
扫描器只负责产生候选和校验清单，不自动改写内容。

候选类型：

- 表格空单元格与破折号占位单元格；
- 占位式图片说明、整页扫描图；
- 只有图片、没有实质文本的 raw 页；
- 源文编号表格在 structured/translation 中找不到对应表格；
- 已写编号表题但附近没有 Markdown 表格。

清单处置：

- `fixed`：候选已消失，必须给出现存工作区证据；
- `retained_source_image`：原书即以图片呈现，必须写明理由和内容描述；
- `legitimate`：空单元格/破折号等为源书原有含义，必须写明理由和证据；
- `false_positive`：编号命中不是实际表格，必须写明理由和证据。

`qa` 把完整性错误计入审计并返回 `released_reason=completeness_open`；`status` 暴露同一状态并
给出 `completeness` 下一任务；`artifacts_digest` 覆盖清单字节，清单修改使旧报告过期。

## 任务

1. [x] 写合成回归测试，先确认扫描、清单校验和 QA 阻断失败；
2. [x] 实现 `qa/completeness.py` 与 CLI/QA/status/摘要接线；
3. [x] 更新中英文 QA、delivery、workflow 文档与计划索引；
4. [x] 运行聚焦测试、全量 pytest、ruff、i18n 与链接检查；
5. [x] 提交到独立分支并推送 PR #117；提交前检查 diff 只含代码、合成测试和文档。

## 验收

- 候选缺失清单、未决候选、失效源哈希、越界/缺失证据均 fail closed；
- 已修复候选消失且证据存在时通过；
- 合法保留图片/空单元格有理由和证据时通过，并保留 warning 可见性；
- 无候选的干净工作区不被人为新增清单阻塞；
- 清单字节进入报告摘要；
- 全量测试与静态检查通过。

## 验证记录

- 新增 `tests/test_completeness.py`：16 个合成回归全部通过，覆盖候选扫描、清单缺失/失效/越界、
  `fixed` 仍存在、重复 ID、合法保留、CLI 退出码、status 指针、QA 阻断与报告摘要。
- 全量 pytest：`1670 passed, 4 skipped, 1 deselected`（排除既有版式基线用例）。
- 完整全量 pytest 另执行一次：`1669 passed, 4 skipped, 1 failed`；唯一失败为
  `test_typography_fixtures.py::test_baseline_matches_current_build`。在未修改的
  `origin/main`（`c809b04`）独立工作树复跑同一用例得到完全相同的 PDF 文本 SHA 差异，
  确认是环境/既有基线问题，不是本变更引入。
- `ruff check .`、`ruff format --check .`、`python3 scripts/i18n.py --check`、
  `python3 scripts/i18n.py --links` 全部通过。
- diff 检查无空白错误；提交清单只含代码、合成测试、双语文档和本计划，无真实书籍或用户数据。

## 风险

| 风险 | 处置 |
|---|---|
| 编号表格误报（目录、正文引用） | 只把“表题 + 邻近 Markdown 表格”视为自动匹配；其余进入清单 |
| 合法空单元格被误判 | 允许 `legitimate`，但必须逐项给理由和证据 |
| 旧工作区被新门禁大面积阻断 | 无候选不要求清单；有候选才要求明确处置 |
| 清单被篡改为空绿 | 当前候选重新扫描，缺项、未知项、重复 ID、失效证据均报错 |
