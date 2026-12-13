<!-- i18n: source=configuration.zh.md sha256=38ca7a37ada40411e7aa1b96f49d7dcba2aa4c616e4b3f4e1044021e39909535 -->
> **English** | [中文](configuration.zh.md)

# Configuration reference (target `config.yaml` schema)

This document collects the configuration items of each stage as the unified shape of
`config.yaml`.
The implementation contract is `src/auto_common/config.py`; newly added configuration items
must be synced to this document, the root example, and the tests.
At `init` time, only key items are snapshotted into `publication.json.config` (a top-level
field, containing only `target_language`, see `workspace/models.py::ConfigSnapshot`),
not a full mirror of this table.

**Single-LLM principle**: the CLI does not call any LLM, and the configuration has no
provider/secret/tier section; all semantic work (understanding/translation/review) is done by
the agent operating the CLI with its own abilities.

```yaml
# ── language and genre ───────────────────────────────────────
language:
  source: auto          # auto=deterministic script heuristic detection; or hard-code ISO 639-1 (en/ja/ru/ko/fr/de/es…)
  target: zh-CN         # target language, any configurable value
  genre: auto           # auto=heuristic determination; or explicit novel/academic/paper/poetry/newspaper

# ── quality control ──────────────────────────────────────────
qc:
  length_ratio: { too_short: 0.30, too_long: 3.0 }   # G0 length-ratio warning thresholds
  epubcheck:
    jar: "~/.cache/epubcheck.jar"
    strict: true

# ── PDF parsing ──────────────────────────────────────────────
pdf:
  backend: auto           # auto | pymupdf | mineru (auto=prefer MinerU when it is a scan and MINERU_API_KEY exists)
  ocr: auto               # auto | off | force rapidocr (rapidocr 3.x, falls back to 1.x)
  page_dpi: 300           # page render resolution (OCR fallback)
  mineru_effort: medium   # not wired (the MinerU v4 API has no such parameter); kept for compatibility with old configs
  mineru_model: pipeline  # pipeline (default, deterministic, zero hallucination) | vlm (high precision, internally a VLM)
  mineru_language: ch     # MinerU OCR language (PaddleOCR language code: ch/en/ja/…)
  mineru_batch_pages: 200 # automatically batch above this page count (MinerU single-file ≤200 pages limit; ≤0 disables)
  font_stack: ""          # print PDF font stack (CSS font-family); empty = Latin-first + Noto SC fallback,
                          # custom stacks receive Noto SC automatically; AEP_PDF_FONT may override the default, this key wins
  print_css: ""           # extra print CSS file (relative to the workspace); no @import/remote URL, ≤256 KiB

# ── Pandoc import (DOCX/HTML/EPUB) ──────────────────────────
pandoc:
  ast_check: false        # pilot: additionally run `pandoc -t json` for a text-coverage check
                          # (consumes the word sequence in source order; reports dropped blocks
                          # only, never heading levels or paragraph boundaries); results go to
                          # meta["ast_check"] and structured/raw/pandoc-ast-check.json;
                          # the workspace stays editable Markdown

# ── glossary ─────────────────────────────────────────────────
glossary:
  storage: csv            # csv (default, authoritative storage); sqlite not implemented (reserved)
  scope: chapter          # not wired (reserved; currently terminology injection is filtered by the agent per chapter occurrence)

# ── paths ────────────────────────────────────────────────────
paths:
  workspaces_dir: .       # workspace root directory (one <book-slug>/ per book)
  knowledge_dir: ""       # unified terminology/knowledge store; empty = default ~/Documents/auto-epublizer
                          # override: --dir > AUTO_EPUBLIZER_HOME > this field > default
  knowledge_remote: ""    # unified store git remote (cross-device sync + public knowledge base);
                          #   empty = use the built-in default
                          #   https://github.com/Misaka0x26FE/auto-epublizer-knowledge.git
                          # override: --remote > AUTO_EPUBLIZER_REMOTE > this field > default

# ── generated cover (books without a source cover) ──────────
cover:
  enabled: true           # the cover command is available; false = even explicit generation is refused
  style: quarto           # quarto (界栏) / hanze-academic (汉译学术本); the magadan layout is disabled
  palette: ""             # empty = layout default; quarto: ink|oxblood|forest|indigo|aubergine|slate|rust|paper
                          #                         hanze: ochre|forest|moss|ink|navy|plum
  format: ""              # empty = layout default (quarto: png / hanze: jpeg q92); or png|jpeg
  size: a5                # same set as pdf --size: a5|32k|b5|16k
  dpi: 300                # raster resolution (72–1200)
  imprint: "马加丹汉化组"  # signature at the bottom; empty string = no signature line
  imprint_font: ""        # brush font file; empty = auto-discovery (Zhi Mang Xing / Ma Shan Zheng / …)
  font_serif: ""          # CJK serif file; empty = auto-discover Noto Serif CJK SC (SC face for TTC)
  font_latin: ""          # Latin serif file; empty = auto-discovery (Nimbus Roman / Times)
  auto_sync: true         # re-render during build when the design digest went stale

# ── output ───────────────────────────────────────────────────
output:
  about_page: true        # not wired (reserved; the "about this translation" page is not implemented)
  theme: standard         # layout theme: standard | compact | spacious (docs/epub-template-spec.md §5)
                          # only layout micro-adjustments (line spacing/indent/alignment); no font-family (2026-11-04)
  nav_depth: 3            # maximum TOC nesting depth (1–6, docs/epub-template-spec.md §3 projection)
                          # overly deep units do not enter nav/NCX, but are kept in the spine reading order and anchors
  toc_page: false         # generate a clickable TOC page (D2): the toc unit is rendered from the unit tree,
                          # not copied from source TOC lines; page numbers only from preprocessing/toc_pages.csv
  css: ""                 # per-book style: workspace-relative constrained CSS (spacing only; no font/size/color/URL)
  software_detail: full   # production-info detail: full | brief | rights
```

