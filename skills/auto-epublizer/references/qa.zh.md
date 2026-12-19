> **中文** | [English](qa.md)

# QA（epubcheck + 解包审计）

> 排障与放行判读速查（错误码全集/条件全集）见 `references/invariants.md`。

`qa` 命令对成品 EPUB 做结构 QA（G4），写 `report.json`。

## 命令

```bash
auto-epublizer completeness [--workspace <dir>] [--json]
auto-epublizer qa [--epub <path>] [--workspace <dir>] [--viewport] [--viewport-widths 320,360,390]
# completeness：源书完整性候选 + agent 处置清单；未闭合时退出 1
# qa 输出：G4 审计：pass/fail；epubcheck errors：N；passed：true/false
# --viewport 显式启用 Chromium 窄屏渲染门；缺浏览器/进程失败会显式报错，不写成通过。
```

## epubcheck

- 用配置中的完整发行包 JAR（默认 `~/.cache/epubcheck.jar`）校验；必须保留相邻 `lib/` 依赖目录，不能只复制 JAR。Java headless 运行时足够，无需桌面。
  实际命令是 `java -jar <jar> <epub> --locale en --quiet --json -`（`--quiet` 防止进度信息
  混进 JSON）；读取结构化报告，`checker.nFatal/nError/nWarning` 与逐条 `messages`
  （ID/severity/location）写入 `report.json` 的 `epubcheck.diagnostics`。
  报告缺失、JSON 损坏、字段非法或非零退出都 fail closed（记为 error）。
- jar 缺失时 `available=False`、`ran=False`、`errors=-1`，`passed=False`（未验证 ≠ 合格）。
- 报告 `epubcheck.returncode` 保存实际退出值，未执行为 null，未知不得补成 0。缺此证据的旧 released 报告会标记 stale、进度降为未放行，须重新 QA，不手改历史 released。

## 解包逐项审计（离线，零 token）

标准 EPUB 注释必须离线独立验收：核证有效登记绑定、完整内容、注释/引用语义、目标、回链及资源身份，`inventory=none` 也须零对零。仅有效、未过期的登记图且本次已执行独立成品注释门时，才移交旧计数/必须有回链判据；新门任一缺陷仍阻断。登记字段非空或出现 `[^ref]` 文本本身不构成证据，未登记/过期仍保留旧门。无需桌面；阅读器 GUI 只作有条件兼容抽查，不可用时记「阅读器未实测」，不推断所有阅读器均弹窗（见 `references/delivery.md`）。

