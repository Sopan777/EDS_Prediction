# DHATU BODH EDAX (धातु बोध)
### Unified EDS Material Microanalysis & Contamination Intelligence Platform

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![Django 6.1](https://img.shields.io/badge/Django-6.1-green.svg)](https://www.djangoproject.com/)
[![Standards Compliance](https://img.shields.io/badge/Standards-ASTM%20E1508%20%7C%20ISO%2022309%20%7C%20VDA%2019.1-orange.svg)]()
[![Tests Passing](https://img.shields.io/badge/Tests-164%20passed-brightgreen.svg)]()

**DHATU BODH EDAX** is an enterprise-grade Energy-Dispersive X-ray Spectroscopy (EDS/EDAX) microanalysis platform engineered for failure analysis, technical cleanliness (VDA 19.1 / ISO 16232), and precision particulate origin identification. The platform provides two logically independent, database-isolated workspaces within a unified interface:

1. **CRI (Customer Rejection Investigation)**: Broad metallurgical classification, stoichiometric ratio gating, and component fingerprint matching across 48 standard alloy parts.
2. **CRIN (Customer Rejection Investigation and Notification at NaP)**: Dedicated common-rail direct injector microanalysis combining **Direct Material Source Identification** with **Indirect NaP Assembly Station / Process Origin Prediction**.

---

## Unified Dual-Workspace Architecture

Users toggle seamlessly between workspaces using the persistent switcher in the top navigation bar:

```
+-----------------------------------------------------------------------------------+
|  [DHATU BODH EDAX]   [ • CRI | • CRIN ]             (Search) (Theme) (Settings)   |
+---------------------+-------------------------------------------------------------+
|  LEFT SIDEBAR       |  MAIN OPERATIONAL CANVAS                                    |
|                     |                                                             |
|  CRI Mode:          |  CRI Workspace: General particulate analysis, 12 alloy      |
|  - Dashboard        |  families, 48 component fingerprints, ratio calibration     |
|  - Analyze EDS      |  Database: spectral_lab.db                                  |
|  - History          |                                                             |
|  - Knowledge Base   |-------------------------------------------------------------|
|  - Reports          |  CRIN Mode (NaP): Direct injector components, NaP station   |
|  - Settings         |  routing, indirect process source root cause notification   |
|                     |  Database: crin_lab.db                                      |
+---------------------+-------------------------------------------------------------+
```

### Complete Database Isolation

CRI and CRIN maintain strict data isolation via Django's multi-database router (`CRINDatabaseRouter`):
- **CRI Workspace (`spectral_lab.db`)**: Stores general CRI history, feedback loops, audit trails, and general alloy reference models.
- **CRIN Workspace (`crin_lab.db`)**: Stores CRIN case investigations, direct injector component fingerprints, NaP station registries, and notification logs.
- Cross-module data contamination is prevented at the database routing layer.

---

## Direct vs. Indirect Source Intelligence (CRIN)

CRIN solves the industrial challenge of microscopic contamination in common rail direct injectors by answering two critical questions:
1. **What physical component is this particle made from?** (*Direct Material Source*)
2. **Where in the plant or assembly line did it originate?** (*Indirect Process / Station Source*)

```
                         [ EDS Spectrum + Metadata Ingestion ]
                                         |
                       +-----------------+-----------------+
                       |                                   |
                       v                                   v
       [ DIRECT MATERIAL SOURCE ENGINE ]     [ INDIRECT PROCESS SOURCE ENGINE ]
       - Metal-basis normalization           - Particle location spatial routing
       - Stoichiometric discriminator bands   - Station process operation mapping
       - Non-parametric fingerprint matching  - Injector type & pressure stage context
       - Robust z-score (median, IQR)        - Machine tool / assembly cell linkage
                       |                                   |
                       v                                   v
             Top Candidate Component:            Probable NaP Indirect Source:
           "Magnet Sleeve (16MnCrS5)"         "Station 10: Magnet Sub-Assembly"
                       |                                   |
                       +-----------------+-----------------+
                                         |
                                         v
                      [ Prioritized Investigation Result ]
                      - Direct Component Confidence (wt% fit)
                      - Indirect Assembly Line Root Cause Alert
                      - Plant Engineer Notification Record
```

### 1. Direct Material Source Prediction

Identifies the physical injector component through empirical elemental fingerprinting:
- **Metal-Basis Renormalization**: Strips non-alloy elements (`C, O, N, F, Ca, K, Na, Cl, Mg`) and normalizes alloy-forming elements to 100 wt%.
- **Robust Statistical Matching**: Evaluates standardized distance against empirical median and Interquartile Range ($z = |x - \text{median}| / \text{IQR}$).
- **Discriminator Weighting**: Applies 2.0× multipliers to key discriminatory elements (e.g., $W$ and $Mo$ for High-Speed Steels, $Cr$ and $Ni$ for Stainless Steels).
- **Core Direct Components**:
  - `MAGNET_SLEEVE`: 16MnCrS5 ($Fe \sim 97.4\%$, $Cr \sim 1.08\%$, $Mn \sim 0.88\%$)
  - `DGV_BUSHING`: ETG 100 / High-Mn Free-Cutting Steel ($Mn \sim 1.45\%$, $Si \sim 0.25\%$)
  - `VALVE_PIECE`: 100Cr6 Bearing Steel ($Cr \sim 1.42\%$, $Mn \sim 0.32\%$)
  - `NOZZLE_NEEDLE`: S6-5-2 / M2 High-Speed Tool Steel ($W \sim 4.65\%$, $Mo \sim 4.20\%$, $V \sim 1.45\%$)
  - `INJECTOR_BODY`: 42CrMo4 Quenched & Tempered Steel ($Cr \sim 1.10\%$, $Mo \sim 0.22\%$)
  - `INP`: X8CrNiS18-9 Austenitic Stainless ($Cr \sim 18.2\%$, $Ni \sim 8.8\%$)
  - `ARMATURE_PLATE`: 16MnCrS5 at Z-Hole location
  - `O_RING`: Fluorocarbon Elastomer FPM ($C \sim 58\%$, $O \sim 18\%$, $F \sim 20\%$)

**Historic particle model (headline result).** CRIN results are now produced per
particle by a model learned from 570 analyst-labelled particles in the historic
CRIN EDS reports (FTIR reports excluded). Complaint-grouped cross-validation:
material family 89.6 % (rule engine 81.6 %), first-listed injector source 84.0 %
(rule engine 19.7 %). The rule engine's answer is still returned under
`ruleEngine`, and is used as the headline when the historic model abstains.
See [docs/crin-historic-model.md](docs/crin-historic-model.md).

### 2. Indirect Process & NaP Station Source Prediction

Pinpoints the manufacturing process, cleaning line, or assembly station where the contaminant was introduced:
- **Location Context Filtering**: Distinguishes between components with identical bulk metallurgy (e.g. Magnet Sleeve vs. Armature Plate both sharing 16MnCrS5) by leveraging particle location metadata:
  - *Small O-Ring / NB Seat* $\rightarrow$ Station 10 (Magnet Sleeve Insertion)
  - *Z-Hole / Throttle Chamber* $\rightarrow$ Station 20 (Armature & Valve Plate Assembly)
  - *Nozzle Tip / Sac Hole* $\rightarrow$ Station 35 (Needle Lapping & Tip Assembly)
  - *High-Pressure Inlet* $\rightarrow$ Station 40 (Rail Connection & Calibration Test)
- **Assembly Line Station Mapping**: Links predicted material families to assembly cells, component washing lines, deburring operations, and calibration test benches.
- **Root-Cause Notifications**: Generates actionable notification tickets for plant quality engineers to halt defective tooling or inspect specific filtration baths.

---

## File Ingestion & Spectrum Extraction

The platform supports automated, zero-configuration ingestion across laboratory file formats:

| Format | Parsing Engine | Capabilities |
|---|---|---|
| **Word (.doc / .docx)** | Pure Python OLE2 + XML CFBF parser | Extracts elemental wt%/at% tables, sample IDs, case references, and multiple spectra directly from microscope investigation reports. Tested with 100% accuracy on real laboratory `.doc` files. |
| **PDF (.pdf)** | PyMuPDF (fitz) text and table extraction | Extracts tabular EDS spectra, accelerating voltage ($kV$), and spectrometer metadata. |
| **Excel (.xlsx)** | openpyxl multi-sheet reader | Ingests standard consolidation sheets and customer templates. |
| **CSV / TXT / JSON** | Built-in stream parsers | Ingests Oxford Instruments, EDAX Genesis, and Bruker ESPRIT raw exports. |
| **Manual Entry** | Interactive elemental grid | Real-time wt%/at% conversion, dataset element presets, and automated Fe balancing. |

---

## Web Navigation & Route Structure

### CRI Workspace (General Microanalysis)
- `/` or `/dashboard/` — Executive CRI Dashboard & Recent Analyses
- `/analyzer/` — Multi-Spectrum Particle Ingestion & 7-Step Metallurgical Analyzer
- `/history/` — CRI Investigation Records, Analyst Feedback Log, & Audit Trail
- `/knowledge/` — CRI Knowledge Base (12 Families, 48 Components, Ratio Gates)
- `/gates/<family_id>/` — Ratio Gate Calibration Workbench
- `/reports/` — Formal ISO/IEC 17025 Compliant Certificates
- `/settings/` — CRI System Settings & Authorized Metallurgists

### CRIN Workspace (NaP Direct Injector & Notification)
- `/crin/` — Dedicated CRIN Executive Dashboard
- `/crin/analyze/` — CRIN Investigation Ingestion (Word/PDF/Excel/Manual)
- `/crin/history/` — CRIN Case Archive & NaP Station Origin Records
- `/crin/knowledge/` — CRIN Knowledge Base (12 Injector Components & NaP Stations)
- `/crin/reports/` — CRIN Investigation Summary & Line Tracking Reports
- `/crin/settings/` — CRIN Module Preferences & Database Management

---

## Getting Started

### 1. Prerequisites
- Python 3.10+ (64-bit)
- SQLite3

### 2. Setup Virtual Environment & Dependencies
```bash
# Open a terminal in the project folder

# Create and activate virtual environment
python -m venv .venv

# On Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# On Linux / macOS:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Initialize Databases
```bash
# Migrate primary CRI database (spectral_lab.db)
python manage.py migrate

# Migrate dedicated CRIN database (crin_lab.db)
python manage.py migrate --database=crin
```

### 4. Run the Development Server
```bash
python manage.py runserver 127.0.0.1:8000
```
Open **http://127.0.0.1:8000** in your browser to access the CRI workspace, or **http://127.0.0.1:8000/crin/** for the CRIN workspace.

---

## Automated Test Suite

Run the full automated test suite using `pytest`:
```bash
pytest tests/ -v
```

All 164 automated tests pass cleanly:
- `test_crin_engine.py`: CRIN scoring, distance bounds, and NaP station prediction.
- `test_crin_word_extraction.py`: Extraction and scoring of real laboratory Word (`.doc`) reports.
- `test_indirect_engine.py`: Indirect process and assembly station mapping logic.
- `test_django_app.py`: Full-stack Django views, routers, and API endpoints.
- `test_database_persistence.py`: Multi-database isolation and audit trail persistence.
- `test_scoring_invariance.py`: Metallurgical determinism and ratio gate invariants.

---

## Industrial Compliance & Design System

- **Standards**: Compliant with **ASTM E1508** (EDS Quantitative Analysis), **ISO 22309** (Microbeam Analysis), and **VDA 19.1 / ISO 16232** (Technical Cleanliness).
- **Design Language**: Bosch-inspired industrial UI featuring crisp typography (Inter & JetBrains Mono), official Bosch Red (`#ED0007`) accents, fluid Apple-inspired animations, and dedicated OLED Charcoal dark mode.
- **Traceability**: Comprehensive audit logging of analyst confirmations, gate adjustments, and manual feedback.
