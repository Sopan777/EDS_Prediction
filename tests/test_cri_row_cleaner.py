"""Unit and property tests for training/cri_row_cleaner.py."""
from __future__ import annotations

import pytest
from hypothesis import given, settings, strategies as st

from training.cri_row_cleaner import (
    ATOMIC_NUMBER, SHIFT_ORDER, clean_row, clean_spectrum, clean_text_field, garbage_reason, is_non_eds_report,
)

GARBAGE_WORD = (
    "rtv\u00e4?\u00f1\u00aa\u255d\u255b\u2514\u03a6\u03a9\u221e\u25a0 \" 5?CJ$OJQJaJ$h&l\u00e5 $ & ( : V ^ ` b p "
    "h\u258cAQ5?OJQJ\\?\"h&l \u00b1\u03c0\u2564\u03c0\u2554\u253c\u2534\u255c\u2534\u2562\u00bc\u00d1?\u00f4"
)


def test_cri_z_25_09_column_shift():
    clean, outcome, reasons = clean_spectrum({"In": 2.27, "C": 1.22, "O": 1.16, "Mn": 95.36, "Fe": 100.0})
    assert outcome == "repaired:column_shift" and reasons
    assert clean == pytest.approx({"C": 2.27, "O": 1.22, "Mn": 1.16, "Fe": 95.36})


def test_shift_follows_atomic_number_order_not_export_order():
    # eds_spectra_clean row 82: Si and Cr come after Fe in the export columns
    clean, outcome, _ = clean_spectrum({"In": 0.25, "Mn": 98.74, "Fe": 100.0, "Cr": 0.83, "Si": 0.18})
    assert outcome == "repaired:column_shift"
    assert clean == pytest.approx({"Si": 0.25, "Cr": 0.18, "Mn": 0.83, "Fe": 98.74})


def test_pure_iron_shift():
    clean, outcome, _ = clean_spectrum({"In": 100.0, "Fe": 100.0})
    assert outcome == "repaired:column_shift" and clean == {"Fe": 100.0}


def test_ambiguous_shift_is_dropped():
    clean, outcome, reasons = clean_spectrum({"In": 3.0, "C": 1.0, "Fe": 80.0})
    assert clean is None and outcome == "excluded:column_shift_ambiguous" and reasons


def test_aligned_spectrum_kept():
    clean, outcome, reasons = clean_spectrum({"C": 2.4, "O": 10.8, "Fe": 63.6, "P": 6.8, "Zn": 14.8})
    assert outcome == "kept" and reasons and clean["Fe"] == 63.6


def test_zero_and_out_of_range():
    assert clean_spectrum({"C": 0.0, "Fe": 0.0})[1] == "excluded:zero_spectrum"
    assert clean_spectrum({})[1] == "excluded:zero_spectrum"
    assert clean_spectrum({"Fe": 99.0, "As": -0.08})[1] == "excluded:value_out_of_range"


@pytest.mark.parametrize("text", ["[pic] [pic]", GARBAGE_WORD, "abc\x07def"])
def test_garbage_text_is_blanked(text):
    out, outcome, reasons = clean_text_field("probable_injector_source", text)
    assert out == "" and outcome == "repaired:garbage_field:probable_injector_source" and reasons


@pytest.mark.parametrize("text", ["Injector body , IC Stud", "1.5 Mn plain C steel", "Cr \u2013 Mn steel", "Zn 12 %", "20 \u00b5m"])
def test_clean_text_is_kept(text):
    assert garbage_reason(text) is None


def test_non_eds_report_row_excluded():
    clean, outcome, reasons = clean_row({"source_file": "CRI/FTIR report 24-11.doc"}, [{"Fe": 99.0, "Mn": 1.0}])
    assert clean is None and outcome == "excluded:non_eds_report"
    assert is_non_eds_report("FTIR ANALYSIS REPORT")