| 检查 | 失败码 |
|---|---|
| 非 zip | `E_NOT_EPUB` |
| mimetype 非首位 / 被压缩 / 内容错 | `E_MIMETYPE_FIRST` / `E_MIMETYPE_STORED` / `E_MIMETYPE_CONTENT` |
| 缺 container.xml / 未声明 OPF | `E_NO_CONTAINER` / `E_CONTAINER_OPF` |
| OPF 缺失 | `E_OPF_MISSING` |
| spine idref 未在 manifest | `E_SPINE_REF` |
| manifest href 无法解析 | `E_MANIFEST_HREF` |
| nav 链接无法解析 | `E_NAV_HREF` |
| NCX content src 无法解析（悬空引用） | `E_NCX_HREF` |
| landmarks 链接无法解析（悬空引用） | `E_LANDMARKS_HREF` |
| 内容文档 img src 无法解析（媒体悬空） | `E_IMG_SRC` |
| javascript:/data: URL 注入 | `E_UNSAFE_URL` |
| 内容文档缺 lang / h1 数量不为 1 | `W_NO_LANG` / `W_H1_COUNT`（告警） |
| 标题跳级（h1→h3 等） | `E_HEADING_SKIP`（`data` 带 XHTML 文件、标题、`id` 锚点、XHTML 行号与建议；无映射时不写源行号） |
| 中英文句号混用 `。.`/`.。`（正文、注文、书目、索引） | `W_PUNCT_MIXED`（候选；`data` 带 unit/seq/note_id/块号/上下文；代码与 `blockquote` 不作正文证据，不自动替换） |
| HTML 注释残留 / markdown 标记残留（`![` `**` `:::` `{.` `[^`） | `E_RESIDUE` / `W_RESIDUE`（error/告警） |
| 未转换的数学定界符 `$$…$$` 或成行裸 `$`（OCR 行间公式，issue #65） | `W_RESIDUE`（候选；代码/`pre`/MathML 不算，agent 核证后删包裹） |
| DC 元数据缺失（creator/date/publisher/rights） | `W_META_INCOMPLETE`（告警） |
| 内部锚点无法解析（含脚注 noteref→footnote） | `E_ANCHOR` |
| 脚注 aside 缺回链或回链不可解析 | `E_FN_BACKLINK` |
| 未登记 notes.json 且注文写成普通段落（`注 1.` / `[1]` / 连续编号段） | `E_FOOTNOTES_NOT_SEMANTIC`（error，阻断放行） |
| 连续编号段可能是有序列表而非注文 | `W_FOOTNOTES_AMBIGUOUS`（warning，不阻断） |
| 已登记生成封面但成品无 cover-image | `E_COVER_RECORDED_MISSING`（error） |
| 已登记注文的上标记号在译文中不可见，或 back-notes 登记注号全集在译注中缺失 | `footnote_range`（G0 硬门；toc/index 降 advisory） |
| 印刷目录文字与回填页码不一致 | `E_PDF_TOC_MISMATCH`（PDF strict 失败） |
| 前置目录与书末目录同时进 spine | `W_TOC_DUPLICATE`（warning） |
| 主题含具体字体名/字号 / 颜色 | `E_THEME_FONT` / `E_THEME_COLOR` |
| 封面 properties 与 meta 互证失败 | `E_COVER_META` |
| img alt 空值或缺失 / 格式兼容性差（.webp/.avif） | `W_IMG_NO_ALT` / `W_IMG_FORMAT`（告警） |
| 图片超大（>4000px）/ 超宽超高（>5:1）/ 未压缩（>2MB） | `W_IMG_LARGE` / `W_IMG_RATIO` / `W_IMG_UNCOMPRESSED`（告警） |
| EPUB 总体积超阈值（50MB） | `W_EPUB_SIZE`（告警） |
| 已确认注释区疑似未分段 | `W_COLLECTED_NOTES_UNSEGMENTED`（warning 候选，不阻断） |

### Collected-notes 未分段候选（#46）

生产 `qa` 向 `audit_epub(notes_context=...)` 传精确 EPUB 成员路径对应的实际构建输入：
权威 `kind=notes`、unit、Markdown 与 `input_path`。source convert 只看源文；translation build
按每单元实际译文/源文 fallback 选择，不统计尚未渲染的译文。默认 API 调用仍兼容；
没有 context 时只扫描显式 `epub:type=endnotes|footnotes|rearnotes` 或
`role=doc-endnotes|doc-footnotes` 集合区，不凭文件名、全书数字或标题猜身份。

固定保守判据（无新开关）：注号形态是非单词/点字符之后的 1–3 位 ASCII 数字加 `. `，
MD 中 `\.` 同样计数。整单元 MD 候选 ≥8，且 ≥4×（非空 p + 独立 li 数），并有文本块
含 ≥2 个候选时提示失衡；或已确认区单文本块 ≥1000 字符且 ≥2 个候选时提示长块。
含 p 或嵌套 li 的 li 只作容器，不重复计数；独立 li 本身也检查，避免单项 ol 藏住摊平注释。
从不要求一注一个 p。
围栏/行内代码和真实 code/pre 字面量不计；显式单注 footnote/endnote/rearnote
（及 doc-footnote/doc-endnote）的合法内部多段/列表交给独立 N 门，不作 legacy 分段猜测。

发现进入原有 `report.json.audit.findings`，非空 `data` 提供 `file`、`unit`、`input_path`、
`scope`、`region_id`、`paragraph_count`、`list_item_count`、`input_candidate_count`、
`rendered_candidate_count`、`longest_paragraph_chars`、`longest_list_item_chars`、
`longest_block_chars`、`paragraph_indices`、`list_item_indices`、逐段 `paragraphs` 与逐列表项
`list_items`（均为 `{index,chars,candidate_count}`）、`reasons` 与 `raw_evidence=structured/raw/`。
两类索引分别是文件内全部 p / li 的 1-based 序号；集合区无整单元 MD 可比口径时 input 数为 null。
计数均排除代码及上述单注节点，不是已核证注条数。

