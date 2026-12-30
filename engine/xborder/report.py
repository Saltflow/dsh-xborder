"""Markdown report renderer."""

from __future__ import annotations

from math import isfinite

from .business import overview
from .cashflow import (
    cash_flow_value,
    cash_period,
    discount_year,
    terminal_value_at_horizon,
    valuation_years,
)
from .fx import in_cny
from .history import (
    capital_allocation,
    central_price_payload,
    growth_summary,
    indexed_trajectory,
    peer_metrics,
    tsr_components,
    yearly_table,
)
from .model_specs import SPECS
from .models import CompanyHistory, ReportBundle, ValuationResult
from .universe import SECTOR_LABELS
from .util import (
    CURRENCY_NAMES,
    fmt_money,
    fmt_num,
    fmt_pct,
    fmt_price,
    fmt_shares,
    fmt_x,
    md_table,
)
from .util import median as median_or_none


def _money(value: float | None, currency: str, digits: int = 1) -> str:
    return fmt_money(value, currency, unit="bn", digits=digits)


def _pct(value: float | None, digits: int = 1) -> str:
    if isinstance(value, list):
        return " → ".join(fmt_pct(v, digits) for v in value)
    return fmt_pct(value, digits)


def _x(value: float | None, digits: int = 1) -> str:
    return fmt_x(value, digits)


def _num(value: float | None, digits: int = 1) -> str:
    return fmt_num(value, digits)


def _price(value: float | None, currency: str) -> str:
    return fmt_price(value, currency)


def _axis_text(value: float, kind: str) -> str:
    """Format a heatmap axis value by its declared kind."""

    return _x(value) if kind == "multiple" else _pct(value)


def _window(history: CompanyHistory) -> str:
    return f"FY{history.first.year}–FY{history.latest.year}（{len(history.years)} 个财年）"


_CN_DIGITS = {0: "零", 1: "一", 2: "二", 3: "三", 4: "四", 5: "五",
              6: "六", 7: "七", 8: "八", 9: "九", 10: "十"}


def _cn_number(value: int) -> str:
    if value in _CN_DIGITS:
        return _CN_DIGITS[value]
    if 10 < value < 20:
        return "十" + _CN_DIGITS[value % 10]
    return str(value)


def _history_cn(history: CompanyHistory) -> str:
    return f"{_cn_number(len(history.years))}年"


def _appendix_number(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (int, float)):
        if not isfinite(float(value)):
            return "—"
        text = f"{value:,.6f}".rstrip("0").rstrip(".")
        return text or "0"
    if isinstance(value, (list, tuple)):
        return "、".join(_appendix_number(item) for item in value)
    return str(value)


def _appendix_amount(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, (int, float)):
        if not isfinite(float(value)):
            return "—"
        return f"{value:,.0f}" if abs(value) >= 1000 else f"{value:,.2f}"
    return str(value)


