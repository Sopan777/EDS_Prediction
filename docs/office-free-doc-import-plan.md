# Implementation plan: read `.doc` reports without Microsoft Word or LibreOffice

Status: plan only, not implemented.

## Goal

Remove the dependency on Microsoft Word (COM automation through `pywin32`) and LibreOffice
(`soffice`) from Dhatu Bodh EDAX. Every supported report format should be readable with
pure-Python packages from PyPI, on Windows, Linux and in the Render container, without
installing an office suite.

## Where Office is used today

| Input | Current path | Needs Office? |
|---|---|---|
| `.docx` uploads | Read natively with `zipfile` + XML (`services/eds/extractor.py`) | No |
| `.pdf` uploads | PyMuPDF (`services/eds/eds_geometry.py`, `eds_pipeline.py`) | No |
| `.doc` uploads (Word 97-2003 binary) | `resolve_to_pdf()` -> `docx_to_pdf.convert_file()` (Word COM or LibreOffice), then the PDF parser | **Yes** |
| Rebuilding the training data | `training/convert_doc_to_docx.ps1` (Word COM) converts the raw `.doc` reports into `data/crin_reports_docx/` and `data/cri_reports_docx/` | **Yes** (Word, Windows only) |
| `services/eds/docx_to_pdf.py` command-line tool | Batch conversion to PDF | Yes; used by the app only for the `.doc` path above |
| Render image (`deploy/render`) | Dockerfile installs `libreoffice-writer` and `fonts-liberation` | Yes (several hundred MB) |
| `requirements.txt` | `pywin32` on Windows | Yes |

The only real Office dependency is the legacy binary `.doc` format. Removing it requires a
`.doc` reader; nothing else in the application needs Word or LibreOffice.

## Chosen approach

Read `.doc` files directly in Python:

- **`olefile`** (pure Python, BSD licence, on PyPI) opens the OLE2 compound-file container.
- A small **Word binary text reader** in the project extracts paragraphs and tables from the
  `WordDocument` stream. The format is publicly documented by Microsoft ([MS-DOC]).

The reader produces the same paragraph and table structure that the `.docx` code already
consumes, so spectrum-table detection, particle-site grouping, labels and location handling
stay unchanged.

### Alternatives considered and rejected

| Option | Why not |
|---|---|
| `antiword` / `catdoc` command-line tools | External binaries, not easily available on Windows; weak table output |
| Apache Tika | Needs a Java runtime, heavier than LibreOffice |
| Ask analysts to save as `.docx` | Shifts work to users; the historic corpus is still `.doc` |
| Keep LibreOffice only in the container | Still a large install and a second code path to maintain |

## Steps

### Step 1 - Binary `.doc` reader

New module `services/eds/doc_binary.py` (about 400-600 lines).

1. Open the file with `olefile`; read the `WordDocument` stream and the table stream
   (`0Table` or `1Table`, chosen by the FIB flag).
2. Parse the FIB (file information block) to find the piece table (CLX) and the length of
   each text story: main body, headers, footnotes and text boxes.
3. Rebuild the text from the pieces. Each piece is either 8-bit cp1252 ("compressed") or
   UTF-16LE.
4. Rebuild tables from Word's cell and row-end markers (character `\x07`, together with the
   paragraph properties that mark the end of a table row). Remove field codes and keep only
   the displayed field results.
5. Read the **text-box story** as well. AZtec exports often place the spectrum tables and the
   "Site: Site of Interest N" captions in text boxes, and the particle grouping depends on them.
6. Return an ordered list of blocks (`paragraph` with text, or `table` with rows of cells) in
   document order.
7. Detect unsupported inputs and raise a clear `ValueError` instead of crashing:
   - encrypted or password-protected files;
   - Word 6/95 files (format version number in the FIB);
   - RTF or HTML files saved with a `.doc` extension (detected from the first bytes). RTF could
     later be routed to a small RTF reader; HTML to the standard-library parser.

### Step 2 - Connect the reader to the existing parsers

Two options:

- **(a) Synthetic `.docx` (preferred first).** Write the blocks as a minimal
  `word/document.xml` (`w:p`, `w:tbl`, `w:tr`, `w:tc`) inside an in-memory `.docx`. The
  existing code (`_extract_spectra_from_docx_bytes`, `crin_report_parser.parse_report`,
  `report_sites.apply_report_sites`) runs unchanged.
- **(b) Shared block model.** Refactor the `.docx` parsers to accept the same block list
  directly. Only needed if text-box ordering makes option (a) unreliable.

Then route `.doc` in `services/eds/extractor.py`, `eds_extractor.py` and `eds_geometry.py` to
the new reader instead of `resolve_to_pdf()`.

