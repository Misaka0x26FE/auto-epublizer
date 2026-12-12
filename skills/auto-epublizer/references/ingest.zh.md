> **中文** | [English](ingest.md)

# Ingest（文件解析）

`init` / `convert` 阶段把源文件归一化为 `Document → Unit → Segment` 结构，落 `structured/`，
中间产物落 `structured/raw/`。

## 能力自检与路由（开工前先看这里）

先跑 `auto-epublizer preprocess <input>`（新书）拿 `preprocessing/facts.md`——其中已含
源文件嗅探结果（类型/DRM/文字层/扫描件判定/乱码率）、doctor 能力快照与确定性路由提示；
再结合 **agent 自报 multimodal**（能否看图）与 **search**（是否有网络搜索工具，CLI 探测不到）
按此表定方案（写入 `preprocessing/plan.md`）：

**扫描件 PDF 路由（2026-09 优先级更新：MinerU 最优先）**——传统 OCR 只能识别字符，
**无法识别换行和插图**；MinerU 是版面分析服务，换行/段落/插图/表格/公式全能识别：

| 顺序 | 输入 | 条件 | 路由 |
|---|---|---|---|
| ① 最优先 | PDF 扫描件 | `MINERU_API_KEY` 已配置 | **MinerU 外部 API**（`pdf.backend=auto` 时 init 自动走；强制用 `pdf.backend: mineru`）。版面/换行/插图/表格/公式全部由 MinerU 识别 |
| ① 最优先 | PDF 扫描件 | key 未配置 | **先询问用户是否有 MinerU API key**（facts 路由提示含此指引）——这是扫描件质量最优路径，值得多问一句 |
| ② 次选 | PDF 扫描件 | 无 key，`tesseract`/`ocrmypdf` ✓ | 传统 OCR 重建文字层再入库 + **agent 逐页阅读兜底**（见下方工作流） |
| ② 次选 | PDF 扫描件 | 无 key，`rapidocr` ✓（`uv sync --extra ocr`） | 离线 OCR（`pdf.ocr: auto`，init 自动）+ **agent 逐页阅读兜底**（见下方工作流） |
| 兜底 | PDF 扫描件 | 以上皆无 | 明确告知无法处理；请用户提供 MinerU key / 其他 OCR / 手工 OCR 或换源 |

| 输入 | 条件 | 路由 |
|---|---|---|
| TXT / MD | — | 直接读（`read_text`） |
| EPUB | `pandoc` ✓ | **按 OPF spine 切分**：线性项一项一单元，非线性项（表格等）转 md 在引用处内联；失败回退通用 pandoc（见下「EPUB 按 spine 切分」） |
| DOCX / HTML | `pandoc` ✓ | pandoc → Markdown + 抽媒体 |
| EPUB / DOCX / HTML | `pandoc` ✗ | 请用户先转 PDF/TXT/MD |
| Kindle（`.azw3` / `.azw` / `.mobi`） | calibre `ebook-convert` ✓ | 转临时 EPUB 后走常规 EPUB 链（issue #30 §4.1）；缺转换器 → 明确提示先转换 |
| PDF 文字层 | `pymupdf` ✓ | 按页切片抽文字层（离线、零成本；auto 模式下即使有 MinerU key 也走此路径） |

**OCR 路由优先级固定**：**MinerU 外部 API（询问用户拿 key）→ 传统 OCR/rapidocr
+ agent 逐页阅读兜底 → 询问用户**。facts.md 的「路由提示」给出确定性选择；
agent 在 plan.md 记录最终路由与依据（含「是否已询问用户 MinerU key」）。

`pdf.backend: mineru` 强制 MinerU（无 key 明确报错）；`pdf.backend: pymupdf` 禁用；
`auto`（默认）= 扫描件且 key 存在 → MinerU，文字层 PDF → pymupdf。
`pdf.ocr: off` 可关闭自动 OCR；`pdf.ocr: <其他值>` 视为强制要求（不可用时报错）。

扫描件即使没有 OCR，也可能生成 `facts.md` 和仅含页图的结构稿。开始翻译前，检查各页正文是否实际可读。若目前只能取得页图且操作者无法核证正文，在交接记录中写明待补的文字层、OCR 或逐页转录，以及受影响页码。

## 传统 OCR 的 agent 逐页阅读工作流（次选方案）

传统 OCR（tesseract/ocrmypdf/rapidocr）只保证**字符**识别；换行（段落边界）与插图
需要 agent 逐页阅读补齐：

1. **读 OCR 产物**：`structured/raw/page-NNN.json` 每页的 `ocr:true` 文本块。结构化后端
   按行距合并成段，块内保留 `bbox`（PDF 点）、`ocr_confidence`（均值）、`ocr_lines`（行数）
   与 `ocr_source`（渲染图）；只有字符的旧后端退化为单块、无坐标（不虚构几何）。仍需
   按语义复核段落/换行；
2. **看页图找插图**：init 已把扫描页渲染图持久化到 `structured/raw/pages/pNNN.png`——
   逐页看图（multimodal 自报），找出插图位置；
