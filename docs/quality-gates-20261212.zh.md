> **中文** | [English](quality-gates-20261212.md)

# 成品质量门禁补齐（2026-12-12）

本文对应工作根《成品质量复盘：会话与工作记录中的失控模式》Q01–Q20，记录 auto-epublizer
本轮新增的可执行处置、回归测试与仍须人工核证的语义边界。门禁只读当前源、工作区与成品字节，
不调用 LLM，不自动改译文，也不把候选数当错误数。

## 1. 问题→工具处置

| Q | 工具层处置 | 主要失败码 / 证据 | 仍需人工核证 |
|---|---|---|---|
| Q01 | 源文件存在/工作区内/完整 SHA 身份对账；含页码引用的索引必须声明 original/product/none 与理由/映射证据 | `E_SOURCE_MISSING`、`E_SOURCE_PATH`、`E_SOURCE_SHA_MISMATCH`、`E_INDEX_PAGE_POLICY_MISSING`、`E_INDEX_PAGE_POLICY` | 选哪个版本/ edition 是语义决策，须在 README/global/审计留底本证据 |
| Q02 | raw 页覆盖 + 逐行分区；替换字/私用区/控制字符定位 | `E_SOURCE_PAGE_GAP`、`E_SOURCE_PARTITION_UNRESOLVED`、`W_OCR_SUSPECT` | 竖排阅读序、ruby、OCR 同音错字仍须读原页 |
| Q03 | 源行逐出现次序对位，跨块拆合可定位；页眉/页码须 catalog 批准 | `E_SOURCE_PARTITION_UNRESOLVED`、`evidence partition` | 合法页眉清洗须写理由，不能批量豁免 |
| Q04 | 源行丢失硬阻断；源译长段相同、数字消失、极端短译按单元聚合可见 | `E_SOURCE_PARTITION_UNRESOLVED`、`W_ALIGN_IDENTICAL`、`W_ALIGN_NUMBER_MISMATCH` | 内容是否漏译/误译由审校裁决 |
| Q05 | 同一目标对应不同源、同一源对应不同目标、重复页文本 | `W_ALIGN_DUPLICATE_TARGET`、`W_ALIGN_DUPLICATE_SOURCE`、`W_SOURCE_DUPLICATE_PAGE` | 候选可能来自合法重复句/引文 |
| Q06 | 源注证据→候选文件→notes 图绑定；缺件、漏候选、未处置均阻断 | `E_SOURCE_NOTES_UNREGISTERED`、`E_NOTE_CANDIDATES_*` | 源书实际注数仍须逐页清点 |
| Q07 | 沿用 `notes review` 语言候选与逐条处置；候选清单完整性接入 QA | `E_NOTE_CANDIDATES_UNDISPOSED`、`notes_review_open` | 残片/OCR 杂符回原页核证 |
| Q08 | 索引标签↔正文归一化命中；术语冲突与豁免沿用 | `W_INDEX_LABEL_UNMATCHED`、`glossary_conflict_open` | 实体级跨章音译仍须术语/实体账本 |
| Q09 | 索引页码越界、政策冲突、标签未命中；original 印刷页码不按 PDF 页数强制换算 | `E_INDEX_PAGE_RANGE`、`E_INDEX_PAGE_POLICY*`、`W_INDEX_PAGE_ORIGINAL_UNMAPPED`、`W_INDEX_LABEL_UNMATCHED` | 双栏视觉行、倒装、原文名仍须回源 |
| Q10 | 沿用残留检测与隐式 raw 标签 XHTML 良构校验；新增媒体/封面/视口能力均补负向测试 | `E_RESIDUE`/`W_RESIDUE`、`test_unbalanced_implicit_raw_tag_renders_as_text` | 显式 raw 围栏可跨块片段；新语法仍须同步补检测口 |
| Q11 | PDF 抽图白名单 + 绘制状态探测；成品媒体色彩/ICC/位深/解码硬门 | `E_MEDIA_COLORSPACE`、`E_MEDIA_ICC`、`E_MEDIA_BIT_DEPTH`、`E_MEDIA_DECODE` | 像素语义、错图、alt 内容仍须读图 |
| Q12 | Chromium 320/360/390px 真实渲染；负偏移 CSS 构建拒绝；长串/表格兜底 | `E_VIEWPORT_*`、book CSS `ValueError` | 未覆盖 600/768、200% 字号与桌面阅读器矩阵 |
| Q13 | 生成封面登记 SHA、设计摘要、EPUB 包内字节三方一致 | `E_COVER_RECORD_STALE`、`E_COVER_DESIGN_STALE`、`E_COVER_EPUB_MISMATCH` | 封面语义、字体可读性与目视效果仍须检查 |
| Q14 | 派生 PDF 旁路清单与当前 EPUB 对账；陈旧即阻断 | `E_PDF_STALE` | 目录绝对页码由 `pdf-verify` strict 负责 |
| Q15 | pack 强制版本说明；最新审计/README 绑当前源/EPUB SHA 与版本 | `VERSION_NOTES` 缺项拒绝；`交付审计未绑定`；`README.md 未绑定` | tag/批次登记仍需按同一版本口径维护 |
| Q16 | 阅读日志按 mtime 选最新；完整单元 ID、范围展开、位置/数量、发现处置、时序校验 | `_reading_rows` / `_reading_log` 拒绝打包 | 表格不能证明“真的逐段读过”，scope 不得超记录 |
| Q17 | 每个新门禁均有负向样本；pack/媒体/视口/PDF/封面走真实产物链 | 本文件 §3 | 机械通过不等于语义验收 |
| Q18 | 管道表格行宽硬门；源行分区与栏序证据沿用 | `E_TABLE_RAGGED`、`evidence partition` | 跨页表格合并、双栏栏序、单元粒度仍须专项整备 |
| Q19 | 审计绑当前完整 SHA；阅读时序/覆盖升级；旧报告不覆盖 | pack 预检错误、`E_PDF_STALE` | 审校结论仍需独立复核 |
| Q20 | inbox sha256 清场；版本说明强制；沿用 archive/check_tracked | `check_inbox.py`、pack 拒绝、`E_PDF_STALE` | outbox 顶层最新仍按 archive 计划执行 |

