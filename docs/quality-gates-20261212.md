<!-- i18n: source=quality-gates-20261212.zh.md sha256=49c0a63218fcfe66c8b7a9c6d304ef4cd373bee01c994b4b612e766df003945f -->
> **English** | [中文](quality-gates-20261212.zh.md)

# Product quality gates (2026-12-12)

This document maps Q01–Q20 from the work-root product-quality retrospective to executable
auto-epublizer handling, regression tests and remaining semantic boundaries. Gates read current
source, workspace and product bytes only: no LLM calls, no automatic translation rewrites and no
treatment of candidate counts as defect counts.

## 1. Issue → tool handling

| Q | Tool handling | Main codes / evidence | Still requires human review |
|---|---|---|---|
| Q01 | Source existence/workspace path/full SHA identity; page-referencing indexes must declare original/product/none with reason/mapping evidence | `E_SOURCE_MISSING`, `E_SOURCE_PATH`, `E_SOURCE_SHA_MISMATCH`, `E_INDEX_PAGE_POLICY_MISSING`, `E_INDEX_PAGE_POLICY` | Edition/version choice is semantic; record source evidence in README/global/audit |
| Q02 | Raw-page coverage + line partition; locate replacement/private-use/control characters | `E_SOURCE_PAGE_GAP`, `E_SOURCE_PARTITION_UNRESOLVED`, `W_OCR_SUSPECT` | Vertical order, ruby and OCR sound-alike errors still require source-page reading |
| Q03 | Occurrence-ordered source-line mapping across split/merged blocks; catalog approval for running heads/page numbers | `E_SOURCE_PARTITION_UNRESOLVED`, `evidence partition` | Legitimate header cleaning needs a reason, not blanket exemption |
| Q04 | Lost source lines block; identical long source/target, missing numbers and severe-short signals are aggregated per unit | `E_SOURCE_PARTITION_UNRESOLVED`, `W_ALIGN_IDENTICAL`, `W_ALIGN_NUMBER_MISMATCH` | Reviewers decide omission/mistranslation |
| Q05 | Same target for different sources, same source for different targets, duplicate page text | `W_ALIGN_DUPLICATE_TARGET`, `W_ALIGN_DUPLICATE_SOURCE`, `W_SOURCE_DUPLICATE_PAGE` | Legitimate repeated sentences/quotations may match |
| Q06 | Source-note evidence → candidate file → note graph; missing files, omitted candidates and undisposed rows block | `E_SOURCE_NOTES_UNREGISTERED`, `E_NOTE_CANDIDATES_*` | Actual source-note count still needs page-by-page inventory |
| Q07 | Existing `notes review` language candidates and per-item disposition; candidate completeness enters QA | `E_NOTE_CANDIDATES_UNDISPOSED`, `notes_review_open` | Fragments/OCR noise require source-page verification |
| Q08 | Index label ↔ normalized body matching; existing terminology conflict/exemption gates | `W_INDEX_LABEL_UNMATCHED`, `glossary_conflict_open` | Entity-level cross-chapter transliteration still needs a term/entity ledger |
| Q09 | Index page range/policy conflicts and unmatched labels; original printed pages are not force-converted against PDF count | `E_INDEX_PAGE_RANGE`, `E_INDEX_PAGE_POLICY*`, `W_INDEX_PAGE_ORIGINAL_UNMAPPED`, `W_INDEX_LABEL_UNMATCHED` | Two-column visual rows, inversion and original names require source review |
| Q10 | Existing residue checks and implicit raw-tag XHTML validation; new media/cover/viewport behavior has negative tests | `E_RESIDUE`/`W_RESIDUE`, `test_unbalanced_implicit_raw_tag_renders_as_text` | Explicit raw fences may span blocks; new syntax still needs a matching detector |
| Q11 | PDF extraction whitelist + drawing-state detection; source-independent media color/ICC/depth/decode gate | `E_MEDIA_COLORSPACE`, `E_MEDIA_ICC`, `E_MEDIA_BIT_DEPTH`, `E_MEDIA_DECODE` | Pixel meaning, wrong images and alt semantics still require image reading |
| Q12 | Real Chromium render at 320/360/390px; negative-offset CSS rejected at build; long-string/table fallbacks | `E_VIEWPORT_*`, book-CSS `ValueError` | 600/768px, 200% text and desktop-reader matrix remain unmeasured |
| Q13 | Generated-cover record SHA, design digest and packaged bytes agree | `E_COVER_RECORD_STALE`, `E_COVER_DESIGN_STALE`, `E_COVER_EPUB_MISMATCH` | Cover meaning, font legibility and visual quality still need inspection |
| Q14 | Derived-PDF sidecar manifest reconciles with current EPUB; stale products block | `E_PDF_STALE` | `pdf-verify` strict owns absolute TOC page accuracy |
| Q15 | Packer requires version notes; latest audit/README bind current source/EPUB SHA and version | Missing `VERSION_NOTES` fails; audit/README binding errors | Tags and batch registers still need the same version identity |
| Q16 | Newest reading log by mtime; exact unit IDs, range expansion, position/count, disposition and freshness | `_reading_rows` / `_reading_log` reject packing | A table cannot prove every paragraph was read; scope may not exceed records |
| Q17 | Every new gate has a negative fixture; pack/media/viewport/PDF/cover use real product chains | §3 below | Mechanical success is not semantic acceptance |
| Q18 | Ragged pipe-table rows block; source-line partition and existing column evidence | `E_TABLE_RAGGED`, `evidence partition` | Cross-page tables, two-column order and unit granularity still need specialist repair |
| Q19 | Audits bind current full SHA; reading coverage/freshness strengthened; old reports are not overwritten | Pack preflight errors, `E_PDF_STALE` | Review conclusions still need independent verification |
| Q20 | SHA-based inbox clearing; mandatory version notes; existing archive/check_tracked tools | `check_inbox.py`, pack rejection, `E_PDF_STALE` | Keep only the latest outbox batch through the archive plan |

