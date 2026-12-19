> **中文** | [English](invariants.md)

# 不变量速查卡（invariants）

> **定位**：全部机器可验证契约的单一参考——排障、判读 qa 报告、放行决策前读这一份。
> 详细判读与修法在各阶段文档（review/qa/build）；本篇只做全集速查，两者冲突时以
> 代码与 docs/quality-control.md 为准。

## 1. 六道关一览

| 关 | 做什么 | 谁做 | 硬门 | advisory |
|---|---|---|---|---|
| G0 | 静态校验（align/长度/术语/标记守恒/脚注守恒） | CLI（`g0`/`import`） | terminology/marker/footnote | length |
| G1 | 逐段双语审校 | agent | — | — |
| G2 | 证据取证复核 | agent | — | — |
| G3 | 仲裁+修订+收敛 | agent | — | — |
| G4 | epubcheck + 解包审计 | CLI（`qa`） | 全部 E_* | W_* |
| G5 | 放行汇总（report.json） | CLI（`qa`） | 见 §2 | — |

## 2. G5 放行条件全集（`qa/report.py::generate_report`）

`released=true` 当且仅当全部满足：

| 条件 | 不过时的 `released_reason` |
|---|---|
| `g2_confirmed == 0` 或全部已修订（`g2_confirmed <= g3_patched`） | `unresolved_confirmed` |
| `g0_terminology_open == 0`（术语命中=真实缺陷） | `terminology_open` |
| `glossary_conflicts_open == 0`（术语冲突未裁决；裁决写回 glossary.csv 前不放行） | `glossary_conflict_open` |
| `g0_structure_open == 0`（**blocking** 的 align/marker/footnote/heading/table/fidelity 违例） | `structure_open` |
| `notes_ok`（有注书：成品注释门 findings 为空；无注书零对零） | `notes_open` |
| `catalog_unresolved_open == 0`（源盘点未决项；catalog.csv 存在时才检查） | `catalog_open` |
| `completeness.ok == true` 且 `completeness.counts.open == 0`（源表/图片占位/纯图片页/空单元格候选全部处置） | `completeness_open` |
| `audit.ok`（G4 解包审计零 error） | `audit_failed` |
| `prov_ok`（coverage≈1.0 或 null、units_missing/media_lost/inserts_missing_files/toc_flat、findings 无 error 级） | `provenance_incomplete` |
| `epubcheck.ran == true`（jar 缺失或未执行=未验证不放行） | `epubcheck_not_run` |
| `epubcheck.returncode == 0` 且 `epubcheck.errors == 0`（真实进程成功，无错误） | `epubcheck_errors` |

reason 判定优先级 = 上表自上而下（先 g0 硬缺陷 → 冲突 → 结构 → 注释 → 审校 → 源盘点 → 完整性 → 审计 → 溯源 → epubcheck）。

**报告时效（B2）**：`report.json` 记录生成时刻的 `artifacts_digest`（源哈希 + 各单元
structured/translation/align + 注释文件 + 最新审校 result.json + 成品字节）与被审计的
`artifacts_epub`。任何产物变化后：`status`/`status_all`/`ledger` 把该报告视为过期
（`report_stale`，进度降为 `built_not_released`）；重跑 `qa` 时旧成品与新译文不一致
（coverage/drift/注释内容核对）也会被拒绝，不得把旧报告当新证据。旧的「审查后不再改
文件」口头约定不再是唯一保障。

**EPUBCheck 进程证据**：`report.epubcheck.returncode` 是实际进程退出值；未执行为 `null`，未知不能猜 0。jar 存在、Java 启动和旧 `ran` 字段均不足以证明通过；进程失败/FATAL 不得当作零错误。完整发行包须保留 jar 相邻的 `lib`，headless Java 足够。旧 released 报告缺字段或没有可靠 `returncode == 0` 证据时，`status`/`status_all`/`ledger` 将其视为 stale，原因 `epubcheck_unverified`（已有 `digest_missing` 优先）；必须重新 `qa`，不得手改旧 `released`，也不能由缺证据推断历史成品必然通过或失败。

## 3. G0 检查项（`auto_translator/review/g0.py::g0_unit_flags`）

告警自带 `blocking` 字段（默认 True）：import 阻断、G5 放行计数与 CLI 红/黄渲染
**统一读该字段**，不再靠 check 名或消息文本猜级别（B2 真值表修正）。

