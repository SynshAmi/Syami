# File formats

Status: **implemented (S7b)** · 2026-12-02 · Decision: [results.md D-058](results.md) · Related: D-012, D-019, D-034, D-037, D-050, D-051, D-054, D-055, E12, P-012

This is the format matrix: what Syami extracts, how, with what limits, and why the rest is left out. It began as the S7a audit (2026-12-02); §6 records how the implementation differs from that audit's recommendation.

**"Supported" means tested.** Every extension in §1 has extraction tests for success and failure, and passed `eval/run_format_check.py`: one file per extension through the real pipeline (isolated extraction, the real model loaded offline, search by a word unique to that file).

---

## 1. Content-indexed formats

| Group | Extensions | Reader | Since | Extracted | Not extracted |
|---|---|---|---|---|---|
| PDF | `.pdf` | pypdf | V1 base | text per page | scans (no OCR): `no_text_layer`; AES-encrypted: `encrypted` |
| Word | `.docx`, `.docm`, `.dotx`, `.dotm` | python-docx | `.docx` V1 base; variants S7b | paragraphs and tables in order, then headers and footers once | text boxes, content controls, comments, footnotes, macros |
| PowerPoint | `.pptx`, `.pptm`, `.ppsx`, `.ppsm`, `.potx`, `.potm` | python-pptx | `.pptx` V1 base; variants S7b | per slide: text boxes, grouped shapes, tables; speaker notes | charts, images, macros |
| Excel 2007+ | `.xlsx`, `.xlsm`, `.xltx`, `.xltm` | openpyxl (read-only, streaming) | S7b | every sheet (hidden too): rows of cell values; cached formula results; dates as ISO | number formats (0.25 stays 0.25), charts, comments, images, pivot caches, macros; formulas without a cached result |
| Excel 97-2003 | `.xls` | xlrd | S7b | as Excel 2007+; a `.xls` that is really a ZIP workbook or an HTML table export is read as one | as above |
| Delimited text | `.csv`, `.tsv` | standard library | S7b | rows; `.csv` delimiter detected among `,` `;` tab `\|`; any common encoding | — (an unparseable CSV is read as plain lines) |
| OpenDocument spreadsheet | `.ods`, `.ots` | standard library + defusedxml | S7b | rows of displayed cell text (number formats kept) | charts, comments, images |
| OpenDocument text | `.odt`, `.ott` | standard library + defusedxml | S7b | headings, paragraphs, lists, sections, text boxes, tables; footnotes after their paragraph; headers and footers once | comments, tracked deletions, tables of contents and other generated indexes |
| OpenDocument presentation | `.odp`, `.otp` | standard library + defusedxml | S7b | per slide: text boxes, shapes, tables; speaker notes | images |
| EPUB | `.epub` | standard library + defusedxml + Syami's HTML extractor | S7b | title and authors, then chapters in reading order | images; DRM-protected books: `encrypted` |
| HTML | `.html`, `.htm`, `.xhtml` | standard library | S4 (D-051) | title and visible text, alt text | scripts, styles |
| RTF | `.rtf` | standard library | S4 | body text | pictures, fields, headers and footers |
| Jupyter | `.ipynb` | standard library | S4 | markdown, code and raw cells | outputs |
| Email | `.eml` | standard library | S4 | Subject, From, To, Cc, Date, body | attachment content (names only) |
| Plain text | 105 extensions: notes and documentation (`.txt`, `.md`, `.rst`, `.adoc`, `.tex`, `.org`, `.rmd`, `.qmd`, `.mdx`), subtitles (`.srt`, `.vtt`), references (`.bib`), source code (incl. `.cu`, `.ino`, `.sol`, `.proto`, `.tf`, `.sv`, `.vhd`), configuration (`.json`, `.yaml`, `.toml`, `.ini`, `.xml`, ...) | Syami's text decoder | S4; 30 more in S7b | lines | binary content: `undecodable` |

The full lists are `domain/document.py` (`FORMAT_FAMILIES`, `TEXT_EXTENSIONS`). Secret-holding files (`.env`, keys) are excluded by default rules, not by this list.

