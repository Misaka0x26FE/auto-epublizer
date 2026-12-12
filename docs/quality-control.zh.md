> **中文** | [English](quality-control.md)

# 质量控制流程设计（auto-epublizer）

本文档把 README 里的"六道关"落成可实现的规格：每道关的**触发时机、输入、输出、失败动作、
成本、数据契约、验收阈值与收敛条件**。范围边界沿用：只负责**交付质量**（准确 / 完整 /
一致 / 规范 / 结构正确 / 可复现），不做价值观 / 政治 / 思想性判断。

## 0. 设计原则

1. **成本分层**：先零 token，再 cheap 档，再 strong 档，按需升级——绝不让 cheap 能挡的错烧 strong 的钱。
2. **角色分离**：翻译 / 审校 / 取证 / 修订 / 仲裁各自独立，审校不直接改译文，修订走影子 overlay。
3. **证据驱动，非投票**：候选问题先取证再裁决；术语库、参考、影子修订都是"待核验材料"。
4. **确定性 + 可续跑 + 可审计**：结果按稳定原文序合并；每道关有检查点；全部产物落盘可回看。

## 1. 六道关总览

```text
translator(强档)                 G0 零 token 静态校验 ── 不过则退回重译/标记
      │                                     │
      ▼                                     ▼
  align/ 句级对照表                G1 逐批双语审校(cheap) ── 报 issue，不直接改
                                            │
                                            ▼
                                G2 证据取证复核(strong) ── 确认/驳回候选
                                            │
                                            ▼
                                G3 冲突仲裁 + 影子修订 + 盲复审(收敛状态机)
                                            │
                                            ▼
                                      build → EPUB
                                            │
                                            ▼
                                G4 EPUB 结构 QA(epubcheck + 解包审计)
                                            │
                                            ▼
                                G5 交付验收(质量报告 + 发布清单)
                                            │
                                            ▼
                          交付审计(agent 门：独立对账 + 抽查 → delivery 记录)
```

| 关 | 名称 | 时机 | 成本 | 可跳过 | 产出 |
|---|---|---|---|---|---|
| G0 | 零 token 静态校验 | 每个单元翻译后立即 | 0 | 否 | 静态告警列表 |
| G1 | 逐批双语审校 | 全书翻译完成后 | cheap | 否（默认） | `issues`（候选） |
| G2 | 证据取证复核 | G1 报 issue 后 | strong，按需 | 是 | `issues`（确认/驳回） |
| G3 | 冲突仲裁 + 影子修订 + 盲复审 | G2 后循环 | strong | 是 | `patches` + 收敛判定 |
| G4 | EPUB 结构 QA | `build` 后 | 0（epubcheck 本地） | 否 | 结构审计报告 |
| G5 | 交付验收 | 发布前 | 0 | 否 | `report.json` + 发布清单 |
| （附加） | 交付审计 | `qa released` 后、交付前 | 低（对账 + 抽样） | 否 | `reviews/delivery-<ts>.md` |

## 2. 关卡详细规格

### G0 零 token 静态校验（纯函数，翻译后立即）

输入：`translation/align/<id>.jsonl` + `structured/<id>.md` + `analysis/glossary.csv`。

