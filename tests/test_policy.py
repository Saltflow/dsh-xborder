from xborder.policy import (
    FCF_FALLBACK_HURDLE,
    TREND_BREAK_CAGR,
    TREND_BREAK_EPS_DIVERGENCE,
    TREND_BREAK_EPS_GROWTH,
)


def test_rules_are_detection_only_and_fully_sourced():
    for spec in (
        TREND_BREAK_CAGR,
        TREND_BREAK_EPS_DIVERGENCE,
        TREND_BREAK_EPS_GROWTH,
        FCF_FALLBACK_HURDLE,
    ):
        assert spec.key
        assert spec.source
        assert spec.rationale
        assert spec.review_by


def test_hard_bounds_are_not_part_of_policy():
    import xborder.policy as policy

    forbidden = (
        "BASE_CAP",
        "BASE_FLOOR",
        "HIGH_CAP",
        "LOW_FLOOR",
        "RECENT_PLUS_PP",
        "SECTOR_GROWTH_CAPS",
        "PAYOUT_BOUNDS",
        "CONVERSION_BOUNDS",
        "ROE_BOUNDS",
    )
    assert not any(hasattr(policy, name) for name in forbidden)
