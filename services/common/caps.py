"""
services/common/caps.py
=======================
Property 8 helpers: no result field may claim certainty.

``assert_no_certainty`` is used by tests. ``clamp_confidences`` is the
production guard; it is not applied in the services because the property
test (tests/test_preservation.py) finds no violation after the share cap in
crin_engine/particle.py, and the legacy rules.json (confidence 1.0) cannot
reach any API. Keep it ready for the day a violation is found.
"""
from typing import Any

CERTAINTY_KEYS = {"confidence", "compatibility", "probability", "share"}
CAP = 0.95


def violations(obj: Any, path: str = "$") -> list:
    """Paths of fields that claim certainty (float 1.0 / percentage >= 100)."""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}"
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                low = str(k).lower()
                if k in CERTAINTY_KEYS and ((isinstance(v, float) and v == 1.0) or v >= 100):
                    out.append((p, v))
                elif low.endswith("pct") and any(w in low for w in ("confid", "compatib", "probab", "share")) and v >= 100:
                    out.append((p, v))
            else:
                out.extend(violations(v, p))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.extend(violations(v, f"{path}[{i}]"))
    return out


def assert_no_certainty(payload: Any) -> None:
    bad = violations(payload)
    assert not bad, f"certainty values in result: {bad[:5]}"


def clamp_confidences(obj: Any) -> Any:
    """In place: cap fractional certainty fields at 0.95 and percentage fields at 95."""
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                low = str(k).lower()
                if k in CERTAINTY_KEYS and isinstance(v, float) and v >= 1.0:
                    obj[k] = CAP
                elif low.endswith("pct") and any(w in low for w in ("confid", "compatib", "probab", "share")) and v >= 100:
                    obj[k] = round(CAP * 100)
            else:
                clamp_confidences(v)
    elif isinstance(obj, list):
        for v in obj:
            clamp_confidences(v)
    return obj