| 检查项 | 规则 | 失败动作 |
|---|---|---|
| 对照表完整性 | 每句原文有 `src↔tgt` 映射，`seq` 连续 1..N 无缺号、无重复，无空原文/空译文 | 阻断该单元 import（报错清单），修正后重跑 |
| 插入标记守恒 | `{fig:NNN}` 等标记 src/tgt **单元级总量**一致（拆并句挪位不误报） | 告警（硬缺陷）；未清零阻断 G5（`structure_open`） |
| 脚注标记守恒 | pandoc `[^label]`（引用+定义）与句末数字注码两种表示，src/tgt 总量一致 | 同上 |
| 表格形状守恒 | structured 与 translation 的 md 管道表格：表数一致、逐表行列数一致（跳围栏、转义管道不计列） | 阻断该单元 import（坏表格直接进 build 产物） |
| 源保真（fidelity） | align 每行 src 的规范化串必在 structured 全部非空行中（反向=硬，import 阻断）；structured 正文块必在 align src 拼接中（前向=advisory，合法剔除如版权残句不阻断） | 反向失配阻断；前向缺块告警 |
| md↔align 一致性 | translation md（build 输入）与 align tgt（校验基准）归一化后一致（去标题/脚注定义/标记/空白；容错约定见 g0） | 不一致 = 一侧缺内容 → 阻断该单元 import（交付审计 S1.1） |
| 长度比 | `len(tgt)/len(src)` 落在 `[0.30, 3.0]`；译文非空 | 告警，交 G1 复核 |
| 术语命中 | 正文出现 glossary `source` 时，译文包含对应 `target`（NFKC 归一化 + 词边界，保留连字符复合词边界） | 未豁免命中须逐条核证清零；有据按单元豁免为 advisory |
| 勘误留痕 | 句 src 命中已知排印讹误先例（IDG→IDF 等）→ align `note` 前缀 `corr:` | 留痕，不告警 |

> 实现状态：以上五项已接线（`g0_unit_flags` / `annotate_correction_notes`）。
> 规格中的「标点规范化」（`normalize_punctuation`）与「残留产物」（HTML 注释/占位符/
> 页眉页码）属确定性纯函数，分别在构建期样式清理与 G4 解包审计（`E_RESIDUE`/`W_RESIDUE`）
> 承担；源语言字符残留属语义判断，归 G1（agent 任务）。

G0 不烧 token、不出"裁决"，只出**确定性告警**，作为 G1 的输入线索。

可选 `preprocessing/terminology_exemptions.csv` 的必需表头为 `unit,source,reason`，
按单元与规范 glossary 源词精确匹配；完整空行跳过，部分填写、缺字段或空白理由报错。
agent 须对照证据核准原题/引文保留，不得用此表批量掩盖误译。豁免产生
`terminology_exempt`（`blocking=false`、`data.reason`），在 import 告警、独立 g0 与
QA `g0_flags` 三链均可追溯。新增、修改或删除表均使报告摘要失效；旧 released 只是历史，
status 变为 stale / built_not_released，重新 QA 后才有当前放行证据。

空 align 的唯一纯标题例外：structured 与 translation 两份文件均存在、非空，且只含
规范 ATX 标题与空行；两侧标题层级仍须守恒。缺源、空源、标题后无空行紧跟正文或译文
额外正文均不得豁免。import 与 G0/QA 共用判定；`import --reviewed` 可在同次调用推进
新校验单元，强制重验失败的单元不得重新提升为 reviewed。

不得以 Unicode 上标替换 `[^label]` / `[^ref-ID]` 绕过守恒：普通数学上标不是引用，
不能抵消缺失注码；引用前引号/省略号也不自动构成 OCR 噪声豁免。含混处须回看源证据、
修复并登记注释图。代码/表格中的字面 `# 1`、行内 `# comment` 不得被剥除。
源文摄入、G0、渲染和 QA 共用 `auto_common/markdown.py` 纯语法 helper，translator
不得反向依赖 epublizer。普通围栏代码跨空行完整保存，内部标题、页码、HTML、图片路径、
脚注与容器标记只作转义显示，不产生目录、资源读取或残留；显式 Pandoc raw HTML 另行处理。

### G1 逐批双语审校（cheap 档 Reviewer）

输入：源句 + 译句（来自 `align/` 对照表）、相关术语子集、G0 告警。