## Generated cover

`cover` produces a typeset cover for books that have no usable source cover (plain-text or
Markdown sources, or scans whose first page was never confirmed as the cover). It is pure
deterministic typesetting (PyMuPDF, no LLM, no browser): headline blocks come from
`publication.json` metadata plus the optional agent-written
`preprocessing/cover-spec.json`, and the result is registered in
`preprocessing/cover-generated.json`.

Two layouts (use one per book group): `quarto` (default, 界栏) — full-bleed ground + reversed
flush-left title + double hairline at the left edge + short accent rule + italic original title
+ credits bottom-left + signature bottom-right; and `hanze-academic` (汉译学术本) — paper grain
+ double frame + centred four-block text + optional motif (`globe`/`arch`), one accent colour per
book, JPEG q92 by default. The previous `magadan` layout is **disabled**; asking for it is an
explicit error rather than a silent style switch.

**Legibility floor**: covers are read down to 600px wide (smaller resolutions are out of
scope). Every type size is therefore at least 14px at that width — `MIN_TYPE_FRAC` = 14/600 ≈
2.34% of the page width, enforced by a clamp and by `tests/test_cover_render.py`. Editing the
layout ratios is fine; pushing any size below that line is a defect.

```bash
auto-epublizer cover --workspace <ws> [--palette oxblood] [--size a5] [--dpi 300] \
    [--pdf] [--json] [--format png|jpeg]
auto-epublizer cover --workspace <ws> --template hanze-academic \
    [--accent "#7A2222"] [--motif none|globe|arch] [--series "STUDIES · 229"] \
    [--subtitle "…"] [--publisher-line "BRILL · 2023"] [--note-line "内部研究译本"]
auto-epublizer cover --workspace <ws> --remove
```

Rules that matter:

- **A source cover always wins.** With a confirmed `preprocessing/cover.json`, the generated
  image is never used, and an unconfirmed first-page image is never promoted to cover.
- **Build syncs, it does not create.** Without a registration, `build` adds no cover at all;
  with one, `build` writes `properties="cover-image"` + `<meta name="cover">` and re-renders
  only when the design digest changed (`auto_sync`).
- **No semantic guessing.** Missing subtitle/nationality/role stay empty or neutral; the CLI
  never slices sentences out of `description`.
- **CJK fonts are Noto Simplified Chinese only.** Covers and designed CJK text must use Noto Serif/Sans CJK SC; TTC files select the SC face. Source Han, Songti, SimSun, WenQuanYi, and other substitutes are rejected. Missing Latin serif or brush signature still degrade with an explicit notice (`doctor` exposes `cover-fonts`).

Full layout ratios, palettes, design-sheet schema and troubleshooting:
`skills/auto-epublizer/references/cover.md`.

## Unified terminology / knowledge store

A cross-workspace persistent terminology store and knowledge base (maintained by the agent
itself, avoiding repeated research and repeated arbitration). The directory defaults to
`~/Documents/auto-epublizer/` and is itself a **git repository**. The remote address is
**built into the software**:

- Default remote: `https://github.com/Misaka0x26FE/auto-epublizer-knowledge` — a **public**
  repository; the constant is `auto_common.config.DEFAULT_KNOWLEDGE_REMOTE`.
- That repository's content is licensed under
  **[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)**: anyone may subscribe
  read-only, reuse with attribution, and redistribute adaptations under the same license.
- Override order: `--remote` > `AUTO_EPUBLIZER_REMOTE` > `paths.knowledge_remote` > the
  default above (use this for a self-hosted store or a fork).

Because the address is built in, `knowledge init` configures the remote **without requiring
`--remote`**, which removes the "remote not found / each device configures its own" failure
mode. See `auto-epublizer knowledge --help`:

- `knowledge path` resolves the directory; `knowledge init [--remote URL] [--push]` creates
  the skeleton + git initialization;
- `knowledge export --workspace <ws>` seeds the same-language-pair confirmed terms into
  `preprocessing/terms.csv`;
- `knowledge import --workspace <ws>` merges the workspace `analysis/glossary.csv` into the
  unified store and auto-commits;
- `knowledge status` / `knowledge push` show statistics and push.

Read-only subscription (reuse without maintaining):

```bash
git clone https://github.com/Misaka0x26FE/auto-epublizer-knowledge.git
```

When the source language is `auto` (`publication.json.meta.language` not written back),
`import`/`export` require `--src-lang` to declare the source language explicitly, so the
unified store stays isolated per language pair.

## Configuration snapshot and resume

After `init` succeeds, this run's target-language configuration (`language.target`)
is snapshotted into `publication.json.config`; on resume the
snapshot is preferred, avoiding inconsistent results caused by configuration drift.

## Secrets

This project's configuration has no secret section whatsoever (the only LLM = the agent
itself; the agent's own credentials are unrelated to the CLI).
The only external credential is the optional `MINERU_API_KEY` environment variable (the
MinerU external parsing API), read only from the environment variable, and forbidden from
being written into configuration files, source, tests, or commits.
