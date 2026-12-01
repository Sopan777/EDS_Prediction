# CRIN historic particle model

The CRIN workspace now predicts the material and probable direct-injector
source of a particle from the laboratory's own historic EDS reports
(`C:\Users\A\Downloads\Reports CRIN`, 2023 to 2026). Only EDS reports are used.

## Why

The spectrum-level rule engine (`crin_engine/scoring.py`) ranks components
by fingerprint distance. Most CRIN particles are Cr-Mn steel, and the injector
body, magnet core, magnet sleeve and armature plate are all made of it, so
EDS cannot tell them apart. The analysts resolve that with experience, and
their decisions are written in every report ("Chemistry", "Probable injector
material source"). The particle model learns those decisions.

## Pipeline

| Step | Script | Output |
|---|---|---|
| 1. Extract the zip parts into `data/crin_reports_raw/` | manual | 314 `.doc`, 68 `.docx`, 20 `.pdf` |
| 2. Convert `.doc` to `.docx` with Word (COM) | `training/convert_doc_to_docx.ps1` | `data/crin_reports_docx/` |
| 3. Parse reports, skip non-EDS reports, label particles | `training/build_crin_historic_dataset.py` | `data/historic/crin_sites.csv`, `crin_spectra.jsonl`, `build_log.json` |
| 4. Fit + cross-validate | `training/build_crin_historic_model.py` | `crin_engine/knowledge/crin_historic_model.json`, `data/historic/crin_validation.json` |
| 5. (optional) hyperparameter grid | `training/tune_crin_particle_model.py` | console |

`services/eds/crin_report_parser.py` reads every table in document order,
including tables inside text boxes, and groups spectrum tables with the
"Particle Details" table of the same AZtec "Site of Interest N" page.
`crin_engine/historic_labels.py` normalises the free-text labels (chemistry
class, component list, location). It also handles the older template where
the values are shifted one row up.

A report of another analysis method (infrared spectroscopy) is recognised by its
header title or its result tables and skipped when it has no EDS spectrum table
(142 files).

Dataset after de-duplication: 199 EDS report files, 159 complaints,
570 particles, 1,668 spectra, 423 particles with a chemistry label and
299 with an injector-source list.

## Model (`crin_engine/particle.py`)

1. **Spectrum typing**: organic, oxide/refractory, metallic, or too little signal.
2. **Base-metal gate**: Cu, Al, Sn, Ni, W, Zn or Ti matrix is decided directly.
   Zn on a steel particle is treated as coating and removed.
3. **Material class**: each historic particle is one prototype (median
   metal-basis composition). Class evidence is a tempered kernel density
   over prototypes, pooled over all spectra of the particle, times a
   flattened location prior. Classes with fewer than 15 historic particles
   also get a prototype from the bands in `material_families.json`.
4. **Abstention**: `unknown` when the particle is more than 12 wt% (L1,
   metal basis) away from every reference particle, or when no class is
   clearly supported. The service then keeps the rule-engine headline.
5. **Components**: ranked by how often analysts listed each source, weighted
   by list position, for that material class and location. "No direct
   injector source" is a valid answer when analysts wrote "Nil"/"--".

`services/crin/engine.py` groups uploaded spectra by site, runs the particle
model per particle, and uses the largest particle as the headline result. The
response gains `particles`, `predictionModel` and `ruleEngine` (the previous
spectrum-level answer, kept for comparison).

## Validation

Complaint-grouped 5-fold cross-validation: no complaint is in both training
and test data. Metrics are per particle.

| Metric | Rule engine (before) | Historic model (CV) |
|---|---|---|
| Material family accuracy (423 particles) | 81.6 % | 89.6 % |
| Abstained on injector materials | 4.7 % | 1.0 % |
| Top-1 component in analyst's list (299) | 77.3 % | 87.0 % |
| Any of top-3 in analyst's list | 89.0 % | 92.3 % |
| Top-1 = analyst's first-listed source | 19.7 % | 84.0 % |

Full per-family and per-component numbers: `data/historic/crin_validation.json`.

### Known limits

- Cast iron vs. Si-Cr spring steel: same EDS composition; analysts use
  morphology. Expect confusion.
- 100Cr6 vs. Cr-Mn steel at low Mn, and SS 410/420 (few historic cases).
- Rare components (terminal, nozzle spring, retaining screw, support ring)
  have 1 to 3 historic cases each, so their ranking relies on the family
  membership list.
- Labels are the analysts' "probable" sources, not confirmed root causes.

## Rebuild after adding new reports

```powershell
powershell -ExecutionPolicy Bypass -File training\convert_doc_to_docx.ps1
python training\build_crin_historic_dataset.py
python training\build_crin_historic_model.py
```
