> **中文** | [English](AGENTS.md)

# auto-epublizer 仓库指南（面向开发/维护本项目的 coding agent）

本文件是**维护本仓库代码**的 agent 的入口契约：讲清项目是什么、怎么实现、怎么验证。

> 若你的任务是**用本 CLI 处理一本书**（翻译/转 EPUB），请改读 `skills/auto-epublizer/`——
> 那是把设计翻译成「照抄就能干」步骤的可安装指引（见「skills/ 目录」）。

> 本文件同时是"必须实现成什么样"的契约；若子目录出现更具体的 `AGENTS.md`，以更深层文件为准。

## 项目定位

`auto-epublizer`（Python CLI，三包 monorepo）提供两项能力、一条共用管线：

1. **翻译**：外语文献 → 任意可配置目标语言。
2. **转 EPUB**：来源复杂文件（PDF/扫描 PDF/EPUB/DOCX/HTML/TXT/Markdown）→ 标准 EPUB 3。

- Python 3.12，包管理用 `uv`。
- **唯一 LLM 原则（硬约束）**：本项目中**唯一的 LLM 就是操作本 CLI 的 agent 本身**——
  CLI 只做确定性、零 token 的计算（解析/切片/检测/校验/构建/审计）；一切语义工作
  （理解、翻译、审校判断、术语裁决、公式 LaTeX、内容描述）由 agent 用自身能力完成。
  **禁止新增任何 LLM API 调用**（新依赖、新端点、任何包扩展均不许）；存量内部
  LLM 路径（`auto_common/llm/`、`agents/` 包、translate/analyze/review 命令）**已移除**，
  见 [docs/plans/2026-09-04-remove-internal-llm.md](docs/plans/2026-09-04-remove-internal-llm.md)，
  由 `test_architecture_boundaries.py` 的 `test_no_llm_api_calls_anywhere` 强制回归。
  判据不变：「同样输入必须得到同样输出 → Python；需理解/权衡/判断 → agent」，
  完整版见 [docs/agent-vs-code.md](docs/agent-vs-code.zh.md)。
- 工作区为 `publication.json` 权威索引 + 工作区目录（见下），不沿用旧 `split/` 流程。
- 质量检验六道关（G0–G5），重点参考 wenyi（`trans_novel`）的 Review 体系。
- **只负责交付质量**（准确 / 完整 / 一致 / 规范 / 结构正确 / 可复现），**不做内容的价值观 / 政治 / 思想性判断**。
- **版权与发布责任**：本项目**不审查处理对象（源文件、插图等）是否包含版权风险**——
  权属由用户负责。处理过程中产生的工作目录（含 `source/`）**全量纳入 git**，
  默认作为**私有仓库**上传到指定的 git 托管平台（默认 GitHub）；转为公开仓库需用户
  自行处理或显式声明。
- **能力分工**：CLI 负责确定性计算与校验放行；**内容理解、语义判断、
  质量把关、术语裁决、修复决策**由使用本项目的 agent 用自身能力（读文件、判断、写文件）完成。
  agent 只需基础能力，无需 MCP / 子代理。
- **产物规范**：EPUB 形态规范（无样式模板 / 有限主题 / 标准弹窗注释）见
  [docs/epub-template-spec.md](docs/epub-template-spec.zh.md)；后处理验收与实现计划
  （内容溯源 / 媒体 / 目录层级）见 [docs/postprocessing-spec.md](docs/postprocessing-spec.zh.md)。
