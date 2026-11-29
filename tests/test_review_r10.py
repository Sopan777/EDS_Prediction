"""R-10 review fixes: annotations in reviewed modules must resolve."""
import typing

from validation import confusion_analysis


def test_confusion_analysis_annotations_resolve():
    hints = typing.get_type_hints(confusion_analysis.analyze_confusion)
    assert "loo_results_path" in hints
