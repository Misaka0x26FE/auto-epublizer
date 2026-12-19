<!-- i18n: source=delivery.zh.md sha256=ce5deb50d5a6d31a9199cd92196381d0d59d0976bc65c2c5f94eecfe69a359ab -->
> **English** | [中文](delivery.zh.md)

# Delivery (delivery audit: mandatory full validation after qa and before delivery)

> **Positioning**: `qa` passing only means all **known contracts** are green. This
> checklist requires you to independently perform a full
> "source citation ↔ product inclusion" reconciliation and manual spot-check before
> delivery, preventing "gaps the tools did not catch" from reaching the product. Real
> case: in the *History of Russian Railways* translation task the tool QA fully passed,
> but the product included only 34 of 72 cited images — the root cause was that the
> translation body dropped image segments while tool conservation only checked the
> alignment (align).

## When to execute

After `qa` returns `released=True` and before handing the product to the user/distribution.
**Mandatory**, cannot be skipped (small books may compress the sampling volume of steps
2–4, but not omit it).

## 0. Prerequisite: refresh facts

```bash
auto-epublizer preprocess          # idempotently refresh facts (reconcile against current artifacts, not an old snapshot)
auto-epublizer completeness --json # all source-table/image-placeholder/image-only/empty-cell candidates closed
auto-epublizer qa                  # confirm released=True; released_reason=ok
auto-epublizer qa --viewport       # explicitly run the 320/360/390px Chromium gate; missing browser fails
```

## 1. Tool reconciliation review (read report.json)

| Field | Requirement |
|---|---|
| `released` / `released_reason` | True / ok |
| `epubcheck.ran` / `epubcheck.returncode` / `epubcheck.errors` | true / actual process value 0 / 0 |
| `epub_coverage` | ≈ 1.0 (product paragraph probe; null when there is no probe) |
| `epub_media_missing` / `epub_footnotes_missing` | 0 |
| `align_md_drift` | 0 (translation body consistent with alignment) |
| `g0_terminology_open` / `g0_structure_open` | 0 / 0 |
| `glossary_conflicts_open` / `catalog_unresolved_open` | 0 / 0 |
| `source_coverage` / `note_inventory` / `completeness` / `index_audit` / `semantic_audit` | no errors; verify every candidate against source; `completeness.counts.open=0` |
| `viewport_checked` / `viewport_ok` | true / true when explicitly run; never claim render acceptance otherwise |
| `W_INSERT_NO_DESC` / `W_REPAIR_UNRESOLVED` / `W_REPAIR_STALE_UNIT` / `W_DELIVERY_AUDIT_MISSING` | review and handle item by item (see §4) |

Error-level provenance findings (`provenance_findings`) must be cleared; warnings are
interpreted item by item.

A jar's presence, Java process startup, or a legacy `ran` field cannot prove EPUBCheck passed. Keep the complete distribution's `lib` beside the jar; headless Java is sufficient, with no GUI required. `report.epubcheck.returncode` must record the actual process exit value, or `null` when not executed; never guess 0 for an unknown result. Process failure or FATAL must not release as zero errors. Legacy released reports missing the field or reliable success evidence do not establish current compliance: `status` marks them stale; rerun `qa`, never hand-edit the old `released` value. An existing `digest_missing` reason takes priority; otherwise the stale reason for such legacy reports is `epubcheck_unverified`.

Standard EPUB note acceptance is mandatory and independent of a desktop: verify current registration binding, `noteref`/`footnote`/`endnote` semantics, complete note content, every reference target and backlink, and packaged resource identity through the independent notes gate and offline ZIP/XML reconciliation. Do not replace this with legacy marker counts or a reader screenshot; a registered empty note graph also requires zero-to-zero reconciliation.

## 2. Unpack sampling (first/middle/last + high-risk chapters: image/table/footnote/multilingual dense)

First unpack the product:

```bash
mkdir -p /tmp/epub-check && cd /tmp/epub-check && unzip -o <slug>.epub
```

- **Body probe**: pick 3–5 representative sentences from the translation and grep each
  one in `OEBPS/*.xhtml` for a hit (the tool already reconciles everything; this step is
  a **second safeguard** against the tool itself being misaligned);
- **Images**: reconcile package resource identities and reference locations (reused images
  need not have equal file/reference counts); then **look at 2–3 images** to confirm content
  matches the surrounding position — preventing "the image is there but misplaced/wrong";
- **Notes**: independently reconcile all registered note content against complete package
  notes; manual samples cover first/middle/last and risky page boundaries, listing IDs,
  denominator and selection rationale. Empty strings and truncated substrings do not pass.
- **TOC**: inspect each label/target/hierarchy against real source sections, separating
  subheadings, cover exclusions, nav=no and landmarks; a count equality is not sufficient.

## 3. Manual checks

- Cover: `cover-image` points to the correct image, no cropping anomaly; generated covers also require record SHA, design digest and packaged bytes to agree;
- Narrow viewport: `qa --viewport` has zero overflow/table overflow/CJK italics; fix wide tables and long URLs in content, not with negative margins;
- Metadata: `dc:title/creator/translator/language` vs the copyright page (already written
  back via `meta` during preprocessing; recheck here);
- landmarks: frontmatter/bodymatter/backmatter point to existing documents.

## 4. inserts description and open items

- An empty `content_desc` in `raw/inserts/<id>.json` (`W_INSERT_NO_DESC`) affects the EPUB
  image alt: fill in item by item, or state "explicitly accepted" and the reason in the
  delivery record (decorative images are acceptable);
