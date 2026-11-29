# Review findings (design G.3 and exploration)

| # | Where | Finding | Disposition |
|---|---|---|---|
| R-1 | `database.py` | Hard-coded production DB path; tests wrote to `spectral_lab.db` | Fixed: `_db_path()` follows `settings.DATABASES`; `init_db()` not run at import under pytest; guard test |
| R-2 | `services/prediction/engine.py` | History id `hist-<ms>` could collide | Fixed: `hist-<ms>-<6 hex>`; test |
| R-3 | `rule_engine/component_scoring.py` | Used the global KB, so overrides were invisible | Fixed: `kb=` and `allowed_ids=` parameters |
| R-4 | `training/build_crin_historic_dataset.complaint_id` | `CRI.I.24-16` and `CRI.I.24-70` filed in the CRIN corpus get `CRIN.I.*` ids | Report only (regenerating CRIN artifacts is forbidden by 3.9). Flagged `R-4` in the workbook; the CRI builder reads those two reports in place under their CRI ids |
| R-5 | `apps/*/views.py` | `except Exception: pass` hid errors (UI-4) | Fixed in CRIN history, CRI history, results, analyze and predict-spectrum views |
| R-6 | `services/knowledge/kb.py` | Knowledge editor overwrote `materials.json` with no backup | Fixed: timestamped `.bak` before each write |
| R-7 | all APIs | `csrf_exempt`, no authentication | Report only. New rule and batch-run endpoints enforce CSRF |
| R-8 | `data_prep/phase1_prepare.py` | Quarantines shifted spectra instead of repairing | Not changed. `training/cri_row_cleaner.py` repairs them and feeds the CRI dataset; phase1 now stops with a clear message when its input is missing |
| R-9 | `real_data.py`, `derive_knowledge.py`, `validate_loco.py` | Tracebacks when `data/EDS Consolidation.xlsx` is missing | Fixed: "missing input" message, exit 2 |
| R-10 | `indirect_engine`, `isp`, `validation`, `backend/ingestion` | Reviewed (task 10.6). `indirect_engine/engine.py`, `isp/decode.py`, `isp/aggregation.py` and `validation/*` were read line by line. The remaining `isp` and `backend/ingestion` files were checked for error handling, divisions and file I/O only. Findings R-10a to R-10g follow | See below |
| R-10a | `validation/confusion_analysis.py` | `Optional` used in a signature but not imported (hidden by `from __future__ import annotations`; `typing.get_type_hints` would raise) | Fixed: import added; `tests/test_review_r10.py` |
| R-10b | `validation/leave_one_out.py` | Called "leave-one-out" but fingerprints and the KB are built from all spectra, so each test spectrum is in its own training data. Accuracy figures are optimistic | Report only. A true LOO needs per-spectrum fingerprint rebuilds, which changes the validation artifacts and is outside this spec. `training/validate_loco.py` is the held-out check |
| R-10c | `indirect_engine/engine.predict_indirect_particle` | The pooled mean divides each element by the number of spectra in which it was reported, not by all spectra, so elements seen in one spectrum are over-stated | Report only. Changing it alters indirect predictions (3.5); the effect is limited to multi-spectrum indirect particles |
| R-10d | `indirect_engine/engine._prepare_dual_basis_composition` | `float('inf')` passes the `> 0` check and enters the composition | Report only. Extraction never emits inf; low risk |
| R-10e | `isp/decode.decode_row` | Elements missing from `ATOMIC_Z` sort last (Z=999), so an "In" row containing one would shift values onto the wrong elements | Report only. The table covers every element in the 188 known spectra; add elements to `ATOMIC_Z` if new ones appear. Changing it risks 3.6 |
| R-10f | `backend/ingestion/eds_extractor.py` (text extraction fallback, lines ~129-141) | Both text extractors failing returns `""` silently, so the report shows "no tables" instead of an error | Report only. Output for valid PDFs is unchanged (3.6); logging would be a safe follow-up |
| R-10g | `backend/ingestion/docx_to_pdf.py` | Windows and Word only (COM); bare `except Exception: pass` around cleanup | Report only. Cleanup failures are intentionally ignored; no data effect |
| R-11 | `crin_lab.db` | Was 0 bytes: CRIN migrations never applied, so CRIN history and audit writes failed silently | Fixed by applying `crin 0001-0002` and `rules 0001` (backups in `backups/`) |
| R-12 | `rule_engine/normalize.ratio` | `OverflowError` for a ~1e-306 wt% reading (found by the Property 8 test) | Fixed: ratio treated as not evaluable |
| R-13 | `crin_engine/particle.py` | Within-class `share` and `probability` could equal 1.0 | Fixed: capped at 0.95 |
| R-14 | CRI rule engine | Abstains on spectra with only C, O and Fe (67 of 88 "Iron / plain carbon" particles): F1a evidence is 0 when Mn/Cr/Si are unmeasured | Not changed (deliberate abstention, 3.5). The `historic_model` engine classifies 66 of 88; choose it in the rule settings if wanted |
