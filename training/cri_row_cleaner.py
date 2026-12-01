"""
training/cri_row_cleaner.py
===========================
Cleaning rules for CRI historic source rows.

The tabular CRI exports (``EDS_Internal_Report_Particle_Dataset.csv``,
``eds_spectra_clean.csv``) were produced by a text extractor that read Word
binary files. Three defects come from that extractor:

* **Column shift.** The report spectrum header starts with an "In stats."
  column, which the extractor read as the element indium. In those rows each
  value sits one column to the left of its true label: the ``In`` cell holds
  the first element, and the last labelled cell holds the ~100 % "Total".
  Example (CRI.Z. 25-09): ``In=2.27, C=1.22, O=1.16, Mn=95.36, Fe=100.0`` is
  really ``C=2.27, O=1.22, Mn=1.16, Fe=95.36`` with ``Total=100.0``.
  The repair shifts each value onto the next label *among the labels present
  in that row* (the report only has columns for the elements it measured),
  and only when the shift test passes: last value 100 +/- 0.6 and the rest
  summing to 100 +/- 2.0. Anything else with a non-empty ``In`` is dropped as
  ambiguous rather than guessed.
* **Binary garbage** in text fields (Word field codes such as
  ``rtv\u201e?\u00a4\u00a6\u00bc...`` and ``[pic]``).
* **Zero spectra** (all cells empty or 0).

Every function is pure and returns ``(clean, outcome, reasons)`` where
``outcome`` is ``kept``, ``kept:<detail>``, ``repaired:<reason>`` or
``excluded:<reason>`` and ``reasons`` is a non-empty list of human-readable
strings. Nothing here invents a label or a value.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

#: Column order of the wide/long CRI exports (``Spectrum_k_<El>``).
ELEMENT_ORDER: Tuple[str, ...] = (
    "In", "C", "O", "Mn", "Fe", "P", "Cr", "Zn", "Si", "Al", "S", "Ni", "As", "Pb",
    "Ag", "F", "Mg", "Cl", "Ca", "K", "Ti", "Sn", "Na", "Nb", "Tc", "Rh", "V", "W",
    "Ac", "Cu", "Bi", "Mo", "Co", "Ba", "N", "Ta",
)

#: Atomic numbers. EDS software lists the measured elements of a spectrum
#: table in atomic-number order, so a shifted row is re-labelled along this
#: order (with the "In stats." column first), not along the export's columns.
ATOMIC_NUMBER: Dict[str, int] = {
    "C": 6, "N": 7, "O": 8, "F": 9, "Na": 11, "Mg": 12, "Al": 13, "Si": 14, "P": 15, "S": 16,
    "Cl": 17, "K": 19, "Ca": 20, "Ti": 22, "V": 23, "Cr": 24, "Mn": 25, "Fe": 26, "Co": 27,
    "Ni": 28, "Cu": 29, "Zn": 30, "As": 33, "Br": 35, "Rb": 37, "Nb": 41, "Mo": 42, "Tc": 43,
    "Rh": 45, "Ag": 47, "Sn": 50, "Ba": 56, "Ta": 73, "W": 74, "Au": 79, "Pb": 82, "Bi": 83, "Ac": 89,
}
#: Shift order: the "In" artefact column first, then elements by atomic number.
SHIFT_ORDER: Tuple[str, ...] = ("In",) + tuple(sorted(ATOMIC_NUMBER, key=ATOMIC_NUMBER.get))

TEXT_FIELDS: Tuple[str, ...] = (
    "location", "chemistry", "surface_coating", "probable_injector_source",
    "Probable_Internal_Source", "probable_indirect_source", "probable_pump_source",
    "internal_candidates",
)

SHIFT_TOTAL_TOL = 0.6       # trailing "Total" must be 100 +/- 0.6
SHIFT_SUM_TOL = 2.0         # remaining values must sum to 100 +/- 2.0
ZERO_SUM = 1.0              # a spectrum summing below 1 wt% carries no signal
GARBAGE_SHARE = 0.15        # >15 % non-printable characters -> garbage
GARBAGE_RUN = 6             # >=6 consecutive Word-binary characters -> garbage

# Reports of other analysis methods (infrared spectroscopy) carry no EDS spectra; they are
# recognised by the method name in the file name, header or label.
NON_EDS_REPORT = re.compile(r"\bFTIR\b|FT-IR|infra[- ]?red", re.I)
_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1f]")
_PIC = re.compile(r"\[pic\]", re.I)
_BINARY_CHARS = "\u201e\u00a4\u00a6\u00bc\u00be\u00c0\u00e6\u00e8\u00ea\u00ec\u00fe\u00f1\u00e3\u00d1\u00c9\u00c5\u00c1\u00bd\u00b6\u00ac\u017d}"
_BINARY_RUN = re.compile("[" + re.escape(_BINARY_CHARS) + "]{%d,}" % GARBAGE_RUN)
# Word field-code fragments that appear in the garbage (CJ$OJQJaJ, h&l...)
_WORD_CODES = re.compile(r"OJQJ|CJ\$|aJ\$")
_ALLOWED_SYMBOLS = set("%\u00b5\u00b0\u2013\u2014\u00b1\u00d7\u00b2\u00b3\u2019\u2018\u201c\u201d")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _num(v: Any) -> Optional[float]:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        f = float(v)
    else:
        s = str(v).strip().replace(",", ".")
        if not s or s.lower() in ("nan", "none", "-", "--"):
            return None
        try:
            f = float(s)
        except ValueError:
            return None
    if math.isnan(f):
        return None
    return f


def is_non_eds_report(*texts: Any) -> bool:
    """True when any of the texts names a non-EDS analysis report (file name, header, label)."""
    return any(NON_EDS_REPORT.search(str(t)) for t in texts if t)


def spectrum_signature(values: Dict[str, float]) -> str:
    """Stable signature used to detect the same spectrum filed twice."""
    items = sorted((k, round(float(v), 2)) for k, v in values.items())
    return hashlib.sha1(repr(items).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# text fields
# ---------------------------------------------------------------------------
def garbage_reason(text: Any) -> Optional[str]:
    """Return why a text field is binary garbage, or None when it is clean."""
    if text is None:
        return None
    s = str(text)
    if not s.strip():
        return None
    if _PIC.search(s):
        return "contains the Word image placeholder '[pic]'"
    if _CONTROL.search(s):
        return "contains control characters"
    if _BINARY_RUN.search(s):
        return f"contains a run of >= {GARBAGE_RUN} Word-binary characters"
    if _WORD_CODES.search(s):
        return "contains Word field-code fragments"
    bad = sum(1 for ch in s if not (32 <= ord(ch) < 127 or ch in _ALLOWED_SYMBOLS or ch in "\t\n\r"))
    if bad / len(s) > GARBAGE_SHARE:
        return f"{bad}/{len(s)} characters are outside printable text"
    return None


def clean_text_field(name: str, text: Any) -> Tuple[str, str, List[str]]:
    """Blank a garbage text field; otherwise return it normalised."""
    reason = garbage_reason(text)
    if reason:
        return "", f"repaired:garbage_field:{name}", [f"{name}: {reason}; field blanked"]
    s = "" if text is None else re.sub(r"\s+", " ", str(text)).strip()
    if s.lower() == "nan":
        s = ""
    return s, "kept", [f"{name}: clean text"]


# ---------------------------------------------------------------------------
# spectra
# ---------------------------------------------------------------------------
def _ordered(values: Dict[str, Any], order: Sequence[str]) -> List[Tuple[str, float]]:
    seq = []
    known = set(order)
    for el in order:
        if el in values:
            f = _num(values[el])
            if f is not None:
                seq.append((el, f))
    # elements outside the known header keep their insertion order at the end
    for el, v in values.items():
        if el not in known:
            f = _num(v)
            if f is not None:
                seq.append((el, f))
    return seq


def shift_test(values: Dict[str, Any], order: Sequence[str] = SHIFT_ORDER) -> Tuple[bool, str]:
    """Does this row look like the one-column 'In stats.' shift?

    The labels present in the row are put in report order (``In`` first,
    then atomic number); the last value must be the ~100 % total and the
    others must sum to ~100 %.
    """
    seq = _ordered(values, order)
    if not seq or seq[0][0] != "In":
        return False, "no 'In' value"
    if len(seq) < 2:
        return False, "only the 'In' value is present"
    last = seq[-1][1]
    rest = sum(v for _, v in seq[:-1])
    if abs(last - 100.0) > SHIFT_TOTAL_TOL:
        return False, f"last value {last:g} is not a 100 % total"
    if abs(rest - 100.0) > SHIFT_SUM_TOL:
        return False, f"values before the total sum to {rest:.2f}, not 100 +/- {SHIFT_SUM_TOL}"
    return True, "ok"


def clean_spectrum(
    values: Dict[str, Any],
    order: Sequence[str] = ELEMENT_ORDER,
) -> Tuple[Optional[Dict[str, float]], str, List[str]]:
    """Clean one spectrum (element -> wt%). Returns (values|None, outcome, reasons)."""
    seq = _ordered(values or {}, order)
    has_in = any(el == "In" for el, _ in seq)

    if has_in:
        ok, why = shift_test(values, SHIFT_ORDER)
        if not ok:
            return None, "excluded:column_shift_ambiguous", [
                f"'In' column is non-empty but the one-column shift test failed: {why}"
            ]
        shifted = _ordered(values, SHIFT_ORDER)
        labels = [el for el, _ in shifted]
        nums = [v for _, v in shifted]
        out = {labels[i + 1]: nums[i] for i in range(len(nums) - 1)}
        outcome = "repaired:column_shift"
        reasons = [
            "the 'In' column came from the report's 'In stats.' header; values were moved one "
            "label along the report order (atomic number) and the trailing 100 % total was dropped"
        ]
    else:
        out = {el: v for el, v in seq}
        outcome = "kept"
        reasons = ["aligned spectrum ('In' column empty)"]

    total = sum(v for v in out.values() if v > 0)
    if not out or total < ZERO_SUM:
        return None, "excluded:zero_spectrum", [f"element values sum to {total:.2f} wt% (< {ZERO_SUM})"]
    bad = {el: v for el, v in out.items() if v < 0 or v > 100}
    if bad:
        return None, "excluded:value_out_of_range", [f"values outside 0-100 wt%: {bad}"]
    out = {el: v for el, v in out.items() if v > 0}
    return out, outcome, reasons


# ---------------------------------------------------------------------------
# rows
# ---------------------------------------------------------------------------
def clean_row(
    row: Dict[str, Any],
    spectra: Iterable[Dict[str, Any]],
    seen_signatures: Optional[set] = None,
    order: Sequence[str] = ELEMENT_ORDER,
) -> Tuple[Optional[Dict[str, Any]], str, List[str]]:
    """Clean one site row plus its spectra.

    Returns ``(clean_row | None, outcome, reasons)``. ``clean_row`` carries the
    cleaned text fields, ``spectra`` (list of value dicts) and
    ``spectrum_outcomes`` (one outcome per input spectrum). ``seen_signatures``
    is updated in place for duplicate detection across a dataset.
    """
    texts = [row.get("source_file"), row.get("report_title"), row.get("chemistry"), row.get("header")]
    if is_non_eds_report(*texts):
        return None, "excluded:non_eds_report", ["not an EDS report (file name, header or label names another method)"]

    clean: Dict[str, Any] = {k: v for k, v in row.items() if k not in TEXT_FIELDS}
    reasons: List[str] = []
    outcomes: List[str] = []
    label_dropped = False
    for name in TEXT_FIELDS:
        if name not in row:
            continue
        text, oc, why = clean_text_field(name, row.get(name))
        clean[name] = text
        if oc != "kept":
            outcomes.append(oc)
            reasons.extend(why)
            if name == "probable_injector_source":
                label_dropped = True

    spec_out: List[Dict[str, float]] = []
    spec_outcomes: List[Dict[str, Any]] = []
    for i, sp in enumerate(spectra):
        vals, oc, why = clean_spectrum(sp, order)
        spec_outcomes.append({"index": i + 1, "outcome": oc, "reasons": why})
        if vals is not None:
            spec_out.append(vals)

    signature = None
    if spec_out:
        signature = "|".join(sorted(spectrum_signature(v) for v in spec_out))
        if seen_signatures is not None:
            if signature in seen_signatures:
                return None, "excluded:duplicate", ["same spectra as an earlier site (duplicate particle)"]
            seen_signatures.add(signature)

    clean["spectra"] = spec_out
    clean["spectrum_outcomes"] = spec_outcomes
    clean["signature"] = signature

    if not spec_out:
        reasons.append("no usable spectra after cleaning; kept for label statistics only")
        return clean, "kept:no_spectra", reasons
    if label_dropped:
        reasons.append("injector-source label was garbage and was dropped; particle kept unlabelled")
        return clean, "kept:label_dropped_garbage", reasons
    if outcomes:
        return clean, outcomes[0], reasons
    if any(s["outcome"].startswith("repaired") for s in spec_outcomes):
        return clean, "repaired:column_shift", ["one or more spectra repaired (column shift)"]
    return clean, "kept", reasons or ["clean row"]
