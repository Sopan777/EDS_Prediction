# Probable external source prediction

Every analyst report has a "Probable external source" cell: where a particle came from when it
did not come from the injector itself, for example the high-pressure pipe (HPP) and its sleeve and
union nut, the high-pressure connector, plant tanks and pipes, jigs and fixtures, dirt, fibres or
grinding media. Before this change the application did not predict this at all: it only copied
the text of an uploaded report into `probableExternalSource`, so a prediction never named HPP.
The CRI historic dataset did not even keep the label.

## What the historic reports say

Labels read from all historic reports (`data/historic/cri_sites.csv`, `crin_sites.csv`):

| | CRI | CRIN |
|---|---|---|
| Particles with an external-source label | 446 | 328 |
| "No external source" (`--`, `Nil`, `N.A.`) | 228 | 31 |
| Most common first-listed source | HPP (145) | High Pressure Connector (154), then HPP (32) |

HPP is tied to the material: Zn-plated steel (CRI F8a), ~1.5 % Mn steel (CRI F1b, CRIN
free-cutting steel) and part of the plain carbon steel particles. The high-pressure connector is
almost always Cr-Mn steel (CRIN-F4).

## How it works

- `rule_engine/external_sources.py` turns the free text into an ordered list of source ids
  (18 sources, for example `HPP`, `HPP_SLEEVE`, `HPP_UNION_NUT`, `HP_CONNECTOR`,
  `INLET_CONNECTOR`, `TANKS_PIPES`, `JIGS_FIXTURES_TOOLS`, `DIRT_DUST`, `FIBRES_PAPER`). It
  handles the analysts' variants ("hpp, hhp sleeve", "HPP sleeve, HPP nut", "Hi pressure
  connector"); a trailing "?" marks a source as uncertain.
- `rule_engine/external_model.py` ranks the sources for a particle: historic priors for its
  material class (rank-weighted, blended with the particle location and a workspace-wide prior),
  re-ranked by how close the composition is to the historic particles of each source. "No
  external source" is reported as a share (`noExternalShare`), not as a ranked source.
- The material class is the one the particle model predicted. The external prediction never
  changes the material family or the injector components.

Models: `rule_engine/knowledge/cri_external_model.json` and
`crin_engine/knowledge/crin_external_model.json`. Rebuild with:

```
python training/build_cri_historic_dataset.py      # adds external_source_raw to cri_sites.csv
python training/build_external_model.py            # models + data/historic/external_validation.json
```

## Output

`/api/analyze` and `/api/crin/analyze` return `externalSourcePrediction` for the headline and for
every particle:

```json
{"available": true, "materialClass": "F8a",
 "sources": [{"id": "HPP", "name": "High Pressure Pipe (HPP)", "share": 0.52, "historicSupport": 58.0}, ...],
 "noExternalShare": 0.13, "basis": "historic analyst reports for this material", "labelledParticles": 615}
```

The particle panel on the results and history pages lists the sources under each particle.

## Validation

Complaint-grouped 5-fold cross-validation: the particle model and the external model are fitted
on the training complaints only, and the class used is the predicted one. Particles with at least
one external-source label:

| | CRI (393) | CRIN (328) |
|---|---|---|
| hit@1 | **0.542** (baseline 0.331) | **0.726** (baseline 0.470) |
| hit@3 | **0.771** (baseline 0.509) | **0.857** (baseline 0.604) |
| first-listed @1 | 0.491 (baseline 0.323) | 0.665 (baseline 0.470) |
| Analyst named an HPP-group source: one is in the top 3 | 0.958 (144 particles) | 0.969 (32 particles) |

Baseline = the workspace's most frequent sources for every particle. It lists HPP for every
particle, so it "finds" HPP whenever the analyst named it, but is wrong for most other
particles; the model lists HPP where the material supports it.

hit@3 by first-listed source: CRI HPP 0.96, fibres and paper 0.98, tanks and pipes 0.82, jigs and
fixtures 0.80, dirt and dust 0.74; CRIN high-pressure connector 1.00, HPP 0.97, inlet connector
1.00, fibres 1.00. Weak: magnets (CRI 0.00, 15 particles), grinding media (CRI 0.08), paint and
fuel contaminants. Their chemistry does not distinguish them from the more frequent sources.
Sources with fewer than 5 labelled particles are reported as insufficient data. Full figures:
`data/historic/external_validation.json`.