长书目/引文可能假阳性；短摊平段、非数字/四位数字标号、无权威区语义的旧书可能漏报。
agent 按文件/段索引回 `structured/raw/` 与原页逐注核证边界、续页、内容和引用位置，
再按 `notes.zh.md` 完成规范 N 阶段；不得自动切注、以字号/大小写/引号或 DP 代替语义判断。
此 warning 不直接影响 released；独立 N 身份、内容、媒体、href/backlinks hard gate 不变。

## 源完整性、语义与真实渲染门（2026-12-12）

这些门只读当前工作区与成品字节，不调用 LLM，也不自动改写内容。

| 门 | 硬阻断 | 仅候选 / 边界 |
|---|---|---|
| 源件→structured | 源件缺失/越界/不可读/SHA 不符；PDF 缺 raw 页、页号重复/缺页/越界；逐行分区有未解释 `unresolved` | `E_SOURCE_*`；`W_SOURCE_BLOCK_UNMATCHED`、`W_SOURCE_DUPLICATE_PAGE`、`W_OCR_SUSPECT`；页眉/页码等只有在 `catalog.csv` 明确 `excluded`/`absent` 且写理由时才不算丢失 |
| 源注清点 | 有注文证据却缺 `notes.json`；缺 `note_candidates.jsonl`；当前候选被漏列；候选未处置/绑定错误；`inventory=unverified` | 无正证据时保持 unknown，不冒充“已核证无注” |
| 源书完整性 | 表格空/破折号占位格、占位式图注、纯图片 raw 页、无对应表格的编号表题；有候选但缺清单、候选未闭合、源哈希失效、证据越界/缺失 | `completeness` 候选由 agent 回源处置；合法保留须写理由与证据 |
| 索引↔正文/页码 | 含页码引用的索引未声明 `page_numbers.csv`；`policy=none` 却有页码；product 口径越界页码 | `W_INDEX_LABEL_UNMATCHED`、重复标签、无法解析行只作候选；original 印刷页码超出 PDF 页数只报 `W_INDEX_PAGE_ORIGINAL_UNMAPPED`，不按固定偏移换算 |
| 语义对齐 | 管道表格行宽与表头不一致 `E_TABLE_RAGGED` | 重复目标/源、源译长段逐字相同、源数字消失只报可定位候选，不替代审校 |
| 成品媒体 | CMYK/无 alpha 四分量、畸形或非 sRGB ICC、ICC 分量不符、PNG/JPEG >8 bit 或解码失败 | WebP/AVIF/GIF/BMP 解码失败保留 warning；像素语义仍须读图 |
| 窄屏渲染 | 显式 `--viewport` 后，320/360/390px 页面溢出、元素出框、表格越界、CJK `<em>/<i>` | 未启用时 `viewport_checked=false`，不声称已做真实渲染验收 |
| 派生 PDF | `output/<slug>.pdf` 缺旁路清单或与当前 EPUB/清单不一致 `E_PDF_STALE` | PDF 目录页码由 `pdf-verify` 的 strict 检查负责 |
| 生成封面 | 登记文件 SHA、当前设计摘要、EPUB 包内封面字节不一致 | 源封面/cover 单元优先时不拿生成封面误判源封面 |

`report.json` 对应字段为 `source_coverage`、`note_inventory`、`completeness`、`index_audit`、
`semantic_audit`、`viewport_*`；具体错误同时进入 `audit.findings`。源行分区可用
`auto-epublizer evidence partition --workspace <dir> --json` 逐行定位。

### 源书完整性清单

`auto-epublizer completeness --workspace <dir> --json` 每次重新扫描当前 structured/translation/raw，
不信任旧清单。候选只表示“必须回源核证”，不自动判定漏译。agent 在
`preprocessing/completeness.json` 中逐项登记：