## 2. Migration impact of new hard gates

The following gaps now **fail explicitly** on legacy workspaces. This is intended unexplained-gap
blocking, not a regression:

1. PDFs missing `structured/raw/page-*.json`, page-number gaps, or unexplained `unresolved` lines;
2. Note evidence without `notes.json` / `note_candidates.jsonl`, or a candidate file omitting current candidates;
3. Page-referencing indexes without `preprocessing/page_numbers.csv`;
4. CMYK, malformed ICC, excessive bit depth or PNG/JPEG decode failures in the product;
5. Overflow/CJK italics under explicit `qa --viewport`, or missing Chromium;
6. Derived PDF disagreement with the current EPUB/manifest;
7. Missing version notes, current audit/README SHA binding, reading coverage or freshness when packing.

Repair order: locate with `evidence partition` / `notes candidates` / `evidence index`, fix the
source layer or record reasoned catalog/page-policy decisions, then rebuild, reread, run
`qa --viewport`, `pdf-verify` and pack.

## 3. Regression and verification

```bash
uv run pytest -q
uv run ruff check src tests template/work-root/docs
uv run ruff format --check src tests template/work-root/docs
uv run pytest -q tests/test_source_coverage.py tests/test_note_inventory_gate.py \
  tests/test_index_audit.py tests/test_semantic_audit.py tests/test_media_quality.py \
  tests/test_viewport.py tests/test_pdf_stale.py tests/test_pdfdiagnostics.py tests/test_pdftoc.py \
  tests/test_cover.py tests/test_work_root_tools.py
```

