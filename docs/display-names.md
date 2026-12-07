# Renaming families and components, and the shared Knowledge Base and Settings pages

## Renaming

In **Knowledge Base > Prediction Rules** (CRI and CRIN) every material family has a **Display name** box,
and a **Component names** section lists every component. Type a new name, check the "Effective vs.
shipped defaults" panel, and **Save as new version**. **Reset to defaults** brings the shipped names back.

What a rename changes: the shown text on prediction results, the Knowledge Base pages, the Prediction Rules tab
and the report editor (including the Word report it writes). What it never changes: ids (`F4`,
`CRIN-F4`, `MAGNET_SLEEVE` ...), aliases, the knowledge files, the engine inputs and the scoring. The
engines keep working with the shipped names; the new name is put in place when a result is built.

- A rename is part of the rule set (`families.<id>.label`, `components.<id>.display_name`), so it is
  versioned like every other rule change and each prediction records the version it used.
- Results saved earlier keep the name they were saved with.
- A name can have 1 to 80 characters, cannot contain `<`, `>` or control characters, and cannot
  equal the name of another family (or component) of the same workspace.
- CRIN families have two shipped spellings (the Knowledge Base label and the prediction label). A
  rename replaces both.
- Whole names are replaced inside sentences too. A longer name that contains a renamed one (for
  example "Plain Carbon Steel (Leaded / Free-Cutting)") is left as it is.

Code: `services/rules/labels.py`, validation in `apps/rules/schema.py`, UI in `static/js/rules_editor.js`.

## Same pages on both sites

| Page | Shared files |
|---|---|
| Knowledge Base header, tabs, search | `templates/partials/kb_header.html` |
| Material families tab (list, detail, bands, components, gates) | `templates/partials/kb_families.html`, `services/knowledge/family_view.py` |
| Settings header, cards | `templates/partials/settings_header.html` |
| Settings System & Engine (theme, active rule set, thresholds) | `templates/partials/settings_system.html`, `services/settings_view.py` |

The family list shows **Edited** or **Off** when the active rule set changes or disables a family.
"Edit rules for this family" opens the Prediction Rules tab on that family. The Settings numbers (thresholds,
active rule set) are read from the active rule set, so they match the Prediction Rules tab.