def _appendix_text(value) -> str:
    if isinstance(value, dict):
        return "；".join(f"{key}：{_appendix_text(item)}" for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return "；".join(_appendix_text(item) for item in value)
    return _appendix_number(value)


def _appendix_terminal(value, currency: str) -> str:
    if isinstance(value, dict):
        return "；".join(f"{_rate(rate)}：{_price(amount, currency)}"
                        for rate, amount in value.items())
    return _price(value, currency) if isinstance(value, (int, float)) else _appendix_number(value)


def _relative_to_buy(current: float, buy: float) -> str:
    if current is None or current <= 0 or buy is None or buy <= 0:
        return "—"
    if current > buy:
        return f"需下跌 {(1.0 - buy / current) * 100:.1f}%"
    return f"低于买入价 {(1.0 - current / buy) * 100:.1f}%"


def _current_irr(result: ValuationResult) -> str:
    rate = result.implied_discount_rate
    if rate is None:
        rate = result.current_irr
    return _pct(rate) if rate is not None else "—"


# Same-chain growth driver used to invert the price-implied growth rate.  Kept
# in sync with valuation._GROWTH_LIKE_DRIVERS; nuclear has no single driver.
_DRIVER_GROWTH_KEYS = {
    "statement": "revenue_growth",
    "coal": "volume_growth",
    "oil_gas": "volume_growth",
    "bank": "asset_growth",
    "insurance": "roe",
}

_DRIVER_GROWTH_LABELS = {
    "statement": "收入增速",
    "coal": "销量增速",
    "oil_gas": "产量增速",
    "bank": "资产增速",
    "insurance": "集团ROE",
}


def _coal_model(bundle: ReportBundle) -> bool:
    return (bundle.driver_model or {}).get("profile") in ("coal", "mineral_mining")


def _model_text(bundle: ReportBundle) -> list[str]:
    model = bundle.driver_model or {}
    spec = SPECS.get(model.get("profile"))
    if spec and model.get("status") == "ok":
        return [f"**{spec['name']}**", *spec["formulas"]]
    if not bundle.valuations:
        return [f"模型未获得所需输入。{_failure_reason(bundle)}"]
    projection = bundle.valuations["base"].projection
    return [f"基准现金流口径 {projection.cash_flow_basis}，期末处理 {projection.terminal_mode}。"]


def _rate(value: float) -> str:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{100 * numeric:.10g}%"


def _share_basis_table(history):
    from .shares import share_basis
    basis = share_basis(history)
    rows = []
    for key, label in (("annual", "年度股数校验值"), ("current", "直接披露股数")):
        item = basis[key]
        selected = basis["selected_observation"]
        purpose = ("仅交叉校验；历史EPS/BVPS保留当期披露" if key == "annual" else "未采用")
        if selected and selected["value"] == item["value"] and selected["as_of"] == item["as_of"]:
            purpose = basis["uses"]["current"]
        elif selected is None and key == "current":
            purpose = basis["uses"]["current"]
        kind = item["kind"]
        if key == "current" and history.company.key == "BRK-B":
            label = "Class B 等价股本"
        rows.append([label, fmt_shares(item["value"]), kind, item["source"],
                     item["as_of"], purpose])
    return ("**股数口径**\n\n" + md_table(["口径", "股数", "原始/推算", "来源", "报告期", "用途"], rows)
            + "\n\n" + basis["uses"]["historical"] + "。选择依据：" + basis["reason"] + "。"
            + basis["disclosure"])


def _starting_metrics(history: CompanyHistory) -> list[list[str]]:
    company = history.company
    latest = history.latest
    market_cap = history.market_cap_fin
    net_cash = (
        (latest.cash or 0.0) - (latest.debt or 0.0)
        if latest.cash is not None and latest.debt is not None
        else None
    )
    liquidity_label = "现金及等价物" if company.is_financial else "净现金 / (有息债务)"
    liquidity_value = (
        _money(latest.cash, company.financial_currency)
        if company.is_financial
        else (_money(net_cash, company.financial_currency) if net_cash is not None else "—")
    )
    rows = [
        ["最新财年", f"FY{latest.year}（{latest.period_end.isoformat()}）"],
        ["营业收入", _money(latest.revenue, company.financial_currency)],
        ["归母净利润", _money(latest.net_income, company.financial_currency)],
        ["EPS", _num(latest.eps, 2)],
        ["BVPS", _num(latest.bvps, 2)],
        ["ROE", _pct(latest.roe)],
        ["当前市值", _money(market_cap, company.financial_currency)],
        *(
            [
                [
                    "TTM 收入（最新季度滚动）",
                    _money(history.ttm_revenue, company.financial_currency),
                ]
            ]
            if history.ttm_revenue
            and latest.revenue
            and company.sector != "financial"
            and abs(history.ttm_revenue / latest.revenue - 1) > 0.03
            else []
        ),
        [liquidity_label, liquidity_value],
        ["财报币种", f"{company.financial_currency}（{CURRENCY_NAMES.get(company.financial_currency, '')}）"],
    ]
    if company.price_currency != company.financial_currency:
        rows.append(
            [
                "价格币种",
                f"{company.price_currency}；当前价折合 {_price(history.current_price_fin, company.financial_currency)}",
            ]
        )
    return rows


def _peer_table(bundle: ReportBundle) -> str:
    rows: list[list[str]] = []
    for history in [bundle.target, *bundle.peers]:
        metrics = peer_metrics(history)
        rows.append(
            [
                f"{history.company.name}（{history.company.key}）",
                history.company.market,
                history.company.subsector,
                _pct(metrics["revenue_cagr"]),
                _pct(metrics["net_income_cagr"]),
                _pct(metrics["eps_cagr"]),
                _pct(metrics["bvps_cagr"]),
                _pct(metrics["avg_roe"]),
                _pct(metrics["avg_net_margin"]),
                (
                    "N/M"
                    if history.company.is_financial
                    else _pct(metrics["avg_fcf_conversion"])
                ),
                _pct(metrics["avg_payout"]),
            ]
        )
    return md_table(
        [
            "公司",
            "市场",
            "子行业",
            "收入年化",
            "净利年化",
            "EPS年化",
            "BVPS年化",
            "平均ROE",
            "平均净利率",
            "FCF转化",
            "派息中位",
        ],
        rows,
    )


def _valuation_peer_table(bundle: ReportBundle) -> str:
    rows: list[list[str]] = []
    for history in [bundle.target, *bundle.peers]:
        metrics = peer_metrics(history)
        rows.append(
            [
                f"{history.company.name}",
                history.company.market,
                _money(metrics["market_cap_cny"], "CNY"),
                _x(metrics["current_pe"]),
                _x(metrics["current_pb"]),
                _pct(metrics["current_div_yield"]),
                _pct(metrics["tsr"]),
                f"{history.first.year}–{history.latest.year}",
            ]
        )
    return md_table(
        [
            "公司",
            "市场",
            "市值（固定折算人民币）",
            "当前PE",
            "当前PB",
            "当前股息率",
            "区间TSR",
            "区间",
        ],
        rows,
    )


def _peer_valuation_note(bundle: ReportBundle) -> str:
    peer_rows = [peer_metrics(peer) for peer in bundle.peers]
    peer_pes = [row["current_pe"] for row in peer_rows if row["current_pe"]]
    peer_pbs = [row["current_pb"] for row in peer_rows if row["current_pb"]]
    peer_yields = [row["current_div_yield"] for row in peer_rows if row["current_div_yield"]]
    target = peer_metrics(bundle.target)
    parts: list[str] = []
    if peer_pes and target["current_pe"]:
        median_pe = median_or_none(peer_pes)
        parts.append(
            f"目标PE {_x(target['current_pe'])}，同行中位数 {_x(median_pe)}"
        )
    if peer_pbs and target["current_pb"]:
        median_pb = median_or_none(peer_pbs)
        parts.append(
            f"目标PB {_x(target['current_pb'])}，同行中位数 {_x(median_pb)}"
        )
    if peer_yields and target["current_div_yield"]:
        median_yield = median_or_none(peer_yields)
        parts.append(
            f"目标股息率 {_pct(target['current_div_yield'])}，同行中位数 {_pct(median_yield)}"
        )
    if not parts:
        return "同行估值数据不足，无法计算相对溢价。"
    return "；".join(parts) + "。这只是相对估值参照，不构成目标价的直接依据。"


def _peer_trajectory_table(
    bundle: ReportBundle, field: str, label: str
) -> str:
    companies = [bundle.target, *bundle.peers]
    years = sorted({year.year for history in companies for year in history.years})
    points_by_company = {
        history.company.key: {
            point["year"]: point for point in indexed_trajectory(history, field)
        }
        for history in companies
    }
    rows = []
    for history in companies:
        row = [f"{history.company.name}（{history.company.market}）"]
        for year in years:
            point = points_by_company.get(history.company.key, {}).get(year)
            index = point.get("index") if point else None
            row.append(_num(index, 1) if index is not None else "—")
        rows.append(row)
    return md_table(
        [f"{label}（首年=100）", *[f"Y{year}" for year in years]],
        rows,
    )


def _peer_rank_table(bundle: ReportBundle) -> str:
    companies = [bundle.target, *bundle.peers]
    rows = [peer_metrics(history) for history in companies]
    field = "bvps_cagr" if bundle.target.company.is_financial else "eps_cagr"
    fields = {
        "revenue_cagr": "收入CAGR",
        field: "EPS/BVPS CAGR",
        "avg_roe": "ROE",
        "current_pe": "PE",
        "current_pb": "PB",
    }

    def rank_map(key: str, reverse: bool = True) -> dict[str, int]:
        valid = [
            (row.get("key"), row.get(key))
            for row in rows
            if row.get(key) is not None
        ]
        valid.sort(key=lambda item: item[1], reverse=reverse)
        return {key_value: index + 1 for index, (key_value, _) in enumerate(valid)}

    ranks = {
        key: rank_map(key, reverse=key not in ("current_pe", "current_pb"))
        for key in fields
    }
    table = []
    for row in rows:
        key = row.get("key")
        history = next(
            history for history in companies if history.company.key == key
        )
        index = indexed_trajectory(
            history,
            "bvps" if bundle.target.company.is_financial else "eps",
        )
        last_index = next(
            (point["index"] for point in reversed(index) if point["index"] is not None),
            None,
        )
        table.append(
            [
                str(row.get("name") or key),
                *(str(ranks[field].get(key, "—")) for field in fields),
                _num(last_index, 1) if last_index is not None else "—",
            ]
        )
    return md_table(
        ["公司", *fields.values(), "末期指数"],
        table,
    )


def _peer_trajectory_text(bundle: ReportBundle) -> str:
    if not bundle.peers:
        return "本次没有可用同行，无法做行业轨迹比较。"
    return (
        "下表把每家公司最早一年的收入/EPS（金融为BVPS）设为 100，"
        "只比较**同口径经营轨迹**，不把不同财年或不同币种的绝对金额直接相加。"
        "排名表的高低只是横截面描述：高增长/高ROE可能对应高PB，不能单独推出“更值得买”。"
    )


def _yearly_fundamental_table(history: CompanyHistory) -> str:
    include_margin = not history.company.is_financial
    rows = []
    for row in yearly_table(history):
        values = [
            f"FY{row['year']}",
            _money(row["revenue"], history.company.financial_currency),
            _money(row["net_income"], history.company.financial_currency),
            _num(row["eps"], 2),
            _num(row["bvps"], 2),
            _pct(row["roe"]),
        ]
        if include_margin:
            values.append(_pct(row["gross_margin"]))
        if not history.company.is_financial:
            values.extend(
                [
                    _money(row["cfo"], history.company.financial_currency),
                    _money(row["capex"], history.company.financial_currency),
                    _money(row["fcf"], history.company.financial_currency),
                ]
            )
        values.extend(
            [
                _num(row["dps"], 2),
                fmt_shares(row["shares"]),
                row["filing_date"],
            ]
        )
        rows.append(values)
    headers = ["财年", "收入", "归母净利", "EPS", "BVPS", "ROE"]
    if include_margin:
        headers.append("毛利率")
    if not history.company.is_financial:
        headers.extend(["CFO", "Capex", "FCF"])
    headers.extend(["DPS", "股本", "披露日"])
    return md_table(headers, rows)


def _yearly_market_table(history: CompanyHistory) -> str:
    rows = []
    for row in yearly_table(history):
        rows.append(
            [
                f"FY{row['year']}",
                _price(row["price"], history.company.price_currency),
                _x(row["pe"]),
                _x(row["pb"]),
                _pct(row["div_yield"]),
            ]
        )
    return md_table(["财年", "年末价", "PE", "PB", "股息率"], rows)


def _growth_table(history: CompanyHistory) -> str:
    summary = growth_summary(history)
    rows = [
        ["收入 CAGR", _pct(summary["revenue_cagr"])],
        ["归母净利 CAGR", _pct(summary["net_income_cagr"])],
        ["EPS CAGR", _pct(summary["eps_cagr"])],
        ["BVPS CAGR", _pct(summary["bvps_cagr"])],
        ["FCF CAGR", _pct(summary["fcf_cagr"])],
        ["DPS CAGR", _pct(summary["dps_cagr"])],
        ["平均 ROE", _pct(summary["avg_roe"])],
        ["平均净利率", _pct(summary["avg_net_margin"])],
        ["派息率中位数", _pct(summary["avg_payout"])],
        ["含股息 TSR（年末→年末）", _pct(summary["tsr"])],
        ["价格回报（不含股息）", _pct(summary["price_return"])],
        ["PE 中枢年化变化", _pct(summary["pe_change"])],
        ["PB 中枢年化变化", _pct(summary["pb_change"])],
    ]
    return md_table(["指标", "数值"], rows)


def _capital_table(history: CompanyHistory) -> str:
    allocation = capital_allocation(history)
    rows = [
        ["已取得年度合计 CFO", _money(allocation["total_cfo"], history.company.financial_currency)],
        ["已取得年度合计 Capex", _money(allocation["total_capex"], history.company.financial_currency)],
        ["已取得年度合计 FCF", _money(allocation["total_fcf"], history.company.financial_currency)],
        ["已取得年度合计现金分红", _money(allocation["total_dividends"], history.company.financial_currency)],
        ["已取得年度合计回购", _money(allocation["total_buybacks"], history.company.financial_currency)],
        ["(分红+回购)/FCF", _pct(allocation["net_payout_ratio"])],
        ["股本变化", _pct(allocation["shares_change"])],
    ]
    return md_table(["项目", "金额 / 比例"], rows) + "\n\n" + "\n\n".join(c["user_text"] for c in allocation["caveats"])


def _attribution_table(history: CompanyHistory) -> str:
    summary = growth_summary(history)
    rows = [
        ["EPS 增长", _pct(summary["eps_cagr"]), "经营/盈利"],
        ["PE 中枢变化", _pct(summary["pe_change"]), "估值扩张/收缩"],
        ["股息贡献（近似）", _pct(summary["dividend_contribution"]), "现金回报"],
        ["含股息 TSR", _pct(summary["tsr"]), "合计"],
    ]
    return md_table(["来源", "年化贡献", "性质"], rows)


def _attribution_driver(history: CompanyHistory) -> str:
    summary = growth_summary(history)
    values = {
        "EPS 增长": summary.get("eps_cagr"),
        "PE 中枢扩张": summary.get("pe_change"),
        "股息": summary.get("dividend_contribution"),
    }
    if summary.get("tsr") is None or None in values.values():
        return "回报分解资料不全，不判断主导因素。"
    driver = max(values, key=lambda key: abs(values[key]))
    return f"三项中变动幅度最大的是{driver.replace('扩张', '变化')}（{_pct(values[driver])}）。"


def _attribution_text(history: CompanyHistory) -> str:
    summary = growth_summary(history)
    tsr = summary["tsr"]
    eps = summary["eps_cagr"]
    pe = summary["pe_change"]
    dividend = summary["dividend_contribution"]
    if tsr is None:
        return "总回报数据不足，无法分解。"
    pieces = [f"含股息 TSR 约 **{_pct(tsr)}/年**"]
    if eps is not None:
        pieces.append(f"EPS 年化 **{_pct(eps)}**")
    if pe is not None:
        pieces.append(f"PE 中枢年化 **{_pct(pe)}**")
    if dividend is not None:
        pieces.append(f"股息贡献约 **{_pct(dividend)}**")
    return "；".join(pieces) + "。三者相加为近似值，未做再投资摩擦调整。"


def _growth_quality_table(bundle: ReportBundle) -> str:
    diagnostics = bundle.diagnostics or {}
    span = len(bundle.target.years)
    rows = [
        [
            f"{span}年首尾收入CAGR",
            _pct(diagnostics.get("reported_cagr")),
            "历史报表口径，可能受并购/追溯调整影响",
        ],
        *(
            [
                [
                    "organic 收入CAGR",
                    _pct(diagnostics.get("organic_cagr")),
                    "已按复核、可量化的并购收入桥接",
                ]
            ]
            if diagnostics.get("organic_available")
            else []
        ),
        [
            "最近2年收入CAGR",
            _pct(diagnostics.get("recent_2y_cagr")),
            "用最近3个财年计算",
        ],
        [
            diagnostics.get("latest_yoy_label") or "最新报告期同比",
            _pct(diagnostics.get("latest_yoy")),
            "优先使用最新中报/三季报同比",
        ],
        [
            "最新年度EPS增速",
            _pct(diagnostics.get("latest_annual_eps_growth")),
            "用于识别 EPS 与收入背离",
        ],
        [
            f"{span}年去极值增长",
            _pct(diagnostics.get("trimmed_growth")),
            "去掉两端极值后的均值；样本不足时按可用值；仅作参考",
        ],
        [
            "趋势断裂",
            "是" if diagnostics.get("trend_break") else "否",
            "；".join(diagnostics.get("trend_break_reasons") or []) or "未触发",
        ],
        [
            "数据置信度",
            str(diagnostics.get("confidence") or "unknown"),
            "低置信度不代表数字无效，而是需要更多披露/复核",
        ],
    ]
    return md_table(["指标", "数值", "说明"], rows)


def _gate_table(bundle: ReportBundle) -> str:
    gates = (bundle.diagnostics or {}).get("gates") or []
    if not gates:
        return ""
    rows = [
        [
            str(gate.get("key")),
            _pct(gate.get("raw")),
            _pct(gate.get("applied")),
            str(gate.get("source") or ""),
            str(gate.get("reason") or ""),
        ]
        for gate in gates
    ]
    return md_table(
        ["Gate", "原始值", "应用值", "来源", "原因"],
        rows,
    )


def _eps_bridge_table(bundle: ReportBundle) -> str:
    bridge = (bundle.diagnostics or {}).get("eps_bridge") or {}
    if not bridge:
        return "EPS bridge 数据不足（缺少连续两年 EPS/净利率/股本）。"
    rows = [
        [
            f"收入增长（FY{bridge.get('previous_year')}→FY{bridge.get('year')}）",
            _pct(bridge.get("revenue_growth")),
        ],
        ["净利率变化（相对变化）", _pct(bridge.get("margin_growth"))],
        [
            "净利率变化（百分点）",
            f"{bridge['margin_delta_pp']:+.1f}pp"
            if bridge.get("margin_delta_pp") is not None
            else "—",
        ],
        ["股本变化（回购为正）", _pct(bridge.get("share_effect"))],
        ["并购/一次性/交叉项残差", _pct(bridge.get("residual"))],
        ["EPS 增长", _pct(bridge.get("eps_growth"))],
    ]
    return md_table(["桥接项", "贡献"], rows)


def _event_table(bundle: ReportBundle) -> str:
    events = (bundle.events or {}).get("events") or []
    if not events:
        return "未登记并购/股本/一次性事件；基准不包含未公告的并购。"
    rows = []
    for event in events:
        stake = event.get("stake")
        rows.append(
            [
                str(event.get("close_date") or "—"),
                str(event.get("type") or "—"),
                str(event.get("target") or "—"),
                f"{stake * 100:.0f}%" if stake is not None else "—",
                "是" if event.get("same_control") is True else "否" if event.get("same_control") is False else "未知",
                "、".join(str(year) for year in event.get("restated_years") or []) or "—",
                str(event.get("currency") or "—"),
                _money(event.get("acquired_revenue"), bundle.target.company.financial_currency)
                if event.get("acquired_revenue") is not None
                else "未披露",
                _money(event.get("acquired_net_income"), bundle.target.company.financial_currency)
                if event.get("acquired_net_income") is not None
                else "未披露",
                str(event.get("confidence") or "unknown"),
                str(event.get("status") or "needs_review"),
                f"[来源]({event.get('source_url')})"
                if event.get("source_url")
                else "—",
            ]
        )
    return md_table(
        [
            "日期",
            "类型",
            "标的",
            "比例",
            "同一控制",
            "追溯年度",
            "币种",
            "并表收入",
            "并表净利",
            "置信度",
            "状态",
            "来源",
        ],
        rows,
    )


def _growth_quality_text(bundle: ReportBundle) -> str:
    if bundle.driver_model.get("profile") == "tech_cycle" and bundle.driver_model.get("tech_implied_growth"):
        return "**增长诊断**：近期同比与历史CAGR仅供核查；科技预测使用有来源的g1/g2/gN节点，缺依据则停算。"
    diagnostics = bundle.diagnostics or {}
    if diagnostics.get("status") in ("not_applicable", "missing_revenue", "missing_growth", "insufficient_history"):
        return (
            "**增长诊断状态**："
            + str(diagnostics.get("reason") or "数据不足，收入增长诊断不适用")
            + "。报告不会把缺失值填成 0 或伪造增长。"
        )
    if _coal_model(bundle):
        return "**增长诊断**：本表用于查看历史收入的可比性。估值使用各情景的产量、单位采矿现金和其他业务现金。"
    if diagnostics.get("history_comparable") is False:
        return ("**增长口径判断**：历史口径不可比，停用旧CAGR/利润率正常化；"
                "收入和净利率以本次情景路径为准。"
                "这不等于全部历史跌幅由会计调整造成。")
    return "**增长诊断**　下表仅核对历史，当前经营假设与实际代入值见业务驱动模型。"


def _assumption_label(key: str) -> str:
    return {
        "revenue_growth": "收入增速",
        "net_margin": "净利率",
        "fcf_conversion": "FCF转化率",
        "payout": "派息率",
        "roe": "正常化ROE",
        "perpetual_growth": "永续增长 g",
        "buyback": "年回购率",
    }.get(key, key)


def _assumption_value(key: str, value: float) -> str:
    return _pct(value)


def _assumption_table(bundle: ReportBundle) -> str:
    assumptions = bundle.assumptions
    rows = []
    for key in assumptions.base:
        if key.startswith("terminal_"):
            continue
        rows.append(
            [
                _assumption_label(key),
                _assumption_value(key, assumptions.low[key]),
                _assumption_value(key, assumptions.base[key]),
                _assumption_value(key, assumptions.high[key]),
                assumptions.rationale.get(key, ""),
            ]
        )
    rows.append(
        [
            "年回购率",
            _pct(assumptions.fixed.get("buyback", 0.0)),
            _pct(assumptions.fixed.get("buyback", 0.0)),
            _pct(assumptions.fixed.get("buyback", 0.0)),
            f"由{len(bundle.target.years)}年股本变化中位数反推；按当前股价扣除回购支出，不提供无成本增厚",
        ]
    )
    if "buyback_price_fin" in assumptions.fixed:
        price = assumptions.fixed["buyback_price_fin"]
        rows.append(
            [
                "回购价格（财报币种）",
                _num(price, 2),
                _num(price, 2),
                _num(price, 2),
                "回购资金约束使用当前股价；未来股价变化会改变实际回购成本",
            ]
        )
    if "normalized_book_growth" in assumptions.fixed:
        growth = assumptions.fixed["normalized_book_growth"]
        rows.append(
            [
                "资本正常化增速",
                _pct(growth),
                _pct(growth),
                _pct(growth),
                "银行长期BVPS增速约束；超额留存资本通过分红/回购返还",
            ]
        )
    return md_table(["变量", "悲观", "基准", "乐观", "依据"], rows)


def _projection_table(bundle: ReportBundle) -> str:
    projection = bundle.valuations["base"].projection
    company = bundle.target.company
    rows = []
    if projection.terminal_mode == "equity_reinvestment" and projection.cash_flow_basis == "fcfe":
        return md_table(
            ["期末", "收入", "收入增速", "归母净利率", "归母利润", "追加投资", "可分配现金/股"],
            [[r["period_end"], _money(y.revenue, company.financial_currency),
              _pct(r["revenue_growth"], 2) if r["revenue_growth"] is not None else "沿用起点",
              _pct(r["net_margin"], 2), _money(y.net_income, company.financial_currency),
              _money(r["reinvestment"], company.financial_currency), _price(y.fcf/y.shares, company.financial_currency)]
             for y, r in zip(projection.years, projection.bridge["annual_path"])])
    if projection.terminal_mode == "coal_finite":
        coal = projection.bridge["coal_reserves"]
        per_share = coal["basis"] == "dps_per_share"
        fmt = _price if per_share else _money
        if coal.get("deposits") or bundle.driver_model.get("profile") == "mineral_mining":
            return md_table(["预计收款期末", "采矿现金", "其他业务现金", "合计现金"],
                            [[str(row.get("period_end") or row["year"]), *[fmt(row[key], company.financial_currency)
                              for key in ("coal_cash", "noncoal_cash", "total_cash")]] for row in coal["rows"]])
        return md_table(["预计收款期末", "实际产量（百万吨）", "采矿现金", "其他业务现金", "合计现金"],
                        [[str(row.get("period_end") or row["year"]), f"{row['production_tonnes']/1e6:,.2f}",
                          *[fmt(row[key], company.financial_currency) for key in ("coal_cash", "noncoal_cash", "total_cash")]]
                         for row in coal["rows"]])
    for i, year in enumerate(projection.years, 1):
        period_end = cash_period(projection, i).get("period_end") or str(year.year)
        if company.sector == "financial":
            rows.append(
                [
                    period_end,
                    _money(year.net_income, company.financial_currency),
                    _num(year.eps, 2),
                    _num(year.dps, 2),
                    _num(year.bvps, 2),
                    _money(year.equity, company.financial_currency),
                    fmt_shares(year.shares),
                ]
            )
        else:
            rows.append(
                [
                    period_end,
                    _money(year.revenue, company.financial_currency),
                    _money(year.net_income, company.financial_currency),
                    _num(year.eps, 2),
                    _num(year.dps, 2),
                    _money(year.fcf, company.financial_currency),
                    _num(year.bvps, 2),
                ]
            )
    if company.sector == "financial":
        return md_table(
            ["预计收款期末", "净利润", "EPS", "DPS", "BVPS", "归母权益", "股本"],
            rows,
        )
    return md_table(
        ["预计收款期末", "收入", "净利润", "EPS", "可分配现金/股" if projection.terminal_mode == "nuclear_lifecycle" else "DPS", "归母现金" if projection.terminal_mode == "nuclear_lifecycle" else "FCF", "BVPS"],
        rows,
    )


def _hurdle_table(bundle: ReportBundle) -> str:
    currency = bundle.target.company.price_currency
    rates = bundle.hurdles["grid"]
    rows = []
    for scenario in ("low", "base", "high"):
        result = bundle.valuations.get(scenario)
        if result is None:
            continue
        distribution_only = (result.projection.terminal_mode == "coal_finite"
                             and result.projection.cash_flow_basis == "dps")
        prices = []
        for r in rates:
            amount = result.hurdle_prices_quote.get(r)
            display = _price(amount, currency)
            if amount is not None and currency != "CNY":
                display += f"（{_price(in_cny(amount, currency), 'CNY')}）"
        gap = result.projection.bridge.get("valuation_gap")
        if gap:
            rows.append([result.label, *(["不适用"] * len(rates)), "—", gap])
            continue
            prices.append(display)
        rows.append([result.label, *prices,
                     _current_irr(result), "仅供参考" if bundle.valuation_basis in ("statement_proxy", "core_estimate") else
                     "仅计情景分配" if distribution_only else
                     _relative_to_buy(bundle.target.current_price, result.buy_price_quote)])
    return md_table(["情景", *[f"{_rate(r)} hurdle" for r in rates], "当前价隐含折现率", "与行情对照"], rows)


def _terminal_metrics(bundle):
    base = bundle.valuations.get("base")
    if base is None or not base.projection.years:
        return None
    p = base.projection
    if p.cash_flow_basis not in ("fcfe", "dps", "fcff"):
        return None
    rate = bundle.hurdles["buy"]
    terminal = terminal_value_at_horizon(p, rate)
    scale = valuation_years(p)[-1].shares if p.cash_flow_basis == "fcff" else 1
    if terminal is None or not isfinite(terminal) or not scale or scale <= 0:
        return None
    periods = discount_year(p, len(p.years))
    end = terminal / scale
    pv = end / (1 + rate) ** periods
    total = base.hurdle_prices.get(rate)
    share = pv / total if total is not None and isfinite(total) and total > 0 else None
    return dict(end=end, pv=pv, share=share, periods=periods, rate=rate)


def _terminal_cross_check(bundle: ReportBundle) -> tuple[str, str]:
    table, text = _terminal_details(bundle)
    metrics = _terminal_metrics(bundle)
    if metrics is None:
        return table, text + " 终值贡献不可核验；未按零贡献展示。"
    currency = bundle.target.company.financial_currency
    p = bundle.valuations["base"].projection
    timing = cash_period(p, len(p.years)).get("period_end") or "日期未知"
    summary = (f"基准情景；距报价日 {metrics['periods']:g} 期（年），期末 {timing}；"
               f"折现率 {_rate(metrics['rate'])}；金额均为每股 {currency}。占比以今日股权每股总现值为分母"
               "（FCFF 已含净现金调整），期末金额不直接计入今日贡献。\n\n")
    summary += md_table(["期末终值", "折回今日现值", "占总现值比例"], [[
        _price(metrics["end"], currency), _price(metrics["pv"], currency), _pct(metrics["share"], 2)]])
    return summary + "\n\n" + table, text


def _conclusion_limits(bundle):
    metrics = _terminal_metrics(bundle)
    share = metrics["share"] if metrics else None
    model = bundle.driver_model
    label = model.get("profile_label") or "模型名称未知"
    warnings = "；".join(bundle.valuations["base"].projection.warnings)
    proxy = "代理" in label + warnings or model.get("profile") in ("bank", "statement", "insurance", "tech_cycle")
    kind = "代理，非专用" if proxy else "专用" if model.get("profile") in SPECS else "类型未核实"
    return (f"> 终值占现值 {_pct(share, 2)}；模型：{label}（{kind}）；"
            + ("高度依赖终值。" if share is not None and share > .85 else
               "终值占比不可核验。" if share is None else "终值依赖见第 5.1 节。"))


def _terminal_details(bundle: ReportBundle) -> tuple[str, str]:
    buy = _rate(bundle.hurdles["buy"])
    base = bundle.valuations["base"]
    projection = base.projection
    horizon = len(projection.years)
    terminal = terminal_value_at_horizon(projection, bundle.hurdles["buy"])
    growth = projection.perpetual_growth
    final = projection.years[-1] if projection.years else None
    if bundle.driver_model.get('core_only'):
        return (md_table(['项目', '口径'], [['估计期', f'{horizon}年'], ['期后价值', '不计（研究假设）']]),
                '核心字段保守估计：' + projection.warnings[0])
    if projection.terminal_mode == "finite_explicit_zero":
        data = base.horizon_sensitivity
        rate = _rate(data["hurdle"])
        unit, quote = bundle.target.company.financial_currency, bundle.target.company.price_currency
        table = md_table(["显式期（年）", f"{rate} 每股价值（{unit}）", f"{rate} 每股价值（{quote}）", "当前价隐含折现率"], [
            [str(row["years"]), _num(row["price_fin"], 4), _num(row["price_quote"], 4), _pct(row["current_irr"], 2)]
            for row in data["cases"]])
        return f"**显式期长度敏感性（{rate}，基准经营及派息路径）**\n\n" + table, (
            data["basis"] + f"各档只截取同一路径，均不回收期末权益。15/20/25/30年由用户选择，非历史分位；折现率跟随当前买入门槛 {rate}。"
            "集团盈利能力不衰减（含对账项）属于研究假设；当前价缺失或无解时隐含折现率显示—。")
    if projection.terminal_mode == "coal_finite":
        coal = projection.bridge["coal_reserves"]
        currency = bundle.target.company.financial_currency
        company_total = projection.cash_flow_basis == "fcff"
        if coal.get("deposits") or bundle.driver_model.get("profile") == "mineral_mining":
            table = md_table(["矿种", "实物单位", "数量口径", "期初", "显式期末"],
                             [[str(d.get("id", "矿产")), d["unit_label"],
                               ("许可期估计可产量，截至 " + str(d["expiry"])) if d.get("reserve_basis") == "license_capacity" else "可采储量", _num(d["reserves_tonnes"]),
                               _num(d["rows"][-1]["closing_reserves_tonnes"])] for d in (coal.get("deposits") or [coal])])
            residual = _money(terminal, currency) if company_total else _price(terminal, currency)
            return table, f"{buy} 折现率下的预测期末剩余价值为 {residual}。各矿按剩余量开采，其他分部期末价值仅计一次。"
        return md_table(["项目", "数值"], [
            ["基准日剩余储量", f"{coal['reserves_tonnes'] / 1e6:,.2f} 百万吨"],
            ["预测期末剩余储量", f"{coal['rows'][-1]['closing_reserves_tonnes'] / 1e6:,.2f} 百万吨"],
            [f"{buy} 折现率下的预测期末剩余价值" + ("（公司总额）" if company_total else "（每股）"),
             _money(terminal, currency) if company_total else _price(terminal, currency)],
        ]), "预测期末剩余价值包括剩余储量产生的现金和当期一次性其他资产价值，两者均按当前情景计量。"
    if projection.terminal_mode == "nuclear_lifecycle":
        schedule = projection.bridge["cash_flow_schedule"]
        table = md_table(["项目", "数值"], [
            ["模型", "核电投产表→经营现金→维护/建设支出→付息还本→股东现金"],
            ["显式现金流", f"{schedule[0]['year']}–{schedule[-1]['year']}"],
            ["寿命末终值", "0；显式期后继续逐年折现，不接永续或PE"],
            ["融资口径", "借款和还款逐年计入，不重复扣净债务；资金缺口按假设发行价增发并摊薄每股现金"],
        ])
        return table, "公司级现金成本/维护投资与同型号建设估算仍是研究假设，参见逐年现金流桥；不是逐台审计。"
    if projection.terminal_mode == "equity_reinvestment":
        table = md_table(["项目", "数值"], [
            ["模型", "归母盈利/再投资现金代理" if projection.cash_flow_basis == "fcfe" else "保险集团ROE/分红代理"],
            ["长期增长g", _pct(growth)],
            ["再投资ROE", _pct(projection.assumptions.get("reinvestment_roe"))],
            ["稳态留存率（新增投资 ÷ 稳态利润）" if projection.cash_flow_basis == "fcfe" else "稳态留存g/ROE",
             _pct(projection.bridge.get("steady_retention"))],
            ["稳态每股可分配现金", _price(projection.bridge.get("steady_cash_per_share"), bundle.target.company.financial_currency)],
            [f"{buy}期末终值/股", _price(terminal, bundle.target.company.financial_currency)],
        ])
        return table, "稳态剩余盈利全部可分配是估值假设，非公司分红指引；不额外加回现金或重复扣债。"
    if projection.terminal_mode == "exhaustible":
        tail_format = _price if projection.cash_flow_basis == "dps" else _money
        table = md_table(
            ["项目", "数值", "含义"],
            [
                ["现金流口径", "FCFF 代理" if projection.cash_flow_basis == "fcff" else "DPS", "尾期与显式期使用相同单位：公司总现金流或每股股息"],
                ["终值口径", "有限储量", "储量耗尽后不再永续增长"],
                ["探明储量", f"{projection.reserve_start_mmboe:,.0f} mmboe" if projection.reserve_start_mmboe else "—", "模型开采起点的净探明储量（百万桶油当量）"],
                ["R/P", f"{projection.reserve_life_years:.1f} 年" if projection.reserve_life_years else "—", "探明储量 / 年产量"],
                [f"{horizon} 年末剩余储量", f"{projection.reserve_end_mmboe:,.0f} mmboe" if projection.reserve_end_mmboe is not None else "—", "显式期后仍需开采的储量"],
                ["剩余储量年金（每股）" if projection.cash_flow_basis == "dps" else "剩余储量年金（公司总额）", tail_format(projection.reserve_tail_cash_flow, bundle.target.company.financial_currency) if projection.reserve_tail_cash_flow is not None else "—", f"尾期按末期条件的年化采矿现金，剩余开采 {projection.reserve_tail_years:.1f} 年"],
                [f"{buy} 储量终值（每股）" if projection.cash_flow_basis == "dps" else f"{buy} 储量终值（公司总额）", tail_format(terminal, bundle.target.company.financial_currency) if terminal is not None else "—", "剩余储量年金在预测期末的现值"],
                ["净债务" if projection.net_debt is None or projection.net_debt >= 0 else "净现金",
                 _money(abs(projection.net_debt), bundle.target.company.financial_currency) if projection.net_debt is not None else "不可得",
                 "现金减有息负债，折现后加回" if projection.net_debt is not None and projection.net_debt < 0 else "有息负债减现金，折现后扣除"],
                ["当前价隐含折现率", _current_irr(base), "按同一有限储量 DCF 反解"],
            ],
        )
        text = (
            "油气储量是有限存量：显式期后只按剩余储量计算不增长年金，耗尽后不再有 Gordon 永续终值。"
            "未分配 FCFF 已包含在现金流折现中，不在终值里重复加回；低派息只改变现金留存，不创造永续增长。"
        )
        return table, text
    basis = projection.cash_flow_basis
    labels = {"fcfe": ("FCFE", "每股股东可分配现金"),
              "dps": ("DPS", "每股股息"), "fcff": ("FCFF 代理", "企业自由现金流代理（公司总额；未完成利息/税项调整）")}
    if basis not in labels or projection.terminal_mode not in ("perpetual", "tech_cycle"):
        return "终值说明不可用：未识别的现金流或终值口径。", "未将未知口径解释为 DPS 或永续模型。"
    label, meaning = labels[basis]
    final_cash = cash_flow_value(projection, final) if final else None
    fmt = _money if basis == "fcff" else _price
    rows = [["现金流口径", label, meaning],
            ["终值模式", projection.terminal_mode, "技术周期衰减后进入稳态" if projection.terminal_mode == "tech_cycle" else "Gordon 永续"],
            ["永续增长率 g", _pct(growth), f"第 {horizon} 期后增长假设"],
            [f"第 {horizon} 期末 {label}", fmt(final_cash, bundle.target.company.financial_currency), meaning],
            ["当前价隐含折现率", _current_irr(base), "按同一现金流路径反解；FCFF 企业折现率不等于股东 IRR" if basis == "fcff" else "按同一股东现金流路径反解"]]
    if basis == "fcff":
        rows.append(["净债务" if projection.net_debt >= 0 else "净现金",
                     _money(abs(projection.net_debt), bundle.target.company.financial_currency),
                     "企业价值扣净债务后除股数得到股权每股价值"])
    text = (f"显式期折现{meaning}；期末终值与折回今日的贡献分列。"
            + ("技术周期使用第 " + str(horizon + 1) + " 期稳态股东现金计算终值，非股息承诺。"
               if projection.terminal_mode == "tech_cycle" else f"期后按 g={growth * 100:.1f}% 计算 Gordon 终值。"))
    return md_table(["项目", "数值", "含义"], rows), text


def _sensitivity_table(bundle: ReportBundle) -> str:
    buy = _rate(bundle.hurdles["buy"])
    rows = []
    for item in bundle.sensitivity:
        rows.append(
            [
                str(item["driver"]),
                str(item["change"]),
                _price(
                    float(item["price_quote"]) if item.get("price_quote") is not None else None,
                    bundle.target.company.price_currency,
                ),
                _pct(float(item["delta"])) if item["delta"] is not None else "—",
            ]
        )
    return md_table(["变量", "变动", f"{buy} hurdle价格", "相对基准"], rows)


def _implied_table(bundle: ReportBundle) -> str:
    if bundle.driver_model.get("profile") == "tech_cycle" and bundle.driver_model.get("tech_implied_growth"):
        implied = bundle.driver_model["tech_implied_growth"]
        return implied["conclusion"] + "\n\n" + implied["judgment"]
    result = bundle.valuations["base"]
    summary = growth_summary(bundle.target)
    model = bundle.driver_model or {}
    driver_active = model.get("status") == "ok"
    profile = str(model.get("profile") or "") if driver_active else ""
    drivers = (
        ((model.get("scenarios") or {}).get("base") or {}).get("drivers") or {}
    )
    missing_text = "未生成（同链不可解）" if driver_active else "超出区间"
    rows: list[list[str]] = []
    if model.get('core_only'):
        return md_table(['指标', '结果'], [
            [f'固定{len(result.projection.years)}年保守分派路径隐含折现率', _current_irr(result)],
            ['预测期后假设', result.projection.bridge['terminal_basis']]])
    if result.projection.terminal_mode == "finite_explicit_zero":
        return md_table(["指标", "结果"], [
            ["固定30年股息路径及终值0，当前价隐含折现率", _current_irr(result)],
            ["预测期后假设", result.projection.bridge["insurance_parts"]["terminal_basis"]],
        ])
    if profile in ("coal", "mineral_mining"):
        return md_table(["指标", "结果"], [
            ["基准路径对应的当前价隐含折现率", _current_irr(result)],
            ["隐含增长率", "不适用，模型以储量、产量和分部现金计划估值"],
        ])
    if bundle.target.company.sector == "financial":
        rows.append(
            [
                "永续增长 g",
                "—（永续 DCF 不反解）",
                _pct(result.projection.perpetual_growth),
                "—",
            ]
        )
        rows.append(
            [
                "基准情景当前隐含折现率",
                _current_irr(result),
                _pct(bundle.hurdles["buy"]),
                "—",
            ]
        )
    else:
        growth_key = (
            _DRIVER_GROWTH_KEYS.get(profile) if driver_active else "revenue_growth"
        )
        if driver_active and growth_key is None:
            growth_label = "隐含增长率（核电驱动不可定义）"
            growth_base = None
        elif driver_active:
            growth_label = f"隐含{_DRIVER_GROWTH_LABELS.get(profile, '驱动增速')}（同链）"
            growth_base = drivers.get(growth_key)
        else:
            growth_label = f"{bundle.forecast_years}年收入年化增速"
            growth_base = bundle.assumptions.base["revenue_growth"]
        rows.append(
            [
                growth_label,
                _pct(result.implied_growth)
                if result.implied_growth is not None
                else missing_text,
                _pct(growth_base) if growth_base is not None else "—",
                _pct(summary["revenue_cagr"]),
            ]
        )
        rows.append(
            [
                "永续增长 g",
                "—（永续 DCF 不反解）",
                _pct(result.projection.perpetual_growth),
                "—",
            ]
        )
    return md_table(["指标", "当前价隐含", "基准假设", "历史参考"], rows)


def _freshness_text(bundle: ReportBundle) -> str:
    entries = bundle.cache_manifest or []
    stale = [entry for entry in entries if entry.get("stale")]
    refresh_failed = [entry for entry in entries if entry.get("refresh_failed")]
    if not stale and not refresh_failed:
        return ""
    lines = [
        "**数据新鲜度警告**：以下来源使用缓存"
        + ("，本次刷新未成功完成" if refresh_failed else "")
        + "。不要据此直接下单。"
    ]
    rows = []
    for entry in [e for e in entries if e.get("stale") or e.get("refresh_failed")][:12]:
        rows.append(
            [
                str(entry.get("url") or "—"),
                str(entry.get("retrieved_at") or "—"),
                f"{float(entry['age_seconds']) / 3600:.1f}h" if entry.get('age_seconds') is not None else "未知",
                f"{float(entry['ttl_seconds']) / 60:.0f}m" if entry.get('ttl_seconds') is not None else "未知",
            ]
        )
    if rows:
        lines.append(md_table(["URL", "抓取时间", "年龄", "TTL"], rows))
    return "\n".join(lines)


def _data_source_table(bundle: ReportBundle) -> str:
    rows: list[list[str]] = []
    target = bundle.target
    provider = target.source_notes.get("provider", "")
    if provider.startswith("eastmoney"):
        rows.append(
            [
                "A/H 基本面",
                "Eastmoney F10（公司年报/交易所披露汇总）",
                _window(target),
                "收入、归母净利、EPS、BVPS、ROE、CFO、Capex、股息",
            ]
        )
    elif provider == "sec_edgar":
        rows.append(
            [
                "美股/日本 20-F 基本面",
                "SEC EDGAR companyfacts（XBRL）",
                _window(target),
                "10-K/20-F 年度 frame；收入、净利、EPS、权益、CFO、Capex、股息",
            ]
        )
    elif provider == "stockanalysis" and target.company.market == "SG":
        notes = target.source_notes
        rows.append(["SG 基本面", "StockAnalysis.com（聚合器）", _window(target),
                     notes.get("note", "实际取得的完整财年")])
        for key, label in (("fiscal_year_end", "财年结束日"), ("amount_unit", "金额口径"),
                           ("cash_fields", "现金流字段口径"),
                           ("financial_pages", "财务来源链接"), ("receipts", "获取时间"),
                           ("manual_supplement", "手工补充范围")):
            if notes.get(key):
                rows.append([label, notes[key], "", ""])
    elif provider == "stockanalysis":
        rows.append(
            [
                "新加坡/日本 基本面",
                "StockAnalysis.com（聚合器）+ 公司年报补充",
                _window(target),
                "5年结构化数据；2019–2020 由年报五年摘要补充",
            ]
        )
    notes = target.source_notes
    ttm_timing = [
        f"{label}：{notes[key]}"
        for key, label in (
            ("ttm_period_end", "截止日"),
            ("ttm_notice_date", "披露日"),
            ("ttm_update_date", "更新日"),
        )
        if isinstance(notes.get(key), str) and notes[key].strip()
    ]
    ttm_details = [
        f"{label}：{notes[key]}"
        for key, label in (
            ("ttm_basis", "方法"),
            ("ttm_components", "组成报告期"),
            ("ttm_point_in_time_warning", "时点提示"),
        )
        if isinstance(notes.get(key), str) and notes[key].strip()
    ]
    if ttm_timing or ttm_details:
        rows.append([
            "目标公司成对 TTM",
            "Eastmoney F10" if provider.startswith("eastmoney") else (provider or "—"),
            "；".join(ttm_timing) or "—",
            "；".join(ttm_details) or "—",
        ])
    if any(peer.company.market in ("HK", "A") for peer in bundle.peers):
        rows.append(
            [
                "A/H 同行",
                "Eastmoney F10",
                "各公司最近可得财年（按披露）",
                "同一口径的年度损益、资产负债与现金流",
            ]
        )
    if any(peer.company.market == "US" for peer in bundle.peers):
        rows.append(
            [
                "美国同行",
                "SEC EDGAR companyfacts",
                "最近年度（数据源默认回看）",
                "US GAAP 年度数据",
            ]
        )
    if any(peer.company.market == "JP" for peer in bundle.peers):
        rows.append(
            [
                "日本/20-F 同行",
                "SEC EDGAR companyfacts",
                "MUFG FY2020–FY2026",
                "20-F 年度 XBRL；3月财年",
            ]
        )
    if any(peer.company.key == "D05.SI" for peer in bundle.peers):
        rows.append(
            [
                "DBS 2019–2025",
                "StockAnalysis.com（2021–2025）+ DBS Annual Report 2020 p.188（2019–2020）",
                "FY2019–FY2025",
                "收入、净利、EPS、BVPS、DPS、ROE",
            ]
        )
    if notes.get("price_provider") == "tencent_us_close":
        rows.append(["价格", notes["price"], "指定交易日", "最近收盘价"])
    elif notes.get("price_provider") in ("tencent_hk_close", "tencent_ah_close", "yahoo_backup", "eastmoney_backup"):
        rows.append(["价格", notes["price"], "按可用财年末取点", "年末价、最近收盘价"])
    else:
        rows.append(
            [
                "价格、股息、汇率",
                "Yahoo Finance chart（月度行情与分红事件）；投资现金按 valuation_fx.yaml 固定换算",
                "最近10年，按财年末取点",
                "年末价、当前价、含股息总回报、币种折算",
            ]
        )
    if {target.company.price_currency, target.company.financial_currency} != {"CNY"} and notes.get("fx"):
        rows.append(["估值固定汇率", notes["fx"], "全部期间", "财报币、报价币与人民币比较口径"])
    return md_table(["数据类别", "来源", "覆盖", "用途"], rows)


def _estimated_items(bundle: ReportBundle) -> list[str]:
    if _coal_model(bundle):
        return ["各情景储量基准日、产量、单位采矿现金、其他业务现金和尾值的依据见 2.6。"
                "归母现金口径按股本换算为每股价值，A/H 再按所选证券的币种和行情比较。"]
    items = [
        "默认经营假设及其依据见业务驱动模型；现金、股本与终值使用本次计算的相同路径。",
        "历史EPS/BVPS保留各期披露口径；当前市值、PE/PB和估值分母的股数选择、来源与暂停条件见股数口径表。",
        "所有 hurdle 价格在 Python 内同时输出财报币种和报价币种；"
        "Host/报告的状态与距离使用同一币种判断，跨币种不再直接比较原始数字。",
        "行情缓存 TTL 15 分钟、财报 1 天；过期会重新抓取，网络失败回退旧缓存时"
        "会标记 stale，报告和界面都会提示，不把旧数据伪装成当日数据。",
    ]
    if bundle.target.company.is_financial or any(
        peer.company.is_financial for peer in bundle.peers
    ):
        items.append("金融企业的 FCF 列显示为 N/M，估值口径见第 1 节。")
    keys = {bundle.target.company.key, *(peer.company.key for peer in bundle.peers)}
    if "8306.T" in keys:
        items.append(
            "MUFG 的 2024–2026 财年收入受会计/合并范围变化影响，收入增速不可直接与2019–2023比较；"
            "估值以净利、ROE、BVPS 为主。"
        )
    return items


def _missing_items(bundle: ReportBundle) -> list[str]:
    sector = bundle.target.company.sector
    items: list[str] = []
    if _coal_model(bundle):
        items.append("固定矿山成本、关闭与修复费用，以及贸易和运输对自产矿的依赖，都需在现金计划和尾值中评估。"
                     "由集团现金分摊的单位采矿现金不能当作单矿披露值。")
    elif (bundle.driver_model or {}).get("profile") == "oil_gas":
        items.append("增储成本和现金转换使用已披露经营资料估计；储量替代的实际成果取决于勘探和开发。")
    elif sector == "energy":
        items.append(
            "标准财务表未完整披露能源业务的产量、实现价格、单位成本、储量与资源接续；"
            "能源模型用收入与净利率作为合并代理，没有逐矿/逐项目建模。"
        )
    if (bundle.industry or {}).get("profile") in ("insurance", "insurance_sotp") or (bundle.driver_model or {}).get("profile") in ("insurance", "insurance_sotp"):
        items.append("保险偿付能力、其他综合收益和资本交易可能改变可分配股息与退出时的归母权益。")
    elif (bundle.driver_model or {}).get("profile") == "bank":
        items.append(
            "银行在RWA缺失时按内生资本增速近似约束；RWA可得时再与其增速取最小值，不因缺失强制归零。"
            "分部不良率、房地产敞口、RWA密度及逐行监管资本要求未建立完整预测。"
        )
    if sector == "generic":
        items.append(
            "自动识别的行业没有专属模型；当前使用通用收入/利润率/现金转化框架，"
            "对银行、强周期资源或项目制公司的解释力有限。"
        )
    if any(peer.company.market in ("A", "HK") for peer in bundle.peers) or bundle.target.company.market in ("A", "HK"):
        items.append(
            "A股标准 F10 不单列回购现金支出；港股有息债务明细不完整，"
            "报告未把“总负债”当作有息债务。"
        )
    if any(peer.company.key == "D05.SI" for peer in bundle.peers):
        items.append("DBS 2019–2020 只有五年摘要，没有完整现金流与分部数据。")
    company = bundle.target.company
    if company.price_currency != company.financial_currency:
        items.append(f"所选证券以 {company.price_currency} 报价，财报以 {company.financial_currency} 计量。")
    items.append("本报告不使用卖方一致预期、不预测短期商品价格、不做技术分析或实时监控。")
    return items


def _comparability_notes(bundle: ReportBundle) -> list[str]:
    notes = [
        "同行价格只用于比较市场隐含预期，**不作为目标公司合理估值的直接依据**；"
        "合理估值以目标公司所选模型的现金流和期后处理为依据。",
        "不同市场会计口径（中国 CAS、IFRS、US GAAP）、财年结束日、币种和税率不同，"
        "跨市场比较以比率为主，绝对金额仅作规模参考。",
    ]
    if bundle.target.company.dual_listing:
        notes.insert(
            1,
            "A/H 双重上市是同一公司的不同证券，不当作独立同行；"
            "其价差用于检验市场分割与流动性差异。",
        )
    keys = {peer.company.key for peer in bundle.peers}
    if "D05.SI" in keys:
        notes.append("DBS 为新加坡银行，财年12月结束；2019–2020 数据来自年报，2021–2025 来自聚合器，口径已对齐。")
    if "8306.T" in keys:
        notes.append(
            "MUFG 财年3月结束，与A股12月财年错位；FY2026 对应截至2026年3月。"
            "2024–2026 年收入受会计/合并范围变化影响，收入增速不可直接与2019–2023比较，"
            "横向比较以净利、ROE、BVPS为主。"
        )
    if "KO" in keys:
        notes.append("可口可乐是全球品牌饮料，不是白酒；用于品牌、定价权与资本回报对照，不能直接套用其PE。")
    if any(peer.company.subsector != bundle.target.company.subsector for peer in bundle.peers):
        notes.append("同行中包含不同子行业（如煤炭 vs 油气、白酒 vs 啤酒/饮料），用于观察经营结构差异，不强行视为同一估值锚。")
    for peer in bundle.peers:
        if len(peer.years) >= 2:
            latest, previous = peer.years[-1], peer.years[-2]
            if (
                latest.net_income is not None
                and previous.net_income
                and latest.net_income < previous.net_income * 0.5
            ):
                notes.append(
                    f"{peer.company.name} FY{latest.year} 归母净利同比 "
                    f"{(latest.net_income / previous.net_income - 1) * 100:+.1f}%，"
                    "是经营事件而非数据错误；它会显著拉低区间CAGR，阅读同行表时需单独看待。"
                )
    return notes


def _chart_data_section(bundle: ReportBundle) -> str:
    history = bundle.target
    company = history.company
    lines: list[str] = []
    lines.append("## 9. 可视化数据（可追溯）")
    lines.append("")
    lines.append(
        "以下表格与面板图表使用同一组数据；历史值为年报口径，预测值为模型输出，"
        "当前价为研究日价格。"
    )
    lines.append("")
    lines.append("### 9.1 股价与历史估值中枢")
    lines.append("")
    central_rows = []
    central = central_price_payload(history)
    central_series = central["points"] if bundle.valuations else []
    for row in central_series:
        central_rows.append(
            [
                f"FY{row['year']}",
                _price(row["price"], company.price_currency),
                _x(row["multiple"]),
                _x(row["rolling_multiple"]),
                _price(row["central_price"], company.price_currency),
            ]
        )
    if central_series:
        current = central["current"]
        central_rows.append([
            f"当前（{current['year']}）", _price(current["price"], company.price_currency),
            _x(current["multiple"]), _x(current["rollingMultiple"]),
            _price(current["centralPrice"], company.price_currency),
        ])
    lines.append(
        md_table(
            [
                "财年",
                "年末价",
                "PB" if company.is_financial else "PE",
                "滚动5年中位",
                "中枢价",
            ],
            central_rows,
        )
    )
    lines.append("")
    lines.append("### 9.2 股东回报拆解")
    lines.append("")
    attribution_rows = []
    for item in [history, *bundle.peers]:
        comps = tsr_components(item)
        growth_label = "BVPS" if item.company.is_financial else "EPS"
        multiple_label = "PB" if item.company.is_financial else "PE"
        attribution_rows.append(
            [
                item.company.name,
                item.company.market,
                _pct(comps["growth"]),
                _pct(comps["dividend"]),
                _pct(comps["multiple"]),
                _pct(comps["total"]),
                growth_label,
                multiple_label,
            ]
        )
    lines.append(
        md_table(
            ["公司", "市场", "增长贡献", "股息贡献", "估值贡献", "TSR", "增长口径", "估值口径"],
            attribution_rows,
        )
    )
    lines.append("")
    from .charts import build_charts
    charts = build_charts(bundle)
    operating = charts.get("operating") or {}
    lines.append("### 9.3 模型预测路径（图表数据）")
    lines.append("")
    if not operating.get("available"):
        lines.append(f"本模型没有可画出的经营序列：{operating.get('reason') or '缺历史与预测'}")
        lines.append("")
    else:
        chart_rows = []
        for metric in operating.get("metrics") or []:
            history = metric.get("history") or []
            forecast = ((metric.get("forecast") or {}).get("base") or [])
            def chart_value(value):
                if value is None:
                    return "—"
                if metric.get("percent"):
                    return _pct(value)
                scaled = value / (metric.get("scale") or 1)
                if "/股" in str(metric.get("unit") or ""):
                    return _price(scaled, bundle.target.company.financial_currency)
                return f"{scaled:,.2f}"
            def chart_point(point):
                return f"{point.get('period')}：{chart_value(point.get('value'))}" if point else "—"
            chart_rows.append([
                metric.get("label"),
                metric.get("unit"),
                chart_point(history[-1]) if history else "—",
                chart_point(forecast[0]) if forecast else "—",
                chart_point(forecast[-1]) if forecast else "—",
                "同口径" if metric.get("history_comparable") else "不可比（分线显示）",
            ])
        lines.append(md_table(
            ["指标", "单位", "历史最新可用点", "预测首个可用点", "预测末个可用点", "历史/预测口径"],
            chart_rows,
        ))
        lines.append("")
        lines.append("> 图表与本节使用同一 Python 序列；不可比口径不会连成一条历史-预测曲线。")
        lines.append("")
    diagnostics = bundle.diagnostics or {}
    span = len(bundle.target.years)
    if diagnostics:
        lines.append("### 9.4 历史收入诊断（采掘估值独立使用分部现金计划）" if _coal_model(bundle) else "### 9.4 增长质量桥数据")
        lines.append("")
        rows = [
            [f"{span}年首尾收入CAGR", _pct(diagnostics.get("reported_cagr"))],
            ["最近2年收入CAGR", _pct(diagnostics.get("recent_2y_cagr"))],
            [str(diagnostics.get("latest_yoy_label") or "最新报告期同比"), _pct(diagnostics.get("latest_yoy"))],
            [f"{span}年去极值增长", _pct(diagnostics.get("trimmed_growth"))],
            ["趋势断裂", "是" if diagnostics.get("trend_break") else "否"],
        ]
        lines.append(md_table(["指标", "数值"], rows))
        lines.append("")
        bridge = diagnostics.get("eps_bridge") or {}
        if bridge:
            lines.append(
                md_table(
                    ["EPS桥接项", "贡献"],
                    [
                        ["收入增长", _pct(bridge.get("revenue_growth"))],
                        ["净利率相对变化", _pct(bridge.get("margin_growth"))],
                        ["股本变化", _pct(bridge.get("share_effect"))],
                        ["残差", _pct(bridge.get("residual"))],
                        ["EPS增长", _pct(bridge.get("eps_growth"))],
                    ],
                )
            )
            lines.append("")
    return "\n".join(lines)


def _kpi_value(value: float | None, unit: str) -> str:
    if value is None:
        return "—"
    if unit == "%":
        return _pct(value)
    if unit == "CNY/kWh":
        return f"{value:,.4f} {unit}"
    if unit in ("x", "x PE", "x PB"):
        return _x(value)
    return f"{value:,.2f} {unit}".strip()


def _driver_section(bundle: ReportBundle) -> str:
    if bundle.driver_model.get("profile") == "tech_cycle" and bundle.driver_model.get("tech_implied_growth"):
        from .tech_cycle import report
        return report(bundle.driver_model)
    buy = _rate(bundle.hurdles["buy"])
    model = bundle.driver_model or {}
    if not model:
        return ""
    lines = ["### 2.6 业务驱动模型（主模型）", ""]
    lines.append(
        f"**Profile**：{model.get('profile_label') or model.get('profile')}；"
        f"**状态**：{model.get('status')}；"
        f"**回看**：{model.get('lookback_years') or '—'} 年。"
    )
    if model.get("overrides") and model.get("profile") != "statement":
        lines.append(f"- 手工覆盖：{'; '.join(model['overrides'])}")
    lines.append("")
    if model.get("status") != "ok":
        lines.append(
            "**行业模型不可用**："
            f"{model.get('reason') or '关键经营数据不足'}；"
            "已停止估值，未用通用模型替代。"
        )
        lines.append("")
        return "\n".join(lines)
    if model.get("profile") == "mineral_mining":
        lines.append("各矿种的实物单位、采量、现金和开发款可分情景编辑。集团仅汇总同币种现金。")
    elif model.get("profile") == "oil_gas":
        lines.append("三情景分别指定年产量、油气实现价、成本、增储比例及相应投入。")
    elif model.get("profile") == "coal":
        lines.append("煤炭分开估计自产煤、外购煤和其他业务。各情景的产量、单位现金、项目支出及预测期后价值，"
                     "以本次快照列出的基期、计算依据和手工调整为准。")
    elif model.get("profile") == "statement":
        lines.append("历史观测只作参考。首年结果见盈利链，计算使用的完整参数见模型附录。")
    else:
        lines.append(
            "各参数的历史观测或研究假设见下列校准依据，手工调整后的数值列在模型附录。"
        )
    lines.append("")
    cross = bundle.cross_check or {}
    if cross:
        lines.append(
            f"- 交叉验证：驱动模型 {buy} 买入价 {_price(cross.get('driver_buy_quote'), bundle.target.company.price_currency)}，"
            f"generic {buy} 买入价 {_price(cross.get('generic_buy_quote'), bundle.target.company.price_currency)}。"
        )
        lines.append("")
    history = model.get("history") or {}
    if history:
        labels = {
            "price_usd_bbl": "实现油价 USD/bbl",
            "cost_usd_boe": "桶油成本 USD/boe",
            "production_mmboe": "产量 mmboe",
            "price_cny_t": "综合售价 CNY/t",
            "cost_cny_t": "单位成本 CNY/t",
            "combined_ratio": "COR",
            "nim": "NIM",
            "credit_cost": "信用成本率（代理）",
            "utilization_hours": "利用小时",
            "tariff_cny_kwh": "电价 CNY/kWh",
        }
        rows = []
        for key, item in history.items():
            rows.append(
                [
                    labels.get(key, key),
                    _num(item.get("p20"), 4),
                    _num(item.get("median"), 4),
                    _num(item.get("p80"), 4),
                    _num(item.get("latest"), 4),
                    str(item.get("count") or 0),
                ]
            )
        lines.append("**历史区间**")
        lines.append("")
        lines.append(md_table(["驱动", "P20", "中位数", "P80", "最新", "样本"], rows))
        lines.append("")
    for key in (() if model.get("profile") == "statement" else ("low", "base", "high")):
        scenario = (model.get("scenarios") or {}).get(key)
        if not scenario:
            continue
        drivers = scenario.get("drivers") or {}
        calibration = scenario.get("calibration") or {}
        lines.append(
            md_table(
                ["情景", "驱动值", "校准"],
                [
                    [
                        scenario.get("label") or key,
                        "；".join(
                            f"{name}={_appendix_number(value)}" for name, value in drivers.items()
                        ),
                        "；".join(
                            f"{name}:{_appendix_number(value)}" for name, value in calibration.items()
                        ),
                    ]
                ],
            )
        )
        lines.append("")
    projections = model.get("projections") or {}
    bridges = {
        key: projection.bridge
        for key, projection in projections.items()
        if getattr(projection, "bridge", None)
    }
    if bridges:
        # Statement paths retain the historical *_cny_mm keys, but store
        # unconverted financial-currency amounts (paths.py).
        unit = bundle.target.company.financial_currency if model.get("profile") == "statement" else "CNY"
        labels = {
            "price_usd_bbl": "实现油价 USD/bbl",
            "lifting_cost_usd_boe": "桶油成本 USD/boe",
            "production_mmboe": "产量 mmboe",
            "special_levy_per_bbl": "特别收益金 USD/bbl",
            "gross_profit_usd_mm": "毛利 USD mm",
            "gross_profit_cny_mm": "毛利 CNY mm",
            "usd_cny": "USD/CNY",
            "net_income_cny_mm": f"净利润 {unit} mm",
            "payout": "派息率",
            "fcff_cny_mm": "FCFF CNY mm",
            "perpetual_growth": "永续增长 g",
            "price_cny_t": "综合售价 CNY/t",
            "unit_cost_cny_t": "单位成本 CNY/t",
            "revenue_cny_mm": f"收入 {unit} mm",
            "revenue_growth": "收入增速",
            "net_margin": "净利率",
            "premium_cny_mm": "保费 CNY mm",
            "combined_ratio": "COR",
            "underwriting_profit_cny_mm": "承保利润 CNY mm",
            "investment_income_cny_mm": "投资收益 CNY mm",
            "nim": "NIM",
            "credit_cost": "信用成本率（代理）",
            "roe": "ROE",
            "equity_cny_mm": "权益 CNY mm",
            "utilization_hours": "利用小时",
            "tariff_cny_kwh": "电价 CNY/kWh",
            "capacity_mw": "装机 MW",
            "generation_twh": "发电量 TWh",
            "purchase_shares_bn": "购买资产发行 bn 股",
            "placement_shares_bn": "配套融资 bn 股",
            "post_deal_shares_bn": "交易后股本 bn 股",
            "closing_date": "交割日",
        }
        keys = []
        for bridge in bridges.values():
            for key in bridge:
                if key not in keys and key != "year" and isinstance(bridge[key], (int, float)):
                    keys.append(key)
        for caveat in bundle.caveats:
            if caveat.get("code") == "R04":
                lines.extend([caveat["user_text"], ""])
        if model.get("profile") == "statement":
            labels.update(net_margin="首年归母净利率", revenue_growth="首年收入增速",
                          reinvestment_roe="首年再投资回报率", steady_cash_per_share=f"稳态首年现金/股 {unit}",
                          steady_retention="稳态留存率", transition_years="过渡期（仅常数参数）")
        lines.append("**三情景盈利链**")
        lines.append("")
        rows = []
        for key in keys:
            row = [labels.get(key, key)]
            for scenario in ("low", "base", "high"):
                value = (bridges.get(scenario) or {}).get(key)
                if model.get("profile") == "statement" and key in ("revenue_growth", "net_margin", "reinvestment_roe", "steady_retention", "perpetual_growth"):
                    row.append(_pct(value, 2) if value is not None or key != "revenue_growth" else "沿用起点")
                else:
                    row.append(f"{value:,.4f}" if isinstance(value, (int, float)) else "—")
            rows.append(row)
        lines.append(md_table(["环节", "悲观", "基准", "乐观"], rows))
        lines.append("")
    if any((b or {}).get("funding_summary") for b in bridges.values()):
        lines.extend(["**三情景融资假设（全预测路径；金额/股数分别为百万财报币/百万股）**", ""])
        fields = ["issue_price_fin", "equity_raised", "new_shares", "closing_shares"]
        lines.append(md_table(["情景", "发行价/股", "增发金额", "新增股数", "最终股数", "截至年"],
            [[k, *["—" if b['funding_summary'][f] is None else f"{b['funding_summary'][f] / (1 if f == 'issue_price_fin' else 1e6):,.3f}" for f in fields], str(b['funding_summary']['end_year'])]
             for k, b in bridges.items() if b.get("funding_summary")]))
    cash_bridge = bridges.get("base") or {}
    coal = cash_bridge.get("coal_reserves")
    if coal:
        for scenario, bridge in bridges.items():
            plan = (bridge or {}).get("coal_reserve_inputs") or {}
            if schedule := plan.get("mine_schedule"):
                rows = bridge["coal_reserves"]["rows"]
                lines.extend([f"**煤矿接续与煤价调度（{scenario}）**", "", plan["sources"]["coal_cash"],
                    md_table(["期末年", "售价 元/吨", "利用率", "退出产能 Mt/年", "新矿产能 Mt/年",
                              "实际采量 Mt", "归母投入 亿元"],
                             [[str(r["year"]), f"{r['price']:.2f}", f"{r['utilization']:.1%}",
                               f"{r['closed_mt']:.2f}", f"{r['new_mt']:.2f}",
                               f"{r['production_tonnes']/1e6:.2f}", f"{r['parent_spend_bn']*10:.2f}"] for r in rows]),
                    *[f"- {p['name']}：{p['source']}" for p in schedule["projects"] + schedule["exits"]], ""])
        lines.extend(["**有限储量与分部现金（基准情景）**", "",
            f"储量基准日 {coal.get('reserves_as_of')}，现金口径 {coal['basis']}，币种 {coal['currency']}。"])
        for deposit in coal.get("deposits") or [coal]:
            fields = ("year", "opening_reserves_tonnes", "reserve_additions_tonnes", "reserve_retirements_tonnes",
                      "production_tonnes", "closing_reserves_tonnes", "development_cash", "embedded_development_cash", "coal_cash")
            lines.extend([f"{deposit.get('id', '采矿')} · 实物单位 {deposit.get('unit_label', '吨')} · "
                          + (f"许可期估计可产量，截至 {deposit.get('expiry')}" if deposit.get("reserve_basis") == "license_capacity" else "可采储量"),
                md_table(["年", "期初", "新增", "核减", "开采", "期末", "计划开发款", "单位现金已含开发款", "采矿现金"],
                         [[str(row.get("year")), *(_appendix_amount(row.get(k)) for k in fields[1:])]
                          for row in deposit["rows"]]),
                "剩余储量开采计划 "
                + ("；".join(f"{key}={_appendix_number(value)}" for key, value in deposit["coal_tail"].items())
                   if isinstance(deposit.get("coal_tail"), dict)
                   else _appendix_number(deposit.get("coal_tail")))
                + f"。依据 {_appendix_text(deposit.get('sources'))}。"])
        tail = {"continue": "末期年度分配持平持续经营", "none": "仅计预测期分配"}.get(
            coal.get("noncoal_tail_mode"), f"期末一次退出 {_appendix_number(coal.get('noncoal_tail_value'))}")
        lines.extend([f"其他业务收尾按{tail}。依据 {_appendix_text(coal.get('sources'))}。", ""])
    oil = cash_bridge.get("oil_reserves")
    if oil:
        lines.extend(["**报价日油气储量与资本开支**", "",
                      f"报价日 {oil.get('valuation_date')}，储量披露基准日 {oil.get('reserve_date')}，"
                      f"扣除期间开采后的期初估计 {oil.get('opening_reserves_mmboe')} 百万桶油当量。",
                      f"{oil.get('basis', '')}。依据 {oil.get('sources', '')}。", ""])
    if cash_bridge.get("insurance_parts"):
        lines.extend(["**基准归母权益变动（CNY 百万）**", "",
                      md_table(["年", "ROE", "期初权益", "归母利润", "股息", "留存", "期末权益"],
                               [[str(row["year"]), _pct(row["roe"], 2), *[f"{row[k]/1e6:,.2f}" for k in
                                 ("opening_equity", "net_income", "dividends", "retained", "closing_equity")]]
                                for row in cash_bridge["annual_path"]])])
    elif cash_bridge.get("annual_path"):
        lines.extend(["**逐年盈利、资金留存与现金桥（财报币百万）**", ""])
        fields = ["net_income", "reinvestment", "cash_before_funding", "cash_used", "equity_raised", "new_shares", "closing_shares", "fcfe", "dividends", "opening_equity", "closing_equity"]
        lines.append(md_table(["年", "归母利润", "再投资", "融资前现金", "使用储备", "增发金额", "新增百万股", "期末百万股", "可分配现金", "股息", "期初权益", "期末权益"],
            [[str(r["year"]), *[f"{r[k]/1e6:,.2f}" if r.get(k) is not None else "—" for k in fields]]
             for r in cash_bridge["annual_path"]]))
    if cash_bridge.get("cash_flow_schedule"):
        lines.extend(["**核电逐年现金流与融资桥（CNY 百万）**", ""])
        note = (cash_bridge.get("quote_bridge") or {}).get("basis_note")
        if note:
            lines.extend([note, ""])
        fields = ["operating_cash", "investment_cash", "maintenance_capex", "construction_capex", "new_borrowing", "interest", "debt_repayment", "opening_cash", "placement_cash", "equity_raised", "new_shares", "closing_shares", "closing_cash", "equity_cash_flow", "closing_debt"]
        lines.append(md_table(["现金流期间", "距报价日（年）", "经营现金", "投资现金收益", "维护投资", "建设支出", "借款", "利息", "还本", "期初现金", "配套融资", "缺口增发", "新增百万股", "期末百万股", "剩余储备", "归母现金", "期末债务"],
            [[f"{r['period_start']} 至 {r['period_end']}" if r.get("period_start") else str(r["year"]),
              f"{r['discount_years']:.4f}" if r.get("discount_years") is not None else "—",
              *[f"{r[k] / 1e6:,.2f}" if r.get(k) is not None else "—" for k in fields]] for r in cash_bridge["cash_flow_schedule"]]))
        lines.append("项目独立 IRR 与公司当前股价隐含收益率不同；推算不等于已披露事实。")
        for project in cash_bridge.get("project_returns", []):
            result = (_pct(project.get("irr")) + "（" + str(project.get("basis")) + "；" + str(project.get("source")) + "）"
                      if project.get("status") == "ok" else "不可用：" + str(project.get("reason") or "缺少独立项目现金流"))
            lines.append(f"- {project.get('id') or '项目'} 独立 IRR：{result}。")
        for item in cash_bridge["construction_inputs"]:
            project = item.get("project_return") or {}
            project_text = (_pct(project.get("irr")) + "（" + str(project.get("basis")) + "；" + str(project.get("source")) + "）"
                            if project.get("status") == "ok" else "不可用：" + str(project.get("reason") or "缺少独立项目现金流"))
            before = item.get("estimated_pre_forecast_capex_cny")
            lines.append(f"- {item['id']} / {item['type']}：投产 {item['commercial_date']}（{item.get('commercial_date_basis', '—')}）；"
                         f"开工 {item.get('construction_start', '—')}（{item.get('construction_start_basis', '—')}）；"
                         f"{item['basis']}；来源：{item['source']}；期前投入推算 "
                         f"{before / 1e6 if before is not None else '—'} 百万（非实际已付）；项目 IRR：{project_text}。")
    if model.get("profile") == "oil_gas":
        lines.append(
            "- 特别收益金口径：65 美元/桶起征，5 级超额累进，"
            "65–70=20%、70–75=25%、75–80=30%、80–85=35%、85+=40%，"
            "含速算扣除数；财政部通知（2015 起征点提高）："
            "https://czt.hunan.gov.cn/czt/xxgk/zcfg/zcwj/201504/t20150402_2272112.html"
        )
    for warning in model.get("warnings") or []:
        lines.append(f"- {warning}")
    lines.append("")
    return "\n".join(lines)


def _industry_section(bundle: ReportBundle) -> str:
    panel = bundle.industry or {}
    if not panel:
        return ""
    span = len(bundle.target.years)
    lines = ["### 2.5 行业经营指标（Tier1 / Tier2）", ""]
    lines.append(
        f"**行业画像**：{panel.get('profile_label') or panel.get('profile') or '—'}。"
        "本节目的是给估值提供经营证据，不把这些指标自动塞进 hurdle 价格。"
    )
    lines.append("")

    tier1 = panel.get("tier1") or {}
    if tier1:
        lines.append(f"#### Tier1：{span} 年毛利率代理")
        lines.append("")
        if tier1.get("status") in ("not_applicable", "not_comparable"):
            lines.append(f"- {tier1.get('reason') or '不适用'}")
        elif tier1.get("points"):
            years = {point["period"]: point["value"] for point in tier1["points"]}
            peers = {
                point["period"]: point["value"]
                for point in tier1.get("peer_median") or []
            }
            periods = sorted(years)
            rows = [
                [period, _pct(years.get(period)), _pct(peers.get(period))]
                for period in periods
            ]
            lines.append(md_table(["期间", "目标公司", "同行中位数"], rows))
            lines.append("")
            lines.append(
                f"- 最新：{_pct(tier1.get('latest'))}；"
                f"{span}年中位数：{_pct(tier1.get('median'))}；"
                f"去极值均值：{_pct(tier1.get('trimmed_mean'))}；"
                f"覆盖：{tier1.get('coverage') or '—'}。"
            )
            lines.append(
                "- 毛利率是 Tier1 代理变量；它不能替代桶油成本、吨煤成本、"
                "COR 或银行净息差。"
            )
        else:
            lines.append(f"- 没有可用的 {span} 年毛利率序列。")
        lines.append("")

    tier2 = panel.get("tier2") or {}
    if tier2:
        lines.append("#### Tier2：行业关键项")
        lines.append("")
        status = tier2.get("status")
        if status == "source_pending":
            lines.append("- 该行业的关键 KPI 尚未完成结构化回填，暂不展示。")
        elif tier2.get("anchors"):
            rows = [
                [
                    item.get("label") or item.get("key"),
                    _kpi_value(item.get("value"), item.get("unit") or ""),
                    item.get("source") or "—",
                ]
                for item in tier2["anchors"]
            ]
            lines.append(md_table(["指标", "数值", "来源"], rows))
            lines.append("")
            lines.append(
                f"- 这是**上市前/交易口径**，不是普通 {len(bundle.target.years)} 年上市公司历史；"
                "不能与旧东方能源财报直接拼接。"
            )
            lines.append("")

        else:
            for metric in tier2.get("metrics") or []:
                points = metric.get("points") or []
                if not points:
                    continue
                lines.append(
                    f"**{metric.get('label')}**（{metric.get('unit') or '—'}，"
                    f"覆盖 {metric.get('coverage') or '—'}）"
                )
                lines.append("")
                rows = [
                    [point.get("period") or "—", _kpi_value(point.get("value"), metric.get("unit") or "")]
                    for point in points
                ]
                lines.append(md_table(["期间", "数值"], rows))
                lines.append("")
            if tier2.get("notes"):
                for note in tier2["notes"]:
                    lines.append(f"- {note}")
        projects = tier2.get("projects") or tier2.get("units") or []
        if projects:
            status_label = {
                "operating": "在运",
                "construction": "在建",
                "approved": "核准",
            }
            basis_label = {
                "approved": "批复/核准",
                "disclosed_benchmark": "披露执行标杆",
                "benchmark_assumed": "标杆假设",
                "market": "市场化",
            }
            project_rows = []
            for project in projects:
                project_rows.append(
                    [
                        project.get("project") or project.get("plant") or "—",
                        project.get("unit") or "—",
                        _num(project.get("capacity_mw"), 0),
                        status_label.get(project.get("status"), project.get("status") or "—"),
                        str(project.get("commercial_date") or "—"),
                        _num(project.get("tariff_cny_kwh"), 4),
                        basis_label.get(
                            project.get("tariff_basis"),
                            project.get("tariff_basis") or "—",
                        ),
                        _num(project.get("utilization_hours"), 0),
                        _pct(
                            project.get("load_factor")
                            if project.get("load_factor") is not None
                            else (
                                float(project.get("utilization_hours")) / 8760.0
                                if project.get("utilization_hours")
                                else None
                            )
                        ),
                    ]
                )
            lines.append("")
            lines.append(
                md_table(
                    [
                        "项目",
                        "机组",
                        "装机MW",
                        "状态",
                        "投产",
                        "电价CNY/kWh",
                        "电价性质",
                        "利用小时",
                        "负载因子",
                    ],
                    project_rows,
                )
            )
            lines.append("")
            lines.append(
                "注：负载因子 = 利用小时 / 8,760；`标杆假设` 不是核准电价。"
            )
        lines.append("")

    for note in panel.get("notes") or []:
        lines.append(f"- {note}")
    lines.append("")
    return "\n".join(lines)


def _failure_reason(bundle: ReportBundle) -> str:
    model = bundle.driver_model or {}
    reason = str(model.get("valuation_error") or model.get("reason") or "").strip()
    if reason:
        return reason
    for item in [*bundle.model_failure, *bundle.data_notes]:
        text = str(item)
        if text.startswith("行业模型不可用："):
            body = text.split("：", 1)[1]
            return body.split("；", 1)[0]
    return "关键行业经营数据不足"


def _render_etf_report(bundle: ReportBundle) -> str:
    if bundle.target.company.key == "G3B.SI":
        from .etf_reference import checked, report
        return report(checked(bundle))
    if bundle.target.company.key == "518660.SS":
        from .providers.gold_etf import report
        return report(bundle)
    from .fund_coverage import coverage_text
    from .providers.etf_series import SERIES, checked_bundle
    bundle = checked_bundle(bundle)
    if bundle.target.company.key in SERIES and not bundle.valuations:
        return "\n\n".join([f"# {bundle.target.company.name}（{bundle.target.company.key}）｜ETF 暂停估值",
                            coverage_text(bundle.quality), "**未估值。** 不提供三档价格、区间判断或旧估值。",
                            *bundle.data_notes])
    buy = _rate(bundle.hurdles["buy"])
    sell = _rate(bundle.hurdles["sell"])
    sensitivity = _rate(bundle.hurdles["sensitivity"])
    grid = " / ".join(_rate(r) for r in bundle.hurdles["grid"])
    horizon = bundle.forecast_years
    company = bundle.target.company
    metrics = bundle.etf_metrics or {}
    span = len(metrics.get("annual") or []) or len(bundle.target.years)
    valuations = bundle.valuations or {}
    base = valuations.get("base")
    lines = [
        f"# {company.name}（{company.key}）｜ETF 永续 DCF",
        "",
        coverage_text(bundle.quality),
        "",
        f"> 估值口径：跟踪指数 {span} 个完整年度的 PE/PB/ROE 与 EPS 历史决定三情景利润增长；"
        f"显式预测 {bundle.forecast_years} 年，之后按各情景终值增长率及所选门槛折现。"
        f"没有退出 PE/PB，也没有 {horizon} 年退出目标价；ETF 不是企业 DCF，也不是基金净值。",
        "",
    ]
    if base is None or bundle.valuation_basis != "etf_index":
        reason = "；".join(bundle.model_failure) or "ETF 指数估值数据不可用"
        lines.extend(
            [
                "## 0. 价格纪律",
                "",
                f"**未估值。** {reason}",
                "",
                "不输出买入价/卖出价，也不用单点当前 PE 或企业财务模型替代。",
                "",
            ]
        )
        lines.extend(_etf_sources_section(bundle))
        return "\n".join(lines)

    current = base.current_price
    zone_text = {
        "buy": f"基准情景满足 {buy} hurdle（可买区）",
        "hold": f"基准情景仅满足 {sell} hurdle（持有/等待区）",
        "sell": f"基准情景不满足 {sell} hurdle（高估/卖出区）",
        "unknown": "—",
    }.get(base.zone, "—")
    lines.extend(
        [
            "## 0. 价格纪律（基准情景）",
            "",
            md_table(
                ["项目", "数值"],
                [
                    ["当前价", _price(current, company.price_currency)],
                    [f"基准 {buy} 买入价", _price(base.buy_price_quote, company.price_currency)],
                    [f"基准 {sell} 卖出价", _price(base.sell_price_quote, company.price_currency)],
                    [
                        f"{sensitivity} 敏感性价",
                        _price(base.sensitivity_price_quote, company.price_currency),
                    ],
                    ["判断", zone_text],
                ],
            ),
            "",
            f"> 各门槛（{grid}）的现值包含显式 {horizon} 年分配现金及随后永续价值的折现值；"
            "不是单点 PE 的盈利收益率门槛，也不是目标价。",
            "",
            "## 1. 指数当前估值与现金流",
            "",
            md_table(
                ["项目", "数值"],
                [
                    ["基金代码 / 名称", f"{metrics.get('fund_code')} / {metrics.get('fund_name')}"],
                    ["跟踪指数", str(metrics.get("index_name") or "—")],
                    ["指数代码", str(metrics.get("index_code") or "—")],
                    ["数据日期", str(metrics.get("as_of") or "—")],
                    ["当前 PE", f"{float(metrics.get('pe')):.2f}"],
                    ["当前 PB", f"{float(metrics.get('pb')):.2f}" if metrics.get("pb") else "—"],
                    [
                        "当前 ROE",
                        f"{float(metrics.get('roe')) * 100:.2f}%"
                        if metrics.get("roe") is not None
                        else "—",
                    ],
                    [
                        "EPS0（每份 ETF 利润代理）",
                        _price(
                            float(base.projection.assumptions.get("eps0") or 0.0),
                            company.price_currency,
                        ),
                        ("= 每份折算指数敞口 / 指数 PE；基金报价只作比较" if metrics.get("series", {}).get("anchor")
                         else "= 指数观察日 ETF 收盘价 / 同日指数 PE；不是基金已宣告分配"),
                    ],
                    [
                        "派息率（估算）",
                        _pct(float(base.projection.assumptions.get("payout") or 0.0)),
                        "由指数股息率 × 当前 PE 估算",
                    ],
                    [
                        "可分配利润/份",
                        _price(
                            float(base.projection.assumptions.get("cf0") or 0.0),
                            company.price_currency,
                        ),
                        "实际分派与扣损后指数分派取低" if company.key == "VOO" else
                        "= EPS0 × 派息率；用于永续 DCF，避免留存利润双重计算",
                    ],
                ],
            ),
            "",
            ("> 每份净分派用于折现，指数派息率用于留存增长。利润增长取 " if company.key == "VOO" else
             "> 现金流 = 可分配利润 = EPS0 × 估算派息率；利润增长取 ") +
            "min(ROE × 留存率, 历史 EPS 增长)，避免留存利润双重计算。",
            "",
            "## 2. 三情景（历史 ROE 最低 2 年 / 中间 3 年 / 最高 2 年）",
            "",
        ]
    )
    scenario_label = {
        "low": "悲观（低 ROE 2 年）",
        "base": "基准（中位 ROE 3 年）",
        "high": "乐观（高 ROE 2 年）",
    }
    scenario_rows: list[list[str]] = []
    for key in ("low", "base", "high"):
        result = valuations.get(key)
        if result is None:
            continue
        assumptions = result.projection.assumptions
        scenario = (metrics.get("scenarios") or {}).get(key, {})
        scenario_rows.append(
            [
                scenario_label[key],
                _x(scenario.get("pe"), 2),
                _x(scenario.get("pb"), 2),
                _pct(scenario.get("roe")),
                _pct(assumptions.get("eps_growth")),
                _pct(assumptions.get("terminal_growth")),
                _price(result.buy_price_quote, company.price_currency),
                _price(result.sell_price_quote, company.price_currency),
                _price(result.sensitivity_price_quote, company.price_currency),
            ]
        )
    lines.append(
        md_table(
            ["情景", "PE", "PB", "ROE", "利润增长", "终值 g", f"{buy} 买入价", f"{sell} 卖出价", f"{sensitivity} 敏感性价"],
            scenario_rows,
        )
    )
    lines.extend(
        [
            "",
            "> 三情景用历史 ROE 低2/中3/高2 与留存率给出理论增长，再取 "
            "min(理论增长, 历史 EPS 增长)。表中列出各情景实际终值增长率。PE/PB 仅展示历史位置。",
            "",
            _hurdle_table(bundle), "",
            f"## 3. {span} 年年度历史与估值/盈利拆分",
            "",
        ]
    )
    annual_rows = []
    for item in metrics.get("annual") or []:
        annual_rows.append(
            [
                str(item.get("year")),
                f"{float(item.get('close')):.1f}",
                f"{float(item.get('pe')):.2f}",
                f"{float(item.get('pb')):.2f}" if item.get("pb") else "—",
                f"{float(item.get('roe')) * 100:.1f}%" if item.get("roe") is not None else "—",
                f"{float(item.get('eps')):.2f}" if item.get("eps") is not None else "—",
                _pct(item.get("price_return")),
                _pct(item.get("total_return")),
                _pct(item.get("pe_change")),
                _pct(item.get("eps_change")),
            ]
        )
    lines.append(
        md_table(
            [
                "年度",
                "指数收盘",
                "PE",
                "PB",
                "ROE",
                "EPS",
                "价格涨跌",
                "全收益",
                "PE 贡献",
                "EPS 贡献",
            ],
            annual_rows,
        )
    )
    lines.extend(["", "### 3.1 历史估值分布", ""])
    bands = metrics.get("bands") or {}
    pe_band = bands.get("pe") or {}
    pb_band = bands.get("pb") or {}
    growth_band = bands.get("eps_growth") or {}
    sorted_pe = sorted(
        (item for item in metrics.get("annual") or [] if item.get("pe")),
        key=lambda item: item["pe"],
    )
    low_years = ", ".join(str(item["year"]) for item in sorted_pe[:2])
    mid_years = ", ".join(
        str(year) for year in sorted(item["year"] for item in sorted_pe[2:-2])
    )
    high_years = ", ".join(str(item["year"]) for item in sorted_pe[-2:])
    lines.append(
        md_table(
            ["指标", "最低 2 年", "中间 3 年", "最高 2 年"],
            [
                [
                    "PE",
                    f"{float(pe_band.get('low')):.2f}（{low_years}）",
                    f"{float(pe_band.get('mid')):.2f}（{mid_years}）",
                    f"{float(pe_band.get('high')):.2f}（{high_years}）",
                ],
                [
                    "PB",
                    f"{float(pb_band.get('low')):.2f}" if pb_band.get("low") is not None else "—",
                    f"{float(pb_band.get('mid')):.2f}" if pb_band.get("mid") is not None else "—",
                    f"{float(pb_band.get('high')):.2f}" if pb_band.get("high") is not None else "—",
                ],
                [
                    "EPS 年增长",
                    _pct(growth_band.get("low")),
                    _pct(growth_band.get("mid")),
                    _pct(growth_band.get("high")),
                ],
            ],
        )
    )
    decomposition = metrics.get("decomposition") or {}
    lines.extend(
        [
            "",
            "### 3.2 估值扩张 vs 利润改善",
            "",
            md_table(
                ["拆解项", "数值"],
                [
                    [f"{span} 年价格 CAGR", _pct(decomposition.get("price_cagr"))],
                    [
                        f"{span} 年全收益 CAGR（ETF adjusted close）",
                        _pct(metrics.get("total_return_cagr")),
                    ],
                    ["其中：PE CAGR（估值扩张/收缩）", _pct(decomposition.get("pe_cagr"))],
                    ["其中：EPS CAGR（利润改善/恶化）", _pct(decomposition.get("eps_cagr"))],
                    [
                        f"{span} 年累计估值效应（PE）",
                        _pct(decomposition.get("valuation_effect")),
                    ],
                    [
                        f"{span} 年累计盈利效应（EPS）",
                        _pct(decomposition.get("earnings_effect")),
                    ],
                ],
            ),
            "",
            "> 恒等式：价格变化 ≈ (1+PE 变化) × (1+EPS 变化)。"
            "PE/PB/EPS/ROE 使用价格指数；缺复权数据时全收益留空，有数据时使用 ETF adjusted close"
            "（分红再投资；基金份额拆分已按比例复权），避免把除息/拆分的价格跳变"
            "误读为估值或利润恶化。"
            "若历史上涨主要来自 PE 扩张，情景中不能把它外推成利润增长；"
            "本报告把两者分开计算后再用于利润增长情景。",
            "",
            "## 4. 边界与风险",
            "",
        ]
    )
    lines.extend(f"- {risk}" for risk in bundle.risks)
    lines.append("")
    lines.extend(_etf_sources_section(bundle, section="5"))
    return "\n".join(lines)


def _etf_sources_section(bundle: ReportBundle, section: str = "4") -> list[str]:
    lines = [f"## {section}. 数据来源与口径说明", ""]
    for note in bundle.data_notes:
        lines.append(f"- {note}")
    lines.append("")
    span = len((bundle.etf_metrics or {}).get("annual") or []) or len(bundle.target.years)
    lines.append(
        f"ETF 不使用企业行业驱动/generic 企业模型；输出 {span} 年指数历史与三情景，"
        f"但不输出企业{bundle.forecast_years}年盈利预测或终值倍数。"
    )
    lines.append("")
    return lines


def _business_lines(bundle, model):
    card = (bundle.workbench or {}).get("business") or overview(bundle, model)
    if card is None:
        return []
    scenarios = (("low", "悲观"), ("base", "基准"), ("high", "乐观"))
    quoted = model == "statement"
    unit = card["price_currency" if quoted else "financial_currency"]
    prices = card["quote_prices" if quoted else "prices"]
    rows = [[label, card["scenarios"][s], _price(prices[s], unit)] for s, label in scenarios]
    lines = ["## 这门生意值多少", "", card["description"], "",
             md_table(["情景", "经营假设", f"{_rate(card['hurdle'])} 每股现值（{unit}）"], rows), ""]
    if card["parts"]:
        def part_price(value):
            return _num(value, 4) if model == "insurance_sotp" else _price(value, unit)
        parts = [[p["label"], *[part_price(p["values"].get(s)) for s, _ in scenarios]] for p in card["parts"]]
        parts.append(["合计", *[part_price(card["prices"][s]) for s, _ in scenarios]])
        headers = ["业务", "悲观", "基准", "乐观"]
        lines.extend([card.get("parts_title", f"分部估值（{unit}/股）"), "",
                      md_table(headers, parts), ""])
    return lines


def render_report(bundle: ReportBundle) -> str:
    from .caveats import banner
    return banner(bundle.caveats) + _render_report_body(bundle)


def _render_report_body(bundle: ReportBundle) -> str:
    if bundle.industry.get("profile") == "holding":
        h = bundle.target
        lines = [f"# {h.company.name}（{h.company.key}）｜投资控股", "",
                 f"{h.current_price_date} 报价 {_price(h.current_price, h.company.price_currency)}。{bundle.industry['profile_basis']}", ""]
        if not bundle.valuations:
            return "\n".join(lines + [_failure_reason(bundle)])
        lines.extend(_business_lines(bundle, "holding"))
        data = bundle.industry["tier2"]
        lines += [_hurdle_table(bundle), "", "## 应占利润与现金核对", "",
                  md_table([f"亿 {h.company.financial_currency}", str(h.latest.period_end), data["latest"]["period"]],
                           overview(bundle, "holding")["reconciliation"]),
                  "出售收益不外推，处置款已在存款中。中报仅作核对，不按半年翻倍。", "",
                  f"## 实收与预测（亿 {h.company.financial_currency}，每股金额除外）", "",
                  md_table(["年", "经营净现金", "投资收到股息", "合计", "年度每股股息", "派息率"],
                           [[str(y.year), *[_num(v/1e8, 2) if v is not None else "—"
                                            for v in [y.cfo, y.investment_income_cash, y.cfo+y.investment_income_cash
                                                      if y.cfo is not None and y.investment_income_cash is not None else None]],
                             _num(y.dps, 2), _pct(y.payout)] for y in h.years]), ""]
        for result in bundle.valuations.values():
            p = result.projection
            lines += [f"### {result.label} · 回款增长 {_pct(p.perpetual_growth)}", "",
                      md_table(["期末", "回款", "另投", "每股净回款"],
                               [[r["period_end"], _num(r["remittance"], 2), _num(r["extra_investment"], 2),
                                 _num(r["cash_per_share"], 4)] for r in p.bridge["operating_path"]]), ""]
        lines += [data["policy"]["reason"], "期后按下一期回款除以折现率与增速之差，额外注资仅在预测期扣除。",
                  "", _sensitivity_table(bundle), "", "## 披露依据", "", *data["facts"]["sources"]]
        return "\n".join(lines)
    if bundle.target.company.key in ("G3B.SI", "518660.SS"):
        return _render_etf_report(bundle)
    from .providers.etf_holdings import uses_holdings
    if uses_holdings(bundle.target.company):
        from .etf_lookthrough import report
        return report(bundle)
    if bundle.driver_model.get("profile") == "tech_cycle" and bundle.driver_model.get("status") == "growth_unmodelled":
        from .tech_output import unmodelled_report
        return unmodelled_report(bundle)
    base = (bundle.valuations or {}).get("base")
    if base and base.projection.terminal_mode == "finite_explicit_zero":
        bundle.forecast_years = len(base.projection.years)
    buy = _rate(bundle.hurdles["buy"])
    sell = _rate(bundle.hurdles["sell"])
    grid = " / ".join(_rate(r) for r in bundle.hurdles["grid"])
    horizon = bundle.forecast_years
    if bundle.target.company.is_etf:
        return _render_etf_report(bundle)
    company = bundle.target.company
    latest = bundle.target.latest
    unavailable = bundle.valuation_basis == "unavailable" or not bundle.valuations
    base = bundle.valuations.get("base") if bundle.valuations else None
    current = bundle.target.current_price
    model = (bundle.driver_model or {}).get("profile")
    reference = bundle.valuation_basis in ("statement_proxy", "core_estimate")
    base_gap = base.projection.bridge.get("valuation_gap") if base else None
    distribution_only = bool(base and base.projection.terminal_mode == "coal_finite" and base.projection.cash_flow_basis == "dps")
    buy_price = base.buy_price_quote if base else None
    sell_price = base.sell_price_quote if base else None
    status = (
        {
            "buy": f"满足{buy} hurdle（可买区）",
            "hold": f"仅满足{sell} hurdle，不满足{buy}（持有/等待区）",
            "sell": f"不满足{sell} hurdle（高估/卖出区）",
            "unknown": "—",
        }.get(base.zone, "—")
        if base is not None
        else "未估值"
    )
    gap = base.distance if base is not None else None
    gap_text = (
        "—"
        if unavailable
        else f"需下跌 {gap * 100:.1f}% 才到{buy}买入价"
        if gap is not None and base is not None and base.distance_kind == "drop"
        else f"低于{buy}买入价 {gap * 100:.1f}%（安全边际）"
        if gap is not None and base is not None and base.distance_kind == "margin"
        else "—"
    )
    failure_reason = _failure_reason(bundle) if unavailable else ""
    share_conflict = any(c.get("code") == "A02" and c.get("status") == "conflict" for c in bundle.caveats)
    if unavailable:
        valuation_state = "未估值（股数口径冲突）" if share_conflict else "未估值（行业模型不可用）"
    elif reference:
        valuation_state = "降级参考，未生成买卖判断"
    elif base_gap:
        valuation_state = "基准情景不适用"
    elif (bundle.driver_model or {}).get("status") == "ok":
        valuation_state = "业务驱动模型"
    else:
        valuation_state = "通用模型"

    lines: list[str] = []
    lines.append(f"# 跨市场投研报告｜{company.name}（{company.key}）")
    lines.append("")
    if not unavailable:
        lines.extend(_business_lines(bundle, model))
    lines.append("")
    lines.append(
        f"**研究日期**：{bundle.generated_at.isoformat()} ｜ "
        f"**历史窗口**：{_window(bundle.target)} ｜ "
        f"**预测期**：{len(base.projection.years) if base is not None else '—'} 年 ｜ "
        f"**估值状态**：{valuation_state} ｜ "
        f"**财报币种**：{company.financial_currency} ｜ "
        f"**价格币种**：{company.price_currency}"
    )
    from .history_status import history_status, history_status_text
    sample_status = history_status(company, bundle.target.years, bundle.generated_at)
    lines.append("\n**上市与历史分档**：" + history_status_text(sample_status))
    if company.price_currency != "CNY" and not unavailable:
        lines.append(f"固定人民币口径：当前价 {_price(in_cny(current, company.price_currency), 'CNY')}，"
                     f"{buy} 基准现值 {_price(in_cny(buy_price, company.price_currency), 'CNY')}。")
    lines.append("")
    if model == "tech_cycle" and bundle.driver_model.get("tech_implied_growth"):
        implied = bundle.driver_model["tech_implied_growth"]
        lines.extend(["> **结论先行**：" + implied["conclusion"], "> " + implied["judgment"]])
    elif unavailable:
        lines.append(
            f"> **结论先行**：当前价 {_price(current, company.price_currency)}；"
            "**未估值**。"
            f"{'股数证据未通过' if share_conflict else '行业模型不可用'}：{failure_reason}；已停止估值，未用通用模型替代，"
            "因此本报告不输出买入价、卖出价与隐含折现率。"
        )
    elif bundle.valuation_basis == "pre_listing_appraisal":
        lines.append(
            f"> **结论先行**：当前价 {_price(current, company.price_currency)}；"
            f"上市前目标资产每股评估值约 {_price(buy_price, company.price_currency)}，"
            f"发行价约 {_price(sell_price, company.price_currency)}。"
            f"本报告**不把通用 {buy} hurdle 套在核电交易/评估口径上**；"
            "核电资产级 DCF 与交易桥接完成前，隐含折现率/买入区暂不生成。"
        )
    elif reference:
        lines.append(f"> **降级参考**　原模型未能出价。按{buy}折现的代理现值为"
                     f"{_price(buy_price, company.price_currency)}，不据此给出买卖判断。")
    elif base_gap:
        lines.append(f"> **基准情景不适用**　{base_gap}。其余情景分别列示。")
    elif distribution_only:
        lines.append(f"> **有限期股息现值**　{buy} 折现率下每股 {_price(buy_price, company.price_currency)}。"
                     "只计入情景中的股息和期末分配；未分配资产的其余价值尚未估计。")
    else:
        lines.append(
            f"> **结论先行**：当前价 {_price(current, company.price_currency)}，"
            f"基准情景 {buy} hurdle 买入价约 {_price(buy_price, company.price_currency)}，"
            f"{sell} hurdle 卖出价约 {_price(sell_price, company.price_currency)}。"
            f"当前价对应基准隐含折现率 **{_current_irr(base)}**；{status}，{gap_text}。"
        )
        if base.horizon_sensitivity:
            lines.append("> 前提：" + base.horizon_sensitivity["basis"])
    if base is not None and not unavailable:
        lines.append(_conclusion_limits(bundle))
    if bundle.valuation_basis == "pro_forma_nuclear":
        anchors = {
            item.get("key"): item.get("value")
            for item in ((bundle.industry or {}).get("tier2") or {}).get("anchors", [])
        }
        lines.append(
            f"> 交易锚：目标资产每股评估值约 "
            f"{_price(anchors.get('per_share_appraisal_cny'), company.price_currency)}，"
            f"发行价约 {_price(anchors.get('issue_price_cny'), company.price_currency)}；"
            f"上方 {buy} 买入价为机组投产 + 交易后股本的 Pro forma DCF。"
        )
    lines.append("")
    if (bundle.diagnostics or {}).get("trend_break") and not _coal_model(bundle):
        lines.append(
            "> **增长质量警告**："
            + "；".join((bundle.diagnostics or {}).get("trend_break_reasons") or [])
            + "。以上为历史诊断，实际预测见逐年推导。"
        )
        lines.append("")
    lines.append("## 0. 条件参考" if reference or base_gap else
                 "## 0. 股息折现口径" if distribution_only else "## 0. 价格纪律")
    lines.append("")
    if model == "tech_cycle" and bundle.driver_model.get("tech_implied_growth"):
        from .tech_output import discipline_rows
        rows = discipline_rows(bundle.driver_model, current, company.price_currency)
        lines.extend([bundle.driver_model["tech_implied_growth"]["conclusion"], ""])
    elif unavailable:
        rows = [
            ["当前价", f"{_price(current, company.price_currency)}（{bundle.target.current_price_date.isoformat()}）"],
            [f"基准 {buy} 买入价", "—（未估值）"],
            [f"基准 {sell} 卖出价", "—（未估值）"],
            ["当前价对应基准隐含折现率", "—"],
            ["判断", "未估值（行业模型不可用）"],
            ["原因", failure_reason],
            ["说明", "已停止估值，未用通用模型替代；不输出买入价、目标价或隐含折现率"],
        ]
    elif bundle.valuation_basis == "pre_listing_appraisal":
        rows = [
            ["当前价", f"{_price(current, company.price_currency)}（{bundle.target.current_price_date.isoformat()}）"],
            ["目标资产每股评估值（未桥接）", _price(buy_price, company.price_currency)],
            ["发行价", _price(sell_price, company.price_currency)],
            ["判断", "待核电资产级 DCF / 交易桥接"],
            ["误差边界", "交易口径不是公允价值；需加回剩余资产、配套融资与净债务"],
        ]
    elif reference or base_gap:
        rows = [["当前报价", _price(current, company.price_currency)],
                [f"基准 {buy} 参考现值", _price(buy_price, company.price_currency)],
                ["适用范围", base_gap or "仅查看替代假设的结果，原模型缺项仍未补齐。"]]
    elif distribution_only:
        rows = [["当前报价", _price(current, company.price_currency)],
                [f"{buy} 股息现值", _price(buy_price, company.price_currency)],
                [f"{sell} 股息现值", _price(sell_price, company.price_currency)],
                ["计价范围", "计划股息及单列的期末分配，其他留存资产未计价"]]
    else:
        rows = [
            ["当前价", f"{_price(current, company.price_currency)}（{bundle.target.current_price_date.isoformat()}）"],
            [f"基准 {buy} 买入价", _price(buy_price, company.price_currency)],
            [f"基准 {sell} 卖出价", _price(sell_price, company.price_currency)],
            ["当前价对应基准隐含折现率", _current_irr(base)],
            ["判断", status],
            [f"距 {buy} 买入价", gap_text],
            ["误差边界", "留存资本的盈利能力与30年截断均为研究假设；终值0、期后账面不计" if model == "insurance_sotp" else
             "未估计统计误差；终值/储量寿命、正常化利润率及折现率均需做敏感性分析"],
        ]
    if not unavailable and company.price_currency != company.financial_currency:
        rows.insert(
            1,
            [
                "当前价折合财报币种",
                _price(bundle.target.current_price_fin, company.financial_currency),
            ],
        )
    lines.append(md_table(["项目", "数值"], rows))
    from .share_bridge import price_note
    if bridge_note := price_note(bundle.caveats):
        lines.append(bridge_note)
    lines.extend(c['user_text'] for c in bundle.caveats if c.get('code')=='T01')
    from .payout_bridge import price_note as payout_note
    if note := payout_note(bundle.caveats):
        lines.append(note)
    lines.append("")
    if model == "tech_cycle" and bundle.driver_model.get("tech_implied_growth"):
        lines.append("隐含θ只代表首期，反解时g2联动；±20%区间仍只扰动g1、固定g2及其余参数，不是统计置信区间。单点值仅作参考。")
    elif unavailable:
        lines.append(
            "**价格纪律的解释**：行业模型不可用时本报告停止估值："
            "不给出买入价/卖出价/目标价，也不切换到通用模型重算——"
            "换一条计算链会得到与主结论无关的价格。修复关键经营数据后重新生成报告。"
        )
    elif bundle.valuation_basis == "pre_listing_appraisal":
        lines.append(
            "**价格纪律的解释**：这是重大资产置换/借壳交易的上市前评估口径，"
            f"不是普通上市公司的 {buy} hurdle。目标资产每股评估值尚未加回剩余资产、"
            "配套融资、过渡期损益和净债务，不能直接当作买入价。"
        )
    elif reference or base_gap:
        lines.append("报价与折现结果只供核查，不产生交易区间。")
    elif distribution_only:
        lines.append("估值覆盖各分部计划分配给股东的现金。未设变现路径的留存收益和资产仍待单独估值。")
    elif base.projection.terminal_mode == "finite_explicit_zero":
        lines.append(f"买入和卖出门槛分别为 {buy} 和 {sell}。两档价格均只折现30年普通股分红；终值0、期后账面不计。")
    else:
        lines.append(
            f"**价格纪律的解释**：买入门槛为 {buy}，卖出门槛为 {sell}。"
            f"表中价格按{base.projection.cash_flow_basis.upper()}口径的同一现金流折现。"
        )
    lines.append("")

    lines.append("## 1. 公司概况与模型选择")
    lines.append("")
    lines.append(f"**公司**：{company.name}（{company.name_en}）  ")
    lines.append(f"**市场 / 代码**：{company.market} / {company.key}  ")
    subsector = {"bank": "银行", "insurance": "保险"}.get(company.subsector, company.subsector)
    lines.append(f"**行业**：{SECTOR_LABELS.get(company.sector, company.sector)} / {subsector}  ")
    lines.append(f"**业务**：{company.description}")
    lines.append("")
    lines.extend(_model_text(bundle))
    lines.append("")
    lines.append(md_table(["起点指标", "数值"], _starting_metrics(bundle.target)))
    lines.extend(["", _share_basis_table(bundle.target)])
    lines.append("")
    if bundle.dual_listing:
        dual = bundle.dual_listing
        premium = dual.get("a_share_premium")
        lines.append("### A/H 双重上市交叉检验")
        lines.append("")
        lines.append(
            md_table(
                ["项目", "数值"],
                [
                    [f"{company.name}（{company.key}）", _price(current, company.price_currency)],
                    [
                        f"{dual['name']}",
                        f"{_price(float(dual['price']), str(dual['price_currency']))} "
                        f"（折合 {_price(dual.get('price_fin'), company.financial_currency)}）",
                    ],
                    [
                        "A/H 溢价",
                        f"{float(premium) * 100:+.1f}%" if premium is not None else "—",
                    ],
                ],
            )
        )
        lines.append("")
        lines.append(
            "A/H 价差反映流动性、投资者结构与汇率预期；它不能直接证明哪一边“正确”，"
            "但可以作为市场分割的 sanity check。"
        )
        lines.append("")

    lines.append("## 2. 跨市场同行选择")
    lines.append("")
    for note in bundle.selection_notes:
        lines.append(f"- {note}")
    lines.append("")
    lines.append(f"### 2.1 {_history_cn(bundle.target)}经营表现")
    lines.append("")
    lines.append(_peer_table(bundle))
    lines.append("")
    lines.append(
        f"注：年化按各公司实际财年区间计算（{len(bundle.target.years)}个财年通常对应"
        f"{max(0, len(bundle.target.years) - 1)}个年度间隔）；"
        "金融企业 FCF 不适用，以 N/M 表示。"
    )
    lines.append("")
    lines.append("### 2.2 当前估值与股东回报")
    lines.append("")
    lines.append(_valuation_peer_table(bundle))
    lines.append("")
    lines.append(_peer_valuation_note(bundle))
    lines.append("")
    lines.append("### 2.3 可比性差异")
    lines.append("")
    for note in _comparability_notes(bundle):
        lines.append(f"- {note}")
    lines.append("")
    lines.append(f"### 2.4 同行{_history_cn(bundle.target)}经营轨迹与相对位置")
    lines.append("")
    lines.append(_peer_trajectory_text(bundle))
    lines.append("")
    if bundle.peers:
        lines.append("#### 收入轨迹")
        lines.append("")
        lines.append(_peer_trajectory_table(bundle, "revenue", "收入指数"))
        lines.append("")
        lines.append("#### 每股盈利/每股净资产轨迹")
        lines.append("")
        lines.append(
            _peer_trajectory_table(
                bundle,
                "bvps" if bundle.target.company.is_financial else "eps",
                "BVPS指数" if bundle.target.company.is_financial else "EPS指数",
            )
        )
        lines.append("")
        lines.append("#### 横截面排名（1=最好/最便宜）")
        lines.append("")
        lines.append(_peer_rank_table(bundle))
        lines.append("")

    lines.append(_industry_section(bundle))
    lines.append(_driver_section(bundle))
    lines.append("## 3. 目标公司历史基本面与估值变化")
    lines.append("")
    lines.append("### 3.1 年度基本面")
    lines.append("")
    lines.append(_yearly_fundamental_table(bundle.target))
    for year in bundle.target.years:
        if split := bundle.target.split_basis(year):
            note = (f"每股指标按 1 股拆为 {split['ratio']} 股换算" if split["divisor"]
                    else "股数和每股收益无法核对，暂停该期每股比较")
            lines.append(f"- FY{year.year} 表中保留原值。跨年比较及图表{note}。"
                         f"[原始披露]({split['original']}) · [拆股依据]({split['restated']})")
    lines.append("")
    lines.append("### 3.2 年末估值")
    lines.append("")
    lines.append(_yearly_market_table(bundle.target))
    lines.append("")
    lines.append(f"### 3.3 {_history_cn(bundle.target)}增长与回报")
    lines.append("")
    lines.append(_growth_table(bundle.target))
    lines.append("")
    lines.append("### 3.4 资本配置")
    lines.append("")
    lines.append(_capital_table(bundle.target))
    lines.append("")
    lines.append(
        "注：累计现金分红优先取现金流量表“分配股利、利润或偿付利息”口径；缺失时用“DPS × 股本”估算。"
        "两种口径都可能包含上一年度末期股息、少数股东分红或利息。主估值的现金口径见所选模型。"
    )
    lines.append("")
    lines.append("### 3.5 基本面增长 vs 估值中枢变化")
    lines.append("")
    lines.append(_attribution_text(bundle.target))
    lines.append("")
    lines.append(_attribution_table(bundle.target))
    lines.append("")
    lines.append(_attribution_driver(bundle.target))
    lines.append("")
    lines.append(
        "**读法**：若 TSR 主要由 EPS 增长驱动，说明回报来自经营；若主要由 PE/PB 变化驱动，"
        "说明过去回报依赖估值扩张，未来不可简单外推。"
    )
    lines.append("")
    lines.append("### 3.6 增长质量与假设桥")
    lines.append("")
    lines.append(_growth_quality_text(bundle))
    lines.append("")
    lines.append(_growth_quality_table(bundle))
    lines.append("")
    if gate_table := _gate_table(bundle):
        lines.extend(["#### 已记录的假设调整", "", gate_table, ""])
    lines.append("#### EPS bridge（最新年度）")
    lines.append("")
    lines.append(_eps_bridge_table(bundle))
    lines.append("")
    lines.append(
        "EPS 增长若明显高于收入增长，必须由净利率、股本或并购/一次性因素解释；"
        "不能把残差当成可持续增长。"
    )
    lines.append("")
    lines.append("#### 并购/股本/一次性事件")
    lines.append("")
    lines.append(_event_table(bundle))
    lines.append("")
    event_flags = (bundle.events or {}).get("flags") or []
    if event_flags:
        for flag in event_flags:
            lines.append(f"- {flag}")
        lines.append("")
    lines.append(
        "事件表是结构化输入：`null` 表示未披露，不表示 0；基准不包含未公告并购。"
        f"同一控制下并购和追溯调整会降低 {len(bundle.target.years)} 年 CAGR 的可比性。"
    )
    lines.append("")

    driver_active = (bundle.driver_model or {}).get("status") == "ok"
    model = bundle.driver_model or {}
    profile = str(model.get("profile") or "") if driver_active else ""
    drivers = (
        ((model.get("scenarios") or {}).get("base") or {}).get("drivers") or {}
    )
    if unavailable:
        lines.append("## 4. 三情景假设：未生成")
        lines.append("")
        lines.append(
            f"行业模型不可用，本报告已停止估值：未生成三情景假设、{horizon}年预测、"
            "hurdle 价格、终值交叉检验、敏感性矩阵与隐含增长。"
            "为避免把另一条计算链的参数当作结论，未使用通用模型替代。"
        )
        lines.append("")
        lines.append("## 5. Hurdle 估值：未生成")
        lines.append("")
        lines.append(
            f"未生成 {grid} hurdle 价格、永续增长交叉检验与关键变量敏感性；"
            "本报告不输出任何买入价、卖出价或隐含折现率。"
        )
        lines.append("")
        lines.append("## 6. 当前市价隐含的盈利与增长预期：未生成")
        lines.append("")
        lines.append(
            "缺少同一驱动链时，反解当前价隐含的增长/永续增长假设没有经济含义，"
            "因此显式留空，也没有改用通用模型反解。"
        )
        lines.append("")
    elif driver_active and not bundle.cross_check:
        lines.append("## 4. 三情景假设：业务驱动模型")
        lines.append("")
        lines.append(
            "主估值使用业务驱动模型（见 2.6）；企业 generic 对照已停用，"
            "不展示第二套假设。以下预测、hurdle 价、终值和隐含指标均来自"
            "同一条业务驱动链。ETF 另行使用指数 PE/PB 聚合口径。"
        )
        lines.append("")
        lines.append(f"### 4.1 基准情景{horizon}年预测")
        lines.append("")
        if timing := base.projection.bridge.get("cash_timing_basis"):
            lines.extend([timing, ""])
        lines.append(_projection_table(bundle))
        lines.append("")
        final_row = base.projection.years[-1] if base.projection.years else None
        if base.projection.terminal_mode == "nuclear_lifecycle":
            endpoint = final_row.fcf / final_row.shares if final_row else None
            endpoint_note = "核电预测期末每股股东现金；后续按投产/还贷/寿命表继续逐年折现，寿命末终值为零。"
        elif base.projection.terminal_mode == "coal_finite":
            endpoint = (final_row.dps if base.projection.cash_flow_basis == "dps"
                        else final_row.fcf / final_row.shares)
            endpoint_note = "预测期末经营期现金折合每股；之后的采矿现金与预测期末其他资产价值另列于 5.1。"
        elif base.projection.terminal_mode == "exhaustible":
            endpoint = (final_row.fcf / final_row.shares if base.projection.cash_flow_basis == "fcff" else final_row.dps) if final_row else None
            endpoint_note = "油气标的按探明储量有限期，储量耗尽后不永续；无退出 PE/PB。"
        elif base.projection.terminal_mode == "finite_explicit_zero":
            endpoint = final_row.dps
            endpoint_note = "末年每股分红；显式期30年、终值0、期后账面不计，期限敏感性见5.1。"
        elif base.projection.terminal_mode == "equity_reinvestment":
            endpoint = final_row.fcf / final_row.shares if base.projection.cash_flow_basis == "fcfe" else final_row.dps
            endpoint_note = "预测末年每股可分配现金，下一期稳态现金与再投资另见 5.1。"
        elif base.projection.cash_flow_basis in ("fcfe", "fcff"):
            endpoint = final_row.fcf / final_row.shares if final_row and final_row.shares and final_row.fcf is not None else None
            endpoint_note = (f"预测末年每股{base.projection.cash_flow_basis.upper()}，期后增长率 "
                             f"{_pct(base.projection.perpetual_growth)}。")
            endpoint_note = "普通标的按 FCFF 永续增长；无退出 PE/PB。"
        else:
            endpoint = final_row.dps if final_row else None
            endpoint_note = "末年每股股息，按情景假定的增长率延续。"
        lines.append(
            f"基准情景终点现金流：**{_price(endpoint, company.financial_currency)}**；" + endpoint_note
        )
        lines.append("")
        lines.append(f"## 5. Hurdle 估值：{grid}")
        lines.append("")
        lines.append(_hurdle_table(bundle))
        lines.append("")
        lines.append(
            "各折现率对应计划分配现金的每股现值，留存资产的其余价值未计入。" if distribution_only else
            "各情景数值为剩余经营现金与期末价值按所选 hurdle 折现的每股金额。"
        )
        lines.append("")
        terminal_table, terminal_text = _terminal_cross_check(bundle)
        lines.append("### 5.1 终值口径与当前价隐含折现率")
        lines.append("")
        lines.append(terminal_table)
        lines.append("")
        lines.append(terminal_text)
        lines.append("")
        lines.append("## 6. 当前市价隐含的盈利与增长预期")
        lines.append("")
        lines.append(_implied_table(bundle))
        lines.append("")
    else:
        lines.append(
            "## 4. 三情景假设（generic cross-check）"
            if driver_active
            else "## 4. 三情景假设"
        )
        lines.append("")
        if driver_active:
            lines.append(
                "> 主估值已切换为 **业务驱动模型**（2.6）；本节参数是 generic 交叉验证，"
                "不是主模型的驱动值。主模型的驱动值/校准见 2.6。"
            )
            lines.append("")
        lines.append(f"情景参数及默认依据见下表，资料中的最新财年为 FY{latest.year}。")
        lines.append("")
        lines.append(_assumption_table(bundle))
        lines.append("")
        lines.append(f"### 4.1 基准情景{horizon}年预测")
        lines.append("")
        if (
            bundle.target.ttm_revenue
            and latest.revenue
            and profile == "statement"
            and abs(bundle.target.ttm_revenue / latest.revenue - 1) > 0.03
        ):
            lines.append(
                f"**起点口径**：基准收入使用 TTM {_money(bundle.target.ttm_revenue, company.financial_currency)}"
                f"（最新季度滚动12个月），而不是 FY{latest.year} 年报收入 "
                f"{_money(latest.revenue, company.financial_currency)}；"
                "这是为了反映资产注入/最新经营规模，历史表仍为年报口径。"
            )
            lines.append("")
        if timing := base.projection.bridge.get("cash_timing_basis"):
            lines.extend([timing, ""])
        lines.append(_projection_table(bundle))
        lines.append("")
        lines.append(
            f"现金流口径：{base.projection.cash_flow_basis}；期后处理：{base.projection.terminal_mode}。"
            "当前参数及折现明细见模型附录；预测期末剩余价值包含随后各期现金的折现值。"
        )
        lines.append("")
        if base.projection.warnings:
            lines.append("**基准情景警告**：")
            for warning in base.projection.warnings:
                lines.append(f"- {warning}")
            lines.append("")

        lines.append(f"## 5. Hurdle 估值：{grid}")
        lines.append("")
        lines.append(_hurdle_table(bundle))
        lines.append("")
        lines.append(
            "各折现率对应计划分配现金的每股现值，留存资产的其余价值未计入。" if distribution_only else
            "各情景数值为剩余经营现金与期末价值按所选 hurdle 折现的每股金额。"
        )
        lines.append("")
        terminal_table, terminal_text = _terminal_cross_check(bundle)
        lines.append("### 5.1 终值口径与当前价隐含折现率")
        lines.append("")
        lines.append(terminal_table)
        lines.append("")
        lines.append(terminal_text)
        lines.append("")
        lines.append(f"### 5.2 关键变量敏感性（基准情景，{buy} hurdle）")
        lines.append("")
        lines.append(_sensitivity_table(bundle))
        lines.append("")
        lines.append(
            "敏感性只移动一个变量，其他保持不变；基准行与主估值为同一投影链，"
            "真实世界变量相关，不能把单变量结果相加。"
        )
        lines.append("")

        lines.append("## 6. 当前市价隐含的盈利与增长预期")
        lines.append("")
        lines.append(_implied_table(bundle))
        lines.append("")
        summary = growth_summary(bundle.target)
        if base.projection.terminal_mode == "finite_explicit_zero":
            lines.append(f"15/20/25/30年股息路径的隐含折现率及{buy}现值见5.1。")
        elif bundle.target.company.sector == "financial":
            lines.append(
                "银行不报告“隐含ROE/PB”单变量解：永续 DCF 固定 "
                f"g={base.projection.perpetual_growth * 100:.1f}% 与派息现金流，"
                "不反解退出 PB；市场预期用当前价隐含折现率 表达："
            )
            lines.append("")
            lines.append(
                f"- 当前价对应隐含折现率 **{_current_irr(base)}**；"
                f"若基准假设成立，高于 {buy} hurdle 只说明按门槛价格低于买入价，"
                "不等于市场定价错误（市场可能要求更高股权风险溢价）。"
            )
        else:
            if base.implied_growth is not None:
                if driver_active:
                    growth_key = _DRIVER_GROWTH_KEYS.get(profile)
                    growth_label = _DRIVER_GROWTH_LABELS.get(profile, "同链驱动")
                    growth_base = drivers.get(growth_key) if growth_key else None
                    lines.append(
                        f"当前价隐含的{growth_label}约 **{_pct(base.implied_growth)}**"
                        "（同链业务驱动反解），基准驱动值 "
                        f"{_pct(growth_base) if growth_base is not None else '—'}，"
                        f"历史实现收入CAGR {_pct(summary['revenue_cagr'])}。"
                    )
                else:
                    lines.append(
                        f"当前价隐含的{bundle.forecast_years}年收入年化增速约 **{_pct(base.implied_growth)}**，"
                        f"基准假设 {_pct(bundle.assumptions.base['revenue_growth'])}，"
                        f"历史实现 {_pct(summary['revenue_cagr'])}。"
                    )
            else:
                if driver_active:
                    growth_key = _DRIVER_GROWTH_KEYS.get(profile)
                    if growth_key is None:
                        lines.append(
                            "未生成隐含增长率：核电收入由机组投产/利用小时/电价驱动，"
                            "无法用单一增长变量反解，已显式置空（未使用通用收入增长模型）。"
                        )
                    else:
                        growth_label = _DRIVER_GROWTH_LABELS.get(profile, "同链驱动")
                        lines.append(
                            f"未生成隐含增长率：同链{growth_label}无法在合理区间反解出当前价"
                            "（该驱动可能不直接进入利润，或预期超出区间），"
                            "已显式置空（未使用通用模型）。"
                        )
                else:
                    lines.append(
                        "当前价隐含的收入增速超出 -25%–35% 的求解区间；说明价格包含了模型外的极端预期，"
                        "不应为了拟合价格而强行外推增长。"
                    )
            lines.append(
                f"永续增长 g 固定为 **{base.projection.perpetual_growth * 100:.1f}%**；"
                f"当前价对应隐含折现率 **{_current_irr(base)}**。"
                f"永续 DCF 不反解退出 PE/PB，也不再输出第 {horizon} 年退出目标价。"
            )
        lines.append("")

    lines.append("## 7. 三项最重要的风险与模型失效条件")
    lines.append("")
    lines.append("### 7.1 三项最重要风险")
    lines.append("")
    for index, risk in enumerate(bundle.risks[:3], start=1):
        lines.append(f"{index}. {risk}")
    lines.append("")
    lines.append("### 7.2 模型失效条件")
    lines.append("")
    for item in bundle.model_failure:
        lines.append(f"- {item}")
    lines.append("")

    lines.append("## 8. 数据来源、估算项与缺失信息")
    lines.append("")
    lines.append("### 8.1 数据来源")
    lines.append("")
    lines.append(history_status_text(sample_status))
    lines.append(sample_status["history_count_basis"])
    lines.append("上市日期来源：" + (sample_status["ipo_date_source"] or "来源未披露有效上市日期"))
    lines.append("")
    lines.append(_data_source_table(bundle))
    lines.append("")
    freshness = _freshness_text(bundle)
    if freshness:
        lines.append(freshness)
        lines.append("")
    lines.append("**关键来源链接**：")
    lines.append("")
    if company.market != "SG":
        lines.append(
            "- Eastmoney F10 数据中心：[datacenter.eastmoney.com](https://datacenter.eastmoney.com/securities/api/data/v1/get)"
        )
    if bundle.target.source_notes.get("provider") == "sec_edgar" or any(
        peer.company.market in ("US", "JP") for peer in bundle.peers
    ):
        lines.append(
            "- SEC EDGAR companyfacts：[data.sec.gov](https://data.sec.gov/api/xbrl/companyfacts/)"
        )
    if any(peer.company.key == "D05.SI" for peer in bundle.peers) or bundle.target.company.key == "D05.SI":
        lines.append(
            "- DBS Annual Report 2020 p.188：[SGX filing](https://links.sgx.com/FileOpen/DBS%20AR2020_Final_6%20Mar.ashx?App=Announcement&FileID=651179)"
        )
    if bundle.target.source_notes.get("price_provider") in ("tencent_hk_close", "tencent_ah_close", "yahoo_backup", "eastmoney_backup", "tencent_us_close"):
        lines.append("- " + bundle.target.source_notes["price"])
    else:
        lines.append(
            "- Yahoo Finance chart API：[query1.finance.yahoo.com](https://query1.finance.yahoo.com/v8/finance/chart/)"
        )
    lines.append("")
    lines.append("### 8.2 估算项（不是公司披露值）")
    lines.append("")
    for item in _estimated_items(bundle):
        lines.append(f"- {item}")
    lines.append("")
    lines.append("### 8.3 缺失信息与处理")
    lines.append("")
    for item in _missing_items(bundle):
        lines.append(f"- {item}")
    lines.append("")
    lines.append("### 8.4 可复现性与误差边界")
    lines.append("")
    lines.append(
        f"- 复现命令：`python -m xborder report {company.key} --out reports/{company.key.replace('.', '_')}.md`\n"
        "- 数据缓存、URL、检索时间与 SHA-256 保存在 `data/cache/*.meta.json`。\n"
        "- 价格四舍五入到分或日元整数，精确位数不代表估计精度。\n"
        "- 本报告不构成投资建议，也不包含自动交易、实时行情监控或复杂预测。"
    )
    lines.append("")
    lines.append(_chart_data_section(bundle))
    lines.append("")
    lines.append("## 10. 最终回答")
    lines.append("")
    if bundle.driver_model.get("profile") == "tech_cycle" and bundle.driver_model.get("tech_implied_growth"):
        implied = bundle.driver_model["tech_implied_growth"]
        lines.extend([implied["conclusion"], "", implied["judgment"], "",
                      "反解首期θ，g2联动；单点值仅作参考。", ""])
    elif unavailable:
        lines.append(
            f"**未估值。** 当前价 {_price(current, company.price_currency)} 仅作行情参考；"
            f"行业模型不可用：{failure_reason}。"
            "本报告已停止估值，未给出买入价、卖出价或目标价，"
            "也未用通用模型替代。修复关键经营数据后重新生成报告。"
        )
        lines.append("")
    elif reference or base_gap:
        lines.append(base_gap or "仅为降级参考，不能据此推导买卖区间。")
        lines.append(_hurdle_table(bundle))
    elif distribution_only:
        lines.append(f"基准情景的计划分配按 {buy} 折现为每股 {_price(buy_price, company.price_currency)}。")
        lines.append(_hurdle_table(bundle))
    elif base.zone == "unknown":
        reason = ("两档门槛计算出的买入价高于卖出价，区间重叠。"
                  if base.distance_kind == "overlap" else "当前参数未形成有效的买卖区间。")
        lines.append(reason)
    else:
        if base.zone in ("hold", "sell"):
            lines.append(
                f"**当前价格不满足{buy} hurdle。** 当前价 {_price(current, company.price_currency)} "
                f"高于基准{buy}买入价 {_price(buy_price, company.price_currency)}；"
                f"按基准情景需下跌 **{(base.distance or 0) * 100:.1f}%** 才进入可买区。"
            )
        else:
            lines.append(
                f"**当前价格满足{buy} hurdle。** 当前价 {_price(current, company.price_currency)} "
                f"低于基准{buy}买入价 {_price(buy_price, company.price_currency)}，"
                f"安全边际约 **{(base.distance or 0) * 100:.1f}%**，无需下跌。"
            )
        lines.append("")
        lines.append(
            md_table(
                ["情景", f"{buy}买入价", "相对当前价"],
                [
                    [
                        bundle.valuations[s].label,
                        _price(bundle.valuations[s].buy_price_quote, company.price_currency),
                        _relative_to_buy(current, bundle.valuations[s].buy_price_quote),
                    ]
                    for s in ("low", "base", "high")
                ],
            )
        )
        lines.append("")
        lines.append(
            f"- {sell} hurdle 卖出价：{_price(sell_price, company.price_currency)}；"
            f"当前价{'高于' if current > sell_price else '低于'}卖出价，"
            f"对应{'减仓/卖出' if current > sell_price else '持有/可买'}区间。"
        )
        lines.append(
            "- 价格是所列假设的条件结果，未估计统计误差区间；用参数调整查看不同假设的结果。"
        )
        lines.append("")

    if bundle.workbench:
        workspace = bundle.workbench
        lines.extend(["## 当前模型、假设与计算口径", "",
            f"模型：{workspace['model']['name']}；版本：{workspace['recipe']['model_version']}",
            f"资料快照：{workspace['recipe']['snapshot']['id']}；结果：{workspace['result_id']}", ""])
        lines.append("经营公式见第 1 节。")
        lines.append("参数为小数原值，见所列有限期与期后处理。" if bundle.driver_model.get("core_only") else
                     "参数为小数原值；显式期30年，短参数路径的末值延续；终值0、期后账面不计。"
                     if base and base.projection.terminal_mode == "finite_explicit_zero" else
                     "参数为小数原值；逐年列表按预测年份排列；末期条件延续到生命周期尾部。")
        lines.append("")
        lines.append(md_table(["参数", "悲观", "基准", "乐观"], [
            [p["label"], *(_appendix_number(workspace["recipe"]["parameters"][s].get(p["key"]))
                          for s in ("low", "base", "high"))]
            for p in workspace["model"]["parameters"]
            if not (bundle.driver_model.get("profile") == "statement" and p["key"] == "transition_years" and base
                    and all(v.projection.bridge.get("transition_years") is None for v in bundle.valuations.values()))]))
        lines.append("")
        lines.append(md_table(["情景", "折现率", "报价币价值"], [
            [s, _rate(rate), _price(value, result.price_currency)]
            for s, result in bundle.valuations.items()
            for rate, value in result.hurdle_prices_quote.items()]))
        lines.append("")
        roic = workspace.get("roic_comparison") or {}
        if roic.get("available"):
            lines.extend(["", "### ROIC 经营资本拆解与独立 FCFF 对照", "",
                "此项不替换主股东现金估值；输入须同币种、同期间及经营范围。"])
            if roic.get("scenario_source"):
                lines.append(f"- ROIC 增长及回报情景依据：{roic['scenario_source']}。")
            history = roic.get("historical") or {}
            if history.get("status") == "ok":
                lines.append(f"- ROIC {_pct(history['roic'])} = 税后经营利润率 {_pct(history['nopat_margin'])} × 投入资本周转 {history['invested_capital_turnover']:.3f}。")
                lines.append(f"- 历史输入来源：{_appendix_text(roic.get('historical_sources'))}。")
            for rate, value in (roic.get("valuation") or {}).items():
                if value.get("status") == "ok":
                    lines.append(
                        f"- 折现率 {_rate(rate)}：ROIC 法每股价值（报价币）"
                        f"{_price(value.get('equity_value_per_share_quote'), bundle.target.company.price_currency)}；"
                        f"基期数据来源 {_appendix_text(value.get('input_sources'))}。"
                    )
                    lines.extend("  - " + note for note in value.get("warnings", []))
                else:
                    lines.append(f"- 折现率 {_rate(rate)}：不可用，{value.get('reason', '数据不足')}。")
        tax = workspace.get("investor_tax") or {}
        historical_tax = tax.get("historical") or {}
        if tax.get("available") or historical_tax.get("available"):
            lines.extend(["", "### 港股通投资者股息税情景", "",
                "国内扣税结果不是最终到账；预测派息是假设，不是公司派息承诺，公司税前估值不变。"])
            if historical_tax.get("available"):
                policy = historical_tax.get("policy") or {}
                lines.append(f"- FY{historical_tax['year']} 历史财报每股股息代理 {_appendix_number(historical_tax['gross_dividend'])} "
                             f"{bundle.target.company.financial_currency}；按选定日期政策扣国内税后 {_appendix_number(historical_tax['after_domestic_withholding'])}。"
                             f"来源：{historical_tax['source']}；政策：{_appendix_text(policy.get('source'))}；不等于实际到账凭证。")
                lines.extend("  - " + note for note in historical_tax.get("notes", []))
            for scenario, result in tax.get("scenarios", {}).items():
                if not result.get("available"):
                    continue
                policy = result.get("policy") or {}
                lines.append(f"- {scenario}：{policy.get('document')}；政策来源 {policy.get('source')}；"
                             f"核验至 {policy.get('verified_as_of')}。")
                lines.append(f"  国内扣税后报价币价值：{_appendix_text(result.get('after_domestic_prices_quote'))}；"
                             f"隐含收益率：{_pct(result.get('after_domestic_irr'))}。")
                lines.extend("  - " + note for note in result.get("notes", []))
                lines.append("  其他预提税及退税未指定，最终到账金额不可用。")
        for scenario, result in workspace["traces"].items():
            lines.extend([f"### {scenario} 逐年推导（财报币）", "", result["equation"], "",
                md_table(["预计收款期末", "收入", "利润", "股本", "每股现金"], [
                    [str(row.get("period_end") or row["year"]),
                     _appendix_amount(row["revenue"]), _appendix_amount(row["net_income"]),
                     _appendix_amount(row["shares"]),
                     _price(row.get("cash_per_share"), bundle.target.company.financial_currency)]
                    for row in result["years"]]), "",
                f"期后价值现值：{_appendix_terminal(result['terminal_pv'], bundle.target.company.financial_currency)}；"
                f"净现金调整/股：{_price(result.get('net_cash_per_share'), bundle.target.company.financial_currency)}",
                ""])
    else:
        lines.append("模型公式见当前计算口径；不使用统一的通用公式替代行业模型。")
    lines.append("")
    lines.append("---")
    lines.append(
        f"*生成时间：{bundle.generated_at.isoformat()}；数据窗口 {_window(bundle.target)}；"
        f"目标公司 {company.name}（{company.key}）。*"
    )
    return "\n".join(lines) + "\n"