## 2. 新硬门的迁移影响

以下缺口会让旧工作区在新规则下**明确失败**，这是预期的“未解释缺口阻断”，不是回归：

1. PDF 缺 `structured/raw/page-*.json`、页号缺口，或逐行分区有未解释 `unresolved`；
2. 有注文证据但缺 `notes.json` / `note_candidates.jsonl`，或候选文件漏列当前候选；
3. 索引含页码却没声明 `preprocessing/page_numbers.csv`；
4. 成品含 CMYK、异常 ICC、过深位深或 PNG/JPEG 解码失败；
5. 显式 `qa --viewport` 时溢出/CJK 斜体，或环境缺 Chromium；
6. 派生 PDF 与当前 EPUB/清单不一致；
7. 打包时版本说明、当前审计/README SHA、阅读覆盖或时序不足。

修复顺序：先 `evidence partition` / `notes candidates` / `evidence index` 定位，再修源层或写
有理由的 catalog/页码政策，最后重建、复读、`qa --viewport`、`pdf-verify`、打包。

## 3. 回归与验证

```bash
uv run pytest -q
uv run ruff check src tests template/work-root/docs
uv run ruff format --check src tests template/work-root/docs
uv run pytest -q tests/test_source_coverage.py tests/test_note_inventory_gate.py \
  tests/test_index_audit.py tests/test_semantic_audit.py tests/test_media_quality.py \
  tests/test_viewport.py tests/test_pdf_stale.py tests/test_pdfdiagnostics.py tests/test_pdftoc.py \
  tests/test_cover.py tests/test_work_root_tools.py
```

