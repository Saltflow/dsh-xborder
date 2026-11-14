import pytest
from xborder.policy import (
    BASE_CAP,
    HIGH_CAP,
    SECTOR_GROWTH_CAPS,
    clip_with_gate,
    gate_event,
)


def test_clip_with_gate_records_raw_and_applied():
    gates: list[dict[str, object]] = []
    applied = clip_with_gate(0.20, -0.05, 0.12, BASE_CAP, gates=gates)
    assert applied == pytest.approx(0.12)
    assert gates[0]["key"] == BASE_CAP.key
    assert gates[0]["raw"] == pytest.approx(0.20)
    assert gates[0]["applied"] == pytest.approx(0.12)
    assert gates[0]["source"]


def test_gate_event_requires_a_real_change():
    event = gate_event(HIGH_CAP, 0.25, 0.15)
    assert event["raw"] != event["applied"]
    assert event["review_by"]


def test_sector_growth_caps_are_named_and_sourced():
    assert {"consumer", "energy", "generic"} <= set(SECTOR_GROWTH_CAPS)
    for spec in SECTOR_GROWTH_CAPS.values():
        assert spec.key.startswith("sector.")
        assert spec.source
        assert spec.rationale
