# Analysis results page (CRI and CRIN)

Both workspaces use one layout: `templates/partials/results_shell.html`, styled by
`static/css/results.css` and drawn by `static/js/results.js` (state, editing, re-predict, export) and
`static/js/results_workbench.js` (list and detail panes). The two page templates only pass their own
titles, labels and URLs.

## Layout

- **Tabs:** *Spectrum details*, *All spectra* (the overview table) and *Historic analyst reports* (the particle analysis).
- **Spectrum details:** a searchable list on the left groups the spectra by particle and page. Select one
  (click, or the arrow keys in the list) and the right side shows only that spectrum:
  - header with report chemistry, coating, status and compatibility, and **Edit Spectrum Values**;
  - three tiles: predicted material family (code, name, **Compatibility** and grade), the primary
    component or direct injector source with its score and **Also compatible** (every alternative), and the
    indirect source or NaP station with its full name, score and location;
  - one card per extracted element (`wt%`, **Non-alloy** or **Metal**), with the measured total and the alloy-basis signal;
  - the family panel (reason, caveats, element checks), the candidate table, the indirect source or NaP
    station panel, and the probable external source of the particle when the result has one.
- The address keeps the selection (`#spectrum-3`), so a link opens that spectrum.

## Behaviour that did not change

Editing a spectrum, **Update & Re-Predict**, **Re-Predict All Spectra** (CRI), **Export JSON**, **Print** /
**Export Summary**, **Add predictions to report** and opening a saved analysis (`?id=`) work as before.
After a single-spectrum re-predict the spectrum keeps its particle, page and label so it stays in its group.
Printing shows the selected spectrum, the overview table and the particle analysis.

## Tests

`tests/js/results_workbench.test.mjs` (grouping, search, detail markup from result values),
`tests/test_results_pages.py` (shared shell, labels per workspace). Browser check: select every spectrum
and compare the detail with the stored result, search, tabs, edit and re-predict, saved analysis, no
horizontal scroll at 1440 px and 820 px.

## History pages

`templates/partials/history_shell.html` (CRI `/history/`, CRIN `/crin/history/`) uses the same results body.
It has three tabs: *Saved Analysis Results*, *Analyst Feedback*, *Audit Trail*.

- **Saved runs** is a filterable table (timestamp, file, spectra, status; CRIN adds location and match %). Click a row or
  **Load Results** to open that run below, in the same tabs and spectrum list as the results page. The table can be hidden.
- The run header keeps **Re-Predict All Spectra**, **Export JSON** and **Print**. Editing a spectrum and re-predicting it
  works on a saved run as before. `?id=<analysis id>` opens a given run.
- Code: `static/js/history_page.js` (table, filter, tabs, loading a run), `results.js`, `results_workbench.js`.
- Browser check: load each run, filter, the three tabs, select spectra, edit and re-predict, deep link, no horizontal scroll at 820 px.
