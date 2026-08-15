## Blocked by
- Blocked by #70 (`ler_documento` provides the download and extraction pipeline)

## Problem Statement

Currently, the pipeline assumes all files downloaded from PNCP are PDFs. This causes severe issues when procurements upload ZIP files (e.g. bundling the Edital, TR, and spreadsheets together):

1. **Blind Extension:** `download_e_armazenar_arquivo()` saves the file with a fallback `.pdf` extension even if the binary is a ZIP file or another format.
2. **Extraction Failure:** `extrair_texto_pdf()` expects a valid PDF format. If it receives a ZIP saved as a `.pdf`, the extraction (via `pdfplumber`) will crash or fail entirely, yielding no text.
3. **No Batch Support:** The extraction pipeline only handles single PDFs, not archives of documents containing multiple procurement files.

## Expected Behavior

1. **Format Detection**: Detect the actual MIME type or magic bytes of the downloaded file. Do not blindly rely on or append `.pdf`.
2. **ZIP Extraction**: If a ZIP is detected, safely extract and flatten its contents. Register the extracted documents into the candidate's file list with appropriate `nome_arquivo` and `source_type` routing (ADR-002, ADR-005).
3. **Graceful Fallback**: If an extracted file cannot be text-extracted or is unsupported, mark as unreadable with `valores_encontrados=False` and explanatory log rather than crashing the pipeline.

## Implementation Details

1. **MIME Detection via Magic Bytes:**
   - Detect true file format using magic bytes / file signatures (e.g., `%PDF-` `0x25 0x50 0x44 0x46` for PDF, `PK\x03\x04` for ZIP) either using `python-magic` or manual header inspections to ensure cross-platform compatibility without heavy native dependency requirements.
   - Detect mislabeled extensions (e.g., ZIP saved with a `.pdf` extension) and correct/route accordingly.

2. **ZIP Extraction & Flattening:**
   - Unzip archives safely using Python's `zipfile` module.
   - Flatten directory hierarchies to avoid nested path issues.
   - Limit extraction depth (handle nested ZIPs up to max depth 2) and file count (cap at max 20 files per archive) to prevent zip-bomb / unbounded expansion.
   - Detect format/MIME type for each individual extracted file.

3. **File Routing & Metadata Registration:**
   - Route each extracted file with proper `source_type` and sanitized `nome_arquivo`.
   - Maintain linkage to parent archive / PNCP candidate context so downstream skills (`ler_documento`) can reference them seamlessly.

4. **Graceful Fallback & Error Handling:**
   - For password-protected, encrypted, or corrupted ZIPs, log a descriptive warning and return a structured extraction error without crashing.
   - Handle unsupported binary formats (images, audio) and tabular/office formats (DOCX, XLSX) gracefully (skip with warning or route to specialized parser if available).

## Affected Files
- `backend/app/services/ingestion.py` (`download_e_armazenar_arquivo`)
- `backend/app/services/pdf_extraction.py`
- `backend/app/services/zip_extraction.py` (or new helper module if appropriate)
- `backend/app/core/tools.py` (`ler_documento` integration)

## Edge Cases

- **Non-PDF files in ZIP:** ZIP contains spreadsheets (XLSX), Word documents (DOCX), images (PNG/JPG), or audio files. Pipeline must handle gracefully (skip unsupported files with clear logging).
- **Password-protected ZIPs:** Archive requires a password / is encrypted (`zipfile.BadZipFile` or `RuntimeError: File is encrypted`). Must return a clear, structured error.
- **Corrupted ZIPs:** Truncated download or invalid ZIP headers. Must catch extraction exceptions and return a clear error.
- **Nested ZIPs:** ZIP contains another ZIP. Recursively extract up to maximum recursion depth 2.
- **Archive bombing / Massive file count:** ZIP contains hundreds of files. Impose a hard ceiling (e.g., maximum 20 files per ZIP) and ignore/log remainder.
- **Wrong file extension:** File is downloaded with a `.pdf` extension or header from PNCP, but header signature is actually a ZIP (or vice versa). Detect real type by magic bytes and re-route.

## Test Plan

1. **Unit Tests for MIME Detection:**
   - Test detecting valid PDF (`%PDF-`), valid ZIP (`PK\x03\x04`), and unknown binaries.
   - Test detecting ZIP files renamed to `.pdf`.
2. **Unit Tests for ZIP Extraction:**
   - Test extraction of standard ZIP containing single and multiple PDFs.
   - Test nested ZIP extraction up to depth 2.
   - Test extraction limit enforcement (e.g. ZIP with 30 files extracts top 20 and logs warning).
   - Test password-protected ZIP error handling.
   - Test corrupted ZIP error handling.
   - Test ZIP containing mixed files (PDF, DOCX, XLSX, images).
3. **Integration Tests with Pipeline:**
   - Test end-to-end download + extraction + routing in `download_e_armazenar_arquivo` / `ler_documento`.

## Acceptance Criteria

- [ ] MIME type detected from magic bytes, not file extension
- [ ] ZIP files extracted and contents flattened
- [ ] Each extracted file gets proper `source_type` routing
- [ ] Non-PDF files in ZIP handled gracefully (skip or convert)
- [ ] Password-protected ZIPs return clear error
- [ ] Corrupted ZIPs return clear error
- [ ] Nested ZIPs handled (max depth 2)
- [ ] Extraction limit (max 20 files per ZIP)
- [ ] Wrong-extension files detected and re-routed
- [ ] Existing tests pass
- [ ] New tests for all edge cases
