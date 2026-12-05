"""Nuclear lifecycle cash model: disclosures first, sourced analogues second.

Policy and reference values live in industry_kpis.yaml. This is a transparent
company-level proxy, not a reactor engineering budget or a bank commitment.
"""

from calendar import monthrange
from copy import deepcopy
from datetime import date, timedelta
from functools import lru_cache
from math import exp, isfinite
from pathlib import Path
from typing import Any, Callable

import yaml

from .funding import fund_cash
from .models import CompanyHistory


@lru_cache(maxsize=1)
def references() -> dict[str, Any]:
    data = yaml.safe_load(
        (Path(__file__).resolve().parents[1] / "data" / "industry_kpis.yaml").read_text(
            encoding="utf-8"
        )
    )
    return data["nuclear_estimation"]


def month_index(raw: object) -> int | None:
    try:
        year, month = map(int, str(raw)[:7].split("-"))
        return year * 12 + month - 1 if 1 <= month <= 12 else None
    except (TypeError, ValueError):
        return None


def month_text(index: int) -> str:
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def project_return(unit: dict[str, Any]) -> dict[str, Any]:
    """Calculate a standalone project IRR only from a sourced complete cash series.

    This is a diagnostic: project history is not added to future company capex.
    Cash flows are annual and occur at year-end.  A single sign change is
    required to avoid reporting an arbitrary root for unconventional flows.
    """
    unavailable = {"status": "unavailable", "irr": None,
                   "reason": "缺少有来源的完整项目独立现金流，不能用公司现金代理估算项目收益率"}
    data = unit.get("project_cashflows")
    if (not isinstance(data, dict) or not isinstance(data.get("source"), str)
            or not data["source"].strip() or data.get("complete_lifecycle") is not True):
        return unavailable
    basis = data.get("basis")
    currency = data.get("currency")
    rows = data.get("annual_cashflows")
    if (basis not in ("unlevered", "equity") or not isinstance(currency, str)
            or not currency.strip() or not isinstance(rows, list) or len(rows) < 2):
        return {**unavailable, "reason": "项目现金流缺少完整年度序列、币种或融资口径"}
    years = [row.get("year") if isinstance(row, dict) else None for row in rows]
    values = [row.get("amount") if isinstance(row, dict) else None for row in rows]
    if (any(isinstance(y, bool) or not isinstance(y, int) for y in years)
            or any(b != a + 1 for a, b in zip(years, years[1:]))
            or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) for v in values)):
        return {**unavailable, "reason": "项目现金流必须为连续年度、有限数值"}
    signs = [1 if v > 0 else -1 for v in values if v != 0]
    if not signs or signs[0] != -1 or signs[-1] != 1 or any(a > b for a, b in zip(signs, signs[1:])):
        return {**unavailable, "reason": "项目现金流缺少唯一常规收益率或存在多次变号"}
    scale = max(abs(v) for v in values)

    def value(log_rate: float) -> float:
        exponents = [-i * log_rate for i in range(len(values))]
        shift = max(exponents)
        return sum((v / scale) * exp(e - shift) for v, e in zip(values, exponents))

    low, high = -1.0, 1.0
    while value(low) <= 0 and low > -512:
        low *= 2
    while value(high) >= 0 and high < 512:
        high *= 2
    if value(low) <= 0 or value(high) >= 0:
        return {**unavailable, "reason": "项目收益率无法在数值范围内唯一反解"}
    for _ in range(100):
        mid = (low + high) / 2
        if value(mid) > 0:
            low = mid
        else:
            high = mid
    return {"status": "ok", "irr": exp((low + high) / 2) - 1, "basis": basis,
            "source": data["source"], "currency": currency, "years": years, "annual_cashflows": values,
            "reason": "项目独立完整生命周期现金流；不等同公司股价隐含收益率"}