### Step 3 - Validate against Word's own conversions

Every historic raw report has already been converted once by Word into
`data/crin_reports_docx/` (382 files) and `data/cri_reports_docx/` (514 Word files plus 13 PDFs).
These conversions are the reference:

1. For each raw `.doc`, compare the new reader's result with the extraction from Word's
   `.docx`: number of spectra, element values (within 0.01 wt%), particle grouping, chemistry
   and source labels, location.
2. Rebuild `data/historic/crin_sites.csv`, `crin_spectra.jsonl` and the CRI equivalents
   directly from the `.doc` files, and diff them against the current datasets.
3. Re-run the complaint-grouped cross-validation. Required: CRIN family 0.896 and component
   hit@3 0.940; CRI family 0.879 and component hit@3 0.875 (no metric lower than today).
4. Acceptance target: at least 99 % of files give identical results. Every other file is listed
   with the reason (for example encrypted or Word 6 format).

The comparison script is a development tool; it reads customer data and must not be committed
with any of that data.

### Step 4 - Tests

Use synthetic data only; no customer reports in the repository.

- Small `.doc` fixtures created once and committed under `tests/data/doc/`: a plain table, a
  table inside a text box, 8-bit and UTF-16 text, a report with several particles, and an
  encrypted file to check the error message.
- Unit tests for the piece-table and table reconstruction.
- Upload tests for `.doc` on `/api/extract`, `/api/analyze`, `/api/crin/extract` and
  `/api/crin/analyze`, including the existing `tests/test_crin_word_extraction.py`
  (`data/reports/CRIN_23_78.doc`).
- The release checks in `tests/test_preservation.py` (extraction snapshot, prediction
  snapshots, API contract) must stay green.
- A test that fails if `win32com`, `soffice` or `libreoffice` is referenced by application code.

### Step 5 - Remove the Office dependencies

- `services/eds/extractor.py`: delete the `.doc` -> PDF branch; `resolve_to_pdf()` keeps
  handling PDFs only.
- `services/eds/docx_to_pdf.py`: move to the `archive/development` branch, or keep it as an
  optional command-line tool clearly marked as not used by the application.
- `training/convert_doc_to_docx.ps1`: replace with `python training/convert_doc_reports.py`,
  or let the dataset builders read `.doc` directly so the `*_reports_docx` folders are no longer
  needed.
- `requirements.txt`: remove `pywin32`, add `olefile`.
- `deploy/render` Dockerfile: remove `libreoffice-writer` and `fonts-liberation`; the image no
  longer needs a writable home directory for LibreOffice.
- Documentation: update `README.md`, `docs/setup.md` and `docs/bosch-security.md` (they list
  Word or LibreOffice as optional requirements).

### Step 6 - Rollout

1. Implement on a feature branch from `main`; open a pull request with the Step 3 corpus report.
2. After merge, merge `main` into `security/bosch-sso`.
3. Update `deploy/render` (Dockerfile change).
4. Keep the old converter selectable behind a setting for one release in case a rare file fails;
   remove it once the corpus comparison and real use show no failures.

## Risks

| Risk | Mitigation |
|---|---|
| Text-box content comes out in a different order than Word shows, breaking particle-site grouping | Measured on all historic reports in Step 3; switch to option (b) and use the text-box anchor positions |
| "Fast-saved" or otherwise unusual `.doc` files | The piece table covers fast saves; anything else gets a clear error and appears in the corpus report |
| Word 6/95 or encrypted files | Detected and rejected with a message asking for a `.docx` re-save |
| Tables stored as images (scanned reports) | Not readable today either; out of scope |
| A regression in extraction or scoring | Release checks plus the cross-validation floors in Step 3 |

## Effort

| Part | Estimate |
|---|---|
| Reader (Step 1) | 2-3 days |
| Integration and tests (Steps 2 and 4) | 1-2 days |
| Corpus comparison and fixes (Step 3) | 1-2 days |
| Removing dependencies and updating docs (Step 5) | half a day |
| **Total** | **about one working week** |

The main uncertainty is how text boxes appear in the AZtec `.doc` exports; the Step 3 corpus
comparison settles it early, so do that comparison right after a first version of the reader.

## Definition of done

- No application code, requirement or container image needs Word, LibreOffice or `pywin32`.
- `.doc`, `.docx`, `.pdf`, Excel, CSV and JSON uploads work on Windows and Linux.
- At least 99 % of historic `.doc` reports extract identically to Word's conversion; the rest are
  listed with reasons.
- Cross-validation metrics are not lower than today; all tests pass.
