# Prediction rules in the Knowledge Base (CRI and CRIN)

All rule editing happens in one place: the **Prediction Rules** tab of the Knowledge Base. The tab is the
same on both sites (`templates/partials/kb_rules.html`, `static/js/rules_editor.js`); only the thresholds
differ, because the two engines have different ones.

## What can be edited

- **Engine** and **weights and abstention thresholds**.
- **Material families**, one expandable card each: on/off switch, display name, element bands (min, max,
  required), **ratio gates** (numerator / denominator, min, max, rationale; add, remove, restore the shipped
  gates) and components (ranking order, supported or low prior, add, remove).
- **Component names**.

A counter shows the unsaved changes; **Discard changes** drops them. **Validate** checks with the server
without saving. **Save as new version** creates a new rule-set version and reloads the page, so every tab
(Families, Ratio Gates) shows the rules the engine now uses. **Reset to defaults** and **Activate** in the
version history work the same way. Leaving the page with unsaved changes asks first.

## Ways into the editor

- Families tab: **Edit rules for this family**, **Edit Element Bands**, **Add / Edit Components** and
  **Edit Ratio Gates** open the tab on that family, at that part.
- Ratio Gates tab: **Edit** on a row.
- Address: `?tab=rules&rfam=<family id>`.
- Settings: **Open Prediction Rules**. The old addresses `/settings/rules/` and `/crin/settings/rules/`
  redirect to the tab.

## Ratio gates

A ratio gate is a band for the ratio of two elements of a family (for example `Cr/Ni` between 1.4 and 3.2
for the austenitic stainless family). In the rule engine a measured ratio outside the band contradicts the
family; inside the band it counts as strong evidence. The Ratio Gates tab lists the gates the engine uses
now, per family, on both sites. On CRIN the tab also lists the fixed decision rules that are built into the
engine; they are for reference and are not part of the rule set.

Checks (server): both terms must be element symbols and differ, `0 <= min <= max <= 1000`, no pair twice,
at most 12 gates per family, a note of at most 300 characters without `<` or `>`. For CRI the
knowledge-base validator also refuses to remove a gate that a family discriminator names (for example
`Cr/Ni` for F4); the message is shown next to the gate.

## Notes

- Gates act in the rule engine (the `rule_engine` and `combined` engines, and as the fallback of the
  historic model). The shipped CRI default, the historic model, takes its family from historic reports.
- The Knowledge Base is readable by every role; the Prediction Rules tab needs the rules API (with the
  Bosch profile: Analyst to read, Rule admin to save). Other accounts see a message instead of the editor.
- CRI keeps **New Family**, which adds a family to the CRI knowledge file. Adding families is not part of
  the rule set and has no CRIN equivalent.
