# Ratio gates on the Knowledge Base page

A ratio gate is a stoichiometric band for two elements of a material family (for example `Cr/Ni` between
1.4 and 3.2 for the austenitic stainless family). In the rule engine a measured ratio outside the band
contradicts the family; inside the band it counts as strong evidence.

## Editing

Open a family on the Knowledge Base page (CRI or CRIN) and use **Edit Ratio Gates** (on the family card or
in the gates panel). The editor opens in place: numerator, denominator, min, max and a rationale per gate,
**+ Add ratio gate**, **Restore shipped gates**, **Save as new rule-set version** and **Cancel**. On the CRI
page the **Ratio Gates** tab has an **Edit Gate** button per row that opens the same editor, and the CRIN
**Stoichiometric Gates** tab lists the gates by family the same way. `?edit=gates` in the address opens
the editor of the selected family.

## How it is stored

The gates are part of the rule set (`families.<id>.ratios` in `services/rules/ruleset.py`), like element
bands and component lists. A save creates a new immutable version through the rules API, keeps every other
override, and the engine uses the gates from then on. **Reset to defaults** on the rules page, or **Restore
shipped gates** here, brings the shipped gates back. Settings > Prediction rules shows the gates read only and
keeps them when it saves.

Checks (client and server): both terms must be element symbols and differ, `0 <= min <= max <= 1000`,
no pair twice, at most 12 gates per family, a note of at most 300 characters without `<` or `>`.
For CRI the knowledge-base validator also refuses to remove a gate that a family discriminator names
(for example `Cr/Ni` for F4); the message says so.

## Notes

- The old separate gate page (`/gates/<family>/`) wrote to a database table that neither engine reads.
  It is no longer linked. The Knowledge Base now shows the gates the engine uses.
- Gates act in the rule engine (the `rule_engine` and `combined` engines, and as the fallback of the
  historic model). The shipped CRI default, the historic model, takes its family from historic reports.
- The page needs the rules API: with the Bosch profile, saving needs the same role as the rules page.
