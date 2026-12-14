# 2026-12-14 对齐重建：n:1 与 1:n 的一等流程

状态：已完成（见本文件所在提交）

## 目标

把现场「源块碎片被迫复制成译块碎片」的修复沉淀为 auto-epublizer 核心能力：

- 明确支持 **n 个源块 → 1 个译文块**（合并）；
- 明确支持 **1 个源块 → n 个译文块**（拆分）；
- `align-propose` 能正确处理 align 中的标题行，并显式报告映射关系；
- `align-apply` 能在同一事务中写入译文 Markdown 与 align，重新登记块边界基线；
- 语义判断仍由 agent 做出，核心只提供确定性映射、预检、事务与回滚。

## 现状与差距

已有能力：

- `block_spans` 已支持一个正文块覆盖多个连续 seq；
- `propose_alignment` 已能输出 `merge` 与 `split`；
- `align-apply` 已能事务化写 align 并登记基线；
- `test_align_blocks.py`、`test_align_proposal.py` 已覆盖 n:1 与 1:n 的纯函数契约。

缺口：

1. `align-propose` 把标题行当作普通 align 行参与块映射，真实工作区含标题行时整单元退化为 `propose`；
2. 提案没有显式的 `1:1 / n:1 / 1:n / n:m` 关系字段，使用者不易分辨方向；
3. `align-apply` 只写 align；译文块合并/拆分仍需另一条写入路径，无法在一次事务内同时更新 md 与 align；
4. 文档与示例主要描述 n:1，对 1:n 的显式行拆分说明不足。

## 实施方案

### S1：提案规范化与关系字段

- `propose_alignment` 在推导块区间时剔除标题行，保留原输入不变；
- `align_block_spans` / `md_align_drift` 共用同一标题行规范化，import、QA 与 `align-apply` 口径一致；
- 返回 `ignored_heading_rows`；
- 每个 mapping 增加 `relation`：`1:1`、`n:1`、`1:n`、`n:m`、`unknown`；
- 增加关系计数摘要；
- 保留既有 `status=exact|merge|split|propose|unmatched`，兼容旧消费者。

### S2：`align-apply` 双文件事务

- 计划规则版本升级为 `align-rebuild-2`，继续接受 v1；
- v2 单元项可选字段 `translation_md`；
- 提供 `translation_md` 时，预检新 md 与新 rows 的 drift、源保真和块身份；
- 事务日志同时保存 translation md 与 align 的旧字节；
- 写盘、失败回滚、幂等重试均覆盖两个文件；
- 成功后重登记 `align_structure` / `align_boundary`，`reviewed` / `built` 回退 `aligned`。

### S3：测试与文档

- 合成测试覆盖：标题行、n:1、1:n、双文件应用、双文件回滚、v1 兼容；
- 更新 `references/translation.md`、`references/repair.md`、`references/workflow.md` 及中文版；
- 在 AGENTS 命令清单中补充 v2 计划字段与 1:n 写法；
- 计划文档回写提交号与验证结果。

## 验收

- `pytest tests/test_align_proposal.py tests/test_align_rebuild.py tests/test_align_blocks.py -q` 全绿；
- 全量 `pytest -q`：1649 passed / 4 skipped；
- `ruff check .`、`ruff format --check .`、`python3 scripts/i18n.py --check` 通过；
- 合成标题行样本与真实工作区只读探针均不再因标题行整单元退化为 `propose`；
- n:1 与 1:n 均有端到端事务测试，回滚后 md 与 align 同时恢复。

## 边界

- 核心不做语义合并/拆分，不根据阈值自动改文；
- `structured/` 源文与 `source/` 源件保持原样；
- 旧 v1 计划行为不变；
- 本计划只改 auto-epublizer 仓库，工作根修复数据另行执行。