def balance_anchor(history, *, require_debt=True):
    quoted = history.current_price_date.isoformat()
    anchor = max((b for b in history.interim_balances
                if history.latest.period_end.isoformat() < b["period_end"] <= b["filed"] <= quoted),
               key=lambda b: b["period_end"], default=None)
    if anchor and require_debt and anchor.get("debt") is None:
        raise ValueError(f"{anchor['period_end']}中期有息负债不可得，已暂停估价；未退回旧期债务。"
                         + anchor.get("debt_evidence", {}).get("reason", ""))
    if anchor and not require_debt and any(anchor.get(k) is None for k in ("cash", "equity")):
        raise ValueError(f"{anchor['period_end']}中期现金或权益不可得，已暂停估价；未退回旧期余额。")
    return anchor


def month_boundary(d):
    return d.year * 12 + d.month - 1 + (d.day - 1) / monthrange(d.year, d.month)[1]


def nuclear_periods(start, quote, end_year):
    """Intervals start inclusive, end exclusive. A quote is a close-of-day price."""
    cursor = start + timedelta(days=1)
    first_future = quote + timedelta(days=1)
    while cursor.year <= end_year:
        end = date(cursor.year + 1, 1, 1)
        if cursor < first_future < end:
            end = first_future
        yield cursor, end, end <= first_future
        cursor = end