3. **提取插图**：对含插图的页，用 shell（pymupdf）按 bbox 裁图落
   `structured/raw/media/`，并补 inserts 记录（`raw/inserts/<id>.json`，含
   content_desc）；
4. **改写 structured**：把重断段落后的正文 + `![<id>](raw/media/…)` 插图引用写回
   `structured/<unit>.md`（按页对齐，不要丢 OCR 原文语义）。

> 逐页阅读是 token 密集型工作：先用 facts 的规模估算（页数/字符数）评估工作量，
> 写入 plan.md；页数很多且无 MinerU key 时，优先再次向用户要 key。

## 格式路由（doctor 探测通过后）

| 格式 | 处理 |
|---|---|
| `.txt` `.md` `.markdown` | 直接读文本，识别章节标题、按空行切段 |
| `.epub` | **按 OPF spine 切分**（线性项一项一单元 + 非线性项内联）；结构异常回退通用 pandoc |
| `.html` `.htm` `.xhtml` `.docx` | 走 pandoc → Markdown 纯文本 + `--extract-media` 抽媒体 |
| `.pdf`（有文字层） | pymupdf 按页切片抽文字层，逐页写 `structured/raw/page-NNN.json` |
| `.pdf`（扫描件，MinerU） | MinerU API 整本解析（>200 页自动分批，`pdf.mineru_batch_pages`）：`raw/media/` 插图 + `raw/mineru/`（content_list.json + full.md 审计产物）+ `raw/inserts/` 记录 + 每个 PDF 页一份 `raw/page-NNN.json`（含空白页）作为源覆盖证据；正文按 MinerU 标题层级切章 |
| `.pdf`（扫描件，无 key） | OCR 兜底：逐页渲染为图片 → OCR → 作为该页文本块（`ocr:true`）；渲染页图持久化 `raw/pages/pNNN.png` |

**pandoc 媒体引用在 ingest 时归一化**（2026-09 修复）：`--extract-media` 会把 DOCX 的
`word/media/*` 铺到 `<媒体目录>/media/*` 并往 Markdown 里写**绝对路径**，pandoc 还会在
图片后附 `{width="…" height="…"}` 属性块——三者都会落进持久化的 `structured/`。现在
ingest 会把多出的那层 `media/` 拍平到 `raw/media/`、把引用改写成工作区相对的
`raw/media/<name>`（与下文「中间产物」的布局一致），并剔除图片属性块（渲染层不处理该
语法，原先会作为字面文本漏进成品）。非本地引用（http/…）保持原样。
**EPUB 源同样归一化**（2026-10 D 组修复）：`read_epub` 此前漏了这一步，绝对媒体路径会进入
`structured/` 且构建时命中不到嵌套子目录 → 插图丢失；现与 docx 路径同口径。

**媒体引用必须落在 `structured/raw/media/` 之内**（2026-10 D 组修复，安全边界）：构建收集
媒体时对候选路径做 `resolve()`（含符号链接）后的包含性校验；`../…`、绝对路径、指向工作区
外的符号链接一律**拒绝读取**并记入 `media_dropped` 事件（随后由 provenance
`E_MEDIA_EPUB_LOST` 阻断放行）——此前这些形态可读取工作区之外（乃至 `/etc/*`）的文件并把
`media/../../…` 写进成品。`raw/inserts/<id>.json` 的 `source.file` 同样受包含性校验。
合法形态（嵌套子目录、`raw/media/` 前缀、basename 兜底）不受影响。

不支持的其他格式：先转 PDF/TXT/Markdown，或 `pandoc` 处理后转 PDF 兜底。

## EPUB 按 spine 切分（2026-09 修复）

`read_epub` 不再按 ATX 标题切分，而是**按 OPF spine 切分**——pandoc 对每个线性 spine 项
恰好输出一行独立锚点 `[]{#<href basename>.xhtml}`，以它为边界即「一个 spine 项 = 一个单元」，
标题取自 nav/NCX 标签 → 清洗后的 `<h1>` → `<title>` → 顶层 `<div class>` → 「正文」。
只清理**边界标记**（独立成行、无 fragment 的 `[]{#xx.xhtml}`）、`[text]{.class}` 类属性、`<br>`；
**正文导航锚点 `[]{#xx.html#page_N}`、标题 id `{#id}` 必须保留**（去自身文件前缀后，
由 `structure/links.py` 按 spine 重映射为成品锚点），详见
`lessons/2026-09-12-epub-internal-links-anchors.md`。

**非线性 spine 项**（`linear="no"`，通常是表格/图表文件）pandoc 默认跳过、正文只剩链接：
读取器会单独转 md，并在正文中**恰好是该项表题/图题的独立链接段**处内联（正文内嵌的普通
交叉引用不动）；无引用时追加到最末单元。