| check | 语义 | 级别（`blocking`） |
|---|---|---|
| `align` | seq 连续 1..N、无空 src/tgt；**已登记译文的单元对照表为空/缺失**也在 qa 计为硬门 | 硬 |
| `terminology` | glossary source 出现而译文缺 target | 硬 |
| `marker` | `{fig:NNN}` 等标记 **单元级总量** src/tgt 一致 | 硬 |
| `footnote` | pandoc `[^label]` + 句末数字注码总量一致 | 硬 |
| `heading` | structured↔translation h1–h6 逐层计数（issue #12） | 硬 |
| `table` | 表格形状守恒（表数/逐表行列数） | 硬 |
| `fidelity` | 前向缺块（合法剔除可能）**advisory**；反向 src 不在源文（改写/杜撰）硬 | 前向 `False` / 反向 `True` |
| `length` | 长度比（含短源保护 `qc.length_ratio.min_src_chars`） | advisory（`False`） |
| `footnote_suspect` | 源侧有而译文侧没有的注号集合差集 | advisory（`False`） |
| `footnote_range` | 已登记上标注码在译文不可见，或 back-notes 登记注号全集在译注中缺失 | 硬（toc/index advisory） |

守恒类是**单元级总量**比对：拆句/并句把标记挪到相邻行不误报，丢失必报。

## 4. G4 错误码速查（`qa/audit.py` + `qa/provenance.py`）

### 结构与打包（audit）

| 码 | 级 | 一句话处置 |
|---|---|---|
| E_NOT_EPUB | E | 非法 zip / 溯源读包失败 |
| E_ZIP_DUPLICATE | E | zip 条目重名（手改包损坏）→ 从译文重 build |
| E_MIMETYPE_FIRST/STORED/CONTENT | E | mimetype 首位未压缩/内容错 → 重 build |
| E_NO_CONTAINER / E_CONTAINER_OPF / E_OPF_MISSING | E | 容器或 OPF 缺失 → 重 build |
| E_SPINE_REF / E_MANIFEST_HREF | E | manifest↔spine 不一致 → 重 build |
| E_NAV_HREF / E_NCX_HREF / E_LANDMARKS_HREF | E | 导航链接悬空 → 查对应文档是否存在 |
| E_TOC_COVERAGE | E | spine↔nav 双向覆盖缺口 → 查章节标题层级（`output.nav_depth` 投影剔除的超深单元为预期豁免） |
| E_IMG_SRC | E | 本地图悬空 → 补 raw/media/ 后重 build |
| E_IMG_REMOTE | E | 图片外链 → 下载进包改本地引用 |
| E_UNSAFE_URL | E | javascript:/data: 注入 → 排查译文 HTML |
| E_THEME_FONT / E_THEME_COLOR | E | 具体字体名/字号/颜色 → 换主题，勿改 style |
| E_RESIDUE | E | HTML 注释残留 → 清理译文 |
| E_HEADING_SKIP | E | 标题跳级（h1→h3）→ 补中间层级 |
| E_COVER_META | E | 封面 properties 与 meta 互证失败 → 重 build |
| E_ANCHOR / E_FN_BACKLINK | E | 内部锚点/脚注回链悬空 → 查 noteref/footnote |
| W_META_INCOMPLETE | W | DC 项缺失**或空白** → 预处理期应已用 `meta` 补 |
| W_NO_LANG / W_H1_COUNT | W | 缺 lang / h1 数≠1 |
| W_RESIDUE | W | markdown/pandoc 标记残留（`![` `**` `[^` 等） |
| W_IMG_NO_ALT / W_IMG_FORMAT / W_IMG_LARGE / W_IMG_RATIO / W_IMG_UNCOMPRESSED | W | 可访问性/兼容性/尺寸 |
| W_EPUB_SIZE | W | 总体积 >50MB |
| E_MEDIA_COLORSPACE / E_MEDIA_ICC / E_MEDIA_BIT_DEPTH / E_MEDIA_DECODE | E | 成品图 CMYK/异常 ICC/位深过深/PNG JPEG 解码失败 → 回源转 sRGB 8-bit 后重 build |
| E_COVER_RECORD_STALE / E_COVER_DESIGN_STALE / E_COVER_EPUB_MISMATCH | E | 生成封面登记/设计/包内字节不一致 → 重生成并 build |
| E_PDF_STALE | E | 派生 PDF 与当前 EPUB/清单不一致 → 从当前 EPUB 重跑 pdf |
| E_VIEWPORT_OVERFLOW / E_VIEWPORT_TABLE / E_VIEWPORT_CJK_EM / E_VIEWPORT_LOAD | E | 显式视口门发现溢出/表格越界/CJK 斜体/加载失败 → 修内容或 CSS |
| W_CJK_EMPHASIS | W | 静态发现 CJK `<em>/<i>` 候选；显式视口门升级为硬错误 |

