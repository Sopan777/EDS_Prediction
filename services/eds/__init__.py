"""EDS report ingestion: reads spectra and particle metadata from uploaded reports.

- ``extractor``: entry point used by the views (PDF, Word, Excel, CSV, JSON).
- ``eds_extractor`` / ``eds_geometry`` / ``eds_pipeline``: table extraction from
  AZtec / Phenom PDF exports; ``docx_to_pdf`` converts Word reports (Word or LibreOffice).
- ``crin_report_parser`` / ``cri_report_parser``: document-order parsers for analyst
  reports (particle sites, labels); used for upload grouping and to build the historic
  training data.
- ``report_sites``: groups uploaded spectra by the analyst's particle sites.
"""