- 问题类型：`missing`（漏译）/ `added`（增译）/ `mistranslation`（误译）/ `terminology`（术语违例）/ `pronoun`（人称/性别错误）。
- **宁缺毋滥**：合理语序调整、自然意译、风格润色不算问题，拿不准不报。
- **严格 JSON 协议**：对象末尾必须依次 `reviewed_segments`（= 本批句数）与 `complete:true`；违例整批重试（缩小输入再试），防止坏字段被静默当作"无问题"。
- 输出：`issues` 候选列表（`verdict` 未定），交 G2。

### G2 证据取证复核（strong 档 Agent Loop）

输入：G1 候选问题。

- 只读工具：`glossary_term`（按术语查库）、`term_occurrences`（术语全书命中位置）、`segment_context`（段落附近上下文）、`book_context`（风格/概览/章梗概）。
- 单轮最多 4 个请求、最多 `max_evidence_rounds` 轮取证；**禁止假设未取得的上下文**。
- 每个候选判 `confirmed` / `dismissed`，附 `evidence_refs`。
- 术语库、references、影子修订是**待核验材料**，互相矛盾时驳回候选或保留基线。

### G3 冲突仲裁 + 影子修订 + 盲复审（收敛状态机）

对 G2 确认的问题，分三步循环：

1. **冲突仲裁**：跨块对同一术语/人称/固定表达给出矛盾建议时，Arbiter 终局裁决 `suggested`（取其一）或 `unresolved`（证据不足）。
2. **影子修订**：Fixer 在内存 overlay 上生成"最小修改的完整单句替换"（回显 `segment_ref`、`before_hash`、全部 `issue_ids`，末尾 `complete:true`）。正式 `translation/`、`glossary`、`publication.json` 全程只读。
3. **盲复审**：下一轮审校**不传旧问题说明**，只读修订后的影子译文，防止"按说明书打勾"。

收敛判定（见 §5）：

- 连续 `clean_confirmations` 轮无 issue → `clean_confirmed`；
- 超过轮数上限 → `max_rounds`；
- 影子译文整体摘要（SHA-256）出现 A↔B 循环 → `no_progress`；
- Fixer 失败积压且复审不再报 → `unresolved_fixes`。

Autofix（可选）：先写可恢复索引 `reviews/<ts>/autofix/index.json`，再更新正式 `align/` 的 `tgt`；其余历史保留在 Review 目录。

### G4 EPUB 结构 QA（build 后，本地）

- `epubcheck` 以 `--quiet --json -` 实际执行，读取**结构化 JSON 报告**：`checker.nFatal/nError/nWarning`
  与逐条 `messages`（ID/严重程度/位置）都进 `report.json` 的 `epubcheck.diagnostics`。
  `returncode == 0` 且 `errors == 0` 才放行；报告缺失、JSON 损坏、字段非法或非零退出
  一律 fail closed（记为 error，不得当作零错误）。jar 缓存于 `~/.cache` 时须保留完整
  发行包相邻的 `lib`；headless Java 足够，无需 GUI。仅 jar 存在、Java 启动或旧 `ran`
  字段不证明通过。
- 解包逐项审计（`qa/audit.py`，已实现）：
  - `mimetype` 首位、未压缩、内容恰为 `application/epub+zip`；
  - `META-INF/container.xml` 良构、指向 OPF；
  - manifest 每个 href 可解析、spine 每个 idref 存在；
  - nav / NCX / landmarks / 内容文档 img src 引用全部可解析（悬空检测）；
  - 危险 URL（javascript:/data:）注入拦截；
  - 主题层边界：style.css 无具体字体名/字号（`E_THEME_FONT`）、无颜色（`E_THEME_COLOR`）；
  - 封面 meta 互证：`properties="cover-image"` ↔ `<meta name="cover">`（`E_COVER_META`）；
  - 每个内容文档 `xml:lang` 正确、恰好一个 `h1`、无跳级（`E_HEADING_SKIP`）；
  - 残留：HTML 注释（`E_RESIDUE`）、markdown/pandoc 标记（`W_RESIDUE`）、
    表格单元格 ATX（`W_CELL_ATX`）；
  - 内部锚点可解析（`E_ANCHOR`，含脚注 noteref→footnote）+ 脚注回链（`E_FN_BACKLINK`）；
  - 媒体：alt 空值（`W_IMG_NO_ALT`）、格式兼容（`W_IMG_FORMAT`）、超大/超宽超高/未压缩
    （`W_IMG_LARGE`/`W_IMG_RATIO`/`W_IMG_UNCOMPRESSED`）、EPUB 总体积（`W_EPUB_SIZE`）；
  - DC 元数据缺失提示（`W_META_INCOMPLETE`）。
