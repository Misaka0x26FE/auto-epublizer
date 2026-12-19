<!-- i18n: source=qa.zh.md sha256=e3996865ea4cdea85d46bd096297e858f2c5fa259b524b79959d5f0635df7156 -->
> **English** | [中文](qa.zh.md)

# QA (epubcheck + unpack audit)

> For a quick troubleshooting and release-interpretation reference (full error-code / condition sets), see `references/invariants.md`.

The `qa` command performs structural QA (G4) on the finished EPUB and writes
`report.json`.

## Command

```bash
auto-epublizer completeness [--workspace <dir>] [--json]
auto-epublizer qa [--epub <path>] [--workspace <dir>] [--viewport] [--viewport-widths 320,360,390]
# completeness: source-integrity candidates + agent disposition manifest; exits 1 while open
# qa output: G4 audit: pass/fail; epubcheck errors: N; passed: true/false
# --viewport explicitly enables the Chromium narrow-viewport gate; a missing browser or failed process is an explicit error, never a pass.
```

## epubcheck

- Validate using the configured complete distribution JAR (default `~/.cache/epubcheck.jar`), retaining its adjacent `lib/` dependencies; never copy the JAR alone. A headless Java runtime is sufficient.
  Release requires a successful process exit and no ERROR/FATAL diagnostics. English diagnostics are selected for stable counts; startup failures and unrecognized nonzero exits still block, preserving the exit status and diagnostics.
- When the jar is missing, `available=False`, `ran=False`, `errors=-1`, `passed=False`
  (not verified ≠ qualified).
- Report `epubcheck.returncode` records the actual exit status, or null when no process ran; unknown never means zero. Old released reports without this evidence become stale and no longer count as released progress; rerun QA rather than editing historical release fields.

## Item-by-item unpack audit (offline, zero token)

Standard EPUB note acceptance is mandatory offline: independently verify current registration binding, complete content, note/reference semantics, targets, backlinks and resource identity, including zero-to-zero reconciliation for `inventory=none`. Only a current validated registration graph with the independent product-note gate executed in this run permits handing off legacy counts/mandatory-backlink checks; every finding from the new gate still blocks. Non-empty registration fields or visible `[^ref]` text alone are not evidence, and absent/stale registration keeps the legacy checks. No desktop is required. Reader GUI checks are conditional compatibility sampling; record "reader not tested" when unavailable and never infer universal popups (see `references/delivery.md`).