### 溯源（provenance）

| 码 | 级 | 一句话处置 |
|---|---|---|
| E_UNIT_MISSING / E_UNIT_ORDER | E | structured↔translation↔spine 三边缺口/乱序 → 补译或重 build |
| E_MEDIA_LOST / E_MEDIA_ORDER | E | 译文丢图/图序乱 → 对齐源文图片引用 |
| E_MEDIA_EPUB_LOST | E | 译文引用的图未进成品（构建静默丢弃）→ 查 raw/media 与 `media_dropped` 事件 |
| E_FN_EPUB_LOST | E | 成品脚注数与译文不一致 → 查 `[^label]:` 定义后重 build |
| E_EPUB_PARA_LOST | E | 成品缺译文段落（`epub_coverage` < 1.0）→ 按 `unit:段` 定位重 build |
| E_ALIGN_MD_DRIFT | E | 译文正文与对照表不一致（一侧缺内容）→ 以 align 为准修 md 后重 import |
| E_TOC_FLAT | E | 有层级源的 nav 扁平 → 查单元 level 与标题 |
| E_INSERT_MISSING_FILE | E | inserts 指向的媒体缺失 → 重跑该单元 ingest |
| E_INSERT_BAD_SOURCE | E | inserts source 非法 → 修该 `<id>.json` |
| W_INSERT_NO_DESC / W_INSERT_NO_LATEX | W | 图注描述/公式 LaTeX 未补 → agent 补全后复跑 |
| W_NO_COVER | W | 无封面（权属不明可接受，见 publishing.md §2） |
| W_STRUCT_MISSING | W | structured 源文文件缺失 → 重 ingest |
| W_TOC_DEPTH | W | nav 深度序列与源不一致（按 `output.nav_depth` 投影后对账） |
| W_TOC_MISSING / W_NAMING | W | facts 源书签按 structured/align src 源标题匹配后仍无映射；仅旧工作区标题丢失且顶层书签/单元按序等量时允许顺序兜底 / 成品命名与 slug 不符 |
| W_DELIVERY_AUDIT_MISSING | W | 全单元 built 但无交付记录 → 按 references/delivery.md 执行交付审计 |
| W_REPAIR_UNRESOLVED | W | 语义整备有未决修复（repairs.jsonl unresolved）→ 能修则修，存疑的记录在交付记录 |
| W_REPAIR_STALE_UNIT | W | repairs.jsonl 有行引用的单元已被结构重建删除 → 历史行可忽略；`unresolved` 行请重挂现存单元（issue #23） |
| E_SOURCE_MISSING / E_SOURCE_PATH / E_SOURCE_IDENTITY_MISSING / E_SOURCE_UNREADABLE / E_SOURCE_SHA_MISMATCH | E | 源件缺失/越界/身份缺失/不可读/哈希不符 → 恢复登记字节或重新预处理 |
| E_SOURCE_PAGE_EVIDENCE_MISSING / E_SOURCE_PAGE_GAP / E_SOURCE_PAGE_DUPLICATE | E | PDF raw 页缺失/缺页/越界/重复 → 重 ingest 或补源页证据 |
| E_SOURCE_PARTITION_UNRESOLVED / E_SOURCE_PARTITION_UNKNOWN | E | 源行无去向或分区证据未知 → 补 structured 或写有理由的 catalog |
| W_SOURCE_BLOCK_UNMATCHED / W_SOURCE_DUPLICATE_PAGE / W_OCR_SUSPECT | W | 源块/重页/OCR 字符候选 → 回原页核证 |
| E_SOURCE_NOTES_UNREGISTERED / E_NOTE_CANDIDATES_MISSING / E_NOTE_CANDIDATES_INCOMPLETE / E_NOTE_CANDIDATES_UNDISPOSED | E | 源注未登记或候选清点缺件/漏项/未处置 → 重跑 notes candidates 并绑定 |
| E_COMPLETENESS_MANIFEST_MISSING / E_COMPLETENESS_MANIFEST_INVALID / E_COMPLETENESS_OPEN | E | 源书完整性候选缺清单/清单非法/未闭合 → 运行 completeness，修复候选或补处置与证据 |
| E_COMPLETENESS_SOURCE_STALE / E_COMPLETENESS_ITEM_INVALID / E_COMPLETENESS_ITEM_UNKNOWN / E_COMPLETENESS_EVIDENCE | E | 清单源哈希失效/条目非法或未知/证据缺失越界 → 修正 completeness.json 后重跑 |
| W_COMPLETENESS_RETAINED | W | 已登记理由与证据的保留源图/合法空格/误报 → 交付审计逐项过目 |
| E_INDEX_PAGE_RANGE / E_INDEX_PAGE_POLICY / E_INDEX_PAGE_POLICY_MISSING | E | 索引页码越界/政策冲突/未声明 → 修索引或 page_numbers.csv |
| W_INDEX_LABEL_UNMATCHED / W_INDEX_UNRESOLVED / W_INDEX_DUPLICATE_LABEL | W | 索引标签/行/重复候选 → 回源核证 |
| W_INDEX_PAGE_ORIGINAL_UNMAPPED | W | 原书印刷页码超出源 PDF 页数；不得按固定偏移换算，回版权页/版次核证 |
| note_marker_digit / bare_note_number | W（hygiene） | 注标吞页码末位/句末裸注号候选 → 回源页核证，不自动改写 |
| E_TABLE_RAGGED | E | 管道表格行宽与表头不一致 → 修 structured/translation 表格 |
| W_ALIGN_IDENTICAL / W_ALIGN_NUMBER_MISMATCH / W_ALIGN_DUPLICATE_TARGET / W_ALIGN_DUPLICATE_SOURCE | W | 源译照抄/数字/重复错配候选（按单元聚合） → 回 align 与源文裁决 |
| E_ALIGN_INVALID | E | align JSONL 不可读 → 修复对照表后重跑 |
| W_MEDIA_DECODE_UNSUPPORTED | W | WebP/AVIF/GIF/BMP 当前解码器不支持 → 转 PNG/JPEG 或升级解码器 |