def test_row_with_garbage_label_is_kept_unlabelled():
    seen = set()
    clean, outcome, _ = clean_row(
        {"source_file": "CRI/x.doc", "probable_injector_source": GARBAGE_WORD, "chemistry": "Iron"},
        [{"Fe": 98.0, "O": 2.0}], seen,
    )
    assert outcome == "kept:label_dropped_garbage"
    assert clean["probable_injector_source"] == "" and clean["chemistry"] == "Iron"
    dup, outcome2, _ = clean_row({"source_file": "CRI/y.doc"}, [{"Fe": 98.0, "O": 2.0}], seen)
    assert dup is None and outcome2 == "excluded:duplicate"


def test_row_without_spectra_is_kept_for_labels():
    clean, outcome, _ = clean_row({"source_file": "CRI/z.doc", "chemistry": "Iron"}, [])
    assert outcome == "kept:no_spectra" and clean["spectra"] == []


# ---------------------------------------------------------------------------
# cleaning is total and conservative
# ---------------------------------------------------------------------------
ELEMS = [el for el in SHIFT_ORDER if el != "In"][:20]


@st.composite
def clean_spectra(draw):
    els = draw(st.lists(st.sampled_from(ELEMS), min_size=2, max_size=6, unique=True))
    raw = [draw(st.floats(min_value=0.1, max_value=50.0)) for _ in els]
    tot = sum(raw)
    vals = {el: round(100.0 * v / tot, 2) for el, v in zip(els, raw)}
    # keep the sum at 100 after rounding
    first = els[0]
    vals[first] = round(vals[first] + 100.0 - sum(vals.values()), 2)
    if vals[first] <= 0:
        vals[first] = 0.1
    return vals


def _shift(vals):
    """Inverse of the repair: what the extractor wrote for a shifted row."""
    order = sorted(vals, key=lambda e: ATOMIC_NUMBER[e])
    labels = ["In"] + order
    seq = [vals[e] for e in order] + [100.0]
    return {labels[i]: seq[i] for i in range(len(labels))}


@settings(max_examples=150, deadline=None)
@given(clean_spectra())
def test_property5_shifted_rows_are_repaired(vals):
    shifted = _shift(vals)
    clean, outcome, reasons = clean_spectrum(shifted)
    assert outcome == "repaired:column_shift" and reasons
    assert "In" not in clean
    assert abs(sum(clean.values()) - 100.0) <= 2.0
    assert clean == pytest.approx({k: v for k, v in vals.items() if v > 0})


@settings(max_examples=100, deadline=None)
@given(clean_spectra())
def test_property5_clean_rows_are_kept(vals):
    clean, outcome, _ = clean_spectrum(vals)
    assert outcome == "kept" and clean == pytest.approx({k: v for k, v in vals.items() if v > 0})


@settings(max_examples=60, deadline=None)
@given(st.lists(st.sampled_from(ELEMS), min_size=1, max_size=5, unique=True))
def test_property5_zeroed_rows_are_excluded(els):
    assert clean_spectrum({el: 0.0 for el in els})[1] == "excluded:zero_spectrum"


@settings(max_examples=60, deadline=None)
@given(st.text(min_size=0, max_size=10), st.sampled_from(["[pic]", GARBAGE_WORD[:40], "x\x02y"]))
def test_property5_garbage_injected_text_is_blanked(prefix, junk):
    out, outcome, reasons = clean_text_field("chemistry", prefix + junk)
    assert out == "" and outcome.startswith("repaired:garbage_field:") and reasons


@settings(max_examples=100, deadline=None)
@given(st.dictionaries(st.sampled_from(["In"] + ELEMS), st.one_of(st.none(), st.floats(-10, 150, allow_nan=False)), max_size=8))
def test_property5_every_spectrum_gets_exactly_one_outcome(vals):
    clean, outcome, reasons = clean_spectrum(vals)
    assert outcome in ("kept", "repaired:column_shift", "excluded:column_shift_ambiguous",
                       "excluded:zero_spectrum", "excluded:value_out_of_range")
    assert reasons and all(reasons)
    assert (clean is None) == outcome.startswith("excluded:")