class NuclearCashModel:
    def __init__(
        self,
        history: CompanyHistory,
        units: list[dict[str, Any]],
        panel: dict[str, Any],
        revenue_at: Callable[[dict[str, Any], int, float, float], float],
    ) -> None:
        ref = references()
        policy = {
            **ref["policy"],
            **(panel.get("tier2", {}).get("cashflow_policy") or {}),
        }
        if not (0 <= policy["debt_fraction"] <= 1) or policy["loan_rate"] < 0:
            raise ValueError("核电借款比例须在0..1，利率不得为负")
        if policy["repayment_years"] <= 0 or policy["maintenance_to_depreciation"] < 0:
            raise ValueError("核电还款期限须为正，维护投资比例不得为负")
        self.policy = policy
        self.notes = [policy["basis"], policy["source"], policy["maintenance_basis"]]
        self.base_year = history.latest.year
        self.start = (self.base_year + 1) * 12
        latest = history.latest
        if latest.cfo is None or latest.depreciation is None:
            raise ValueError(
                "核电现金流需要当前经营现金流和折旧，不能用历史FCF转化率代替"
            )
        if policy.get("available_cash_fin", latest.cash) is None or latest.debt is None:
            raise ValueError("核电融资桥需要当前现金和有息负债")
        if (
            latest.investment_income_cash is None
            or latest.total_equity is None
            or latest.equity is None
        ):
            raise ValueError(
                "核电现金桥缺少现金投资收益或含少数股东权益，不能补零/全归母"
            )
        if latest.total_equity <= 0 or not 0 <= latest.equity <= latest.total_equity:
            raise ValueError("核电归母权益/总权益比例无效")
        anchor = balance_anchor(history)
        self.anchor_date = date.fromisoformat(anchor["period_end"]) if anchor else latest.period_end
        self.parent_fraction = anchor["equity"] / anchor["total_equity"] if anchor else latest.equity / latest.total_equity
        self.investment_cash = latest.investment_income_cash
        self.policy = {**policy, "parent_cash_fraction": self.parent_fraction}
        self.notes.append(
            f"现金假设：借款利率{policy['loan_rate']:.2%}，建设融资上限{policy['debt_fraction']:.0%}，还款{policy['repayment_years']}年，维护/折旧{policy['maintenance_to_depreciation']:.2%}，归母现金比例{self.parent_fraction:.2%}。"
        )
        self.notes.append(
            "股东现金为融资后可分配金额，不是公司派息承诺；利润仍为净利率代理，权益按利润、分配及融资衔接；EPS/BVPS不参与核电现金估值。"
        )
        self.notes.append(
            "合营/联营等投资现金收益单列，按最新年度不增长延续至在运资产剩余经济期；未把投资利润直接当现金。"
        )
        self.notes.append(
            "建设支出与经营现金均先用合并口径，项目权益不再重复乘；合并现金流按归母权益/总权益比例估计归母份额（非逐项目少数股东分配）；新配套融资单独归母。"
        )
        self.notes.append("可用资金默认全部账面现金，可覆盖；未核实受限资金。配套融资先留作建设储备，不立即当分红；寿命末未用储备只释放一次。")
        self.cash = policy.get("available_cash_fin", latest.cash)
        if self.cash < 0:
            raise ValueError("可用现金不得为负")
        self.debt = anchor["debt"] if anchor else latest.debt
        self.initial_principal = self.debt / policy["repayment_years"]
        self.new_loans = []
        self.units = deepcopy(units)
        self.disclosures = []
        self.capex = []
        for unit in self.units:
            cod = month_index(unit.get("commercial_date"))
            future = unit.get("status") != "operating" or (cod and cod >= self.start)
            tech = ref["technologies"].get(unit.get("reactor_type")) or {}
            disclosed = (
                unit.get("construction_months") is not None
                and unit.get("operating_life_years") is not None
                and (
                    unit.get("static_cost_cny") is not None
                    or unit.get("remaining_capex_cny") is not None
                )
            )
            if future and not tech and not disclosed:
                raise ValueError(
                    f"核电项目 {unit['id']} 缺少型号，无法选择同型号建设估算"
                )
            if future:
                if unit.get("commercial_date") and cod is None:
                    raise ValueError(
                        f"{unit['id']} 非法投产日期 {unit['commercial_date']}"
                    )
                months = int(
                    unit.get("construction_months", tech.get("construction_months"))
                )
                begin = month_index(unit.get("construction_start"))
                if unit.get("construction_start") and begin is None:
                    raise ValueError(f"{unit['id']} 非法开工日期 {unit['construction_start']}")
                manual = unit.get("manual_override_fields") or []
                if not isinstance(manual, list) or any(not isinstance(key, str) for key in manual):
                    raise ValueError(f"{unit['id']} 手工输入来源标记格式无效")
                cod_basis = ("用户手工假设，非已核实披露" if "commercial_date" in manual
                             else "项目表给定日期（来源见项目资料，未另行验证）")
                if cod is None:
                    if begin is None:
                        raise ValueError(f"{unit['id']} 缺少投产日和开工日，无法推算投产时间")
                    cod = begin + months
                    unit["commercial_date"] = month_text(cod)
                    cod_basis = "由项目表开工月加工期估算，不是已披露投产日期"
                    self.notes.append(f"{unit['id']} 投产月按开工+{months}个月估算")
                start_basis = ("用户手工假设，非已核实披露" if "construction_start" in manual
                               else "项目表给定开工日期（来源见项目资料，未另行验证）")
                if begin is None:
                    begin = cod - months
                    start_basis = "按投产月减工期估算，非披露开工日期"
                life = int(
                    unit.get("operating_life_years", tech.get("operating_life_years"))
                )
                unit["retirement_year"] = int(
                    unit.get("retirement_year", cod // 12 + life)
                )
                ownership = float(unit.get("ownership_pct", 100)) / 100.0
                if not 0 <= ownership <= 1:
                    raise ValueError(f"{unit['id']} 权益比例超出0..100")
                if months <= 0 or life <= 0:
                    raise ValueError(f"{unit['id']} 工期和运营年限必须为正")
                static = unit.get("static_cost_cny")
                cost_source = unit.get("cost_source") or "项目输入（未提供金额来源，待核实）"
                basis = "项目输入静态投资（披露或研究假设，以金额来源为准）"
                if static is None and unit.get("remaining_capex_cny") is None:
                    cost_mw = tech["cost_cny_per_mw"]
                    cost_source = tech.get("source") or "同型号参考造价（缺来源，待核实）"
                    if tech.get("includes_interest"):
                        # Uniform draws: average construction debt is half the
                        # financed budget. Strip estimated IDC before adding
                        # explicit interest in the annual financing bridge.
                        cost_mw /= (
                            1
                            + policy["loan_rate"]
                            * policy["debt_fraction"]
                            * months
                            / 24
                        )
                    static = cost_mw * unit["capacity_mw"]
                    basis = "同型号造价估算（动态造价剔除估算建设期利息）"
                construction_begin = begin
                remaining = unit.get("remaining_capex_cny")
                snapshot = month_index(unit.get("capex_as_of"))
                if remaining is not None:
                    if snapshot is None:
                        raise ValueError(f"{unit['id']} 剩余投资缺少基准日期")
                    begin = snapshot + 1
                    budget = remaining if ownership > 0 else 0
                    basis = "项目输入剩余建设支出；按基准日后剩余月份均摊（来源见金额来源）"
                else:
                    budget = static if ownership > 0 else 0
                if budget < 0:
                    raise ValueError(f"{unit['id']} 剩余建设支出不能为负")
                denominator = cod - begin
                if denominator <= 0 and cod >= self.start:
                    raise ValueError(f"{unit['id']} 建设起止日期无效")
                self.capex.append(
                    (begin, cod, budget / denominator if denominator > 0 else 0)
                )
                self.disclosures.append(
                    {
                        "id": unit["id"],
                        "type": unit.get("reactor_type"),
                        "commercial_date": unit["commercial_date"],
                        "commercial_date_basis": cod_basis,
                        "construction_start": month_text(construction_begin),
                        "construction_start_basis": start_basis,
                        "capex_allocation_start": month_text(begin),
                        "construction_months": months,
                        "construction_months_basis": ("用户手工假设" if "construction_months" in manual else
                            "项目输入" if unit.get("construction_months") is not None else "同型号参考估算"),
                        "construction_months_source": ("用户手工输入（待核实）" if "construction_months" in manual else
                            unit.get("source") if unit.get("construction_months") is not None else tech.get("source")),
                        "project_source": unit.get("source"),
                        "ownership_pct": ownership * 100,
                        "ownership_basis": "项目输入；上游缺值可能按100%代理",
                        "basis": basis,
                        "source": cost_source,
                        "capex_as_of": unit.get("capex_as_of"),
                        "budget_cny": budget,
                        "estimated_pre_forecast_capex_cny": max(0, min(cod, self.start) - begin)
                        * (budget / denominator if denominator > 0 else 0),
                        "estimated_pre_forecast_capex_basis": "按均匀支出假设推算，非实际已投入；不纳入预测期现金支出",
                        "remaining_capex_cny": max(0, cod - max(begin, self.start))
                        * (budget / denominator if denominator > 0 else 0),
                        "project_return": project_return(unit),
                    }
                )
            else:
                unit["retirement_year"] = int(
                    unit.get(
                        "retirement_year",
                        self.base_year + policy["existing_remaining_years"],
                    )
                )
        self.end_year = max(u["retirement_year"] for u in self.units)
        self.last_cod_year = max(
            [self.base_year] + [end // 12 for _, end, _ in self.capex]
        )
        base_revenue = sum(revenue_at(u, self.base_year, 1.0, 1.0) for u in self.units)
        if base_revenue <= 0:
            raise ValueError(
                "核电运营现金流代理缺少已投产机组基准；需提供项目经营现金流"
            )
        self.operating_cost_margin = 1 - latest.cfo / base_revenue
        self.maintenance_margin = (
            latest.depreciation / base_revenue * policy["maintenance_to_depreciation"]
        )
        self.transaction = panel.get("tier2", {}).get("transaction") or {}
        self.rows = []
        self.notes.append(
            "核电：经营现金按当前CFO与项目基准收入校准净经营现金成本；成本随发电量而非电价变化；维护资本开支以披露更新支出/折旧比例估算，非逐台维护预算。"
        )
        self.notes.append(
            "建设期支出按月份均摊；融资缺口按配置比例借款，余款先用可用现金、再假设增发；不要求原股东补资，不假定无限贷款。"
        )
        self.notes.append(
            "经营现金成本含税费和营运资本的历史净效应；利息按融资现金流口径单列，未建逐台燃料/税务模型。"
        )
        self.notes.append(
            "按有限运营期折现，含付息还本；不再扣第二次净债务、不使用历史负FCF转化率或DPS替代。"
        )
        self.notes.append(
            "在运归并项目剩余寿命、借款比例及还款期限为可覆盖研究假设；未逐台审计退役准备金。"
        )

    def year(
        self,
        year: int,
        revenue: float,
        maintenance_revenue: float,
        consolidation: float = 1.0,
        utilization: float = 1.0,
        *,
        issue_price: float,
        start: date, end: date, consolidated_from: date,
    ) -> float:
        p = self.policy
        fraction = (end - start).days / (date(year + 1, 1, 1) - date(year, 1, 1)).days
        cfo = revenue - maintenance_revenue * utilization * self.operating_cost_margin
        investment = (
            self.investment_cash * consolidation
            if year < self.base_year + p["existing_remaining_years"]
            else 0.0
        )
        maintenance = maintenance_revenue * self.maintenance_margin
        construction = sum(
            max(0, min(month_boundary(end), stop) - max(month_boundary(consolidated_from), begin)) * monthly
            for begin, stop, monthly in self.capex
        )
        opening_debt = self.debt
        placement = 0.0
        listing = self.transaction.get("placement_listing_date")
        placement_date = date.fromisoformat(listing if len(listing) != 7 else listing + "-01") if listing else None
        if placement_date is not None and start <= placement_date < end:
            placement = float(self.transaction.get("placement_raise_cny_bn") or 0) * 1e9
        scheduled = self.initial_principal if year <= self.base_year + p["repayment_years"] else 0.0
        scheduled += sum(amount / p["repayment_years"] for first, amount in self.new_loans
                         if first <= year < first + p["repayment_years"])
        principal = min(opening_debt, fraction * scheduled)
        last_debt_year = max(
            [self.base_year + p["repayment_years"]]
            + [start + p["repayment_years"] - 1 for start, _ in self.new_loans]
        )
        if year >= last_debt_year and end == date(year+1, 1, 1):
            principal = opening_debt  # contractual final payment clears float residue
        interest = opening_debt * p["loan_rate"] * fraction
        gap = max(
            0.0,
            construction
            + maintenance
            + interest
            + principal
            - cfo
            - investment
            - self.cash
            - (placement / self.parent_fraction if self.parent_fraction else 0),
        )
        borrowing = min(gap, construction * p["debt_fraction"])
        # Mid-year draw assumption: half a year's interest on new loans.
        interest += borrowing * p["loan_rate"] * fraction / 2
        if borrowing:
            self.new_loans.append((max(year + 1, self.last_cod_year + 1), borrowing))
        self.debt += borrowing - principal
        free_cash = (
            cfo
            + investment
            - maintenance
            - construction
            - interest
            - principal
            + borrowing
        )
        funding = fund_cash(free_cash * self.parent_fraction,
                            self.cash * self.parent_fraction + placement, issue_price)
        equity_cash = funding["distribution"]
        # Unspent reserves are released once at the finite asset's end.
        release = funding["closing_cash"] if year == self.end_year and end == date(year+1, 1, 1) else 0.0
        funding["closing_cash"] -= release
        equity_cash += release
        self.rows.append(
            {
                "year": year,
                "period_start": start.isoformat(),
                "period_end": (end - timedelta(days=1)).isoformat(),
                "opening_debt": opening_debt,
                "operating_cash": cfo,
                "investment_cash": investment,
                "parent_cash_fraction": self.parent_fraction,
                "maintenance_capex": maintenance,
                "construction_capex": construction,
                "interest": interest,
                "debt_repayment": principal,
                "new_borrowing": borrowing,
                **funding,
                "opening_cash": self.cash * self.parent_fraction,
                "reserve_release": release,
                "placement_cash": placement,
                "funding_gap": gap,
                "equity_cash_flow": equity_cash,
                "closing_debt": self.debt,
            }
        )
        self.cash = funding["closing_cash"] / self.parent_fraction if self.parent_fraction else 0.0
        return equity_cash