### Spreadsheets: rows, headers and chunks

- **Units:** a sheet name, then one line per non-empty row with cells joined by ` | `. Empty cells inside a row are kept so values stay under their headers; trailing empty cells are dropped.
- **Chunks:** rows of one sheet are merged up to the target size (about 200 tokens). A chunk never spans two sheets.
  - Every chunk starts with the sheet name and the sheet's first row (usually the column headers), so a chunk from row 500 still says what its numbers are.
  - A header row longer than 40 % of the target is not repeated.
  - A CSV has no sheet name; its header row is repeated the same way.
- **Search evidence:** a result's passage shows the sheet name, header row and matching rows.

### Encrypted, damaged and empty files

| Case | Outcome |
|---|---|
| Password-protected Word, Excel, PowerPoint (all variants) | `metadata_only`, reason `encrypted`, not retried (before S7b: a failure, retried 5 times) |
| Encrypted `.xls`, OpenDocument, DRM'd EPUB, encrypted PDF | `encrypted` |
| Damaged, truncated or zero-byte ZIP-based file (Office, OpenDocument, EPUB) | failure, retried under P-010; listed as `metadata_only` (`extraction_failed`) meanwhile |
| EPUB whose spine names a missing chapter | failure: a book is never indexed with chapters missing |
| Zero-byte `.xls`, `.csv` or text file | `no_text` |
| Binary content in `.csv` or a text extension | `undecodable` |

Every file keeps its SQLite row, so it stays findable by name and metadata in all these cases.

---

## 2. Limits (P-012, provisional)

| Limit | Value | Reason recorded |
|---|---|---|
| File size | PDF, Word, Excel 2007+, OpenDocument, EPUB 200 MiB; PowerPoint 500 MiB; `.xls` 100 MiB; RTF, notebooks, email 50 MiB; text, HTML, CSV, TSV 20 MiB | `too_large` |
| ZIP archives (Office, OpenDocument, EPUB) | 10,000 members; 1 GiB unpacked; ratio 200:1 for members over 1 MiB; checked before anything is inflated | `decompression_limit` |
| XML part or EPUB chapter read whole | 64 MiB each | `decompression_limit` |
| Spreadsheet cells visited | 2,000,000 per file, counting empty cells inside rows; a forged sheet size is ignored | `cell_limit` |
| Extracted text | 3,000,000 characters per file | `text_limit` |
| Time | 120 s per file in the isolated extraction process | failure (`timeout`) |
| XML entity declarations | refused (defusedxml) | failure |

**No partial extraction.** A file that hits a limit has nothing indexed and records the limit; `content_indexed` always means the complete extractable text. The only exception is D-054: an unchanged file that was already indexed keeps its earlier complete extraction when a reprocess hits a limit, with the limit recorded.

---

## 3. Querying formats by type

The planner's type vocabulary is unchanged by S7b (D-058, D-055):

| Words | Extensions |
|---|---|
| "spreadsheet(s)" | `.xlsx`, `.xls`, `.csv` |
| "Excel" | `.xlsx`, `.xls` |
| "Word document", "docx" | `.docx`, `.doc` |
| "slides", "presentation", "PowerPoint" | `.pptx`, `.ppt` (D-012) |
| "PDF", "text file", "markdown", "notebook", "HTML", "python" | as before |

Every other extension is requested explicitly: `type:xlsm`, `type:ods`, `type:odt`, `type:ppsx`, `type:epub`, `type:tsv` (`ext:` is the same). A family's main extension stands for the family, so `type:xls` and `type:xlsx` both mean Excel workbooks.

Filenames: newly content-indexed files have a LanceDB filename row, so words of their names find them. Exact-filename queries (`report.xlsx`) are recognised for the extensions the vocabulary lists. A variant such as `deck.ppsx` is found through its filename row instead; `name:deck` finds it too.

---

## 4. Not content-indexed (name and metadata only)