- 源页/逐行覆盖、源注候选完整性、索引页码政策、表格行宽、成品媒体色彩/ICC/位深、生成封面一致性与派生 PDF 时效均接入 QA；显式 `qa --viewport` 另做 Chromium 窄屏真实渲染。详见 [成品质量门禁补齐（2026-12-12）](quality-gates-20261212.zh.md)。
- 溯源审计（`qa/provenance.py`，postprocessing-spec §2）：三边对账、媒体溯源、逐段覆盖率、
  目录层级——见 G5。
- **成品呈现对账**（交付审计 S1.2，`qa/provenance.py`）：md 图片引用 ↔ 成品 `<img>`
  （`E_MEDIA_EPUB_LOST`，封堵构建静默丢弃）、md 脚注定义数 ↔ 成品 `<aside>` 数
  （`E_FN_EPUB_LOST`）、正文段落全量探针（`E_EPUB_PARA_LOST` + `epub_coverage`，
  复用 build 同款渲染器）；md↔align 一致性兜底（`E_ALIGN_MD_DRIFT`）。构建期丢弃
  引用写 `events.jsonl` 的 `media_dropped` 事件留痕。

正文覆盖不把源 label / ref_id 当成成品显示编号；真实语义 noteref 与 footnote/endnote
内容不计正文，由独立注释门核对引用、内容、href 与回链。注文不能补足邻接丢失正文；
字面代码、普通数学上标仍计正文，标题后紧跟的正文不得随标题一起跳过。
内联 SVG 必须使用真实 XHTML SVG 命名空间，所属内容 manifest 项声明 `svg`。
本地 SVG image href/xlink:href 与图片同样按完整路径身份核对（HTML URL 解码一次，
ZIP 文件名按字面）；源/ZIP 缺资源、同 basename 异目录替身、越界或符号链接逃逸均阻断
放行，未绑定 XML 前缀不得静默转义或丢弃；代码展示的 SVG/img 不是资源引用。

#### 注释分段 advisory（#46）

`W_COLLECTED_NOTES_UNSEGMENTED` 由 `qa/audit.py` 发出并进入 `report.json.audit.findings`，
不直接阻断 released，不自动切注。生产调用传精确成员路径下权威 kind 与实际渲染 Markdown
（convert 源文；build 实际译文/源文 fallback），不凭 basename/全书数字猜注释。
无 context 仍支持显式 endnotes/footnotes/rearnotes 集合语义区；普通正文和代码不扫描为注释。

常量：1–3 位 ASCII 数字加 `. `（前非单词/点字符，MD `\.` 同计）；MD 候选 ≥8 且
≥4×（非空 p + 独立 li 数）并有文本块含 ≥2 候选，或已确认区单文本块 ≥1000 字符且 ≥2 候选。
含 p / 嵌套 li 的 li 不重复计数；单项 ol 内摊平内容仍可定位。独立语义单注及代码不计入，
多段注不要求一注一 p。集合区没有同口径 MD 时只用长块判据。长书目/引文会假阳性；
短块、非数字/四位标号及无权威区的旧书可能漏报。