```json
{
  "schema_version": 1,
  "source_sha256": "<publication.json.meta.source_sha256>",
  "items": [
    {
      "id": "<completeness 输出中的候选 id>",
      "disposition": "fixed",
      "evidence": ["structured/body/ch01.md:12"]
    }
  ]
}
```

处置方式：`fixed`（候选已消失）、`retained_source_image`（源书原图保留，须写 `description`）、
`legitimate`（源书原有空格/破折号，须写 `reason`）、`false_positive`（编号命中不是实际表格，
须写 `reason`）。所有处置都要给工作区内现存文件作为 `evidence`；路径可带 `:行号`。
当前候选仍存在时不能写 `fixed`。无候选的干净工作区不需要清单。

## 质量报告 `report.json`

```json
{"slug":"...","g4_audit":"pass","g4_epubcheck_errors":0,"passed":true,
 "audit":{"ok":true,"errors":0,"findings":[]},
 "epubcheck":{"available":true,"ran":true,"errors":0,"warnings":0}}
```

## 放行条件（G5）

- `g4_epubcheck_errors == 0`（epubcheck 已实际运行）
- `g4_audit == "pass"`（解包审计零 error）
- G0 blocking 术语命中清零（`g0_terminology_open == 0`；经取证登记的 `terminology_exempt` 不计入，见 `translation.md`）
- G0 结构违例清零（`g0_structure_open == 0`：**blocking** 的 align/marker/footnote/
  heading/table/fidelity/language/length_review 及显式 blocking 的空译文 length；
  fidelity 前向缺块与普通长度比是 advisory，不计入）
- 成品注释门清零（有注书：`notes_findings == 0`；`inventory=none` 时零对零）
  ——源件有注文（`structured/notes.json` 已核证，或正文有 `[^ref-…]` 标记）却没
  `notes register` 时**硬失败**（注文门不得静默跳过）；源注候选清点缺件/漏项/未处置同样阻断
- 源页/逐行覆盖、索引页码政策、表格行宽、派生 PDF 与生成封面一致性无 error；
  显式启用视口门时 `viewport_ok=true`，未启用不冒充已渲染验收
- 源书完整性 `completeness.ok=true`、`completeness.counts.open=0`；未闭合 → `completeness_open`
- 未决术语冲突清零（`glossary_conflicts_open == 0`；未清零 → `glossary_conflict_open`——
  回 analysis/glossary_conflicts.jsonl 裁决写回 glossary.csv 后重跑 qa）
- 审校有效问题集合清零：`reviews/` 账本（`review/ledger.py`）的
  `review_effective_open == 0`、`review_unknown == 0`、`review_inconsistent` 为空。
  v2 `result.json` 按 scope/血缘/逐项 `closed_by`+`evidence` 结案——**局部 clean 不关闭
  其他范围**；旧格式只写计数时记为 `opaque:<review_id>:<n>` 未结项，多份旧格式既不
  相加也不只取最新（记 `review_unknown`）。无任何审校记录时按旧计数
  `g2_confirmed == 0` 或全部已修订兼容
- 溯源完整（postprocessing-spec §5）：`provenance_coverage ≈ 1.0`（无翻译产物时为
  null，不适用）、`units_missing == 0`、`units_order_ok`、`media_lost == 0`、
  `toc_flat == false`、`inserts_missing_files == 0`（插图/表格/公式可回溯原始地址且文件在，
  pdf-content-spec §9）
- 成品呈现对账清零（交付审计 S1）：`epub_media_missing == 0`、
  `epub_footnotes_missing == 0`、`align_md_drift == 0`、`epub_coverage ≈ 1.0`
  （成品实际包含 ↔ 译文正文/对照表）