负向样本覆盖：删 raw 页、重复页号、非法页号、源行丢失、catalog 批准噪声、OCR 替换字、
漏候选/未处置候选、索引越界/缺页码政策、表格行宽、CMYK/ICC/位深/解码、窄屏溢出/CJK 斜体、
陈旧 PDF、封面字节漂移、缺版本说明、旧审计/README、旧阅读日志与单元 ID 子串误匹配。
源分区另有块级拆/合、Unicode 兼容形式、软连字符与行末断词连字符回归；PDF 诊断另有 Type3 字体度量、
CJK 收标点悬挂、平铺目录同名条目优先唯一顶层目标，以及源目录独有 § 行保留原版页码的显式告警。
ICC 另有合法 sRGB（desc/mluc）正向样本，防止把正确 profile 误判为畸形；语义候选按单元聚合，
保留总数与最多 20 条样本，避免行级告警淹没报告。

## 4. 2026-12-12 本机全库验证

- 67 个有 `publication.json` 的工作区逐库跑四项直接门禁：源覆盖 50 个失败、注候选 58 个、
  索引 35 个、语义 4 个。失败集中在旧工作区缺 raw 页/逐行裁决、候选文件缺件或过期、
  索引未声明页码政策，以及少量表格行宽缺陷；这是新契约暴露的存量缺口。
- 641 个 EPUB（69 个工作区件、91 个当前 outbox 件、481 个归档件）扫描媒体：
  **当前 160 个交付件全部通过**；7 个归档旧件仍命中 ICC/CMYK，均保留为历史证据。
- 10 个工作区派生 PDF 在新时效门下全部显式失败：6 个缺旁路清单、2 个清单引用旧的
  绝对路径、1 个与当前 EPUB 字节不符、1 个仍是旧清单 schema。
- 在临时副本上跑完整 `qa --viewport`：代表工作区 A 的源/注/索引/语义门与 epubcheck 通过，
  视口门报告 126 条真实遗留问题（93 条 CJK 斜体、33 条溢出）；代表工作区 B 重扫媒体通过，
  但注候选过期与 320px 宽表溢出被拦截；代表工作区 C 的生成封面一致性通过且未报派生 PDF 陈旧，
  源行与注候选缺口被阻断。原工作区未改写。

## 5. 本轮存量修复与未闭环项（2026-12-12）

- **索引**：35 个缺页码政策的工作区已补 `preprocessing/page_numbers.csv`，复跑
  `audit_index` 全部 `ok=true`。Cambridge 源 PDF 没有索引，登记为 `Index=absent`；
  目录删去源书不存在的“索引”行并统一“参考文献”译名，未补造索引单元。
- **语义表格**：Auschwitz、Industrialisation、Nazi ch07、Stalinism 四处行宽硬缺陷已按源
  修复并重建，直接语义审计均为 `ok=true`。
- **派生 PDF**：10/10 已从当前 EPUB 严格重生成并逐件 `pdf-verify` 通过；清单的 schema、
  PDF/EPUB SHA、字节与页数全部匹配。Tamozhennaya 的 80 个源目录独有 `§` 行保留原版页码，
  在成品中显式标注 `[原版页码]` 并记 `W_PDF_TOC_ORIGINAL_ONLY`，不猜章首页。
- **注候选**：58 个缺件/过期工作区已重生成。保留 2,363 条有单元类型或 raw 页号证据的
  非注处置；撤回 393 条仅有同单元同注号、缺上下文绑定的候选，以及 4,410 条仅凭章节、
  附录或前言类型作出的非注处置。当前仍有 24,223 条未决候选，逐条证据台账已生成，其中
  14,376 条可定位到 raw 行；17 个工作区仍缺 `structured/notes.json`，注图不一致为 0。
- **源覆盖**：新增块内拆/合、Unicode 兼容形式、软连字符与行末断词连字符的精确对位，
  并保留单源行到多目标行的完整区间。剩余项仍按源行输出页/块/span，须回源裁决；
  Parliamentary Socialism 缺 raw 页证据，Slave Labor 缺 raw 第 99–347 页，均保持显式失败。

## 6. 边界

本层把“ agent 记得做”升级为“可复算、可定位、可阻断”。它不证明底本选对、OCR 每个字正确、
译文语义忠实、索引双栏恢复正确或封面美观；这些仍由实际阅读、源页核证和独立审校负责。
候选/告警必须逐条处置，不能以清零告警代替内容验收。