- **许可**：本项目自身代码采用 **AGPL-3.0-only**（源码文件带 SPDX 头与版权行；`pyproject.toml` 的 `license` 为 SPDX 表达式）；第三方依赖保留各自许可证，并在 `THIRD_PARTY_LICENSES.md` 登记（AGPL 依赖可直接引入，与项目同许可兼容）。**来源可识别、不追踪**：无遥测/心跳/部署识别；工作区 `meta.producer` + `run_initialized` 事件 + `build` 日志署名固定可判（issue #40）。
  成品来源另由 OPF `generator` + 自定义 `aep:` 元数据、内容 XHTML 中的结构化 JSON 注释记录：
  项目名/URL/**当前实际构建版本**与可取得的源码 revision/dirty，不把初始化 `meta.producer`
  当成构建版本。有 copyright 单元时尾部追加独立软件声明并保留原版权；否则生成非线性
  spine 制作信息页，以 `copyright-page` 地标及 nav/NCX 顶层入口进入，不新增书稿单元。
  制作页补列非空出版/版权字段与 agent 自报生成模型清单；未知不猜，明确未使用单独显示。
  Python/Pydantic 是构建运行时，其他工具只列成功解析时冻结的实际记录；未知版本和历史
  未记录工具保持未知，不从当前安装环境倒推。MinerU API 是外部服务，不宣称其内部开源
  版本或许可。记录不出网、不含机器路径/密钥/唯一跟踪 ID；指纹可移除、非数字签名，
  不授予或改变书稿/译文/图像许可。旧 `output.about_page` 是保留项而非指纹开关。
  QA 只豁免有效结构化指纹注释；制作页须有 OPF 声明、页内标记和一致指纹，普通残留
  注释仍报错。详见 `skills/auto-epublizer/references/build.md`。

## 处理一本著作的标准流程

```bash
# 0. 能力自检（agent 开工前必做：判断自身能力边界 + 环境工具链）
auto-epublizer doctor [--ping]   # 工具链/依赖/MinerU/网络探测；multimodal/search 由 agent 自报补填

# 1. 安装
uv sync

# 2. 配置（无密钥段；可选外部解析 API 的 MINERU_API_KEY 只从环境变量读取，见「配置与密钥」）

# 3. 预处理（零 token 事实收集 + agent 理解）：
auto-epublizer preprocess <input>   # 新书：init + 嗅探/元数据/TOC/体检/规模 → preprocessing/facts.*
#    agent 读 facts.md，按待办清单撰写：todo.md（逐细节任务清单，全程勾选）/ capabilities.md
#    （自报五维）/ plan.md（方案决策）/ global.md（全局理解）/ units/<id>.md /
#    terms.csv / risks.md / report.md
auto-epublizer preprocess           # 已有工作区：幂等刷新 facts
#    --force（省略 input）：从 source/ 原地重建 structured/+facts（误中断恢复）；
#    --original <path>：交付原件归档到 references/user/；--progress：逐页进度到 stderr；
#    支持 Kindle（.azw3/.azw/.mobi，经 calibre 转换）

# 3.5 元数据核对与译者署名（agent 任务）：对照源文版权页核实 facts 嗅探值，
#    经 meta 命令写回；译者署名默认=agent 框架名（OpenCode/DouBao…）
auto-epublizer meta [--translator OpenCode] [--publisher ...] [--date ...] [--rights ...]

# 4. 理解（agent 任务）：analysis/*.md 与术语表由 agent 自身能力撰写
#    （概述/全局/每单元/重点；上下文也可只来自 preprocessing/）

# 4.5 统一术语库/知识库（跨工作区持久化，agent 自行维护；默认 ~/Documents/auto-epublizer，
#     git 仓库，远端已固化为公共库 auto-epublizer-knowledge（内容 CC BY-SA 4.0），
#     可 knowledge push 跨设备）：开工前先 knowledge path/init，
#     再从统一库播种同语对已确认术语（源语言为 auto 时加 --src-lang <code>）
auto-epublizer knowledge export --workspace .   # → preprocessing/terms.csv（agent 审阅增删后 import --terms）
auto-epublizer knowledge status                 # 统计 + git 状态（--json 供机器判定）

# 4.6 语义整备（agent 任务，条件触发）：facts 有可疑信号、或 OCR/扫描件路径时，
#     按 references/repair.md 对照 raw 证据修复 structured/ 并写 preprocessing/repairs.jsonl；
#     单元边界重切/合并另写 preprocessing/structure.csv 后登记（S3）
auto-epublizer restructure [--workspace <dir>]   # 登记重建的单元结构（同 id 未变保留状态）
auto-epublizer evidence breaks   # 导出页边界证据 → preprocessing/breaks.jsonl（判读跨页/断行碎片；只定位证据，不做语义合并）
auto-epublizer evidence partition  # 源行分区账本（只读）：逐行去向/重复对次/跨块区间，--json 供机器读
auto-epublizer evidence source   # 原始页/栏/块/TOC/注文候选 + 扫描封面候选（只读）
auto-epublizer evidence page-numbers  # 目录/索引页码策略与重复候选（只读）
auto-epublizer evidence report   # 成品/外部源/副本的只读重做证据（pass/fail/unknown/manual）
# 扫描件封面：evidence source --json 里的 cover_candidates 只是候选；agent 核证后写
# preprocessing/cover.json（{"file": "structured/raw/media/…", "evidence": "…"}），build 才登记
# cover-image；未确认不自动把首页图当封面
# 3.6 生成封面（确实没有源封面时才做；详见 references/cover.md）：跑一次 `auto-epublizer cover`，
#     产物 structured/raw/media/cover-generated.png + 登记 preprocessing/cover-generated.json
#     （设计摘要/字体/实际文字）；build 据此写 cover-image。没有登记 build 不会平白造封面；
#     已确认的 cover.json 永远优先；元数据改了按设计摘要重绘（auto_sync）

# 4.7 源注核证、抽离与登记（有注书必做；详见 references/notes.md）：notes candidates 导出候选 →
#     agent 回看源件逐条核证（disposition=note|not_note）→ 写 structured/notes.json 与正文
#     原位标记 [^ref-000123] → notes register（分离登记门：契约 + 标记双向对账 + 摘要写
#     publication.json.notes）；翻译时保留同一 ref_id 并写 translation/notes.json，import 校验
auto-epublizer notes candidates  # → preprocessing/note_candidates.jsonl（零 token；重跑保留处置）
auto-epublizer notes register    # 登记 structured/notes.json（分离登记门）
auto-epublizer notes status      # 摘要 / stale / 候选处置进度（--json 供机器读）

# 5. 翻译（agent 任务）：agent 读 structured/ 自己翻译，写 translation/ + align/，
#    然后「import」登记：G0 校验 + 状态推进 + 术语冲突外置（terms.csv 可经 --terms 导入）
auto-epublizer import [--unit <id>] [--terms preprocessing/terms.csv] [--reviewed] [--force]
                                 # 登记 agent 手写翻译产物；--reviewed 把 aligned 单元推进
                                 # reviewed（审校通过的显式登记；reviewed/built 跳过重导）；
                                 # --force 对 reviewed/built 单元重跑阻断校验（交付后修订重登记；
                                 # 通过保持原状态，失败回退 aligned）
auto-epublizer g0                # 翻译/导入后立即静态校验（术语逐条核证；有理由的按单元豁免为 advisory）
auto-epublizer align-propose --workspace .            # 只读重对齐提案：1:1/n:1/1:n 关系、标题行规范化、歧义与未覆盖
auto-epublizer align-apply plan.json [--apply]        # 默认预检；规则 align-rebuild-2 事务写译文 md + align（支持 n:1 与 1:n），失败整组回滚
auto-epublizer hygiene --workspace .                  # 只读排版卫生扫描（空白/标点/混排等），writes=false
auto-epublizer hygiene --review --workspace .          # 附逐条处置骨架（按 unit/block/code 去重）与汇总


# 6. 审校（agent 任务）：agent 按 G1–G3 语义自行审校，写 reviews/review-<ts>/
#    （issues/patches/summary/result.json；qa 从 result.json 读 g1/g2/g3 计数）

# 6.5 统一库回写（术语定稿后）：工作区 glossary.csv 合并进统一库（自动 git 提交；
#     条件允许时 knowledge push 推送托管平台跨设备同步）
auto-epublizer knowledge import --workspace .   # 跨书同键异译外置到统一库 conflicts.jsonl 待 agent 裁决

# 7. 封装输出
auto-epublizer build          # 译文 EPUB → output/（--theme 选排版主题）
auto-epublizer pdf            # 派生印刷版 PDF → output/（不入 qa 摘要；--strict/--json）
auto-epublizer pdf-verify --pdf output/book.pdf  # 核对源 EPUB/PDF 哈希与派生清单
auto-epublizer archive <outbox> [--apply|--recover]  # 旧批次归档：默认只读预览；--apply 事务移动/改链接/补忽略规则

# 8. 质检（G0 静态校验 + G4 审计 + G5 汇总放行 → report.json）
auto-epublizer completeness   # 源表/图片占位/纯图片页/空单元格候选 + agent 处置清单
auto-epublizer qa             # 结构审计 + epubcheck + 完整性硬门（有注书另跑独立成品注释门；notes_open 阻断放行）
#    审校放行按 reviews/ 账本（review/ledger.py）判定：v2 result.json 的 scope/血缘/逐项
#    结案证据；局部 clean 不关闭其他范围；缺父/成环/输入摘要不符不放行
auto-epublizer status --json  # 查看进度/状态机/产物-状态对账（含 next_tasks 机器指针）
auto-epublizer status --all   # 多工作区总览（三档进度：released/built_not_released/preprocessing）
auto-epublizer ledger         # 跨书台账 markdown（机器可重算列 + 待填领域/摘要）
auto-epublizer work-root <dir>  # 生成标准长期多书工作区（见 references/work-root.md；--dry-run 逐项预览）

# 9. 交付审计（agent 任务，强制）：按 skills/auto-epublizer/references/delivery.md
#    做全量独立对账 + 抽样验证 + 人肉核对 → 写 reviews/delivery-<ts>.md
```

仅转换不翻译：`auto-epublizer convert <input> -o output/book.epub`。

**状态不变式**：语义产物由 agent 手写，`publication.json` 状态只经 CLI 命令推进
（`import` 登记翻译产物、`restructure` 登记单元边界重建——agent 手写产物进 CLI 的
两个入口；审校产物 `result.json` 由 agent 手写、状态推进参照其契约），
agent 不手工编辑；所有产物汇入同一套 G0 校验、状态机、术语闭环、构建与质检。

**G0 / 成品保真契约**：可选 `preprocessing/terminology_exemptions.csv` 必含
`unit,source,reason`；按单元与规范术语源词精确匹配，理由不得空白。agent 必须核证原题/
引文保留依据，不得批量豁免误译；`terminology_exempt` 在 import、g0、QA 三链保留
`blocking=false` 与 `data.reason`。新增/修改/删除该表使旧报告摘要失效，历史 released
不改写，须重新 QA。仅当 structured 与 translation 两侧均存在、非空且只含规范 ATX
标题与空行时允许空 align，标题层级仍须守恒；缺源或标题后紧跟正文不属例外。
代码围栏（含空行、假标题/页码）与行内代码须逐字保留，不能变成导航、媒体读取或残留；
表格 `# 1` 不是注码。保留 `[^label]` / `[^ref-ID]`，不得用 Unicode 上标抵消缺失引用；
普通数学上标仍是正文。QA 正文覆盖排除真实语义注释，不以源 label 等同显示编号，也不能
用注文补足丢失正文。SVG 须为真实命名空间并在所属 manifest 项声明 `svg`；本地
href/xlink:href 按完整路径身份核对，HTML URL 仅解码一次、ZIP 名字按字面，不得以同名
异目录文件替代，越界/符号链接逃逸、缺失资源与未绑定 XML 前缀均不得静默放过。

## skills/ 目录（面向下游 agent 的可安装指引）

`skills/auto-epublizer/` 是**模块一**：把 `docs/` 里的设计翻译成「下游 agent 照抄就能完成
一本书」的步骤。它与本文件（`AGENTS.md`）分工如下：

| 文档 | 受众 | 回答的问题 |
|---|---|---|
| `AGENTS.md`（本文件） | 开发/维护本项目的 agent | 项目是什么、怎么实现、怎么验证 |
| `skills/auto-epublizer/` | 使用本 CLI 处理一本书的 agent | 每一步怎么做、怎么判读结果、怎么修 |

`skills/` 结构（纯文档，不写业务逻辑）：

```text
skills/auto-epublizer/
├── SKILL.md               # 入口：按工作区状态路由（无 publication.json → 全新流程；有 → 续跑）
├── manifest.json          # 元数据 + references 清单
└── references/            # 分主题操作指引（按需只读当前阶段的一份）
    ├── workflow.md        # 阶段路由 + 命令总览 + status --json 判读 + 故障排查
    ├── preprocessing.md   # 预处理：读 facts → agent 撰写 plan/global/units/terms/risks/report
    ├── ingest.md          # 文件解析（pandoc / PDF 按页切片 / OCR 兜底）
    ├── repair.md          # 语义整备：解析缺陷/OCR 修正/结构重切（信号→修复→留痕）
    ├── structure.md       # 四层结构归类 + 清洗 + 溯源
    ├── analysis.md        # 分层理解（overview/global/units/keypoints）+ 术语播种
    ├── translation.md     # 切片翻译 + 句对齐 + 术语三态闭环
    ├── review.md          # 六道关 QC 操作指引（G0–G5 何时跑、怎么看报告、怎么修）
    ├── build.md           # EPUB 封装 + 确定性
    ├── qa.md              # epubcheck + 解包审计
    ├── delivery.md        # 交付审计：qa 后强制全量校验（独立对账 + 抽查 + 交付记录）
    └── style.md           # 文体档案（novel/academic/paper/poetry/newspaper）+ langprofile
```

- 每个 reference 只覆盖一个阶段，SKILL.md 用「Route Before Acting」路由表让 agent 按当前
  阶段只读一份，不一次加载全部。
- 文档以**实际 CLI 能力**为准：未实现项（如 G0 自动接入、网络检索）
  显式标注「后续扩展点」，避免 agent 照未实现功能操作。
- 安装：`scripts/install-skills.sh --target opencode` 复制到 agent 的 skills 目录。

> 维护本仓库时，改了 CLI 命令/工作区契约/QC 行为，须同步更新对应 reference 与 SKILL.md 路由表。

## 文档地图（docs/ 四类文档各归其位）

| 目录 | 定位 | 内容 | 何时新增/更新 |
|---|---|---|---|
| `docs/` 根 | **规范 / 交接 / 参考 / 测试指南** | 设计规范（`pdf-content-spec` / `epub-template-spec` / `postprocessing-spec` / `semantic-repair`）、交叉文档（`agent-vs-code` / `quality-control` / `quality-lessons` 规范表 / `configuration` / `translation-flow` / `publishing-workflow`）、参考项目（`reference-projects`）、交接（`workstate`、历史进度快照 `progress-snapshot-2026-09-01`）、豆包环境测试指南（`testing-doubao`） | 改设计/接交流程时 |
| `docs/plans/` | **每次任务的计划文档** | `YYYY-MM-DD-<主题>.md`，立项→实施→回写状态（完成标提交号）；README 索引 | 每轮开发任务立项时 |
| `skills/auto-epublizer/references/` | **面向「用 CLI 处理书」的 agent 常规操作指引** | 每个阶段一份（workflow/preprocessing/ingest/…/style） | 改 CLI 命令/工作区契约/QC 行为时 |
| `skills/auto-epublizer/lessons/` | **真实工作沉淀的特定情况经验** | 判据/处置/验证三段式，每篇一主题；索引含来源与去向 | 遇到并解决一个特定源站/脏源/边界情况时 |

**经验教训的归位规则**：计划文档的验证记录（如 `pdf-dogfooding` §6）是可复用经验的
**来源**，但经验本体**沉淀到 `lessons/`**（计划文档保留验证上下文，lessons 提供
「同型情况怎么判/怎么修」）；规范表（如 `quality-lessons.md` 的正向目标/负面限制）
留在 `docs/` 作为 QC 设计依据。新教训一律写 `lessons/`，不往 plans 里塞经验正文。

**文档 i18n（中英双语）**：文档采用「英文默认 `X.md` + 中文 `X.zh.md`」双语，
**中文为权威源**、英文为派生译文；改中文源须同步英文并运行
`python scripts/i18n.py --finalize X.md`（`--check`/`--links` 由 `tests/test_i18n.py`
强制）；命名、范围、术语对照见 `docs/i18n.md`。历史计划（`docs/plans/`）、
`template/`、`THIRD_PARTY_LICENSES.md`、CLI 输出与代码注释保持中文单语。

## 工作区目录契约

```text
<book-slug>/
├── source/           ① 待处理文件（原样，绝不改动）
├── output/           ② 成品 EPUB（<slug>.epub）
├── structured/       ③ 按出版物四层结构拆分的源文（frontmatter/body/backmatter/media）
│                     + raw/（处理源文件的中间产物：OCR 页图、PDF→HTML、
│                     pages/（扫描页渲染图）、mineru/（MinerU 解析产物），持久化供审查）
│                     + notes.json（有注书的**源注文权威**：注文/引用/双位置证据/核证结论；
│                     正文原位标记 [^ref-…]；CLI 只读不写）
├── analysis/         ④ 分层理解（agent 产物：overview/global/units/keypoints/glossary 等）
├── translation/      ⑤ 译文（镜像 structured 树）+ align/<unit-id>.jsonl 句级对照表
│                     + notes.json（译注：同 note_id 的完整译注，绑定源注文摘要）
├── reviews/          ⑥ 审校运行记录 review-<ts>/（issues/patches/summary/result.json）
├── references/       ⑦ 参考：user/（用户上传）+ web/（agent 网络检索）+ index.jsonl
├── preprocessing/    ⑧ 预处理层：facts.json/facts.md（CLI 零 token 事实）+
│                       agent 撰写的 todo.md（逐细节任务清单）/ plan/global/units/terms/risks/report
│                       + catalog.csv（可选源盘点：included/physical/excluded/unresolved）
│                       + completeness.json（agent 源书完整性处置清单；存在候选时必需）
│                       + repairs.jsonl（可选语义整备留痕：done/unresolved）
│                       + structure.csv（可选结构重建清单，restructure 登记用）
│                       + note_candidates.jsonl（有注书：notes candidates 导出的注释候选+处置）
│                       + terminology_exemptions.csv（可选：unit,source,reason，逐单元有据术语豁免）
│                       + cover-spec.json（可选，agent 手写封面设计稿：副书名/丛书名/署名行）
│                       + cover-generated.json（CLI 写的生成封面登记：设计摘要/sha256/字体）
├── publication.json  权威索引（DC 元数据 + 内容树 + 状态机 + 配置快照）
├── .progress.json    （预留）批次级断点；当前未落盘，断点=单元级跳过
├── glossary.db       术语库内部索引（可选，SQLite）
└── events.jsonl      追加式行为账本
```

单元状态机：`pending → split → analyzed → translated → aligned → reviewed → built`
（`reviewed`=通过审校，`built`=已封装；`convert` 路径跳过理解/翻译/审校，直接 split → built）。

目录生命周期：`source/`、`references/user/` 不可动；`structured/`（含 `raw/` 中间产物）
持久化保存供审查，可由源文件重建；`preprocessing/facts.*` 由 CLI 幂等生成，其余
`preprocessing/` 产物、`analysis/`、`translation/`、`reviews/`、`output/` 是智能产物；
`events.jsonl` 是追加式账本；`.progress.json` 为预留断点文件（当前未落盘，
实际断点续跑 = 按 `publication.json` 单元状态跳过已完成单元）；
`publication.json`、`glossary.db` 是权威真相。

**统一术语库/知识库（工作区之外）**：默认 `~/Documents/auto-epublizer/`（配置
`paths.knowledge_dir` 可改），跨工作区持久化、由 agent 自行维护、本身是 **git 仓库**。
远端地址**已固化在软件里**（`auto_common.config.DEFAULT_KNOWLEDGE_REMOTE`）：

- 默认远端 = 公共仓库 `https://github.com/Misaka0x26FE/auto-epublizer-knowledge`，
  `knowledge init` 无需手填 `--remote`（避免各设备各配一份 / 远端找不到）；
- 该仓库**内容采用 CC BY-SA 4.0**（术语表为词条映射、`knowledge/` 为 agent 自撰判据与
  体例笔记，不含书稿正文）；他人可只读 `git clone` 复用；
- 覆盖顺序：`--remote` > `AUTO_EPUBLIZER_REMOTE` > `paths.knowledge_remote` > 默认值；
- 经 `knowledge push` 跨设备同步；经 `knowledge export`（播种）/ `knowledge import`
  （回写）与工作区 `analysis/glossary.csv` 双向流转（见「标准工作流」4.5 / 6.5）。

> 许可证分界：**知识库内容 = CC BY-SA 4.0**；**本软件代码 = AGPL-3.0-only**，两者互不覆盖。

**预处理分工**：`preprocess` 命令只产出零 token 事实（嗅探/元数据/TOC/体检/规模）；
**方案决策与分层理解是 agent 任务**——读 facts.md 与 docs 决策表写 `plan.md`，
用自身能力完成全局理解/章节理解/术语预提取/风险标注。理解上下文的读取优先级：
`analysis/`（agent 直写）→ `preprocessing/`（agent 预处理产物）。

术语表三态：`种子 → 候选 → 冲突 → 确认`。`analysis/glossary.csv` 是权威（人类/agent 可读），
冲突外置到 `glossary_conflicts.jsonl`；翻译 worker 只读快照 + 追加提案，由单线程合并器裁决后写回 CSV。
**跨书复用**由工作区之外的统一库承担（`knowledge export/import`，见上）。

句级对照表 `translation/align/<unit-id>.jsonl` 每行一句：

```jsonl
{"seq": 1, "src": "原句", "tgt": "译句", "note": null}
```

`seq` 是对照审校、QA 定位、断点续跑的锚点；`note` 记录拆句/并句/漏译/存疑，
`corr:wrong→right` 前缀 = 源文勘误先例留痕（translate/import 两路径自动写入）。

## 架构边界

三包 monorepo，依赖方向必须保持（`test_architecture_boundaries.py` 固定）：

```text
auto_common（基础设施：config/workspace）
      ▲
auto_translator（确定性领域逻辑：glossary/genre/analysis(detect)/translation(align)/review(g0/models/convergence)）
      ▲
auto_epublizer（转 EPUB + 编排：ingest/structure/build/qa + orchestrator/cli）
```

逻辑分层（跨包不变）：

```text
CLI → Orchestrator（薄 façade）→ 领域服务 → glossary / align / g0 / workspace(RunStore)
```

- `auto_common` 是叶子，不得依赖 `auto_translator` / `auto_epublizer`。
- `auto_translator` 只依赖 `auto_common`，不得依赖 `auto_epublizer`。
- `orchestrator.py` 只装配与路由，不直接调用领域函数，不持有线程池。
- 下层不得反向导入 orchestrator。
- 共享数据模型归 `models` 模块（如 `auto_translator.review.models.G0Flag`）；**模块级导入图必须无环**（`test_no_module_level_import_cycles` 固定），互相引用的实现走函数内延迟导入。
- 预处理产物的 schema 契约读取归 `preprocess/`（`preprocessing/catalog.csv`、`repairs.jsonl` → `preprocess/artifacts.py`；契约错误为 `ArtifactContractError(ValueError)`）。
- 用户可预期输入错误须为 `ValueError` 子类（`InitError`/`SourceIdentityError`/`IngestError`/`ArtifactContractError`），CLI 统一转中文提示 + 非零退出码，不冒 traceback。
- 全库不得有任何 LLM 模块/调用（唯一 LLM 原则，由架构边界测试强制）。
- 并发属于具体领域服务；结果必须按稳定原文序合并，不得让线程完成顺序改变输出。
- 第三方依赖保留各自许可证并在 `THIRD_PARTY_LICENSES.md` 登记；AGPL 依赖可直接引入（项目自身为 AGPL）。

**能力分工**：CLI 只做确定性计算与校验放行——解析/切片/检测（语言体裁启发式、PDF 插图/
表格/公式）、G0 静态校验、import 登记、构建、qa 审计。**语义判断类工作全部由 agent
自身完成**：理解层（`analysis/` 与 `preprocessing/`）、翻译（`translation/`+`align/`）、
审校（G1–G3，写 `reviews/review-<ts>/result.json`）、术语冲突终局裁决
（`glossary_conflicts.jsonl` → 写回 `glossary.csv`）、inserts 语义（content_desc/latex）、
未收敛情形（`max_rounds`/`no_progress`/`unresolved_fixes`）的处置、源文勘误、复杂结构
判断、修复与放行决策。agent 只需**读文件、跑 shell、写文件**三种基础能力，
**不要求 MCP、子代理或任何特殊工具**。

**能力自检先行**：agent 开工前先跑 `auto-epublizer doctor` 判断环境工具链（pandoc/pymupdf/
OCR（tesseract/ocrmypdf/rapidocr）/epubcheck/MinerU/网络），并**自报 multimodal 与
search**（能否看图、有无搜索工具，CLI 无法探测）——据此按
skills 的能力-路由决策表选择 ingest 路由（pandoc / 按页切片 / 扫描件档：
**MinerU 外部 API 最优先（无 key 时先询问用户）→ 传统 OCR + agent 逐页阅读兜底**；
「看」是 agent 自身能力）。PDF 内容提取
（插图/表格/公式/多栏/书签切章）规范见 [docs/pdf-content-spec.md](docs/pdf-content-spec.zh.md)。

## 状态与续跑不变量

- `publication.json` 是初始化成功的最终标志：派生状态先落盘，最后原子提交。
- JSON 状态经同目录临时文件 + `os.replace` 原子写；禁止直接覆盖。
- 状态用源文件 `source_sha256` 绑定内容；不得按同名静默复用不同内容。
- 已完成单元必须可安全跳过；改翻译/术语/解析/审校缓存时须覆盖中断后续跑。
- 导出从一致快照读取；审校只能改影子译文，正式 segment 只有显式 Autofix 可改。
- 用量账本追加式；一次审校增量只合并一次，重试/续跑不得重复计费。

## 质量检验流程（G0–G5 + 交付审计）

1. **零 token 廉价校验**：对照表完整性、长度比异常（<0.30 / >3.0 / 空，advisory；
   短源保护 `qc.length_ratio.min_src_chars` 默认 20，issue #39）、
   术语命中（硬）、插入标记/脚注标记守恒（硬，单元级总量比对，含 pandoc `[^N]` 与
   句末数字两种表示）、标题守恒（硬，structured 与 translation 的 h1–h6 逐层计数
   对账；issue #12）、源保真（align src ↔ structured 双向块级绑定；反向失配
   =src 被改写/杜撰，import 阻断；前向缺块=advisory）、注号差集
   （`footnote_suspect`，advisory：源侧有而译文侧没有的注号 + 行级样本，issue #34）；
   已登记上标注码丢失或 back-notes 登记注号全集在译注中缺失（`footnote_range`，硬门，
   toc/index 降 advisory；无登记时保持 advisory）。
2. **逐批审校 Agent（cheap）**：missing/added/mistranslation/terminology/pronoun；宁缺毋滥；JSON 协议末尾必须 `reviewed_segments` + `complete:true`，违例整批重试。
3. **证据取证 Agent Loop（strong）**：候选先取证再裁决，禁止假设未取得的上下文；术语库与影子修订都是待核验材料。
4. **冲突仲裁 + 影子修订 + 盲复审**：跨块矛盾终局仲裁；Fixer 只在影子 overlay 改；下一轮盲审不传旧说明；连续 clean 确认或 max_rounds 收敛；振荡检测（摘要 SHA-256 循环）。
5. **EPUB 结构 QA**：epubcheck（`--quiet --json -`，结构化诊断）零 error + 解包逐项审计
   （mimetype 首位、manifest/spine/nav 解析、封面、lang、每章一个 h1、脚注双向跳转、无残留）。
5b. **成品注释门（有注书，N 阶段）**：独立解析最终 XHTML——每条已登记引用恰好一个
   noteref 锚点且 href 指向真实 aside、注文内容与译注一致、回链覆盖每条引用、
   `inventory=none` 零对零；未语义化/部分遗漏/错配 → `released_reason=notes_open`
   阻断放行（见 `skills/auto-epublizer/references/notes.md`）。
6. **交付验收**：汇总 G0–G4 + 溯源审计生成 `report.json`（g0_flags/g1_issues/g2_confirmed/
   g3_termination/error_rate/provenance_coverage/units_missing/media_lost/released/
   released_reason），放行条件为 **G0 术语命中清零**（`terminology` 是真实缺陷，非 advisory）、
   **G0 结构违例清零**（`marker`/`footnote` 标记守恒；`g0_structure_open`）、
   **未决术语冲突清零**（`glossary_conflicts_open`：裁决写回 glossary.csv 前不放行）、
   **源盘点未决清零**（`catalog_unresolved_open`，catalog.csv 存在时才检查）、
   `g2_confirmed == 0` 或全部已修订、`g4_epubcheck_errors == 0`、
   `g4_audit == "pass"`、溯源完整（`provenance_coverage ≈ 1.0`（无翻译产物为 null）、
   三边对账/媒体溯源零缺失、目录层级不扁平；详见 docs/postprocessing-spec.md §5）。
   成品呈现对账同样清零：`epub_media_missing`/`epub_footnotes_missing`/`align_md_drift` 为 0、
   `epub_coverage ≈ 1.0`（交付审计 S1；md 是 build 输入、align 是校验基准，二者与成品独立对账）。
   有注书另加**成品注释门清零**（`notes_findings` / `notes_missing`；`released_reason=notes_open`）。
7. **交付审计（agent 门，qa released 之后强制执行）**：按
   `skills/auto-epublizer/references/delivery.md` 做独立对账 + 解包抽查（首/中/尾 +
   高风险章：正文探针/看图/脚注内容）+ 人肉核对（目录/封面/元数据）+ inserts 描述
   处置 + 产物同步字节核对，写 `reviews/delivery-<ts>.md`；发现缺陷走修复循环
   （修 → import → build → qa → 重新审计）。全部单元 built 后 qa 以
   `W_DELIVERY_AUDIT_MISSING` 提示缺记录（warning 不阻断）。

> 翻译期间的过程校验（QC 落实，豆包实测教训）：每译 3–5 个单元 build 一次，格式契约
> 问题当轮暴露（图片段缺 `<img>` 行、空行破坏）；每单元写完 `import --unit <id>` +
> `g0 --unit <id>` 当场处理术语告警；标题开工前一次性定稿进 plan.md。

## 配置、密钥与 provider

- 配置**无任何 LLM/密钥段**（唯一 LLM 原则）；可选外部解析 API 的 `MINERU_API_KEY`
  只从环境变量读取，禁止写入源码、测试、文档示例或提交。
- 测试全部确定性离线：不调用任何 LLM、不依赖外部网络。
- 用户可预期错误 → 明确异常 + 简洁中文提示；CLI 不打印 traceback。

## 开发与验证命令

```bash
uv sync                      # 安装
uv run pytest -q             # 全量测试（离线、确定、快速，不依赖真实书籍；外部工具缺失即 skip）
uv run ruff check .
uv run ruff format --check .
uv run python scripts/i18n.py --check   # 中英文档孪生戳一致
```

CI（`.github/workflows/ci.yml`）固定 pandoc 3.1.3 / EPUBCheck 5.2.1 / Java 21 / uv 版本，
并设置 `AUTO_EPUBLIZER_REQUIRE_EXTERNAL=1`：pandoc 与 epubcheck jar 缺失时
`tests/test_external_tools_required.py` **失败而不是 skip**，真实外部工具集成测试必跑。

修复缺陷先添加能失败的最小回归测试；测试数据写 `tempfile`，不依赖仓库外的真实书籍。

## 代码与交付风格

- 中文领域命名与提示词；公共代码带类型提示与简短 docstring。
- 遵循 pyproject 的 Ruff 规则（目标 Python 3.12）。
- 提交信息用 Conventional Commits；只暂存本次任务修改的文件；不提交密钥与用户本地数据。
- 交付前运行受影响测试 + ruff check + ruff format --check。