> **报告时效**：`report.json` 记录生成时的 `artifacts_digest`（源哈希 + 各单元
> structured/translation/align + 注释文件 + **全部**审校 result + 成品字节）。之后改过
> 译文/对照表/审校（含更早的未结项）/注释或成品，`status`/`status_all`/`ledger` 即把报告标为过期
> （`report_stale`，进度降为 `built_not_released`）；须重跑 `build`/`qa` 才恢复。
> 重跑 qa 时旧成品与当前产物不一致也会被 coverage/drift/注释内容核对拒绝。
>
> `preprocessing/completeness.json` 与 `preprocessing/terminology_exemptions.csv` 的创建、修改、删除同样使摘要失效；
> 历史 released 不重写，但 status 标为 stale / `built_not_released`，须重新 QA。

正文与注文独立核对：源 `label`/`ref_id` 不等于显示注号；语义 noteref 与完整脚注/尾注内容
不计入正文覆盖率，由独立注释门核对引用、内容、href 和回链。注文不能补偿邻接正文丢失。
字面代码、普通数学上标仍属正文；标题后紧接的正文不能随标题块一起跳过。
合法字面代码和表格中的 `# 1`、行内代码 `# comment` 必须保留，不能当残留剥掉。

> `qa released=True` 只代表已知契约全绿；**交付前还须执行 `references/delivery.md`
> 的交付审计清单**（独立对账 + 人工抽查 + 写交付记录），两者都完成才算交付。

`released` 为 False 时看 `released_reason` 判定原因：
`review_inconsistent`（缺父/成环/父记录不在更早目录/输入摘要不符/结案缺证据/虚增 patched）/
`review_unknown`（范围内未处置继承问题、或多份旧格式待重登）/
`unresolved_confirmed`（G2 确认未修订）/ `structure_open`（含 align 缺失/空对照表）/
`notes_open`（有注书成品注释门未清零）/ `completeness_open`（源书完整性候选未闭合）/
`audit_failed` / `provenance_incomplete`
（溯源不完整：看 `provenance_findings` 里的 E_UNIT_MISSING/E_UNIT_ORDER/E_MEDIA_LOST/
E_MEDIA_ORDER/E_MEDIA_EPUB_LOST/E_FN_EPUB_LOST/E_EPUB_PARA_LOST/E_ALIGN_MD_DRIFT/
E_TOC_FLAT/E_TOC_MISMATCH/E_TOC_SOURCE_LOST/E_TOC_BROKEN_LINK/E_INSERT_MISSING_FILE/
E_INSERT_BAD_SOURCE 定位；目录条目顺序、层级、数量、目标身份不一致记 E_TOC_MISMATCH，
源目录独有条目丢失记 E_TOC_SOURCE_LOST，链接目标/锚点不存在记 E_TOC_BROKEN_LINK）/

`epubcheck_not_run`（jar 缺失，装 jar 重跑）/ `epubcheck_errors`。
G0 **长度比**类告警是 advisory 线索，不阻断放行；**术语命中**（`g0_terminology_open`）
是放行硬门，未清零 → `released_reason=terminology_open`。
**译文为空**与**语言一致性**（`language`：源译文逐字相同）同为 blocking 硬门；
经 `preprocessing/style_exemptions.csv` 登记体例豁免的命中输出 `language_exempt`
（advisory），未豁免的仍阻断。
严重短译另报 `length_review`（阻断）或核证后的 `length_review_exempt`（advisory），
不粗暴升格原 0.30 长度比告警。修改体例 CSV、analysis/style.md 或单元 nav 开关
都会使旧报告过期；仅看历史 released 字段不足以交付。
`toc_missing`（facts 源 TOC 对账）与 `W_TOC_DEPTH` 是 warning 线索，不阻断。TOC 对账使用
`structured/` 源标题与 align `src` 标题；publication 已译标题只作回退。旧工作区若结构标题
也已本地化，仅未匹配顶层书签与单元按序等量、且结构标题等于 publication 标题时按顺序
认定覆盖；源标题仍在但匹配不上时不兜底。

## 图注与重复图（成品呈现）

- 空 `<img alt>` 只报 `W_IMG_NO_ALT`（warning）；构建器不把空 alt 填成文件名，因此不会
  再制造 `E_CAPTION_FILENAME`。
- `E_CAPTION_FILENAME` / `E_CAPTION_PLACEHOLDER`（**error**）：成品的 `<img alt>`
  或 `<figcaption>` 是**文件名**（`p001-img01`、`image_1.png`）或**占位词**
  （`image`、`插图`、`TODO`）→ 不是说明文字，须改写。