finding 非空 `data` 保留 `file/unit/input_path/scope/region_id`、`paragraph_count`、
`list_item_count`、`input_candidate_count`（无可比输入为 null）、`rendered_candidate_count`、
`longest_paragraph_chars`、`longest_list_item_chars`、`longest_block_chars`、
`paragraph_indices` / `list_item_indices`、逐段 `paragraphs` / 逐项 `list_items`
（均为 `{index,chars,candidate_count}`）、`reasons` 和 `raw_evidence=structured/raw/`；
两类索引分别按全文件 p / li 以 1 起计。
agent 据此回 raw 与原页逐注核证；候选数不是真实注数。字号/大小写/引号/DP 不可自动裁决。
最终按规范 N 的 note/ref 身份、内容、媒体、href/backlinks hard gate 验收，不按 p 数；
具体入口与边界见 `skills/auto-epublizer/references/qa.zh.md`、`notes.zh.md`。

### G5 交付验收（发布前）

- 汇总 G0–G4 + 溯源审计生成 `report.json`：
  ```json
  {
    "slug": "…", "epub_path": "…",
    "g0_flags": [], "g0_terminology_open": 0, "g1_candidates": 0, "g2_confirmed": 0,
    "g3_patched": 0, "g3_termination": "clean_confirmed", "g3_rounds": 2,
    "total_sentences": 0, "error_rate": 0.0,
    "g4_epubcheck_errors": 0, "g4_audit": "pass", "passed": true,
    "audit": {"ok": true, "errors": 0, "findings": []},
    "epubcheck": {"available": true, "ran": true, "errors": 0, "warnings": 0, "returncode": 0, "messages": []},
    "provenance_coverage": 1.0, "units_missing": 0, "units_order_ok": true,
    "media_lost": 0, "toc_missing": [], "toc_flat": false,
    "inserts_missing_files": 0, "provenance_findings": [],
    "released": true, "released_reason": "ok"
  }
  ```
- 发布清单核对：成品命名（`<slug>.epub`，`W_NAMING`）、元数据（DC 项齐全）、
  封面、版权署名、许可。
- **放行条件**（对齐 docs/postprocessing-spec.md §5 与 `qa/report.py::generate_report`）：
  `g2_confirmed == 0` 或全部已修订（`g3_patched`）——**旧格式计数**；v2 审校账本存在时
  改看有效问题集合：`review_effective_open == 0` 且 `review_unknown == 0` 且
  `review_inconsistent` 为空（局部 clean 不关闭其他范围；缺父/成环/输入摘要不符不放行，
  见 `auto_translator/review/ledger.py` 与 `report.review_contract`）；
  **`g0_terminology_open == 0`**（未豁免术语命中须逐条核证清零；
  有理由的单元级 `terminology_exempt` 不计阻断项，否则 `released_reason=terminology_open`）；
  **`g0_structure_open == 0`**（标记/脚注守恒违例；`structure_open`）；
  **`glossary_conflicts_open == 0`**（未决术语冲突；`glossary_conflict_open`——
  裁决写回 glossary.csv 前不放行）；
  **`catalog_unresolved_open == 0`**（`catalog.csv` 存在时的源盘点未决项；
  `catalog_unresolved_open`——先决内容不得带病放行）；
  `epubcheck.ran == true`、实际 `epubcheck.returncode == 0` 且 `g4_epubcheck_errors == 0`；`g4_audit == "pass"`；溯源完整
  （`provenance_coverage ≈ 1.0`（无翻译产物为 null）、三边对账/媒体溯源零缺失、
  `toc_flat == false`、溯源 findings 无 error 级）；
  成品呈现对账清零（**`align_md_drift == 0`、`epub_media_missing == 0`、
  `epub_footnotes_missing == 0`、`epub_coverage ≈ 1.0`**，交付审计 S1）；
  **登记注释图必须另过独立成品注门**（含 none 的零对零对账；`notes_findings` 空、
  `notes_missing` 零：noteref/aside、href、回链、编号、内容/资源及版本绑定违例零，
  否则 `released_reason=notes_open` 阻断放行；见 `qa/notes_audit.py` 与 `references/notes.md`）。
  仅在登记图未过期且独立门通过后移交旧计数/回链检查；未登记或过期不得豁免旧门。
  G0 **长度比**告警是 advisory，不阻断（英→中长度比天然偏低，实测大量误报）；
  epubcheck 未运行视为未验证，不放行。`report.epubcheck.returncode` 保存实际进程退出值，未执行为 `null`，未知不得猜 0。旧 released 报告缺字段或没有可靠成功进程证据，不构成当前合规证据：`status`/`ledger` 标 stale（`epubcheck_unverified`，已有 `digest_missing` 优先），必须重新 `qa`，不得手改旧 `released`，也不由缺证据断言历史成品通过或失败。