| Format | Reason |
|---|---|
| `.doc`, `.ppt` (Office 97-2003) | No permissive, maintained, local reader: antiword and catdoc are GPL (D-034); LibreOffice and Apache Tika are external installs (Tika's Python client downloads a server); Office automation is excluded. A custom OLE parser (D-019) can only be validated against files saved by Office: that needs the owner's paired fixtures (D-037). **Next step:** the owner saves 2–4 documents as both `.doc` and `.docx` (and `.ppt`/`.pptx`); then a parser can be measured against E12. |
| `.msg` (Outlook) | extract-msg is GPL; a custom MAPI parser has the same validation problem as `.doc`. |
| `.xlsb` | The only readers are LGPL (pyxlsb) or native code (python-calamine), for a rare format. |
| Apple `.pages`, `.key`, `.numbers` | No maintained permissive reader (protobuf inside ZIP). |
| Images (OCR), archives, audio, video | Out of V1 (D-051). Since 2026-12-03: OCR of images and scanned PDFs is planned for M8 and visual search for M7 (D-066, ROADMAP.md); archives, audio and video stay deferred. |
| `.log` and other generated text | Usually large, generated and noisy; not added. |

---

## 5. Dependencies and setup

**Runtime** (pinned in `pyproject.toml` `constraint-dependencies` and `uv.lock`, D-038; all pure Python and permissive, D-034; approved by the owner on 2026-12-02, CODING_RULES §7):

| Package | Version | Licence | Used for |
|---|---|---|---|
| openpyxl | 3.1.5 | MIT | `.xlsx` family |
| et-xmlfile | 2.0.0 | MIT | openpyxl's dependency |
| xlrd | 2.0.2 | BSD | `.xls` |
| defusedxml | 0.7.1 | PSF | hardened XML parsing (OpenDocument, EPUB, and openpyxl automatically) |

Unchanged: pypdf (BSD-3), python-docx (MIT), python-pptx (MIT), lancedb, sentence-transformers.

**Dev only:**
- xlwt 1.3.0 (BSD) writes the `.xls` test fixtures (approved by the owner on 2026-12-02).
- The OpenDocument fixtures are written by hand from the ODF 1.2 specification. odfpy, proposed for them, was not approved: its package-level licence is ambiguous, and the modules used are LGPL-2.1-or-later only (D-058).
- Password-protected fixtures are committed (`tests/fixtures/encrypted/`, see its README).

**Setup:** see [SETUP.md](SETUP.md). `uv sync` installs everything; no format needs a network connection, an external program or Office. Every reader is offline code, and tests check this with all network calls blocked.

---

## 6. From the S7a audit to S7b

The audit recommended `.xlsx`/`.xlsm` and `.csv`/`.tsv`, optionally `.xls`, and deferred the rest. The owner then asked for broad V1 support. The implementation:
- **Added beyond the recommendation:**
  - OpenDocument text, spreadsheets and presentations, and EPUB. These needed only the standard library and defusedxml, and their structure is documented in public specifications (ODF 1.2, EPUB 3), so the deferral in D-051 was reversed (D-058). Their test fixtures are written from those specifications, not by an independent tool (§5), so evidence that files from other software are read correctly waits for the real-file E12 run.
  - The Word and PowerPoint macro, template and slideshow variants, through the existing readers.
  - Excel templates.
  - 30 plain-text extensions.
- **The audit's open choices, as settled in D-058** (working decisions, open to the owner's review):
  1. **Format set:** as in §1.
  2. **Readers:** openpyxl and xlrd (not python-calamine).
  3. **Large sheets:** all or nothing, with a cell limit.
  4. **Chunking:** header rows repeated per chunk.
  5. **Vocabulary:** unchanged.
  6. **Real-folder survey:** not done; no real files were read.
  7. **Lock files:** the `office_lock_files` default rule.
  8. **D-051 deferrals:** revised for OpenDocument and EPUB only.
- **Kept deferred:** legacy `.doc`/`.ppt` and `.msg`, for the reasons in §4.

**E12 status: partial.** Extraction matched the expected text exactly on generated fixtures for every format (100 % token recall on those). That does not satisfy E12: representative real files were not measured, because no real folders were read. The real-file run is an S9 task, now ROADMAP M9 (D-059); the choices it still needs are listed in results.md E12.
