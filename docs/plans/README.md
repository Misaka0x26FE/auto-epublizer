# 计划文档目录（docs/plans/）

本目录专门存放**每次更新的计划文档**：每轮开发任务先在此立项（写计划），实施时以计划为
权威依据，完成后回写状态。规范类文档（如 `docs/pdf-content-spec.md`）与交接类文档
（如 `docs/workstate.md`）仍留在 `docs/`。

> **计划中的经验归位**：计划文档的验证记录是可复用经验的来源；经验本体沉淀到
> `skills/auto-epublizer/lessons/`（判据/处置/验证三段式，每篇一主题），计划文档保留
> 验证上下文并在完成后互相引用（见 `AGENTS.md`「文档地图」）。

## 命名与状态约定

- 文件名：`YYYY-MM-DD-<主题>.md`（立项日期前缀，便于按时间排序）。
- 文档头部状态行：`规划中` → `实施中` → `已完成（<提交号>）`；被取代的标 `已被 <new> 取代`。
- 实施时须同步的文档（`skills/`、`AGENTS.md`、`README.md`）在计划内列明；完成后一并提交。
- 完成后若验证记录含可复用经验，同步沉淀一篇 `lessons/` 并互相引用。

## 索引

| 文档 | 状态 | 内容 |
|---|---|---|
| [2026-12-19-source-completeness-gate.md](2026-12-19-source-completeness-gate.md) | 已完成（`295e9fd` / `a300c7a`；PR #117） | 源表/图片占位/纯图片页/空单元格候选扫描、agent 处置清单、QA 硬门与报告摘要 |
| [2026-12-15-noto-cjk-sc-face.md](2026-12-15-noto-cjk-sc-face.md) | 已完成（见计划文件） | TTC/OTC 按名称表选 SC 字面、PyMuPDF 运行时字体名核验、封面字体契约升级与旧 JP 字面成品重绘 |
| [2026-11-03-publication-typography-system.md](2026-11-03-publication-typography-system.md) | 已实施 M1（P0–P2）；P3–P9 待实施 | 借鉴前端设计系统、语义组件、响应式与视觉回归；EPUB/PDF 双端排版规则、合成样本册、诊断、CI与实书试点任务 |
| [2026-11-03-issue-pr-repair-handoff.md](2026-11-03-issue-pr-repair-handoff.md) | 已实施（T0–T7/T9/T10 完成；T6a 延期、T8 实书 blocked） | 38 个开放 issue / 17 个历史 PR 全覆盖；批次清单协议、归档冲突、卫生扫描范围、版面 raw 身份、PDF 整书缩放与角色/混合强调、修复职责与 T9 决定；全量 1300 passed / 1 skipped |
| [2026-11-01-issue-pr-followup.md](2026-11-01-issue-pr-followup.md) | 已完成主体（5aee910/db20a42）；H2 实书 blocked | 38 个开放 issue / 17 个历史 PR 增量对账；诊断、段落与逐句对齐、目录、书版 PDF、归档、审查修复与复审 5 项缺口 |
| [2026-10-31-issue-pr-update.md](2026-10-31-issue-pr-update.md) | 已完成（本仓范围） | 21 个开放 issue 与全部 18 个历史 PR 对账；状态/CLI/PDF 目录元数据/注文证据/修复事务/页码策略/工作根治理与双语指南已落地；全量 1134 passed / 3 skipped，实书 unknown 项见 §8 |
| [2026-10-29-structured-document-stack.md](2026-10-29-structured-document-stack.md) | 已完成（`ad1461f`） | markdown-it-py token 解析、EPUBCheck JSON 诊断、OCR 坐标/置信度、Pandoc AST 试点、Hypothesis 性质测试与固定工具 CI |
| [2026-10-27-issue-pr-triage.md](2026-10-27-issue-pr-triage.md) | 已交付（main `10597f1`；§6 工作树已被清理，§7 为重做与推送记录） | #68 审校账本、#65 `$$` 候选、PR66 单项列表、PR67 PDF D1–D3、#62/#58 源分区、#63 扫描封面；证据与未验证范围见 §7 |
| [2026-10-23-issue-pr-triage.md](2026-10-23-issue-pr-triage.md) | 已实施（`f4d6c24`） | PR59 独立审查补修、历史对账、制作页和证据/安全修复接口已交付；保留投稿历史，实书语义核证另列；恢复及推送证据见 §11 |
| [preprocessing-plan.md](preprocessing-plan.md) | 已被 v2 取代 | 预处理 v1（分类识别 + 分层理解 + 补充环节） |
| [preprocessing-plan-v2.md](preprocessing-plan-v2.md) | 已完成 | 预处理 v2（能力边界确认 + 计划 A OCR 路由 / B 网络搜索 / C PDF 内容提取） |
| [2026-09-04-skills-inserts-guidance.md](2026-09-04-skills-inserts-guidance.md) | 已完成 | skills 缺口：inserts 补全与判读指引（translation/qa + 审计源切换） |
| [2026-09-04-capabilities-status.md](2026-09-04-capabilities-status.md) | 已完成 | capabilities.md 接入 status 完整性检查 |
| [2026-09-04-pdf-dogfooding.md](2026-09-04-pdf-dogfooding.md) | 已完成 | 真书 dogfooding：新 PDF 管线实战验证与阈值回填（5 缺陷修复） |
| [2026-09-04-remove-internal-llm.md](2026-09-04-remove-internal-llm.md) | 已完成 | 移除内部 LLM 路径（唯一 LLM = agent 本身；代码 + 文档全库落地） |
| [2026-09-05-scanned-pdf-mineru.md](2026-09-05-scanned-pdf-mineru.md) | 已完成 | 扫描件 PDF 处理方式更新：MinerU 最优先（后端落地）+ 传统 OCR 逐页阅读兜底 |
| [2026-09-06-adoption-plan.md](2026-09-06-adoption-plan.md) | 已完成 | 跨项目审查借鉴吸收：S1 放行门加固+守恒接线 / S2 meta 命令+译者署名 / S3 发布 gate+invariants 速查卡+红线 / S4 源保真+表格守恒+SourceCatalog（4.3/4.5/4.6 归档，设计留存） |
| [2026-09-11-epub-reader.md](2026-09-11-epub-reader.md) | 已完成 | EPUB 读取器：按 OPF spine 切分 + 非线性 spine 项（表格）内联 + 标题锚点清洗 |
| [2026-09-13-toc-depth-footnotes.md](2026-09-13-toc-depth-footnotes.md) | 已完成（73b2230） | 标准输出模板：注释 `[N]` 章内编号 + 导航深度投影（`output.nav_depth`） |
| [2026-09-13-semantic-repair.md](2026-09-13-semantic-repair.md) | 已完成（841dedc / 4e83420 / 190e27b） | 语义整备（agent 语义任务）：信号层（facts 可疑指标）+ 修复留痕（repairs.jsonl）+ 结构重建登记（restructure 命令） |
| [2026-09-13-delivery-audit.md](2026-09-13-delivery-audit.md) | 已完成（7041126 / ece1790 / c9ae1ba） | 交付审计：交付前全量完整性与可靠性校验（md↔align 一致性 + EPUB 媒体/脚注/段落呈现对账 + delivery.md 强制清单与记录） |
| [2026-09-13-issue-triage.md](2026-09-13-issue-triage.md) | 已完成（320201a / 13240bd / 9a58459 / 5bacc1d） | Issue 清理（#3–#6）：术语命中 NFKC 归一化 + 句末注码排除集 + MinerU >200 页自动分批 + #6 验证关闭 |
| [2026-09-18-i18n-english-docs.md](2026-09-18-i18n-english-docs.md) | 已完成（8226135 / deb26a5 / 8a3d9e0 / 072d6f8 / da52a03 / 11553dc / 293b03b / 5f59985 + 收尾回写） | 文档 i18n：50 份英文版（英文默认 `X.md` / 中文 `X.zh.md`）+ sha256 同步契约（脚本 + 测试强制） |
| [2026-09-25-unified-terminology-store.md](2026-09-25-unified-terminology-store.md) | 已完成（34d6d2b） | 统一术语库/知识库：跨工作区持久化（默认 `~/Documents/auto-epublizer`）+ agent 自行维护 + git 持续维护/跨设备同步（`knowledge` 命令组） |
| [2026-09-29-nav-depth.md](2026-09-29-nav-depth.md) | 已完成（6b3acb7） | 成品导航层级：单元内锚点目录 + 标题层级保真（PDF level≥2 书签）与守恒（g0 heading，issue #12）+ qa 锚点级对账 |
| [2026-09-30-workflow-microtasks.md](2026-09-30-workflow-microtasks.md) | 实施中（S1 已完成） | 工作阶段细分：原子任务卡 + `status --json` 机器可判的下一任务指针（弱模型按小任务多次完成全流程）；S1 `next_tasks` 已于 2026-10-05 落地 |
| [2026-10-04-backlog-three-items.md](2026-10-04-backlog-three-items.md) | 规划中 | 三项待办梳理：#16 导航层级（GitHub Issue，部分完成）+ skills 化（未立项）+ 工作原子化（规划中）——来源、真实状态核实与修改思路；已完成可行性审查（S-A 风险解除 / S-B 约束澄清 / 依赖修正） |
| [2026-10-05-skills-standardization.md](2026-10-05-skills-standardization.md) | 已完成 | 仓库 skills 标准化（skills.sh / Agent Skills）：P0 合规 + P1 发布 + P2 SKILL.md 减重 + P3 原子任务卡（9 张双语）完成；P4 多 skill 拆分经真书实测判定「暂不拆分」（证据不支持）；含「全部事项」总表与实测记录 |
| [2026-10-05-remaining-fixes.md](2026-10-05-remaining-fixes.md) | 已完成（R0–R4） | 现场核对（代码现状 + 本机真实工作区：布局嵌套/schema 异构）与剩余修复计划：R0 `status --all` 嵌套布局（新缺陷）→ R1 #14 页边界证据 → R2 #31 PDF 标题识别 → R3 #30 §4.1/4.4 → R4 模板固化 |
| [2026-10-14-review-and-repair.md](2026-10-14-review-and-repair.md) | 实施中（§12 代码与架构已提交 `1db8752`，真实书未完） | 单一成品路径、旧注释门移交与入口前移；checker fail-open、旧报告失效、完整媒体身份及当前架构图；真实书 N/术语核证保留 |
| [2026-10-15-review-backflow.md](2026-10-15-review-backflow.md) | 当前代码与架构已提交（§10.4，`1db8752`） | 更正旧 checker 证据，记录实际退出码/旧报告 stale、无桌面注释及媒体正负验收、架构浏览器核证；644 passed、1 skipped，不冒充原书完整验收 |
| [2026-10-17-pr42-repair.md](2026-10-17-pr42-repair.md) | 已合并（`8850c51`，实现 `601c002`） | PR42 八类修复与 source ingest 围栏保真；保留作者 12 提交，755 passed / 1 skipped、真实无桌面正负验收，不冒充真实书迁移 |
| [2026-10-17-field-followups.md](2026-10-17-field-followups.md) | 已完成（集成 `5de1225`；PR44 `0b2c7a6`、PR45 `05db7b8`） | #43 相对摘要；注释经验边界与 #46 分段 advisory；#47 四项工作根工具及失败护栏；802 passed / 1 skipped、真实无桌面 CLI/Java/Git 验收 |
| [2026-10-31-generated-cover.md](2026-10-31-generated-cover.md) | 实施中（代码/测试/文档已落地，待提交号） | 生成式封面（Magadan 版式）内置：`cover` 命令 + `cover-generated.json` 登记 + build 写 `cover-image`；源封面优先、不凭空造封面、字体降级明说；配套 skill `references/cover.md` 与 status 封面全景 |
| [2026-11-10-field-archive-gap-analysis.md](2026-11-10-field-archive-gap-analysis.md) | 已完成（未提交） | 实战归档差距分析 16 项：证据校准、清洗/媒体/表格正确性、注文语言核验、分块暂存、报告摘要、制作信息/doctor、归档资产迁移与独立审查 |
| [2026-11-10-archive-census.md](2026-11-10-archive-census.md) | 已完成（未提交） | 归档只读普查口径：52 工作区、154,239 报告句 vs 153,458 align 行、16,199 注文 ID 契约与七本高风险书候选分层 |
| [2026-11-11-open-issues-repair-plan.md](2026-11-11-open-issues-repair-plan.md) | 已完成（未提交） | 39 个 open issue 逐条证据矩阵与关闭建议；第一轮修非语义脚注、书名页残余、align 基线覆盖、PDF 目录/§/收敛、生成封面重建、归档版本策略与链接自检、hygiene 处置、字体栈/元数据、OCR 切段/双栏、errata 可见性等；第二轮基于 translate.tar.gz 真实书完成 #58 索引/TOC/注文证据、#57/#72-1、#91 链接改写收窄、#93 术语/引号边界、#96 页眉/图版/print.css、#100 像素口径、#101 CJK 优先与 #40 PyPI 决策；产物与测试计数见计划 §6（全量 1513 passed / 3 skipped） |
| [2026-12-14-alignment-reblock.md](2026-12-14-alignment-reblock.md) | 已完成（见计划文件） | 对齐重建一等流程：`align-propose` 标题行规范化与 `1:1/n:1/1:n/n:m` 关系字段；`align-apply` v2 同事务写译文 md 与 align；n:1/1:n 合成测试、回滚与双语文档 |
| [2026-11-19-academic-editorial-methodology.md](2026-11-19-academic-editorial-methodology.md) | 新版首轮与后续四项已验证 | 见 §10 的源页和块错配诊断、旧注码回查、EPUB 逐格核对、印刷 PDF 续表及清洗候选实测。原规划保留供追溯。 |
| [2026-11-20-pdf-evidence-and-single-draft.md](2026-11-20-pdf-evidence-and-single-draft.md) | 实施与验收记录 | 原页任务、交付路由、单份译稿的实书回放与核证边界。 |