### 交付审计（agent 门，qa released 后强制）

`qa released=True` 只代表**已知契约**全绿。交付前按
`skills/auto-epublizer/references/delivery.md` 执行独立全量校验并写
`reviews/delivery-<ts>.md`：工具对账复核 → 解包抽查（首/中/尾 + 高风险章：正文
探针/看图/脚注内容）→ 目录/封面/元数据人肉核对 → inserts 描述与未决项处置 →
产物同步字节核对。发现缺陷走修复循环（修 → import → build → qa → 重新审计）。
全部单元 built 后 qa 以 `W_DELIVERY_AUDIT_MISSING` 提示缺记录（warning 不阻断）。

标准注释语义/链接/回链/图一致性、内容与资源核证及 epubcheck 是不依赖桌面的强制验收，
五项语义质量门不降级。阅读器 GUI 仅作有条件兼容抽查：可用时记录阅读器名称、版本和
弹窗/跳转/返回观察；不可用明示「阅读器未实测」，不因此阻塞、不保证所有阅读器弹窗。
跳转与章末内容仍须可访问；无桌面不豁免任何内容或结构缺陷。

> 依据：真实交付案例——《俄国铁路史》工具 QA 全过，成品 72 张引用图仅收录 34 张
> （译文正文丢图片段，工具守恒只查对照表）。成品校验必须独立做「源引用 ↔ 成品
> 包含」对账，不能只依赖工具 QA。

## 3. 数据契约（落 `reviews/`）

### Issue（G1 产出、G2 定谳）

```json
{
  "issue_id": "r1-ch01-0003",
  "chapter": "ch01",
  "index": 3,
  "seq": [12, 13],
  "type": "terminology",
  "detail": "sample greeting 未用已确认译法「老兄」",
  "suggestion": "改为「老兄」",
  "evidence_refs": ["glossary:sample greeting"],
  "consistency": null,
  "verdict": "confirmed",
  "status": "open"
}
```

`seq` 定位到 `align/<id>.jsonl` 的具体句，是对照定位、修回、统计差错率的锚点。

### Patch（G3 影子修订）

```json
{
  "patch_id": "p-ch01-0003-1",
  "chapter": "ch01",
  "index": 3,
  "before_hash": "sha256 当前译文",
  "after": "修订后的完整译句",
  "issue_ids": ["r1-ch01-0003"],
  "review_round": 1,
  "status": "provisional"
}
```

### Review 运行目录

```text
reviews/review-<ts>/     # agent 手写的审校记录（G1–G3 由 agent 自身执行）
├── issues/               # 审校发现
├── patches/              # 修订补丁
├── summary               # 汇总说明
└── result.json           # 终局（qa 从此读取）：g1_candidates / g2_confirmed /
                         # g3_patched / termination / rounds（issue_count 为旧回退键）
```

## 4. 验收阈值（默认，可配置）