- `W_IMAGE_DUPLICATE`（**warning**）：按文档相对路径解析资源，按包内字节摘要归组；
  空 alt、不同文件名也计数。各 figure 只检查自身 figcaption，支持两种属性引号。
  同字节图片被引用多次 → 交流程裁决
  （流程门禁可对已解释的条目放行，CLI 只报事实）。
- 纯数字图号（如 `1`、`1955`、`1.2`）不是文件名证据，不按机器文件名阻断。
- 源/目标语言及出版元数据同样参与报告摘要；改变语言门依据或成品元数据后须重建/重验。

## 插入内容（inserts）审计判读

`raw/inserts/<id>.json`（插图/表格/公式描述文件，pdf-content-spec §2）存在时，
provenance 追加四码检查（E 级进放行门；W 级不阻断，但按 translation.md「inserts 补全」补齐后再复跑）：

| 码 | 级别 | 含义与处置 |
|---|---|---|
| `E_INSERT_MISSING_FILE` | error | `source.file` 指向的媒体文件不在盘——重跑该单元 ingest（`preprocess`/`init`）或从源 PDF 重新提取；确认不是被误删 |
| `E_INSERT_BAD_SOURCE` | error | `source.page` 非正整数或 `bbox` 非法——描述文件损坏，手工修正该 `<id>.json` 的 source 字段（回源 PDF 核对页号/坐标） |
| `W_INSERT_NO_DESC` | warning | `content_desc` 为空——agent 按 translation.md「inserts 补全」回源页写内容描述 |
| `W_INSERT_NO_LATEX` | warning | formula 记录 `latex` 为空——agent 手写 LaTeX 填入（依据 bbox 定位公式，图为准） |

report.json 落盘的计数字段只有 `inserts_missing_files`（进放行门）；
`inserts_total` / `inserts_no_desc` / `inserts_no_latex` 只在溯源结果对象内存在，
不落盘——需要计数时自行统计 `provenance_findings` 里的 `W_INSERT_NO_DESC` /
`W_INSERT_NO_LATEX` 条目。

## 排查

- `epubcheck errors: -1` → 校验未执行；根据 messages 检查 JAR、Java 或超时。解压完整发行包、保留 `lib/`，让 `qc.epubcheck.jar` 指向包内 JAR 后重跑。
- `epubcheck 进程退出码` / `NoClassDefFoundError` → 启动或校验失败，不是零错误；检查分发包依赖和报告里的原始诊断，不能靠重装 JRE 或只看 JAR 存在来认定可用。
- `成品不存在` → 先 `build` 或 `convert`。
- 审计发现 `W_H1_COUNT` → 内容文档标题层级问题（每章应恰一个 h1）。
- `E_ZIP_DUPLICATE` → zip 条目名重复（手改包/损坏）；从译文重新 build，不修成品。
- `E_IMG_REMOTE` → 图片外链；把图下载进 raw/media/、译文改本地引用后重 build。
- `E_TOC_COVERAGE` → spine↔nav 双向覆盖缺口（章节缺 nav 条目 / nav 幽灵条目）；
  注意**目录深度投影**（`output.nav_depth`）剔除的超深单元是预期豁免，不算缺口；
  其他情况查该单元 translation md 的标题层级，重 build。
- `E_MEDIA_EPUB_LOST` → 译文引用的图片未进成品（构建静默丢弃/渲染缺失）：
  查 `structured/raw/media/` 是否有该文件、`events.jsonl` 的 `media_dropped` 事件；
  补文件后重 build。
- `E_FN_EPUB_LOST` → 成品脚注数与译文不一致：查译文 md 的 `[^label]:` 定义是否完整、
  重 build；`W_RESIDUE` 提示字面 `[^` 残留时即定义缺失。
- `E_EPUB_PARA_LOST` → 成品缺失译文段落（正文探针 `epub_coverage` < 1.0）：
  从报告中定位 `unit:段`，核对 translation md 与 structured 后重 build。