入库后自查（写入 `plan.md`）：
- 单元数 ≈ 线性 spine 项数（`facts.md` 结构清单应与 NCX/目录条目数量级一致）；
- 标题无 `{.small}` 等**类属性**残留（但 `{#id}` 标题锚点、`[]{#page_N}` 页码锚点应保留）；
- 内部链接/锚点无 `.html/.xhtml` 源文件名残留、无 `#xx.html#frag` 双 #（links 重写后为
  `chNN.xhtml#frag` 或纯 `#frag`）；
- 抽样 grep 原书表格中的数值/表头，确认非线性项表体确实进了 `structured/`；
- 前置辅文（版权页/献词等）归入 `frontmatter/`，而非碎成多个 `body/chNN`。

若发现非线性项未被内联或标题仍有残留：核对 OPF `spine` 的 `linear` 属性与 `manifest` href，
并参考 `lessons/2026-09-11-epub-nonlinear-spine-tables.md`。

## PDF 按页切片

- pymupdf 路径按行框做两件确定性工作（issue #86/#58）：上一行以句末标点收束且当前行
  x0 比块内最左行缩进 `max(font*0.8, 2)` 点 → 切成新段；页面 x0 成两簇时给块标
  `column: 0|1`（版面位置，不推断阅读顺序）。证据不足时保持整块，不按字数硬切。
- 每页独立处理、独立落盘 `page-NNN.json`（`{page_idx, blocks:[{type,bbox,text,lines,column?}], source}`），
  可单独重跑——断点续跑粒度 = 页。
- 每页文本块保留 `bbox` 与页号，是后续结构聚合与对账的 ground truth。
- 无文字层的扫描件：`page.get_pixmap(dpi)` 渲染 PNG → OCR → 作为该页文本块（`ocr:true`）。
- 页面块支持四种 type：`text` / `image` / `table` / `formula`（保留 bbox）——插图/表格/公式
  的提取与 md 表示见 `docs/pdf-content-spec.md`；对应描述文件落 `raw/inserts/`。
- 版面段落候选：`auto-epublizer evidence layout --workspace <dir> --json` 只读输出每页的
  栏号、块序、字符范围、字号、估算行高、缩进/列表/引文分类和同段续行候选。无 `bbox`
  的页明确 `unknown`；候选只供 agent 核证，不重排双栏/RTL，也不按字符数硬切原文。

## 中间产物

```text
structured/raw/
├── page-001.json ...   # PDF 逐页切片（文字层/OCR；blocks 含 text/image/table/formula）
├── pages/              # 扫描页渲染图 pNNN.png（传统 OCR 路径；agent 逐页阅读找插图的素材）
├── mineru/             # MinerU 路径：content_list.json + full.md（审计对账 ground truth）
├── inserts/            # 插图/表格/公式描述文件（<id>.json 为权威）+ index.jsonl（快照）
└── media/              # pandoc 抽取的图片 + PDF 提取的插图/裁剪图 + MinerU 插图
```

`raw/` 持久化供审查，可由源文件重建。inserts 的 `index.jsonl` 只是 ingest 时的汇总
快照；**读取与审计一律以 `<id>.json` 单文件为准**——agent 补语义（content_desc/latex）
只需编辑对应单文件，见 `references/translation.md`「inserts 补全」。

## 注意事项

- `source/` 原样，绝不改动；源内容身份以 `publication.json.meta.source_sha256` 绑定。
- MinerU 是**外部解析 API（非 LLM）**：整本上传（≤200MB/≤200 页）、异步轮询，
  每天有免费高优先级页数额度；>200 页自动按 `pdf.mineru_batch_pages`（默认 200）
  切批顺序解析后合并（全局页序连续、图片名防撞、块完整拼接），网络失败会以
  中文错误明确报出。
- OCR 引擎懒加载：文字层 PDF 不付模型加载成本；`init` 遇扫描页自动调 RapidOCR
  （优先新版 `rapidocr`，缺失时回落 `rapidocr_onnxruntime`）。
- 难页视觉兜底是你的能力（multimodal 自报）：可自行渲染难页看图理解，结果按页写回
  `structured/raw/page-NNN.json`（`ocr:true`）。
- **批量改写后抽查**：对 `structured/` 做批量清洗/OCR 修正后，抽首/中/尾代表页与
  `raw/` 页证据（page-NNN.json 或页图）对照，防批量清洗静默吞内容。
- 常见错误：`不支持的格式`（换扩展名）、`该 PDF 没有可抽取的文字层`（扫描件，
  装 OCR extra / 配 MinerU key / 用逐页阅读兜底）、`未配置 MINERU_API_KEY`（强制
  mineru 后端但缺 key——询问用户）。

### EPUB 目录层级（nav 嵌套）

`read_epub` 从 spine 顺序的单元标题推导目录层级（`heading_level`）：
分部标题（`PART I/II/…`，大小写不敏感）为 1 级并开启「部内」状态；
其后的编号章（`2.` `10.` 等）为 2 级（部之子章）；其余标题回到 1 级并关闭该状态。
无分部结构的书全部落 1 级（扁平目录）。入库后请核对 `status --json`
中各单元的 `level` 与源书结构一致（如「部 → 章」嵌套），不符时先修 ingest 再翻译。