## 5. 工作区契约压缩版

- 状态机：`pending → split → analyzed → translated → aligned → reviewed → built`
  （`import` 推 translated→aligned；`import --reviewed` 推 aligned→reviewed；
  `build` 推 built；reviewed/built 跳过重导）。
- 权威真相：`publication.json`（不手编；元数据经 `meta` 命令写）、glossary.csv。
- 源书完整性处置清单：`preprocessing/completeness.json`（agent 撰写，`completeness` 校验，QA 硬门；字节进入报告摘要）。
- import 阻断（errors）：缺文件、align 断号/空译文、**对照表 src 不在源文中**、
  **表格形状不守恒**。import 告警（warnings）：terminology/marker/footnote/fidelity
  前向缺块/length（硬缺陷类红色显示，漏修被 G5 兜底）。
- 术语三态：seed→candidate→conflict→confirmed；冲突外置
  `analysis/glossary_conflicts.jsonl`，**裁决写回前 qa 不放行**。
- 术语裁决写回后：对**全部已译单元**重跑 `g0`（旧译法违例当场清零）。

## 6. 构建约束

- 三主题：`standard`（默认）/`compact`/`spacious`；只排版微调，禁具体字体名/字号/颜色。
- 确定性构建：`dcterms:modified` 冻结为常量，同一输入必得同一 EPUB。
- EPUB 3：nav+NCX、每章恰一个 h1、标准注释语义与双向跳转、封面 cover-image+`linear="no"`。注文内容/资源/有效登记绑定必须通过独立离线验收；阅读器 GUI 兼容抽查有条件，不保证普遍弹窗（见 `references/delivery.md`）。
- 译者署名：`dc:creator(creator-trl)` + `role=trl`（`meta --translator` 写入）。
