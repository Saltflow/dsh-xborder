"""Named, auditable valuation rules.

Policy here is limited to rules that *detect* a regime or choose a model input.
It must not silently truncate a computed value.  Hard caps/floors were removed:
a large growth rate, a negative growth rate or an extreme payout must show up
in the output instead of being clipped.

Physical/accounting constraints (production cannot exceed reserves, months
must be 0..12, ownership 0..1, dividends non-negative) stay in the projection
code because they are facts about the asset, not valuation gates.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RuleSpec:
    key: str
    value: float
    source: str
    rationale: str
    review_by: str = "2027-06-30"


def _rule(key: str, value: float, source: str, why: str) -> RuleSpec:
    return RuleSpec(key=key, value=value, source=source, rationale=why)


# Detection thresholds, not value bounds.  They decide whether the recent
# trend is inconsistent with the long-run anchor; they do not change the
# measured growth rate itself.
TREND_BREAK_CAGR = _rule(
    "growth.trend_break.cagr",
    0.05,
    "diagnostics.py trend-break rule",
    "A positive seven-year CAGR cannot be extrapolated through a recent decline.",
)
TREND_BREAK_EPS_DIVERGENCE = _rule(
    "growth.trend_break.eps_divergence",
    0.05,
    "diagnostics.py EPS-vs-revenue bridge",
    "EPS growth more than 5pp above revenue growth is not operating growth.",
)
TREND_BREAK_EPS_GROWTH = _rule(
    "growth.trend_break.latest_eps_growth",
    0.05,
    "diagnostics.py EPS-vs-revenue bridge",
    "Revenue down while EPS up means non-operating growth.",
)

# DCF fallback is a model input, not a bound.
FCF_FALLBACK_HURDLE = _rule(
    "cashflow.fcff_fallback_hurdle",
    0.07,
    "policy.py DCF hurdle default",
    "When FCFF equity is non-positive the fallback DPS test uses the model's base hurdle.",
)