Negative fixtures cover deleted raw pages, duplicate/invalid page numbers, lost source lines,
catalog-approved noise, OCR replacement characters, omitted/undisposed note candidates, index
range/policy failures, ragged tables, CMYK/ICC/depth/decode failures, narrow-viewport overflow/CJK
italics, stale PDFs, cover byte drift, missing version notes, stale audit/README, stale reading
logs and unit-ID substring false matches. Source-partition regressions also cover block-level
split/merge reflow, Unicode compatibility forms, soft hyphens and discretionary line-end
hyphens. PDF diagnostics cover Type3 font
metrics, hanging CJK closing punctuation, unique top-level disambiguation for duplicate flat-TOC
labels, and explicit original-page warnings for source-only `§` rows. Valid sRGB ICC fixtures
(desc/mluc) prevent false “malformed profile” failures. Semantic candidates are aggregated per unit
with a total and at most 20 samples, keeping row-level noise from overwhelming the report.

## 4. Local library verification (2026-12-12)

- Direct gates ran across 67 workspaces with `publication.json`: 50 source-coverage failures,
  58 note-candidate failures, 35 index failures and 4 semantic failures. These are concentrated
  in legacy workspaces with missing raw pages/line adjudication, missing or stale candidate files,
  undeclared index page policies and a small number of ragged tables: existing gaps exposed by
  the new contract.
- Media scan of 641 EPUBs (69 workspace products, 91 current outbox products, 481 archived
  products): **all 160 current delivery products pass**. Seven archived legacy products still
  match ICC/CMYK findings and remain historical evidence.
- All 10 workspace-derived PDFs explicitly fail the new freshness gate: six lack sidecar
  manifests, two reference old absolute paths, one differs from the current EPUB bytes and one
  uses the old manifest schema.
- Full `qa --viewport` runs on temporary copies: representative workspace A passes source/note/
  index/semantic gates and epubcheck, while the viewport gate reports 126 real legacy findings
  (93 CJK italics, 33 overflows). Workspace B passes the media rescan but is blocked for stale
  note candidates and a 320px wide-table overflow. Workspace C passes generated-cover
  consistency with no stale derived-PDF finding, while source-line and note-candidate gaps
  block release. Original workspaces were not modified.

## 5. Library remediation and open items (2026-12-12)

- **Indexes**: all 35 workspaces missing a page policy now declare
  `preprocessing/page_numbers.csv`, and every repeated `audit_index` returns `ok=true`.
  The Cambridge source PDF has no index, so it is recorded as `Index=absent`; its TOC drops
  the nonexistent index row and uses the nav-consistent “References” title. No index unit was
  invented.
- **Semantic tables**: ragged rows in Auschwitz, Industrialisation, Nazi ch07 and Stalinism
  were repaired from source and rebuilt; direct semantic audits return `ok=true`.
- **Derived PDFs**: all 10 were strictly regenerated from current EPUBs and pass
  `pdf-verify`; manifest schema, PDF/EPUB SHA, byte counts and page counts match. Tamozhennaya's
  80 source-only `§` rows retain printed page numbers, display `[原版页码]` in the product and
  emit `W_PDF_TOC_ORIGINAL_ONLY` rather than guessing a chapter-start page.
- **Note candidates**: all 58 missing/stale workspaces were regenerated. The remediation keeps
  2,363 non-note dispositions backed by unit type or raw page-number evidence. It withdraws
  393 candidates bound only by same-unit/same-label guesses, plus 4,410 non-note decisions based
  only on chapter/appendix/preface type. There remain 24,223 pending candidates with a per-item evidence
  ledger; 14,376 can be located to a raw line. Seventeen workspaces still lack
  `structured/notes.json`; note-graph mismatches are zero.
- **Source coverage**: exact mapping now covers block-level split/merge reflow, Unicode
  compatibility forms, soft hyphens and discretionary line-end hyphens, retaining the full
  destination-line range for one source line. Remaining rows still carry page/block/span
  evidence for source-page adjudication. Parliamentary Socialism has no raw-page evidence, and
  Slave Labor lacks raw pages 99–347; both remain explicit failures.

## 6. Boundaries

This layer turns “the agent remembered” into “recomputable, locatable and blocking”. It does not
prove the right edition was selected, every OCR character is correct, translation semantics are
faithful, two-column indexes are restored correctly or covers are attractive. Actual reading,
source-page verification and independent review remain mandatory. Candidates and warnings must
be disposed individually; clearing warnings is not content acceptance.
