"""Named, auditable valuation gates.

No inline numeric gate is allowed in growth/valuation code.  Every constant
here carries its source and review date; runtime hits are recorded by
``gate_event`` and shown in the report.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GateSpec:
    key: str
    value: float | tuple[float, float]
    source: str
    rationale: str
    review_by: str = "2027-06-30"


def _spec(key: str, value: float | tuple[float, float], source: str, why: str) -> GateSpec:
    return GateSpec(key=key, value=value, source=source, rationale=why)


# Growth diagnostics: recent-anchor policy.
TREND_BREAK_CAGR = _spec(
    "growth.trend_break.cagr",
    0.05,
    "diagnostics.py trend-break rule",
    "A positive seven-year CAGR cannot be extrapolated through a recent decline.",
)
TREND_BREAK_EPS_DIVERGENCE = _spec(
    "growth.trend_break.eps_divergence",
    0.05,
    "diagnostics.py EPS-vs-revenue bridge",
    "EPS growth more than 5pp above revenue growth is not operating growth.",
)
TREND_BREAK_EPS_GROWTH = _spec(
    "growth.trend_break.latest_eps_growth",
    0.05,
    "diagnostics.py EPS-vs-revenue bridge",
    "Revenue down while EPS up means non-operating growth.",
)
TREND_BREAK_HIGH = _spec(
    "growth.trend_break.high",
    0.03,
    "diagnostics.py trend-break branch",
    "High case is capped at 3% until a catalyst is verified.",
)
RECENT_PLUS_PP = _spec(
    "growth.recent_plus_pp",
    0.02,
    "diagnostics.py forward-anchor policy",
    "Base growth must not exceed the latest reported growth by more than 2pp.",
)
BASE_FLOOR = _spec(
    "growth.base_floor",
    -0.05,
    "diagnostics.py forward-anchor policy",
    "Floor avoids a false negative terminal value; below this the company is a special case.",
)
BASE_CAP = _spec(
    "growth.base_cap",
    0.12,
    "diagnostics.py forward-anchor policy",
    "No company is modeled above 12% perpetual growth without a separate case.",
)
HIGH_CAP = _spec(
    "growth.high_cap",
    0.15,
    "diagnostics.py forward-anchor policy",
    "High scenario ceiling; values above this need a company-specific note.",
)
LOW_FLOOR = _spec(
    "growth.low_floor",
    -0.20,
    "diagnostics.py forward-anchor policy",
    "Low scenario floor for a going-concern forecast.",
)

# Sector caps applied when diagnostics become assumptions.  These are model
# policy, not data facts; the report shows raw -> applied whenever they fire.
SECTOR_GROWTH_CAPS: dict[str, GateSpec] = {
    "consumer": _spec(
        "sector.consumer.growth_cap",
        0.10,
        "policy.py sector policy",
        "Consumer durable/food & beverage growth assumption ceiling.",
    ),
    "energy": _spec(
        "sector.energy.growth_cap",
        0.06,
        "policy.py sector policy",
        "Energy is priced from KPIs; generic revenue growth is only a fallback.",
    ),
    "generic": _spec(
        "sector.generic.growth_cap",
        0.08,
        "policy.py sector policy",
        "Generic non-financial growth ceiling.",
    ),
}

SECTOR_MARGIN_CAPS: dict[str, GateSpec] = {
    "consumer": _spec("sector.consumer.margin_cap", 0.55, "policy.py sector policy", "Consumer margin ceiling."),
    "energy": _spec("sector.energy.margin_cap", 0.35, "policy.py sector policy", "Energy margin ceiling."),
    "generic": _spec("sector.generic.margin_cap", 0.45, "policy.py sector policy", "Generic margin ceiling."),
}

PAYOUT_BOUNDS = _spec(
    "assumption.payout_bounds",
    (0.15, 0.90),
    "policy.py capital-return policy",
    "Extreme payout ratios are clipped and reported; they are not treated as forecasts.",
)
CONVERSION_BOUNDS = _spec(
    "assumption.fcf_conversion_bounds",
    (0.35, 1.30),
    "policy.py cash-conversion policy",
    "Extreme FCF conversion is clipped and reported; capex anomalies need manual review.",
)
ROE_BOUNDS = _spec(
    "assumption.roe_bounds",
    (0.03, 0.20),
    "policy.py financial normalization",
    "Listed-bank/insurer normalized ROE range.",
)
FINANCIAL_PAYOUT_BOUNDS = _spec(
    "assumption.financial_payout_bounds",
    (0.15, 0.85),
    "policy.py financial capital-return policy",
    "Financial payout is normalized to the observed policy range.",
)
FCF_FALLBACK_HURDLE = _spec(
    "cashflow.fcff_fallback_hurdle",
    0.07,
    "policy.py DCF hurdle default",
    "When FCFF equity is non-positive the fallback DPS test uses the model's base hurdle.",
)


def gate_event(
    spec: GateSpec,
    raw: float,
    applied: float,
    *,
    reason: str | None = None,
) -> dict[str, object]:
    """Record a gate hit; the value must actually change."""

    return {
        "key": spec.key,
        "raw": float(raw),
        "applied": float(applied),
        "source": spec.source,
        "rationale": spec.rationale,
        "reason": reason or spec.rationale,
        "review_by": spec.review_by,
    }


def clip_with_gate(
    value: float,
    low: float,
    high: float | None,
    spec: GateSpec,
    *,
    gates: list[dict[str, object]],
) -> float:
    applied = value
    if high is not None:
        applied = min(applied, high)
    applied = max(applied, low)
    if applied != value:
        gates.append(gate_event(spec, value, applied))
    return applied
