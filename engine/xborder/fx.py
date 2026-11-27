"""Fixed translation of investor cash flows and cross-listing comparisons."""

from collections.abc import Mapping
from functools import lru_cache
from math import isfinite
from pathlib import Path
from types import MappingProxyType

import yaml


@lru_cache(maxsize=1)
def cny_per_unit() -> Mapping[str, float]:
    config = Path(__file__).resolve().parents[1] / "data" / "valuation_fx.yaml"
    units = yaml.safe_load(config.read_text(encoding="utf-8"))["cny_per_unit"]
    if units.get("CNY") != 1 or any(
        type(v) not in (float, int) or not isfinite(v) or v <= 0
        for v in units.values()
    ):
        raise ValueError("固定汇率表需要正数，人民币基准须为 1")
    return MappingProxyType(units)


def fixed_rate(source: str, target: str) -> float | None:
    rates = cny_per_unit()
    if source not in rates or target not in rates:
        return None
    return rates[source] / rates[target]


def in_cny(amount: float | None, currency: str) -> float | None:
    rate = cny_per_unit().get(currency)
    return amount * rate if rate is not None and amount is not None else None