- `W_REPAIR_UNRESOLVED` (unresolved semantic-repair fixes) interpreted item by item: fix
  what can be fixed; record genuinely doubtful ones in the delivery record.
- `W_REPAIR_STALE_UNIT` (`repairs.jsonl` rows for units removed by a structure rebuild):
  historical `done` rows are harmless; re-attach `unresolved` rows to a surviving unit.

## 5. Reader compatibility spot-check (conditional, non-blocking)

When a desktop and target reader are available, use Foliate / Apple Books / a phone reader to inspect first/middle/last: TOC targets, note navigation and return position, image rendering, and any popup behavior. Record reader/version and actual observations. Reader implementation and user settings determine popups; standard EPUB semantics do not guarantee them in every reader.

Without a desktop/reader, record **reader not tested** with the reason; do not block standard delivery or claim GUI compatibility. The mandatory offline content, links/backlinks, resources, registration, notes gate, epubcheck, and independent reconciliation checks still apply.

## 6. Repair loop (when a defect is found)

```text
defect found → locate (source text structured / translation translation / build)
  → repair (text defects go through semantic repair repairs.jsonl for traceability; boundary/structure goes through restructure)
  → import (validate + advance state) → g0 → build → qa → return to step 0 of this checklist and rerun
```

- After repairing the translation body you must re-`import` (an md↔align inconsistency
  blocks it);
- After a repair you must **rerun the entire reconciliation + sampling**, not only verify
  the one place that was fixed.

## 7. Delivery record (mandatory)

Actual reading must be complete before writing the record: `reviews/**/reading-log.md` records
positions/block or sentence counts plus findings and disposition per unit; reread after repairs,
and read after the final structured/translation/EPUB changes. `scope:"full"` may not exceed
recorded coverage; for >10 units follow G1 sampling and read high-risk chapters in full.
The packer selects the newest log by mtime and rejects substring unit matches, missing
positions/dispositions and stale logs.

Write `reviews/delivery-<YYYYMMDD-HHMMSS>.md` (once this file exists, qa no longer warns
`W_DELIVERY_AUDIT_MISSING`):

```markdown
# Delivery audit <YYYYMMDD-HHMMSS>

- artifacts_digest: `<copy artifacts_digest from the current report.json>`

- Audit target: <slug>.epub (qa released, reason=ok); facts refresh time …
- Tool reconciliation: epub_coverage=…; epub_media_missing=0; epub_footnotes_missing=0; align_md_drift=0
- Sampled chapters: <list of first/middle/last/high-risk chapters>
- [ ] Body probe N/N hits
- [ ] Image semantic spot-check M images correct (list them)
- [ ] All note content reconciled; manual sample IDs/scope/denominator/rationale/results (or verified zero-to-zero)
- [ ] TOC/cover/metadata check (conclusion)
- [ ] inserts desc empty-value handling: fill in X / explicitly accept Y (reason)
- Mandatory offline notes gate: registration/semantics/content/links/backlinks/resources (result)
- Reader compatibility: <reader/version and observed behavior, or "reader not tested: no desktop/reader">
- Findings and handling: (defect → root cause → fix → re-verify; or "none")
- Repair loop rounds: 0 (or N)
- Artifact list and sync: local/backup/cloud/repository (byte-check result)
- Check mode: mark each check redo/reuse; reuse requires unchanged input digest and checking rules
- Source identity: full actual source/ sha256 vs registered identity; missing external sources/ is unknown, not a three-way match
- Product identity: current full EPUB sha256, byte count, version (vMAJOR.MINOR.PATCH) and change level/reason
- Version consistency: README, delivery audit, MANIFEST and git tag use the same version identity
- Mechanical green is not content acceptance: state verified scope, unknowns and remaining manual review
```

Custom audit/index-repair tools must follow the [evidence and safe-repair contract](quality-evidence.md).
Unexecuted checks remain unknown/manual, never pre-checked. H1 hits, token bags and TOC counts
cannot stand in for content acceptance.

After all applicable delivery checks pass, add `- delivery_result: pass` on its own line.
`status --json` uses that line and the current report digest to identify the audit record.
If the record belongs to an earlier report or QA has withheld release, status still points to verification or repair.

## 8. Artifact sync and distribution

Per `references/publishing.md`: product checklist + byte verification of distributed
copies (all copies updated: local `output/`, backup, cloud/repository, etc.); update the
distribution notes and version record.

When delivering a print PDF: the PDF and `<pdf>.manifest.json` are **derived artifacts**
outside the EPUB `qa` digest. Use `pdf-verify --pdf <path> --json` to reconcile the source
EPUB/PDF hashes, page count and parameters, and record `pdf.sha256` in the delivery record.
After an EPUB rebuild, a stale PDF/manifest is blocked by `qa` as `E_PDF_STALE`. A corrupt
manifest, missing source or changed PDF must fail; "the EPUB still builds" is not a substitute
for derived-artifact reconciliation.

## 9. Distilling experience

**Reusable criteria** found during delivery (not just this book's special case) go into
`lessons/` (the three-part criterion/handling/verification form) and are cross-referenced
in the delivery record; plan-level verification context is written back to the
corresponding `docs/plans/` document.

## Common misconceptions

- **Trusting only tool QA**: tools validate the contracts they know (align conservation /
  structural audit); the translation body that build actually consumes and the product
  inclusion must be independently reconciled (this round is now automated, sampling is the
  second safeguard);
- **Treating facts as live**: facts is a snapshot; after rebuild/re-split/repair, first
  `preprocess` to refresh before reconciling;
- **Verifying only the fixed point**: a repair introduces new inconsistencies
  (state/artifacts/distribution), so a full re-verification is required.