- `E_ALIGN_MD_DRIFT` → 译文正文与对照表不一致（一侧缺内容），或块边界与 import 登记的
  `meta.align_structure` 基线不符（全文归一化相等但段落被合并/拆分/换块）：以 align 为准
  核对并重写 md，拆并句确认后重跑 `import` 重新登记基线。
  历史单元没有基线时报告 `align_structure_unknown`（迁移可见性，不阻断放行），第一次
  成功 `import` 后登记。
- `E_SOURCE_PARTITION_UNRESOLVED` → 源行未进入 structured：运行 `evidence partition` 定位，补齐源行或在 `catalog.csv` 写明有理由的 excluded/absent；不得用空 catalog 假装零缺口。
- `E_COMPLETENESS_MANIFEST_MISSING` / `E_COMPLETENESS_OPEN` → 运行 `completeness --json`，回源修复候选，或在 `preprocessing/completeness.json` 写 `retained_source_image`/`legitimate`/`false_positive` 及证据；已消失候选写 `fixed`。
- `E_COMPLETENESS_SOURCE_STALE` / `E_COMPLETENESS_EVIDENCE` → 清单源哈希与当前源件不一致，或证据文件不存在/越界/行号越界；修正清单后重跑。
- `E_NOTE_CANDIDATES_MISSING` / `E_NOTE_CANDIDATES_INCOMPLETE` → 重跑 `notes candidates`，逐条 disposition=note/not_note 并完成稳定身份绑定。
- `E_INDEX_PAGE_POLICY_MISSING` → 在 `preprocessing/page_numbers.csv` 声明 original/product/none、理由与映射证据。
- `E_MEDIA_COLORSPACE` / `E_MEDIA_ICC` / `E_MEDIA_BIT_DEPTH` / `E_MEDIA_DECODE` → 回源重抽/转换为 sRGB 8-bit 后重建；不要手改 EPUB 包。
- `E_PDF_STALE` → 从当前 EPUB 重新运行 `pdf` 生成旁路清单，再运行 `pdf-verify`。
- `E_VIEWPORT_*` → 修内容层断行/拆表或移除不安全按书 CSS；中文强调改用非斜体。
- `W_DELIVERY_AUDIT_MISSING` → 全部单元已构建但无交付记录：按
  `references/delivery.md` 执行交付审计并写 `reviews/delivery-<ts>.md`。
- `W_REPAIR_UNRESOLVED` → 语义整备有未决修复（`preprocessing/repairs.jsonl`
  中 status=unresolved）：能修则修后复跑 qa；确属存疑的在交付记录中说明。
- `W_REPAIR_STALE_UNIT` → `repairs.jsonl` 有行引用的单元已被结构重建删除：历史 `done` 行可
  忽略；`unresolved` 行请重挂现存单元。仅为 warning，不会中断 qa（issue #23）。
- `W_NAMING` → 成品文件名与 slug 前缀不符；`-o` 重命名或按 `<slug>.epub` 输出。
- `W_STRUCT_MISSING` → structured/ 源文文件缺失（被误删）；从源文件重跑该单元 ingest。
- `provenance_incomplete` →
  - `E_UNIT_MISSING`：spine 缺单元——检查该单元译文/源文是否存在、是否为空壳被跳过；
  - `E_MEDIA_LOST`/`E_MEDIA_ORDER`：译文丢图或图片顺序变了——对照 `structured/` 原文补齐；
  - 覆盖率 < 1.0：读取 `report.json` / `qa --json` 的 `coverage_missing`（`unit:段序`）及
    `coverage_missing_details`（unit、从 1 开始的正文块序 block、工作区相对 path、压缩空白后的
    前 30 字 preview）；文本输出显示前 5 处，JSON 保留全部缺段。段序属于源文正文块，不是
    文件行号或 align seq。纯转换无对齐时覆盖率仍为 null、清单为空，不表示已核验翻译覆盖；
  - `E_TOC_FLAT`：源文有层级（单元 level 链或正文子标题）但目录扁平——确认源单元 `level`
    已登记（重跑 init/preprocess）；单元内子标题锚点自 2026-09-29 起参与期望序列对账。
