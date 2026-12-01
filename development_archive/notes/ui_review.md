# UI review log

Found by reading the scripts and templates and by `tests/test_ui_smoke.py`
(every CRI and CRIN route, with and without seeded history) and
`tests/js/*.test.mjs` (scripts run in a DOM stub). No headless browser is
installed, so the DevTools checklist at the end is manual.

| # | Route / file | Symptom | Cause | Fix |
|---|---|---|---|---|
| UI-1 | `/analyzer/results/` | A CRIN analysis showed on the CRI results page | `results.js` and `analyzer.js` shared sessionStorage key `DHATU_LATEST_PREDICTION` | `results.js` uses `window.STORAGE_PREDICTION_KEY` (CRIN pages set it); `analyzer.js` mirrors to the shared key only when no workspace key is set |
| UI-2 | `/crin/results/` Re-Predict All | Re-ran the CRI engine and wrote CRI history | `fetch('/api/analyze')` hard-coded | `window.ANALYZE_API_URL`, set to `/api/crin/analyze` in the CRIN results and history templates; location is sent |
| UI-3 | CRIN results and history | `particles`, `predictionModel`, `ruleEngine` never shown | `results.js` was written for `perSpectrum` only | New `static/js/particle_panel.js` (pure render, "not available" for missing values, escaped) plus `#particle-panel` in 4 templates; render wrapped in try/catch |
| UI-4 | `/crin/history/` | Legacy CRIN rows vanished | `_reconstruct_full_result_from_crin_history` called `predict_single_crin_spectrum_full` with five keyword arguments it does not have; `except Exception: pass` hid the `TypeError` | Correct call; failures are logged and a placeholder payload keeps the row listed |
| UI-5 | header gear, search, "new analysis" | CRIN pages linked to CRI settings, knowledge base and analyzer | URLs hard-coded in `base.html` and `main.js` | `WORKSPACE_*_URL` globals set from `current_module`; gear links to `/crin/settings/` on CRIN pages |
| UI-6 | `/crin/` dashboard | "13 families" and "858 spectra" were constants | Hard-coded in `crin_dashboard_view` | Computed from the knowledge files |
| UI-7 | `config/urls.py` | `gates/<fid>/` registered twice under two names | Copy-paste | One route; only `gate_editor` is used by templates |
| UI-8 | `apps/knowledge/views.py` | `customize_component_api` not routed | Used only through `apps/analyzer/views.py` `/api/components` POST/PUT | Not dead code; no change |
| UI-9 | all pages | No place to set prediction rules | Missing feature | `/settings/rules/` and `/crin/settings/rules/` with engine, family toggles, bands, component tiers, thresholds, versions |
| UI-10 | history/results/reports pages | Silent failures (`except: pass`) | R-5 | Logged through `dhatu_bodh` |
| UI-11 | `/reports/`, `/crin/reports/` | No way to get the batch results | Missing feature | "Download historic batch workbook" |

## Manual DevTools checklist (Chrome)

For each route open DevTools, hard-reload, and confirm the Console is empty and
no request is red: `/`, `/analyzer/`, `/analyzer/results/`, `/knowledge/`,
`/history/`, `/reports/`, `/settings/`, `/settings/rules/`, `/crin/`,
`/crin/analyze/`, `/crin/results/`, `/crin/history/`, `/crin/knowledge/`,
`/crin/reports/`, `/crin/settings/`, `/crin/settings/rules/`. Then run one
CRIN analysis, open Re-Predict All, and confirm the request goes to
`/api/crin/analyze`.
