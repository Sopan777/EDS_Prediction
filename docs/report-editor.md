# Adding predictions to a Word report

After a Word report (`.docx` or `.doc`) is uploaded and predicted, the results page (CRI and
CRIN) shows **Add predictions to report**. It opens the report editor
(`/analyzer/report-editor/`, `/crin/report-editor/`).

## Editor

One card per particle of the report, with the fields of the analyst's "Particle Details" table:

| Field | Prediction applied by default |
|---|---|
| Chemistry | the report's text, or the predicted material family (and grade) |
| Surface coating | the report's text (not predicted) |
| Probable injector material source | the report's list, or the top 3 predicted components |
| Probable indirect material source | the report's text, or the top predicted indirect source / NaP station |
| Probable source from pump | the report's text (not predicted) |
| Probable external material source | the report's list, or the top 3 predicted external sources (e.g. HPP) |
| Remarks | the report's text |

Predicted changes are **applied by default**. A field whose prediction differs from the report's text
shows an **Apply** switch (on). Switch it off to cancel that change and keep the report's exact cell text,
including placeholders such as `??`. **Cancel all changes** restores every field; **Apply all predictions**
applies them again. Fields without a prediction (surface coating, pump source, remarks, unknown or abstained
material) always keep the report's text. Typing in a field marks it *edited*. The panel on the right of a field shows
the report's text and the prediction. Component and source lists can be reordered,
items removed with x, and new items added (suggestions from the full component, family and
external-source lists). 

Finding things: the toolbar stays at the top while scrolling and holds a **particle navigator**
(one chip per particle, marked when it has changes), a **filter** box (matches the particle name or any
value), and a counter of changes. Click a particle header to collapse it, or press Enter or
Space on a focused header. The *What happens to these values?* box explains where each field
goes in the Word file.

**Download Word report** writes every field into the matching cell of each particle's "Particle
Details" table (formatting of the cell is kept; a missing row is added). Particles without such a
table are listed in one **EDAX prediction summary** table at the end. The last line of the document
reads "Prediction by Dhatu Bodh EDAX (CRI/CRIN), reviewed by <name>, <date>". The name comes from
sign-in where the deployment has it (Bosch profile), otherwise from the *Reviewed by* box.

Legacy `.doc` reports are downloaded as `.docx`. The text and tables are kept; images and page
layout of a binary `.doc` are not carried over.

## Storage

The uploaded Word file is kept in `MEDIA_ROOT/report_sources/<analysis id>` so the editor can write
into it; files older than 30 days are deleted. The folder is not served to the browser and is
ignored by Git. When no file is stored (for example after **Re-Predict All**), the editor asks for
the report again.

## API

| Endpoint | Body | Returns |
|---|---|---|
| `POST /api/report-editor/prefill` (`/api/crin/...`) | JSON `{"analysisId", "result"}`, or multipart with `payload` and `file` | particles with `value` / `predicted` / `report` / `original` / `changed` / `origin` per field, option lists |
| `POST /api/report-editor/download` (`/api/crin/...`) | JSON `{"analysisId", "reviewer", "particles": [{"key", "label", "fields"}]}` | the `.docx` file |

Both require the CSRF token; the analyze responses carry `reportSource` (`available`, `filename`, `storedId`). After **Re-Predict All Spectra** the results page keeps `reportSource` (with `storedId` = the original analysis id) so the editor still finds the stored report.