| 指标 | 阈值 | 含义 |
|---|---|---|
| 长度比 | `0.30 ≤ ratio ≤ 3.0`（advisory） | 过小疑漏译、过大疑失控；G1 复核 |
| 空译文 | 禁止 | import 阻断该单元 |
| 术语命中 | `g0_terminology_open == 0`（放行硬门） | 全书一致性；真实缺陷须清零 |
| 差错率 | `confirmed / total_sentences ≤ 1e-4`（agent 自查参考，非 CLI 硬门） | 对齐出版差错率惯例 |
| epubcheck | 实际执行、returncode == 0 且 errors == 0 | 结构合法性 |

> **校准状态（2026-11-10）**：仓库内没有人工标注的「正常压缩 / 真实漏译」对照集，
> 因此 **不调整 0.30/3.0 默认值**。`auto_translator.review.length_calibration.evaluate`
> 提供固定输入格式（`src/tgt/label`）的误报/漏报评估；调整阈值前必须给出样本量、
> 分母与独立验证集结果，不能以「告警变少」作为通过依据。空译文与严重短译门独立于
> 比值，不受阈值调整影响。

## 5. 收敛状态机（G3）

```text
start ──▶ R1 审校 ──▶ 无 issue ──▶ clean_streak++ ──▶ 达 clean_confirmations ──▶ clean_confirmed
   │                        │
   │                        └─▶ 有 issue ──▶ 仲裁+影子修订 ──▶ R2 盲审（重复，且 clean_streak=0）
   │
   └─▶ 轮数超限 ──▶ max_rounds
   └─▶ 摘要 SHA-256 循环 ──▶ no_progress
   └─▶ Fixer 失败积压且复审不再报 ──▶ unresolved_fixes
```

轮数上限 = `(fix_max_rounds + 1) × clean_confirmations`（默认 `3 × 2 = 6`）。

## 6. 配置项（`config` 的 `qc` 段）

`config.yaml` 的 `qc` 段**实际只有两项**（见 `auto_common/config.py`）：

```yaml
qc:
  length_ratio: { too_short: 0.30, too_long: 3.0 }   # G0 长度比告警阈值
  epubcheck: { jar: "~/.cache/epubcheck.jar", strict: true }
```

以下参数是 **agent 审校操作的参考值**（G1–G3 由 agent 自行执行，CLI 不接线）：

| 参数 | 参考值 | 说明 |
|---|---|---|
| `error_rate_threshold` | 0.0001 | 差错率自查阈值（`g2_confirmed / total_sentences`） |
| `review.output_retries` | 2 | 审校 JSON 协议违例重试次数 |
| `evidence.max_rounds` | 2 | 取证轮数上限 |
| `fix_loop.max_rounds` | 2 | 修复轮数上限（收敛状态机：`(max_rounds+1)×clean_confirmations`） |
| `fix_loop.clean_confirmations` | 2 | 连续 clean 确认次数 |

## 7. 与工作区目录的对应

| QC 产物 | 落点 |
|---|---|
| 句级对照表 | `translation/align/<id>.jsonl` |
| 静态告警 | G0 在 `import`/`g0` 命令当轮输出；`qa` 时重算并聚合进 `report.json` 的 `g0_flags`（不单独落盘） |
| 审校问题/补丁/仲裁 | `reviews/review-<ts>/`（agent 手写，`result.json` 必备） |
| 质量报告 | `report.json`（工作区根） |
| 行为账本 | `events.jsonl`（追加式；用量账本已随内部 LLM 移除而删除） |

## 8. 与传统三审三校的对应

| 传统 | 本项目关卡 |
|---|---|
| 校异同 | G0（确定性对照 + 对照表完整性） |
| 校是非 | G1 + G2（报 issue、取证裁决，不直接改） |
| 初审 | G1（基础错误） |
| 复审 | G2 + G3 仲裁（一致 + 存疑） |
| 编辑加工 | G3 影子修订（只读、留痕、疑难上报） |
| 核红 | G3 盲复审 + 振荡检测 |
| 三校一读 | G3 连续 clean 确认 + G4 结构审计 |
| 付印清样 | G4 + G5（零 error 放行） |