| Check | Failure code |
|---|---|
| not a zip | `E_NOT_EPUB` |
| mimetype not first / compressed / wrong content | `E_MIMETYPE_FIRST` / `E_MIMETYPE_STORED` / `E_MIMETYPE_CONTENT` |
| missing container.xml / OPF not declared | `E_NO_CONTAINER` / `E_CONTAINER_OPF` |
| OPF missing | `E_OPF_MISSING` |
| spine idref not in manifest | `E_SPINE_REF` |
| manifest href unresolvable | `E_MANIFEST_HREF` |
| nav link unresolvable | `E_NAV_HREF` |
| NCX content src unresolvable (dangling reference) | `E_NCX_HREF` |
| landmarks link unresolvable (dangling reference) | `E_LANDMARKS_HREF` |
| content document img src unresolvable (dangling media) | `E_IMG_SRC` |
| javascript:/data: URL injection | `E_UNSAFE_URL` |
| content document missing lang / h1 count not 1 | `W_NO_LANG` / `W_H1_COUNT` (warning) |
| heading level skip (h1→h3 etc.) | `E_HEADING_SKIP` (`data` carries the XHTML file, heading, `id` anchor, XHTML line and advice; no source line is invented when unmapped) |
| mixed Chinese/Latin full stops `。.`/`.。` (body, notes, bibliography, index) | `W_PUNCT_MIXED` (candidate; `data` carries unit/seq/note_id/block/context; code and `blockquote` are not body evidence, never auto-replaced) |
| HTML comment residue / markdown marker residue (`![` `**` `:::` `{.` `[^`) | `E_RESIDUE` / `W_RESIDUE` (error/warning) |
| Unconverted math delimiters `$$…$$` or a bare `$` on its own line (OCR display math, issue #65) | `W_RESIDUE` candidate; code/`pre`/MathML excluded, the agent verifies and removes the wrapper |
| DC metadata missing (creator/date/publisher/rights) | `W_META_INCOMPLETE` (warning) |
| internal anchor unresolvable (including footnote noteref→footnote) | `E_ANCHOR` |
| footnote aside missing backlink or backlink unresolvable | `E_FN_BACKLINK` |
| unregistered notes and note text left as ordinary paragraphs (`注 1.` / `[1]` / consecutive numbered paragraphs) | `E_FOOTNOTES_NOT_SEMANTIC` (error, blocks release) |
| consecutive numbered paragraphs may be an ordered list, not notes | `W_FOOTNOTES_AMBIGUOUS` (warning, non-blocking) |
| generated cover registered but the product has no cover-image | `E_COVER_RECORDED_MISSING` (error) |
| a registered note's superscript marker is invisible in the translation, or a registered back-note number is missing from the translated note set | `footnote_range` (G0 hard gate; advisory for toc/index) |
| printed TOC text and back-filled page numbers disagree | `E_PDF_TOC_MISMATCH` (fails under PDF strict) |
| a front TOC and a back TOC are both in the spine | `W_TOC_DUPLICATE` (warning) |
| theme contains a concrete font name/size / color | `E_THEME_FONT` / `E_THEME_COLOR` |
| cover properties and meta cross-verification fails | `E_COVER_META` |
| img alt empty or missing / poor format compatibility (.webp/.avif) | `W_IMG_NO_ALT` / `W_IMG_FORMAT` (warning) |
| image too large (>4000px) / too wide or tall (>5:1) / uncompressed (>2MB) | `W_IMG_LARGE` / `W_IMG_RATIO` / `W_IMG_UNCOMPRESSED` (warning) |
| EPUB total size over threshold (50MB) | `W_EPUB_SIZE` (warning) |
| Confirmed notes region may be unsegmented | `W_COLLECTED_NOTES_UNSEGMENTED` (warning candidate, nonblocking) |

### Collected-notes segmentation candidates (#46)

Production `qa` passes actual build inputs keyed by exact EPUB member path to
`audit_epub(notes_context=...)`: authoritative `kind=notes`, unit, Markdown and `input_path`.
Source conversion uses source only; translation builds select the actual translation/source
fallback per unit, never unrendered translations. Existing default API calls remain compatible;
without context, only explicit `epub:type=endnotes|footnotes|rearnotes` or
`role=doc-endnotes|doc-footnotes` collection regions are scanned. Filenames, whole-book numbers
and headings never establish notes identity.

Fixed conservative criteria (no new switches): a number shape is 1–3 ASCII digits followed by
`. `, not preceded by a word character or dot; MD `\.` also counts. Warn for imbalance when
whole-unit MD candidates ≥8 and ≥4× (nonempty p + independent li count), with a text block
containing ≥2 candidates; or for a confirmed-region text block ≥1000 characters with ≥2 candidates.
An li containing p or nested li is only a container, not double-counted. Independent li blocks
are checked too, so a one-item ol cannot hide flattened notes. One p per note is never required.
Fenced/inline code and actual code/pre literals are excluded. Explicit individual
footnote/endnote/rearnote nodes (and doc-footnote/doc-endnote) retain legitimate internal
paragraphs/lists under the independent N gate, not legacy segmentation guessing.

The finding uses existing `report.json.audit.findings`; nonempty `data` contains `file`, `unit`,
`input_path`, `scope`, `region_id`, `paragraph_count`, `list_item_count`,
`input_candidate_count`, `rendered_candidate_count`, `longest_paragraph_chars`,
`longest_list_item_chars`, `longest_block_chars`, `paragraph_indices`, `list_item_indices`,
per-paragraph `paragraphs` and per-item `list_items` (each `{index,chars,candidate_count}`),
`reasons` and `raw_evidence=structured/raw/`. The two index types are independently 1-based
across all p / li elements in the file; input count is null for a semantic region without
comparable whole-unit MD. Counts exclude code and the individual semantic notes above;
they are not verified note counts.

Long bibliographies/quotations can false-positive; short flattened text, nonnumeric/four-digit
labels, and legacy books without authoritative region semantics can be missed. The agent uses
file/paragraph indices to verify boundaries, continuations, content and reference positions
against `structured/raw/` and original pages, then completes canonical phase N per `notes.md`.
Never split automatically or substitute font size, capitalization, quotes or DP for semantic
judgement. This warning does not directly affect released; the independent N identity, content,
media, href/backlink hard gate is unchanged.

## Source integrity, semantic and real-render gates (2026-12-12)

These gates read current workspace and product bytes only. They call no LLM and never rewrite content.

| Gate | Hard failures | Candidates / limits |
|---|---|---|
| Source → structured | Source missing/outside workspace/unreadable/SHA mismatch; PDF missing raw pages, duplicate/gapped/out-of-range page numbers; unexplained `unresolved` rows in the line partition | `E_SOURCE_*`; `W_SOURCE_BLOCK_UNMATCHED`, `W_SOURCE_DUPLICATE_PAGE`, `W_OCR_SUSPECT`; running heads/page numbers count as approved noise only when `catalog.csv` explicitly marks them `excluded`/`absent` with a reason |
| Source-note inventory | Note evidence without `notes.json`; missing `note_candidates.jsonl`; omitted current candidates; undisposed/misbound candidates; `inventory=unverified` | No positive evidence stays unknown, never “verified no notes” |
| Source completeness | Empty/dash placeholder cells, placeholder image captions, image-only raw pages, numbered captions without a table; candidates without a manifest, open candidates, stale source hash, missing/escaping evidence | `completeness` candidates require agent source review; legitimate retention needs a reason and evidence |
| Index ↔ body/pages | Page-referencing index without `page_numbers.csv`; `policy=none` with page references; out-of-range product pages | Unmatched/duplicate/unresolved labels are candidates; original printed pages beyond PDF count only produce `W_INDEX_PAGE_ORIGINAL_UNMAPPED`, never a fixed-offset conversion |
| Semantic alignment | Ragged pipe-table row width `E_TABLE_RAGGED` | Duplicate targets/sources, long identical source/target and missing source numbers are locatable candidates, not a substitute for review |
| Product media | CMYK/four-component non-alpha, malformed or non-sRGB ICC, ICC channel mismatch, PNG/JPEG >8 bit or decode failure | WebP/AVIF/GIF/BMP decode failures remain warnings; pixel meaning still requires image reading |
| Narrow viewport | With explicit `--viewport`: overflow, out-of-frame elements, table overflow or CJK `<em>/<i>` at 320/360/390 CSS px | Without the flag, `viewport_checked=false`; no real-render acceptance is claimed |
| Derived PDF | `output/<slug>.pdf` lacks a sidecar manifest or disagrees with the current EPUB/manifest (`E_PDF_STALE`) | PDF TOC page accuracy belongs to `pdf-verify` strict checks |
| Generated cover | Record SHA, current design digest and packaged cover bytes disagree | A confirmed source cover or cover unit takes precedence; generated-cover checks never judge a source cover |

The matching `report.json` fields are `source_coverage`, `note_inventory`, `completeness`,
`index_audit`, `semantic_audit` and `viewport_*`; errors also appear in `audit.findings`. Use
`auto-epublizer evidence partition --workspace <dir> --json` for line-level source locations.

### Source completeness manifest

`auto-epublizer completeness --workspace <dir> --json` rescans current
structured/translation/raw bytes and never trusts an old manifest. A candidate means
“verify against the source”, not an automatic omission verdict. The agent records each item
in `preprocessing/completeness.json`:

```json
{
  "schema_version": 1,
  "source_sha256": "<publication.json.meta.source_sha256>",
  "items": [
    {
      "id": "<candidate id from completeness output>",
      "disposition": "fixed",
      "evidence": ["structured/body/ch01.md:12"]
    }
  ]
}
```

Dispositions: `fixed` (candidate disappeared), `retained_source_image` (source image retained;
requires `description`), `legitimate` (source-authored blank/dash; requires `reason`), and
`false_positive` (numbered hit is not a real table; requires `reason`). Every disposition needs
an existing workspace-relative evidence file, optionally with `:line`. A current candidate
cannot be marked `fixed`. A clean workspace with no candidates needs no manifest.

## Quality report `report.json`

```json
{"slug":"...","g4_audit":"pass","g4_epubcheck_errors":0,"passed":true,
 "audit":{"ok":true,"errors":0,"findings":[]},
 "epubcheck":{"available":true,"ran":true,"errors":0,"warnings":0}}
```

## Release conditions (G5)

- `g4_epubcheck_errors == 0` (epubcheck actually ran)
- `g4_audit == "pass"` (unpack audit zero error)
- Blocking G0 terminology hits cleared (`g0_terminology_open == 0`; evidence-registered
  `terminology_exempt` is excluded; see `translation.md`)
- G0 structural violations cleared (`g0_structure_open == 0`: **blocking** align/marker/
  footnote/heading/table/fidelity/language/length_review and explicitly blocking empty-target
  length flags; fidelity forward missing blocks and ordinary length ratios are
  advisory and not counted)
- Product note gate cleared (books with notes: `notes_findings == 0`; zero-to-zero when
  `inventory=none`)
  Source notes present in `structured/notes.json` or registered-form body references without
  `notes register` block the operation; a malformed inventory is an error, never “no notes”.
  Missing/omitted/undisposed source-note candidates also block.
- No errors from source-page/line coverage, index page policy, table row width, derived PDF
  or generated-cover consistency. When explicitly enabled, `viewport_ok=true`; otherwise no
  real-render acceptance is claimed.
- Source completeness `completeness.ok=true` and `completeness.counts.open=0`; otherwise
  `completeness_open`.
- Unresolved terminology conflicts cleared (`glossary_conflicts_open == 0`; if not
  cleared → `glossary_conflict_open` — go back to analysis/glossary_conflicts.jsonl,
  arbitrate and write back to glossary.csv, then rerun qa)
- Effective review issue set cleared: the `reviews/` ledger (`review/ledger.py`) reports
  `review_effective_open == 0`, `review_unknown == 0` and no `review_inconsistent`.
  A v2 `result.json` closes issues by scope/lineage plus itemized `closed_by`+`evidence` —
  a **local clean review closes no other scope**; legacy count-only records become
  `opaque:<review_id>:<n>` open items, and several legacy records are neither summed nor
  reduced to the latest (`review_unknown`). With no review records at all, the legacy
  `g2_confirmed == 0` / all revised counts remain the compatible rule
- Complete provenance (postprocessing-spec §5): `provenance_coverage ≈ 1.0` (null when
  there is no translation artifact, not applicable), `units_missing == 0`,
  `units_order_ok`, `media_lost == 0`, `toc_flat == false`,
  `inserts_missing_files == 0` (illustrations/tables/formulas traceable to the original
  location with the file present, pdf-content-spec §9)
- Finished-product presentation reconciliation cleared (delivery audit S1):
  `epub_media_missing == 0`, `epub_footnotes_missing == 0`, `align_md_drift == 0`,
  `epub_coverage ≈ 1.0` (actual product inclusion ↔ translation body/alignment)

> `qa released=True` only means all known contracts are green; **before delivery you must
> also execute the delivery-audit checklist in `references/delivery.md`** (independent
> reconciliation + manual spot-check + write the delivery record); only when both are
> done does it count as delivered.

> **Report freshness**: `report.json` records the `artifacts_digest` taken at generation
> time (source hash + each unit's structured/translation/align + note files + latest review
> result + product bytes). After the translation/alignment/review/notes or the product
> change, `status`/`status_all`/`ledger` mark the report stale (`report_stale`, progress
> downgraded to `built_not_released`); rerun `build`/`qa` to restore it. Re-running qa also
> rejects an old product that disagrees with the current artifacts (coverage/drift/note
> content reconciliation).

Creating, changing or removing `preprocessing/completeness.json` or
`preprocessing/terminology_exemptions.csv` also invalidates the digest. Historical released
fields are not rewritten, but status becomes stale /
`built_not_released`; rerun QA.

The same applies to `preprocessing/style_exemptions.csv`, `analysis/style.md`, and each
unit's `nav` switch. A historical `released=true` field alone does not establish freshness.

Body and note reconciliation are independent: source labels/ref_ids are not displayed
note numbers. Semantic noterefs and footnote/endnote content are excluded from body
coverage; the independent notes gate checks references, content, hrefs and backlinks.
Note text cannot supply adjacent lost prose. Literal code and ordinary mathematical
superscripts remain body content; body immediately after a heading cannot be skipped
with that heading. Preserve literal table `# 1` and inline-code `# comment`, not strip
them or declare them residue.

When `released` is False, look at `released_reason` to determine the cause:
`review_inconsistent` (missing parent, cycle, parent not earlier, input digest mismatch,
closure without evidence, inflated patched count) / `review_unknown` (inherited issue left
undisposed inside scope, or several legacy records awaiting re-registration) /
`unresolved_confirmed` (G2 confirmed but unrevised) / `structure_open` (includes empty or
missing alignment on registered units) / `notes_open` (product note gate not cleared for a
book with notes) / `completeness_open` (source-completeness candidates not closed) /
`audit_failed` /
`provenance_incomplete` (incomplete provenance: locate via the
E_UNIT_MISSING/E_UNIT_ORDER/E_MEDIA_LOST/E_MEDIA_ORDER/E_MEDIA_EPUB_LOST/E_FN_EPUB_LOST/E_EPUB_PARA_LOST/E_ALIGN_MD_DRIFT/
E_TOC_FLAT/E_TOC_MISMATCH/E_TOC_SOURCE_LOST/E_TOC_BROKEN_LINK/E_INSERT_MISSING_FILE/
E_INSERT_BAD_SOURCE entries in `provenance_findings`; entry order/depth/count/target identity
mismatches are E_TOC_MISMATCH, a lost source-only TOC entry is E_TOC_SOURCE_LOST, and a missing
target or fragment is E_TOC_BROKEN_LINK) /
`epubcheck_not_run` (missing jar, install the jar and rerun) / `epubcheck_errors`.
G0 **length-ratio** warnings are advisory clues and do not block release; **terminology
hits** (`g0_terminology_open`) are a release hard gate, and if not cleared →
`released_reason=terminology_open`.
`toc_missing` (facts source-TOC reconciliation) and `W_TOC_DEPTH` are warning clues and do
not block. TOC reconciliation uses source headings from `structured/` and align `src`; translated
publication titles are only a fallback. For legacy workspaces with localized structured titles,
ordered coverage is accepted only when unmatched top-level bookmarks and units are equal in count
and order and each structured title equals its publication title; an existing non-matching source
title never triggers the fallback.

Empty targets, unresolved copied-prose signals (`language`) and severe-short review signals
(`length_review`) block import and G5. Evidence-backed style exemptions remain visible as
advisories; see `translation.md`. The old ratio advisory is not wholesale promoted.

## Image labels and duplicate media

An empty `<img alt>` only emits `W_IMG_NO_ALT`; the builder no longer fills it with a filename,
so it cannot manufacture `E_CAPTION_FILENAME`.

`E_CAPTION_FILENAME` and `E_CAPTION_PLACEHOLDER` are errors for filename/placeholder image
alt text or a figure's own figcaption. Parsed XHTML supports either attribute quote style.
`W_IMAGE_DUPLICATE` groups repeated image references by package bytes, resolving paths
relative to each document, even for empty alt or distinct member names. This is a warning
for agent review, not authority to delete legitimate repeated ornaments. External/missing
resources remain the responsibility of the existing resource checks.
Pure numeric labels such as `1`, `1955` and `1.2` are not filename evidence and do not
trigger that error. Source/target languages and publication metadata also participate in
the report digest; changing gate inputs or product metadata requires rebuilding/rechecking.

## Inserts audit interpretation

When `raw/inserts/<id>.json` (illustration/table/formula description files,
pdf-content-spec §2) exists, provenance adds a four-code check (E-level enters the release
gate; W-level does not block, but supplement per translation.md "inserts completion" and
rerun):

| Code | Level | Meaning and handling |
|---|---|---|
| `E_INSERT_MISSING_FILE` | error | the media file that `source.file` points to is not on disk — rerun that unit's ingest (`preprocess`/`init`) or re-extract from the source PDF; confirm it was not accidentally deleted |
| `E_INSERT_BAD_SOURCE` | error | `source.page` is not a positive integer or `bbox` is invalid — the description file is corrupt; manually fix the source field of that `<id>.json` (check the page number/coordinates against the source PDF) |
| `W_INSERT_NO_DESC` | warning | `content_desc` is empty — the agent writes a content description from the source page per translation.md "inserts completion" |
| `W_INSERT_NO_LATEX` | warning | formula record `latex` is empty — the agent hand-writes LaTeX into it (locate the formula by bbox; the image is authoritative) |

The only count field persisted in report.json is `inserts_missing_files` (enters the
release gate); `inserts_total` / `inserts_no_desc` / `inserts_no_latex` exist only inside
the provenance result object and are not persisted — when a count is needed, tally the
`W_INSERT_NO_DESC` / `W_INSERT_NO_LATEX` entries in `provenance_findings` yourself.

## Troubleshooting

- `epubcheck errors: -1` → validation did not run; inspect messages for a missing JAR, Java or timeout. Extract the complete distribution, retain `lib/`, and point `qc.epubcheck.jar` at its JAR before retrying.
- A reported process exit status / `NoClassDefFoundError` → startup or validation failed, not zero errors. Check distribution dependencies and the original diagnostics; reinstalling the JRE or merely finding a JAR does not establish usability.
- `product does not exist` → `build` or `convert` first.
- Audit finds `W_H1_COUNT` → content-document heading hierarchy problem (each chapter
  should have exactly one h1).
- `E_ZIP_DUPLICATE` → duplicate zip entry names (hand-edited package/corrupt); rebuild
  from the translation, do not fix the product.
- `E_IMG_REMOTE` → image external link; download the image into raw/media/, change the
  translation to a local reference, and rebuild.
- `E_TOC_COVERAGE` → spine↔nav bidirectional coverage gap (chapter missing a nav entry /
  ghost nav entry); note that super-deep units removed by **TOC depth projection**
  (`output.nav_depth`) are an expected exemption and do not count as gaps; otherwise
  check that unit's translation md heading hierarchy and rebuild.
- `E_MEDIA_EPUB_LOST` → an image referenced by the translation did not make it into the
  product (silently dropped by build / rendering missing): check whether the file exists
  in `structured/raw/media/` and the `media_dropped` event in `events.jsonl`; add the
  file and rebuild.
- `E_FN_EPUB_LOST` → product footnote count inconsistent with the translation: check
  whether the `[^label]:` definitions in the translation md are complete and rebuild;
  `W_RESIDUE` indicating a literal `[^` residue means a definition is missing.
- `E_EPUB_PARA_LOST` → product is missing a translation paragraph (body probe
  `epub_coverage` < 1.0): locate `unit:paragraph` from the report, check the translation
  md against structured, and rebuild.
- `E_ALIGN_MD_DRIFT` → translation body inconsistent with the alignment (one side missing
  content), or block boundaries no longer match the `meta.align_structure` baseline
  registered by import (normalized full text equal, but paragraphs were merged/split/moved):
  check against align as authoritative, rewrite the md, and rerun `import` to register the
  baseline once split/merge is confirmed. Historical units without a baseline appear as
  `align_structure_unknown` (migration visibility, not a release blocker) and register on the
  first successful `import`.
- `E_SOURCE_PARTITION_UNRESOLVED` → a source line never entered structured: run `evidence partition`, restore it or record a reasoned excluded/absent row in `catalog.csv`; an empty catalog is not zero-gap evidence.
- `E_COMPLETENESS_MANIFEST_MISSING` / `E_COMPLETENESS_OPEN` → run `completeness --json`, repair candidates against the source, or record `retained_source_image`/`legitimate`/`false_positive` with evidence in `preprocessing/completeness.json`; disappeared candidates use `fixed`.
- `E_COMPLETENESS_SOURCE_STALE` / `E_COMPLETENESS_EVIDENCE` → the manifest source hash disagrees with the current source, or evidence is missing/escaping/out of range; fix the manifest and rerun.
- `E_NOTE_CANDIDATES_MISSING` / `E_NOTE_CANDIDATES_INCOMPLETE` → rerun `notes candidates`, dispose every row as note/not_note and complete stable identity binding.
- `E_INDEX_PAGE_POLICY_MISSING` → declare original/product/none, reason and mapping evidence in `preprocessing/page_numbers.csv`.
- `E_MEDIA_COLORSPACE` / `E_MEDIA_ICC` / `E_MEDIA_BIT_DEPTH` / `E_MEDIA_DECODE` → re-extract/convert to sRGB 8-bit and rebuild; never patch the EPUB directly.
- `E_PDF_STALE` → rerun `pdf` from the current EPUB to produce its sidecar manifest, then run `pdf-verify`.
- `E_VIEWPORT_*` → fix wrapping/table structure in content or remove unsafe book CSS; use non-italic CJK emphasis.
- `W_DELIVERY_AUDIT_MISSING` → all units built but no delivery record: perform the
  delivery audit per `references/delivery.md` and write `reviews/delivery-<ts>.md`.
- `W_REPAIR_UNRESOLVED` → semantic repair has an unresolved fix (status=unresolved in
  `preprocessing/repairs.jsonl`): fix it if possible and rerun qa; explain genuinely
  doubtful ones in the delivery record.
- `W_REPAIR_STALE_UNIT` → `repairs.jsonl` has rows whose unit was removed by a structure
  rebuild: historical `done` rows can be ignored; re-attach `unresolved` rows to a surviving
  unit. A warning only — it never aborts qa (issue #23).
- `W_NAMING` → product filename does not match the slug prefix; rename with `-o` or output as `<slug>.epub`.
- `W_STRUCT_MISSING` → structured/ source file missing (accidentally deleted); rerun that
  unit's ingest from the source file.
- `provenance_incomplete` →
  - `E_UNIT_MISSING`: spine missing a unit — check whether that unit's translation/source
    exists and whether it was skipped as an empty shell;
  - `E_MEDIA_LOST`/`E_MEDIA_ORDER`: the translation dropped an image or the image order
    changed — supplement against the `structured/` source text;
  - coverage < 1.0: read `coverage_missing` (`unit:block`) and `coverage_missing_details`
    from `report.json` / `qa --json`. Details contain unit, 1-based source body block,
    workspace-relative path, and a whitespace-collapsed preview of up to 30 characters.
    Text output shows the first five locations; JSON keeps every missing block. The block
    number is neither a file line nor an align seq. Conversion without alignment still
    has null coverage and empty lists, not a verified translation-coverage result;
  - `E_TOC_FLAT`: the source text has hierarchy (unit level chain or in-body sub-headings)
    but the TOC is flat — confirm the source unit `level` is registered (rerun init/preprocess);
    since 2026-09-29 in-unit sub-heading anchors participate in the expected-sequence reconciliation.
