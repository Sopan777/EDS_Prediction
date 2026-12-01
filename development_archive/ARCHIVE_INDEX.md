# Development archive

This branch keeps development material that was removed from `main` during the
repository cleanup: coding-agent plans, working notes, debugging scripts, knowledge-file
backups and the exploratory tests written while fixing prediction accuracy.

- Source commit: `b012461e3a776d112566b019ef21d6cfa16edf07` (`main` at `ba7d05d` plus the final local working copy).
- The application code on this branch is the same as at that commit, so the archived
  tests run against the code they were written for.

## Folders

| Folder | Contents |
|---|---|
| `development_archive/plans/` | Coding-agent specs (requirements, design, task list) |
| `development_archive/notes/` | Investigation notes, review logs, UI review, the 2026 audit, agent steering |
| `development_archive/debugging/` | One-off exploration script and its output |
| `development_archive/knowledge_backups/` | Timestamped backups that the knowledge editor wrote next to `materials.json` / `material_families.json` |

## Moved files

| Original path | Archive path |
|---|---|
| `.kiro/specs/eds-prediction-accuracy-and-rules-fix/.config.kiro` | `development_archive/plans/kiro_specs/eds-prediction-accuracy-and-rules-fix/.config.kiro` |
| `.kiro/specs/eds-prediction-accuracy-and-rules-fix/bugfix.md` | `development_archive/plans/kiro_specs/eds-prediction-accuracy-and-rules-fix/bugfix.md` |
| `.kiro/specs/eds-prediction-accuracy-and-rules-fix/design.md` | `development_archive/plans/kiro_specs/eds-prediction-accuracy-and-rules-fix/design.md` |
| `.kiro/specs/eds-prediction-accuracy-and-rules-fix/tasks.md` | `development_archive/plans/kiro_specs/eds-prediction-accuracy-and-rules-fix/tasks.md` |
| `.kiro/specs/eds-prediction-accuracy-and-rules-fix/tasks.meta.json` | `development_archive/plans/kiro_specs/eds-prediction-accuracy-and-rules-fix/tasks.meta.json` |
| `.kiro/steering/caveman.md` | `development_archive/notes/agent_steering/caveman.md` |
| `docs/exploration_findings.md` | `development_archive/notes/exploration_findings.md` |
| `docs/ui_review.md` | `development_archive/notes/ui_review.md` |
| `docs/review_findings.md` | `development_archive/notes/review_findings.md` |
| `docs/rule_validation_approval.md` | `development_archive/notes/rule_validation_approval.md` |
| `docs/EDS_AUDIT.md` | `development_archive/notes/EDS_AUDIT.md` |
| `training/explore_bug_conditions.py` | `development_archive/debugging/explore_bug_conditions.py` |
| `data/historic/exploration_diagnostics.json` | `development_archive/debugging/exploration_diagnostics.json` |
| `crin_engine/knowledge/material_families.json.20261122_114019.bak` | `development_archive/knowledge_backups/crin_engine__material_families.json.20261122_114019.bak` |
| `rule_engine/knowledge/materials.json.20261120_153707_405320.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261120_153707_405320.bak` |
| `rule_engine/knowledge/materials.json.20261122_110857_724890.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_110857_724890.bak` |
| `rule_engine/knowledge/materials.json.20261122_111058_954712.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_111058_954712.bak` |
| `rule_engine/knowledge/materials.json.20261122_111916_429498.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_111916_429498.bak` |
| `rule_engine/knowledge/materials.json.20261122_114019.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_114019.bak` |
| `rule_engine/knowledge/materials.json.20261122_114127_978863.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_114127_978863.bak` |
| `rule_engine/knowledge/materials.json.20261122_114136_526623.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_114136_526623.bak` |
| `rule_engine/knowledge/materials.json.20261122_114235_779862.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_114235_779862.bak` |
| `rule_engine/knowledge/materials.json.20261122_114251_503155.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_114251_503155.bak` |
| `rule_engine/knowledge/materials.json.20261122_114629_724795.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_114629_724795.bak` |
| `rule_engine/knowledge/materials.json.20261122_115626_040054.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_115626_040054.bak` |
| `rule_engine/knowledge/materials.json.20261122_120137_670340.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_120137_670340.bak` |
| `rule_engine/knowledge/materials.json.20261122_120412_766096.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_120412_766096.bak` |
| `rule_engine/knowledge/materials.json.20261122_120500_577724.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_120500_577724.bak` |
| `rule_engine/knowledge/materials.json.20261122_120927_531177.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_120927_531177.bak` |
| `rule_engine/knowledge/materials.json.20261122_121359_322416.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_121359_322416.bak` |
| `rule_engine/knowledge/materials.json.20261122_121516_724499.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_121516_724499.bak` |
| `rule_engine/knowledge/materials.json.20261122_121835_836434.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_121835_836434.bak` |
| `rule_engine/knowledge/materials.json.20261122_121913_465435.bak` | `development_archive/knowledge_backups/rule_engine__materials.json.20261122_121913_465435.bak` |

## Archived tests (kept at their original paths)

These tests stay in `tests/` on this branch so pytest discovery, `tests/conftest.py` and
their fixture paths keep working. They are removed from `main`.

| Test | What it checks |
|---|---|
| `tests/test_bug_exploration.py` | Exploration tests that reproduced each defect before it was fixed; they pass on the fixed code |
| `tests/js/bug_exploration.test.mjs` | The same for the results-page JavaScript |
| `tests/test_review_r10.py` | Type annotations of the modules reviewed during the code review resolve |

Run them (Windows PowerShell, from the repository root):

```
git switch archive/development
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pytest pytest-django hypothesis
.\.venv\Scripts\python.exe -m pytest -q tests/test_bug_exploration.py tests/test_review_r10.py
node --test tests/js
```

Two exploration tests need files that are not in Git and fail without them:

- `test_hss_valve_piece_rows_are_flagged` reads `data/primary/CRIN_Spectra_Consolidation.csv`
  (customer workbook export, kept out of the repository);
- `test_historic_batch_workbook_exists_with_required_sheets` reads
  `outputs/historic_batch_latest.xlsx`; create it first with
  `python training/run_historic_batch.py --workspace both`.

Result on a clean checkout of this branch (2026-12-01): 12 passed, 2 failed for the two
reasons above; `node --test tests/js`: 11 passed. With those files present all 14 pass.