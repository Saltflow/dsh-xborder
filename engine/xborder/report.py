"""Markdown report renderer."""

from __future__ import annotations

from .history import (
    capital_allocation,
    central_price_series,
    growth_summary,
    indexed_trajectory,
    peer_metrics,
    tsr_components,
    yearly_table,
)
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


def _relative_to_buy(current: float, buy: float) -> str:
    if not current or not buy:
        return "—"
    if current > buy:
        return f"需下跌 {(1.0 - buy / current) * 100:.1f}%"
    return f"低于买入价 {(1.0 - current / buy) * 100:.1f}%"


def _current_irr(result: ValuationResult) -> str:
    return _pct(result.current_irr) if result.current_irr is not None else "—"


# Same-chain growth driver used to invert the price-implied growth rate.  Kept
# in sync with valuation._GROWTH_LIKE_DRIVERS; nuclear has no single driver.
_DRIVER_GROWTH_KEYS = {
    "statement": "revenue_growth",
    "coal": "volume_growth",
    "oil_gas": "volume_growth",
    "bank": "asset_growth",
    "insurance": "premium_growth",
}

_DRIVER_GROWTH_LABELS = {
    "statement": "收入增速",
    "coal": "销量增速",
    "oil_gas": "产量增速",
    "bank": "资产增速",
    "insurance": "保费增速",
}


def _model_text(bundle: ReportBundle) -> list[str]:
    sector = bundle.target.company.sector
    if sector == "energy":
        return [
            "**能源模型**：收入视为“产量/发电量 × 实现价格/电价”的合并结果；"
            "正常化净利率吸收全口径成本；用 (CFO − Capex)/净利润 检验资本开支后的现金转化；"
            "终值用退出 PE。",
            "**不做的部分**：没有把煤炭、电力、铁路、煤化工逐项 SOTP。结构化数据不含分部产量/价格，"
            "强行拆分会产生伪精确；分部信息只在风险与缺失数据中提示。",
        ]
    if sector == "financial":
        return [
            "**金融模型**：以正常化 ROE × BVPS 为核心，留存收益推动 BVPS 增长，"
            "终值用退出 PB；DDM/GGM 只作为交叉验证，不通过调 Ke/g 拟合当前价。",
            "**关键约束**：ROE、派息率、资本充足率和信用成本必须互相一致；"
            "若 ROE 低于资本成本，PB 应低于 1x，而不是用高终值 PB 掩盖。",
        ]
    if sector == "generic":
        return [
            "**通用经营模型**：自动识别行业后，用收入增长 × 正常化净利率估算盈利，"
            "用 (CFO − Capex)/净利润 检验现金转化，终值用退出 PE。",
            "**适用边界**：这不是行业定制模型；若公司是强周期资源、银行或高增长品牌，"
            "应优先使用对应行业模型，自动结果只作为初筛。",
        ]
    return [
        "**消费模型**：收入视为“销量 × 单价 × 产品结构”的合并结果；正常化净利率吸收费用率；"
        "用 (CFO − Capex)/净利润 检验现金转化；终值用退出 PE。",
        "**区分三件事**：行业增长、市场份额提升、短期景气。模型只把前两者写进收入增速，"
        "短期景气通过悲观/乐观情景表达，不把周期高点当成永久增长。",
    ]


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
        ["期末股本（最新年报）", fmt_shares(latest.shares)],
        [
            "当前股本",
            fmt_shares(history.current_shares)
            + (
                f"（较年报 {(history.current_shares / latest.shares - 1) * 100:+.1f}%）"
                if history.current_shares
                and latest.shares
                and abs(history.current_shares / latest.shares - 1) > 0.03
                else ""
            ),
        ],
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
                _money(metrics["market_cap"], history.company.financial_currency),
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
            "市值（本币）",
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
        ["累计 CFO", _money(allocation["total_cfo"], history.company.financial_currency)],
        ["累计 Capex", _money(allocation["total_capex"], history.company.financial_currency)],
        ["累计 FCF", _money(allocation["total_fcf"], history.company.financial_currency)],
        ["累计现金分红", _money(allocation["total_dividends"], history.company.financial_currency)],
        ["累计回购", _money(allocation["total_buybacks"], history.company.financial_currency)],
        ["(分红+回购)/FCF", _pct(allocation["net_payout_ratio"])],
        ["股本变化", _pct(allocation["shares_change"])],
    ]
    return md_table(["项目", "金额 / 比例"], rows)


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
    available = {key: value for key, value in values.items() if value is not None}
    if not available:
        return "数据不足，无法判断主导因素。"
    driver = max(available, key=lambda key: abs(available[key]))
    if driver == "PE 中枢扩张":
        return "过去回报最主要来自**估值中枢扩张**，这部分不可简单外推；未来回报更依赖EPS与股息。"
    if driver == "EPS 增长":
        return "过去回报最主要来自**基本面盈利增长**，估值扩张不是主因；可持续性取决于增长能否延续。"
    return "过去回报主要由**股息**贡献，属于现金回报型；需关注派息可持续性。"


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
    rows = [
        [
            "7年首尾收入CAGR",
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
            "7年去极值增长",
            _pct(diagnostics.get("trimmed_growth")),
            "6个年度增速去掉2高2低后的均值；仅作参考",
        ],
        [
            "基准收入增长",
            _pct(diagnostics.get("base_growth")),
            "本次预测实际采用值",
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
    diagnostics = bundle.diagnostics or {}
    if diagnostics.get("status") in ("not_applicable", "missing_revenue", "insufficient_history"):
        return (
            "**增长诊断状态**："
            + str(diagnostics.get("reason") or "数据不足，收入增长诊断不适用")
            + "。报告不会把缺失值填成 0 或伪造增长。"
        )
    if diagnostics.get("trend_break"):
        reasons = "；".join(diagnostics.get("trend_break_reasons") or [])
        return (
            "**增长质量警告**："
            f"{reasons}。因此基准收入增长取 **{_pct(diagnostics.get('base_growth'))}**，"
            "而不是把历史 7 年 CAGR 直接外推；乐观情景也只给明确催化，不默认均值回归。"
        )
    return (
        "**增长质量判断**：未触发趋势断裂；基准增长是近期趋势与长期去极值的混合，"
        f"并限制在近期增速附近（基准 {_pct(diagnostics.get('base_growth'))}）。"
    )


def _assumption_label(key: str) -> str:
    return {
        "revenue_growth": "收入增速",
        "net_margin": "净利率",
        "fcf_conversion": "FCF转化率",
        "payout": "派息率",
        "terminal_pe": "终值PE",
        "roe": "正常化ROE",
        "terminal_pb": "终值PB",
        "buyback": "年回购率",
    }.get(key, key)


def _assumption_value(key: str, value: float) -> str:
    if key in ("terminal_pe", "terminal_pb"):
        return _x(value)
    return _pct(value)


def _assumption_table(bundle: ReportBundle) -> str:
    assumptions = bundle.assumptions
    rows = []
    for key in assumptions.base:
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
            "由7年股本变化中位数反推；按当前股价扣除回购支出，不提供无成本增厚",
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
    for year in projection.years:
        if company.sector == "financial":
            rows.append(
                [
                    f"FY{year.year}E",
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
                    f"FY{year.year}E",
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
            ["财年", "净利润", "EPS", "DPS", "BVPS", "归母权益", "股本"],
            rows,
        )
    return md_table(
        ["财年", "收入", "净利润", "EPS", "DPS", "FCF", "BVPS"],
        rows,
    )


def _hurdle_table(bundle: ReportBundle) -> str:
    company = bundle.target.company
    current = bundle.target.current_price
    rows = []
    for scenario in ("low", "base", "high"):
        result = bundle.valuations[scenario]
        prices = result.hurdle_prices_quote
        rows.append(
            [
                result.label,
                _price(prices.get(0.05), company.price_currency),
                _price(prices.get(0.07), company.price_currency),
                _price(prices.get(0.09), company.price_currency),
                _current_irr(result),
                _relative_to_buy(current, prices.get(0.07)),
            ]
        )
    return md_table(
        ["情景", "5% hurdle", "7% hurdle", "9% hurdle", "当前价IRR", "当前价 vs 7%买入价"],
        rows,
    )


def _terminal_cross_check(bundle: ReportBundle) -> tuple[str, str]:
    assumptions = bundle.assumptions
    base = bundle.valuations["base"]
    model = bundle.driver_model or {}
    driver_active = model.get("status") == "ok"
    profile = str(model.get("profile") or "") if driver_active else ""
    nuclear_terminal = driver_active and profile in ("nuclear", "nuclear_platform")
    chain_terminal = base.projection.terminal_multiple
    implied_display = (
        "不反解（核电终值PE按情景固定）"
        if nuclear_terminal
        else "未生成（同链不可解）"
        if driver_active and base.implied_exit_multiple is None
        else "超出区间"
        if base.implied_exit_multiple is None
        else ""
    )
    if assumptions.sector == "financial":
        roe = assumptions.base["roe"]
        growth = assumptions.fixed.get("normalized_book_growth", 0.045)
        justified = (roe - growth) / (0.07 - growth)
        historical = median_or_none(
            [
                point.pb
                for point in bundle.target.market.values()
                if point.pb is not None and point.pb > 0
            ]
        )
        current_implied = base.implied_exit_multiple
        table = md_table(
            ["方法", "终值PB", "含义"],
            [
                ["7年历史中位数", _x(historical), "市场过去愿意支付的中枢"],
                [
                    "7% Gordon 交叉验证",
                    _x(justified),
                    f"ROE {roe * 100:.1f}%、长期增长 {growth * 100:.1f}%、要求回报7%的理论PB",
                ],
                [
                    "当前价隐含",
                    _x(current_implied) if current_implied is not None else implied_display,
                    "当前价格倒推的退出PB",
                ],
                [
                    "基准采用",
                    _x(chain_terminal),
                    f"主估值链终值口径：{base.projection.terminal_basis}",
                ],
            ],
        )
        justified_text = f"{justified:.2f}x" if justified is not None else "—"
        historical_text = f"{historical:.2f}x" if historical is not None else "—"
        text = (
            f"若接受7%的要求回报率、{growth * 100:.1f}%的长期BVPS增速和"
            f"{roe * 100:.1f}%的正常化ROE，Gordon隐含PB约{justified_text}，远高于历史中位数"
            f"{historical_text}。两者的差距是市场对资产质量、资本管制和ROE持续性的风险折价。"
            "基准采用历史中位数，属于保守选择；乐观情景的PB仍低于Gordon值，"
            "因此没有用理论高值强行证明当前价便宜。"
        )
        return table, text

    growth = assumptions.base["revenue_growth"]
    payout = assumptions.base["payout"]
    justified = payout * (1.0 + growth) / (0.07 - growth) if growth < 0.07 else None
    historical = median_or_none(
        [
            point.pe
            for point in bundle.target.market.values()
            if point.pe is not None and point.pe > 0
        ]
    )
    current_implied = base.implied_exit_multiple
    table = md_table(
        ["方法", "终值PE", "含义"],
        [
            ["7年历史中位数", _x(historical), "市场过去愿意支付的中枢"],
            ["7% Gordon 交叉验证", _x(justified), "派息率、增长与7%要求回报一致的理论PE"],
            [
                "当前价隐含",
                _x(current_implied) if current_implied is not None else implied_display,
                "当前价格倒推的退出PE"
                if current_implied is not None or not nuclear_terminal
                else "核电终值PE按情景固定，无法反解",
            ],
            [
                "基准采用",
                _x(chain_terminal),
                f"主估值链终值口径：{base.projection.terminal_basis}",
            ],
        ],
    )
    justified_text = f"{justified:.1f}x" if justified is not None else "—"
    historical_text = f"{historical:.1f}x" if historical is not None else "—"
    if justified is None:
        text = (
            f"长期增长 {growth * 100:.1f}% 已接近或高于7%的要求回报率，Gordon永续增长公式失效，"
            "不能用一个不成立的公式证明估值。基准采用历史中位数"
            f"{historical_text}并做行业区间截断，取 {assumptions.base['terminal_pe']:.1f}x，"
            "属于保守选择；7%门槛下的价值高度依赖增长能否持续。"
        )
    else:
        text = (
            f"若接受7%的要求回报率、{growth * 100:.1f}%的长期增长和"
            f"{payout * 100:.0f}%的派息率，Gordon隐含PE约"
            f"{justified_text}；历史中位数只有{historical_text}。"
            "历史倍数隐含了更高的风险溢价（周期、政策、资源接续）。基准采用历史中位数，"
            "因此7%买入价偏保守；乐观情景仍低于Gordon值，说明报告没有用理论高值掩盖风险。"
        )
    if nuclear_terminal:
        text += (
            f" 核电业务驱动链的终值PE按情景固定（基准 {chain_terminal:.1f}x），"
            "因此不反解当前价隐含终值PE，该行显式留空，未借用通用模型。"
        )
    return table, text


def _sensitivity_table(bundle: ReportBundle) -> str:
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
    return md_table(["变量", "变动", "7% hurdle价格", "相对基准"], rows)


def _implied_table(bundle: ReportBundle) -> str:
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
    if bundle.target.company.sector == "financial":
        rows.append(
            [
                "终值 PB",
                _x(result.implied_exit_multiple)
                if result.implied_exit_multiple is not None
                else missing_text,
                _x(result.projection.terminal_multiple),
                _x(
                    median_or_none(
                        [
                            point.pb
                            for point in bundle.target.market.values()
                            if point.pb is not None and point.pb > 0
                        ]
                    )
                ),
            ]
        )
        rows.append(
            [
                "基准情景当前IRR",
                _current_irr(result),
                _pct(0.07),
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
            growth_label = "7年收入年化增速"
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
                "终值 PE",
                _x(result.implied_exit_multiple)
                if result.implied_exit_multiple is not None
                else missing_text,
                _x(result.projection.terminal_multiple),
                _x(
                    median_or_none(
                        [
                            point.pe
                            for point in bundle.target.market.values()
                            if point.pe is not None and point.pe > 0
                        ]
                    )
                ),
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
        "**数据新鲜度警告**：以下缓存已过期"
        + ("，且网络刷新失败" if refresh_failed else "")
        + "。不要据此直接下单。"
    ]
    rows = []
    for entry in stale[:12]:
        rows.append(
            [
                str(entry.get("url") or "—"),
                str(entry.get("retrieved_at") or "—"),
                f"{float(entry.get('age_seconds') or 0) / 3600:.1f}h",
                f"{float(entry.get('ttl_seconds') or 0) / 60:.0f}m",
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
    elif provider == "stockanalysis":
        rows.append(
            [
                "新加坡/日本 基本面",
                "StockAnalysis.com（聚合器）+ 公司年报补充",
                _window(target),
                "5年结构化数据；2019–2020 由年报五年摘要补充",
            ]
        )
    if any(peer.company.market in ("HK", "A") for peer in bundle.peers):
        rows.append(
            [
                "A/H 同行",
                "Eastmoney F10",
                "各公司最近7个财年",
                "同一口径的年度损益、资产负债与现金流",
            ]
        )
    if any(peer.company.market == "US" for peer in bundle.peers):
        rows.append(
            [
                "美国同行",
                "SEC EDGAR companyfacts",
                "最近7个10-K年度",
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
    rows.append(
        [
            "价格、股息、汇率",
            "Yahoo Finance chart API（月度 close/adj close、分红事件、USD 交叉汇率）",
            "最近10年，按财年末取点",
            "年末价、当前价、含股息总回报、币种折算",
        ]
    )
    return md_table(["数据类别", "来源", "覆盖", "用途"], rows)


def _estimated_items(bundle: ReportBundle) -> list[str]:
    items = [
        "正常化净利率/FCF转化率取最近7个财年去极值均值（7年以上去2高2低，5–6年去1高1低）；"
        "银行ROE取最近3年均值；派息率取最近3年中位数。"
        "终值 PE/PB 取历史中位数并做行业区间截断，趋势断裂时下调。这是**假设**，不是公司指引。",
        "收入增长不使用单一7年CAGR：先看最近2年与最新报告期同比，"
        "若历史CAGR为正但近期为负，基准增长降为0%，不自动假设均值回归；"
        "并购只计入已公告且可量化的部分。",
        "A股历史PE用“年末价 / 当年EPS”；当前PE优先用“当前价 / TTM EPS”"
        "（TTM归母净利 / 当前股本），无TTM时退回最新年报EPS。"
        "若当前股本与年报期末股本差异>3%，报告会单独标注。",
        "港股股本源自“归母净利 / EPS”；DPS 源自“已付股息 / 股本”，可能包含上一年度末期股息，"
        "存在现金流时间错位。",
        "回购不再是免费增厚：按当前股价作为回购价，回购支出从权益/现金扣除；"
        "金融股年度回购受5%权益上限约束，非金融股受可用现金约束，资金不足时会自动缩减。",
        "所有 hurdle 价格在 Python 内同时输出财报币种和报价币种；"
        "Host/报告的状态与距离使用同一币种判断，跨币种不再直接比较原始数字。",
        "行情缓存 TTL 15 分钟、财报 1 天；过期会重新抓取，网络失败回退旧缓存时"
        "会标记 stale，报告和界面都会提示，不把旧数据伪装成当日数据。",
    ]
    if bundle.target.company.is_financial or any(
        peer.company.is_financial for peer in bundle.peers
    ):
        items.append("银行/金融不适用 FCF；估值用 ROE/BVPS，FCF 列显示为 N/M。")
    keys = {bundle.target.company.key, *(peer.company.key for peer in bundle.peers)}
    if "601088.SS" in keys:
        items.append(
            "中国神华 2025–2026 年推进控股股东煤炭资产注入，当前股本约216.9亿股，"
            "高于 FY2025 年报期末约198.7亿股；本报告用当前股本计算前瞻 EPS，"
            "但未做完整 pro forma 重述。"
        )
    if "8306.T" in keys:
        items.append(
            "MUFG 的 2024–2026 财年收入受会计/合并范围变化影响，收入增速不可直接与2019–2023比较；"
            "估值以净利、ROE、BVPS 为主。"
        )
    return items


def _missing_items(bundle: ReportBundle) -> list[str]:
    sector = bundle.target.company.sector
    items: list[str] = []
    if sector == "energy":
        items.append(
            "结构化数据不含煤炭/油气的产量、实现价格、单位成本、储量与资源接续；"
            "能源模型用收入与净利率作为合并代理，没有逐矿/逐项目建模。"
        )
    if sector == "financial":
        items.append(
            "银行的分部不良率、房地产敞口、资本充足率明细未进入模型；"
            "这些是 ROE 假设的重要背景，但不做机械量化。"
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
    if bundle.target.company.market == "HK":
        items.append("港股价格为 HKD，财报为 CNY；本币回报与汇率变动混合，报告已按期末/当前汇率折算。")
    items.append("本报告不使用卖方一致预期、不预测短期商品价格、不做技术分析或实时监控。")
    return items


def _comparability_notes(bundle: ReportBundle) -> list[str]:
    notes = [
        "同行价格只用于比较市场隐含预期，**不作为目标公司合理估值的直接依据**；"
        "合理估值来自目标公司自身的现金流、ROE 与终值假设。",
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
    central_series = central_price_series(history)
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
        latest = history.latest
        latest_rolling = central_series[-1]["rolling_multiple"]
        per_share = latest.bvps if company.is_financial else latest.eps
        current_multiple = (
            history.current_price_fin / per_share if per_share else None
        )
        central_rows.append(
            [
                f"当前（{history.current_price_date.isoformat()}）",
                _price(history.current_price, company.price_currency),
                _x(current_multiple),
                _x(latest_rolling),
                _price(
                    (latest_rolling * per_share / history.fx_current)
                    if latest_rolling and per_share and history.fx_current
                    else None,
                    company.price_currency,
                ),
            ]
        )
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
    if bundle.valuation_basis != "pre_listing_appraisal" and bundle.heatmap:
        heat = bundle.heatmap
        x_values = [float(value) for value in heat.get("x_values", [])]
        y_values = [float(value) for value in heat.get("y_values", [])]
        values = heat.get("values", [])
        x_label = str(heat.get("x_label", "X"))
        y_label = str(heat.get("y_label", "Y"))
        x_kind = str(heat.get("x_kind") or "multiple")
        y_kind = str(heat.get("y_kind") or "pct")
        headers = [f"{y_label} \\ {x_label}"] + [
            _axis_text(value, x_kind) for value in x_values
        ]
        heat_rows = []
        for index in range(len(y_values) - 1, -1, -1):
            row_values = values[index] if index < len(values) else []
            heat_rows.append(
                [_axis_text(y_values[index], y_kind)]
                + [_price(float(value), company.financial_currency) for value in row_values]
            )
        lines.append("### 9.3 7% hurdle 敏感性矩阵")
        lines.append("")
        lines.append(md_table(headers, heat_rows))
        lines.append("")
        chain_label = (
            "业务驱动模型（与主估值同一链）"
            if heat.get("chain") == "driver"
            else "通用模型（与主估值同一链）"
        )
        lines.append(
            f"矩阵使用{chain_label}，单元格为 7% hurdle 买入价"
            f"（{company.financial_currency}）；中心格严格等于主估值 7% 买入价。"
            f"基准假设为 {x_label}={_axis_text(float(heat.get('base_x', 0)), x_kind)}、"
            f"{y_label}={_axis_text(float(heat.get('base_y', 0)), y_kind)}。"
        )
        lines.append("")
    diagnostics = bundle.diagnostics or {}
    if diagnostics:
        lines.append("### 9.4 增长质量桥数据")
        lines.append("")
        rows = [
            ["7年首尾收入CAGR", _pct(diagnostics.get("reported_cagr"))],
            ["最近2年收入CAGR", _pct(diagnostics.get("recent_2y_cagr"))],
            [str(diagnostics.get("latest_yoy_label") or "最新报告期同比"), _pct(diagnostics.get("latest_yoy"))],
            ["7年去极值增长", _pct(diagnostics.get("trimmed_growth"))],
            ["基准收入增长", _pct(diagnostics.get("base_growth"))],
            ["悲观收入增长", _pct(diagnostics.get("low_growth"))],
            ["乐观收入增长", _pct(diagnostics.get("high_growth"))],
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
    if unit in ("x", "x PE", "x PB"):
        return _x(value)
    return f"{value:,.2f} {unit}".strip()


def _driver_section(bundle: ReportBundle) -> str:
    model = bundle.driver_model or {}
    if not model:
        return ""
    lines = ["### 2.6 业务驱动模型（主模型）", ""]
    lines.append(
        f"**Profile**：{model.get('profile_label') or model.get('profile')}；"
        f"**状态**：{model.get('status')}；"
        f"**回看**：{model.get('lookback_years') or '—'} 年。"
    )
    if model.get("overrides"):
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
    lines.append(
        "驱动层用 7/10 年历史分布生成悲观/基准/乐观情景；generic PE/PB 只做终值，"
        "不再用净利率 ±1pp 冒充业务情景。"
    )
    lines.append("")
    cross = bundle.cross_check or {}
    if cross:
        lines.append(
            f"- 交叉验证：驱动模型 7% 买入价 {_price(cross.get('driver_buy_quote'), bundle.target.company.price_currency)}，"
            f"generic 7% 买入价 {_price(cross.get('generic_buy_quote'), bundle.target.company.price_currency)}。"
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
            "provision_ratio": "拨贷比",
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
    for key in ("low", "base", "high"):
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
                            f"{name}={value:.4g}" for name, value in drivers.items()
                        ),
                        "；".join(
                            f"{name}:{value}" for name, value in calibration.items()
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
        labels = {
            "price_usd_bbl": "实现油价 USD/bbl",
            "lifting_cost_usd_boe": "桶油成本 USD/boe",
            "production_mmboe": "产量 mmboe",
            "special_levy_per_bbl": "特别收益金 USD/bbl",
            "gross_profit_usd_mm": "毛利 USD mm",
            "gross_profit_cny_mm": "毛利 CNY mm",
            "usd_cny": "USD/CNY",
            "net_income_cny_mm": "净利润 CNY mm",
            "payout": "派息率",
            "dividend_cny_mm": "潜在分红 CNY mm",
            "terminal_pe": "终值 PE",
            "terminal_multiple": "终值倍数",
            "terminal_eps": "终值 EPS（财报币种）",
            "terminal_value_fin": "终值/股（财报币种）",
            "price_cny_t": "综合售价 CNY/t",
            "unit_cost_cny_t": "单位成本 CNY/t",
            "revenue_cny_mm": "收入 CNY mm",
            "revenue_growth": "收入增速",
            "net_margin": "净利率",
            "premium_cny_mm": "保费 CNY mm",
            "combined_ratio": "COR",
            "underwriting_profit_cny_mm": "承保利润 CNY mm",
            "investment_income_cny_mm": "投资收益 CNY mm",
            "nim": "NIM",
            "provision_ratio": "拨贷比",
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
            "terminal_pb": "终值 PB",
        }
        keys = []
        for bridge in bridges.values():
            for key in bridge:
                if key not in keys and key != "year":
                    keys.append(key)
        lines.append("**三情景盈利链**")
        lines.append("")
        rows = []
        for key in keys:
            row = [labels.get(key, key)]
            for scenario in ("low", "base", "high"):
                value = (bridges.get(scenario) or {}).get(key)
                row.append(f"{value:,.4f}" if isinstance(value, (int, float)) else "—")
            rows.append(row)
        lines.append(md_table(["环节", "悲观", "基准", "乐观"], rows))
        lines.append("")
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
    lines = ["### 2.5 行业经营指标（Tier1 / Tier2）", ""]
    lines.append(
        f"**行业画像**：{panel.get('profile_label') or panel.get('profile') or '—'}。"
        "本节目的是给估值提供经营证据，不把这些指标自动塞进 hurdle 价格。"
    )
    lines.append("")

    tier1 = panel.get("tier1") or {}
    if tier1:
        lines.append("#### Tier1：7 年毛利率代理")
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
                f"7年中位数：{_pct(tier1.get('median'))}；"
                f"去极值均值：{_pct(tier1.get('trimmed_mean'))}；"
                f"覆盖：{tier1.get('coverage') or '—'}。"
            )
            lines.append(
                "- 毛利率是 Tier1 代理变量；它不能替代桶油成本、吨煤成本、"
                "COR 或银行净息差。"
            )
        else:
            lines.append("- 没有可用的 7 年毛利率序列。")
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
                    "公告/评估报告" if item.get("source") else "—",
                ]
                for item in tier2["anchors"]
            ]
            lines.append(md_table(["指标", "数值", "来源"], rows))
            lines.append("")
            lines.append(
                "- 这是**上市前/交易口径**，不是普通 7 年上市公司历史；"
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
    reason = str(model.get("reason") or "").strip()
    if reason:
        return reason
    for item in [*bundle.model_failure, *bundle.data_notes]:
        text = str(item)
        if text.startswith("行业模型不可用："):
            body = text.split("：", 1)[1]
            return body.split("；", 1)[0]
    return "关键行业经营数据不足"


def _render_etf_report(bundle: ReportBundle) -> str:
    company = bundle.target.company
    metrics = bundle.etf_metrics or {}
    valuations = bundle.valuations or {}
    base = valuations.get("base")
    lines = [
        f"# {company.name}（{company.key}）｜ETF 指数估值",
        "",
        "> 估值口径：跟踪指数 7 个完整年度的 PE/PB/ROE 与 EPS 历史。三情景按"
        "历史最低 2 年、中间 3 年、最高 2 年构建；同时拆分估值扩张（PE 变化）"
        "与利润改善（EPS 变化）。ETF 不是企业 DCF，也不是基金净值。",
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
        "buy": "基准情景满足 7% hurdle（可买区）",
        "hold": "基准情景仅满足 5% hurdle（持有/等待区）",
        "sell": "基准情景不满足 5% hurdle（高估/卖出区）",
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
                    ["基准 7% 买入价", _price(base.buy_price_quote, company.price_currency)],
                    ["基准 5% 卖出价", _price(base.sell_price_quote, company.price_currency)],
                    [
                        "9% 敏感性价",
                        _price(base.sensitivity_price_quote, company.price_currency),
                    ],
                    ["判断", zone_text],
                ],
            ),
            "",
            "> 7%/5%/9% 买入价 = 7 年情景目标价 ÷ (1+hurdle)^7，未计期间分红；"
            "不是单点 PE 的盈利收益率门槛。",
            "",
            "## 1. 指数当前估值",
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
                        "当前 EPS（指数点位/PE）",
                        f"{float(metrics.get('eps_index')):.2f}"
                        if metrics.get("eps_index") is not None
                        else "—",
                    ],
                ],
            ),
            "",
            "## 2. 三情景（历史最低 2 年 / 中间 3 年 / 最高 2 年）",
            "",
        ]
    )
    scenario_label = {
        "low": "悲观（低 PE 2 年）",
        "base": "基准（中位 PE 3 年）",
        "high": "乐观（高 PE 2 年）",
    }
    scenario_rows: list[list[str]] = []
    for key in ("low", "base", "high"):
        result = valuations.get(key)
        if result is None:
            continue
        assumptions = result.projection.assumptions
        scenario_pb = (metrics.get("scenarios") or {}).get(key, {}).get("pb")
        scenario_pe = assumptions.get("scenario_pe")
        implied_roe = (
            f"{float(scenario_pb) / float(scenario_pe) * 100:.1f}%"
            if scenario_pb and scenario_pe
            else "—"
        )
        scenario_rows.append(
            [
                scenario_label[key],
                _x(scenario_pe, 2),
                _x(scenario_pb, 2),
                implied_roe,
                _pct(assumptions.get("eps_growth")),
                _pct(assumptions.get("multiple_change")),
                _pct(assumptions.get("earnings_change")),
                _price(result.projection.terminal_value, company.price_currency),
                _price(result.buy_price_quote, company.price_currency),
                _price(result.sell_price_quote, company.price_currency),
            ]
        )
    lines.append(
        md_table(
            [
                "情景",
                "PE",
                "PB",
                "情景 ROE (PB/PE)",
                "EPS 年增长",
                "估值倍数效应",
                "盈利累计效应",
                "7 年目标价",
                "7% 买入价",
                "5% 卖出价",
            ],
            scenario_rows,
        )
    )
    lines.extend(
        [
            "",
            "> 目标价 = 当前价 × (1+EPS 年增长)^7 × (情景 PE / 当前 PE)。"
            "“估值倍数效应”只来自 PE 变化，“盈利累计效应”只来自 EPS 增长；两者相乘才是目标价变化，"
            "不能把 PE 扩张当成利润改善。",
            "",
            "## 3. 7 年年度历史与估值/盈利拆分",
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
                _pct(item.get("pe_change")),
                _pct(item.get("eps_change")),
            ]
        )
    lines.append(
        md_table(
            ["年度", "指数收盘", "PE", "PB", "ROE", "EPS", "价格涨跌", "PE 贡献", "EPS 贡献"],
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
                    ["7 年价格 CAGR", _pct(decomposition.get("price_cagr"))],
                    ["其中：PE CAGR（估值扩张/收缩）", _pct(decomposition.get("pe_cagr"))],
                    ["其中：EPS CAGR（利润改善/恶化）", _pct(decomposition.get("eps_cagr"))],
                    [
                        "7 年累计估值效应（PE）",
                        _pct(decomposition.get("valuation_effect")),
                    ],
                    [
                        "7 年累计盈利效应（EPS）",
                        _pct(decomposition.get("earnings_effect")),
                    ],
                ],
            ),
            "",
            "> 恒等式：价格变化 ≈ (1+PE 变化) × (1+EPS 变化)。"
            "若历史上涨主要来自 PE 扩张，情景中不能把它外推成利润增长；"
            "本报告把两者分开计算后再合成目标价。",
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
    lines.append(
        "ETF 不使用企业行业驱动/generic 企业模型；输出 7 年指数历史与三情景，"
        "但不输出企业七年盈利预测或终值倍数。"
    )
    lines.append("")
    return lines


def render_report(bundle: ReportBundle) -> str:
    if bundle.target.company.is_etf:
        return _render_etf_report(bundle)
    company = bundle.target.company
    latest = bundle.target.latest
    unavailable = bundle.valuation_basis == "unavailable" or not bundle.valuations
    base = bundle.valuations.get("base") if bundle.valuations else None
    current = bundle.target.current_price
    buy_price = base.buy_price_quote if base else None
    sell_price = base.sell_price_quote if base else None
    status = (
        {
            "buy": "满足7% hurdle（可买区）",
            "hold": "仅满足5% hurdle，不满足7%（持有/等待区）",
            "sell": "不满足5% hurdle（高估/卖出区）",
            "unknown": "—",
        }.get(base.zone, "—")
        if base is not None
        else "未估值"
    )
    gap = base.distance if base is not None else None
    gap_text = (
        "—"
        if unavailable
        else f"需下跌 {gap * 100:.1f}% 才到7%买入价"
        if gap is not None and base is not None and base.distance_kind == "drop"
        else f"低于7%买入价 {gap * 100:.1f}%（安全边际）"
        if gap is not None and base is not None and base.distance_kind == "margin"
        else "—"
    )
    failure_reason = _failure_reason(bundle) if unavailable else ""
    if unavailable:
        valuation_state = "未估值（行业模型不可用）"
    elif (bundle.driver_model or {}).get("status") == "ok":
        valuation_state = "业务驱动模型"
    else:
        valuation_state = "通用模型"

    lines: list[str] = []
    lines.append(f"# 跨市场投研报告｜{company.name}（{company.key}）")
    lines.append("")
    lines.append(
        f"**研究日期**：{bundle.generated_at.isoformat()} ｜ "
        f"**历史窗口**：{_window(bundle.target)} ｜ "
        f"**预测期**：{len(base.projection.years) if base is not None else '—'} 年 ｜ "
        f"**估值状态**：{valuation_state} ｜ "
        f"**财报币种**：{company.financial_currency} ｜ "
        f"**价格币种**：{company.price_currency}"
    )
    lines.append("")
    if unavailable:
        lines.append(
            f"> **结论先行**：当前价 {_price(current, company.price_currency)}；"
            "**未估值**。"
            f"行业模型不可用：{failure_reason}；已停止估值，未用通用模型替代，"
            "因此本报告不输出买入价、卖出价与 IRR。"
        )
    elif bundle.valuation_basis == "pre_listing_appraisal":
        lines.append(
            f"> **结论先行**：当前价 {_price(current, company.price_currency)}；"
            f"上市前目标资产每股评估值约 {_price(buy_price, company.price_currency)}，"
            f"发行价约 {_price(sell_price, company.price_currency)}。"
            "本报告**不把通用 7% hurdle 套在核电交易/评估口径上**；"
            "核电资产级 DCF 与交易桥接完成前，IRR/买入区暂不生成。"
        )
    else:
        lines.append(
            f"> **结论先行**：当前价 {_price(current, company.price_currency)}，"
            f"基准情景 7% hurdle 买入价约 {_price(buy_price, company.price_currency)}，"
            f"5% hurdle 卖出价约 {_price(sell_price, company.price_currency)}。"
            f"当前价对应基准 IRR **{_current_irr(base)}**；{status}，{gap_text}。"
        )
    if bundle.valuation_basis == "pro_forma_nuclear":
        anchors = {
            item.get("key"): item.get("value")
            for item in ((bundle.industry or {}).get("tier2") or {}).get("anchors", [])
        }
        lines.append(
            f"> 交易锚：目标资产每股评估值约 "
            f"{_price(anchors.get('per_share_appraisal_cny'), company.price_currency)}，"
            f"发行价约 {_price(anchors.get('issue_price_cny'), company.price_currency)}；"
            "上方 7% 买入价为机组投产 + 交易后股本的 Pro forma DCF。"
        )
    lines.append("")
    if (bundle.diagnostics or {}).get("trend_break"):
        lines.append(
            "> **增长质量警告**："
            + "；".join((bundle.diagnostics or {}).get("trend_break_reasons") or [])
            + f"。基准收入增长已降为 **{_pct((bundle.diagnostics or {}).get('base_growth'))}**，"
            "没有把历史 7 年 CAGR 直接外推。"
        )
        lines.append("")
    lines.append("## 0. 价格纪律")
    lines.append("")
    if unavailable:
        rows = [
            ["当前价", f"{_price(current, company.price_currency)}（{bundle.target.current_price_date.isoformat()}）"],
            ["基准 7% 买入价", "—（未估值）"],
            ["基准 5% 卖出价", "—（未估值）"],
            ["当前价对应基准 IRR", "—"],
            ["判断", "未估值（行业模型不可用）"],
            ["原因", failure_reason],
            ["说明", "已停止估值，未用通用模型替代；不输出买入价、目标价或 IRR"],
        ]
    elif bundle.valuation_basis == "pre_listing_appraisal":
        rows = [
            ["当前价", f"{_price(current, company.price_currency)}（{bundle.target.current_price_date.isoformat()}）"],
            ["目标资产每股评估值（未桥接）", _price(buy_price, company.price_currency)],
            ["发行价", _price(sell_price, company.price_currency)],
            ["判断", "待核电资产级 DCF / 交易桥接"],
            ["误差边界", "交易口径不是公允价值；需加回剩余资产、配套融资与净债务"],
        ]
    else:
        rows = [
            ["当前价", f"{_price(current, company.price_currency)}（{bundle.target.current_price_date.isoformat()}）"],
            ["基准 7% 买入价", _price(buy_price, company.price_currency)],
            ["基准 5% 卖出价", _price(sell_price, company.price_currency)],
            ["当前价对应基准 IRR", _current_irr(base)],
            ["判断", status],
            ["距 7% 买入价", gap_text],
            ["误差边界", "±15%–20%（终值倍数与正常化利润率是主要误差源）"],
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
    lines.append("")
    if unavailable:
        lines.append(
            "**价格纪律的解释**：行业模型不可用时本报告停止估值："
            "不给出买入价/卖出价/目标价，也不切换到通用模型重算——"
            "换一条计算链会得到与主结论无关的价格。修复关键经营数据后重新生成报告。"
        )
    elif bundle.valuation_basis == "pre_listing_appraisal":
        lines.append(
            "**价格纪律的解释**：这是重大资产置换/借壳交易的上市前评估口径，"
            "不是普通上市公司的 7% hurdle。目标资产每股评估值尚未加回剩余资产、"
            "配套融资、过渡期损益和净债务，不能直接当作买入价。"
        )
    else:
        lines.append(
            "**价格纪律的解释**：7% 是买入所需的最低预期年化股东总回报；5% 是卖出阈值——"
            "当价格高于 5% hurdle 价格时，前瞻回报已低于 5%，应减仓/卖出。"
            "价格在两者之间时，回报介于 5%–7%，属于持有/等待区。"
            "7% 是**用户设定的门槛**，不是市场共识，也不代表市场要求的风险溢价；"
            "报告只回答“在7%门槛下价格是否合适”，不宣称市场一定错误。"
        )
    lines.append("")

    lines.append("## 1. 公司概况与模型选择")
    lines.append("")
    lines.append(f"**公司**：{company.name}（{company.name_en}）  ")
    lines.append(f"**市场 / 代码**：{company.market} / {company.key}  ")
    lines.append(f"**行业**：{SECTOR_LABELS.get(company.sector, company.sector)} / {company.subsector}  ")
    lines.append(f"**业务**：{company.description}")
    lines.append("")
    lines.extend(_model_text(bundle))
    lines.append("")
    lines.append(md_table(["起点指标", "数值"], _starting_metrics(bundle.target)))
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
                    [f"{company.name} A股", _price(current, company.price_currency)],
                    [
                        f"{dual['name']}",
                        f"{_price(float(dual['price']), str(dual['price_currency']))} "
                        f"（折合 {_price(float(dual['price_fin']), company.financial_currency)}）",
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
    lines.append("### 2.1 七年经营表现")
    lines.append("")
    lines.append(_peer_table(bundle))
    lines.append("")
    lines.append(
        "注：年化按各公司实际财年区间计算（7个财年通常对应6个年度间隔）；"
        "银行 FCF 不适用，以 N/M 表示。"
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
    lines.append("### 2.4 同行七年经营轨迹与相对位置")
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
    lines.append("")
    lines.append("### 3.2 年末估值")
    lines.append("")
    lines.append(_yearly_market_table(bundle.target))
    lines.append("")
    lines.append("### 3.3 七年增长与回报")
    lines.append("")
    lines.append(_growth_table(bundle.target))
    lines.append("")
    lines.append("### 3.4 资本配置")
    lines.append("")
    lines.append(_capital_table(bundle.target))
    lines.append("")
    lines.append(
        "注：累计现金分红优先取现金流量表“分配股利、利润或偿付利息”口径；缺失时用“DPS × 股本”估算。"
        "两种口径都可能包含上一年度末期股息、少数股东分红或利息，与当年归属DPS不完全一致；"
        "估值使用按财年归属的 DPS。"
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
        "同一控制下并购和追溯调整会降低 7 年 CAGR 的可比性。"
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
            "行业模型不可用，本报告已停止估值：未生成三情景假设、七年预测、"
            "hurdle 价格、终值交叉检验、敏感性矩阵与隐含增长。"
            "为避免把另一条计算链的参数当作结论，未使用通用模型替代。"
        )
        lines.append("")
        lines.append("## 5. Hurdle 估值：未生成")
        lines.append("")
        lines.append(
            "未生成 5% / 7% / 9% hurdle 价格、终值倍数交叉检验与关键变量敏感性；"
            "本报告不输出任何买入价、卖出价或 IRR。"
        )
        lines.append("")
        lines.append("## 6. 当前市价隐含的盈利与增长预期：未生成")
        lines.append("")
        lines.append(
            "缺少同一驱动链时，反解当前价隐含的增长/终值倍数没有经济含义，"
            "因此显式留空，也没有改用通用模型反解。"
        )
        lines.append("")
    elif driver_active and not bundle.cross_check:
        lines.append("## 4. 三情景假设：默认不生成 generic 对照")
        lines.append("")
        lines.append(
            "默认报告只使用业务驱动模型（见 2.6）；企业 generic 对照已停用，"
            "不再展示第二套假设、七年预测或 generic 价格。ETF 另行使用指数"
            " PE/PB 聚合口径，不使用企业 generic 模型。"
        )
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
        lines.append(
            f"每个情景只保留 3–5 个关键变量；其余参数固定（回购率、预测期、会计口径）。"
            f"基准起点的最新财年为 FY{latest.year}。"
        )
        lines.append("")
        lines.append(_assumption_table(bundle))
        lines.append("")
        lines.append("### 4.1 基准情景七年预测")
        lines.append("")
        if (
            bundle.target.ttm_revenue
            and latest.revenue
            and company.sector != "financial"
            and abs(bundle.target.ttm_revenue / latest.revenue - 1) > 0.03
        ):
            lines.append(
                f"**起点口径**：基准收入使用 TTM {_money(bundle.target.ttm_revenue, company.financial_currency)}"
                f"（最新季度滚动12个月），而不是 FY{latest.year} 年报收入 "
                f"{_money(latest.revenue, company.financial_currency)}；"
                "这是为了反映资产注入/最新经营规模，历史表仍为年报口径。"
            )
            lines.append("")
        lines.append(_projection_table(bundle))
        lines.append("")
        lines.append(
            f"基准情景终值：**{_price(base.projection.terminal_value, company.financial_currency)}**，"
            f"口径为 {base.projection.terminal_basis}。"
        )
        lines.append("")
        if (
            bundle.target.current_shares
            and latest.shares
            and abs(bundle.target.current_shares / latest.shares - 1) > 0.03
        ):
            lines.append(
                f"**股本口径提示**：前瞻 EPS 使用当前股本 {fmt_shares(bundle.target.current_shares)}，"
                f"而 FY{latest.year} 报告 EPS 使用加权/期末股本 {fmt_shares(latest.shares)}。"
                "若新增股份对应的资产盈利尚未完整体现在最新年报中，FY2026E EPS 会被低估；"
                "本报告未做 pro forma 重述。"
            )
            lines.append("")
        if base.projection.warnings:
            lines.append("**基准情景警告**：")
            for warning in base.projection.warnings:
                lines.append(f"- {warning}")
            lines.append("")

        lines.append("## 5. Hurdle 估值：5% / 7% / 9%")
        lines.append("")
        lines.append(_hurdle_table(bundle))
        lines.append("")
        lines.append(
            "价格为对应 hurdle 下、未来股息与终值现金流贴现值；不是目标价，而是“在这个价格买入，"
            "长期年化回报约等于该 hurdle”的上限。"
        )
        lines.append("")
        terminal_table, terminal_text = _terminal_cross_check(bundle)
        lines.append("### 5.1 终值倍数的经济交叉检验")
        lines.append("")
        lines.append(terminal_table)
        lines.append("")
        lines.append(terminal_text)
        lines.append("")
        lines.append("### 5.2 关键变量敏感性（基准情景，7% hurdle）")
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
        if bundle.target.company.sector == "financial":
            lines.append(
                "银行不报告“隐含ROE”单变量解，因为ROE与终值PB必须同向变动；"
                "固定PB反推ROE会得到误导性的低值。这里改用**当前价隐含终值PB**与"
                "**基准情景当前IRR**来表达市场预期："
            )
            lines.append("")
            lines.append(
                f"- 当前价隐含终值PB约 **{_x(base.implied_exit_multiple)}**，"
                f"基准终值倍数 {_x(base.projection.terminal_multiple)}；"
                "市场在定价资产质量、资本管制与ROE持续性风险。"
            )
            lines.append(
                f"- 若基准假设成立，当前价对应 IRR **{_current_irr(base)}**，"
                "高于7% hurdle；这只说明按7%门槛价格低于买入价，"
                "不等于市场定价错误——市场可能要求更高的股权风险溢价。"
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
                        f"当前价隐含的7年收入年化增速约 **{_pct(base.implied_growth)}**，"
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
            if base.implied_exit_multiple is not None:
                lines.append(
                    f"当前价隐含的终值 PE 约 **{_x(base.implied_exit_multiple)}**，"
                    f"基准终值倍数 {_x(base.projection.terminal_multiple)}。"
                )
            else:
                if driver_active and profile in ("nuclear", "nuclear_platform"):
                    lines.append(
                        "未生成隐含终值PE：核电终值PE按情景固定，无法反解，已置空。"
                    )
                elif driver_active:
                    lines.append(
                        "未生成隐含终值倍数：同链反解无法在合理区间内重建，"
                        "已显式置空（未使用通用模型）。"
                    )
                else:
                    lines.append("当前价隐含的终值倍数超出合理区间，无法用单变量解释。")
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
    lines.append(_data_source_table(bundle))
    lines.append("")
    freshness = _freshness_text(bundle)
    if freshness:
        lines.append(freshness)
        lines.append("")
    lines.append("**关键来源链接**：")
    lines.append("")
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
        "- 价格四舍五入到分/日元整数；合理买入价不应被解读为精确到小数点的目标价。\n"
        "- 本报告不构成投资建议，也不包含自动交易、实时行情监控或复杂预测。"
    )
    lines.append("")
    lines.append(_chart_data_section(bundle))
    lines.append("")
    lines.append("## 10. 最终回答")
    lines.append("")
    if unavailable:
        lines.append(
            f"**未估值。** 当前价 {_price(current, company.price_currency)} 仅作行情参考；"
            f"行业模型不可用：{failure_reason}。"
            "本报告已停止估值，未给出买入价、卖出价或目标价，"
            "也未用通用模型替代。修复关键经营数据后重新生成报告。"
        )
        lines.append("")
    else:
        if base.zone in ("hold", "sell"):
            lines.append(
                f"**当前价格不满足7% hurdle。** 当前价 {_price(current, company.price_currency)} "
                f"高于基准7%买入价 {_price(buy_price, company.price_currency)}；"
                f"按基准情景需下跌 **{(base.distance or 0) * 100:.1f}%** 才进入可买区。"
            )
        else:
            lines.append(
                f"**当前价格满足7% hurdle。** 当前价 {_price(current, company.price_currency)} "
                f"低于基准7%买入价 {_price(buy_price, company.price_currency)}，"
                f"安全边际约 **{(base.distance or 0) * 100:.1f}%**，无需下跌。"
            )
        lines.append("")
        lines.append(
            md_table(
                ["情景", "7%买入价", "相对当前价"],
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
            f"- 5% hurdle 卖出价：{_price(sell_price, company.price_currency)}；"
            f"当前价{'高于' if current > sell_price else '低于'}卖出价，"
            f"对应{'减仓/卖出' if current > sell_price else '持有/可买'}区间。"
        )
        lines.append(
            "- 价格应作为区间与纪律使用，误差边界约 ±15%–20%；终值倍数和正常化利润率是最大误差源。"
        )
        lines.append("")

    lines.append("## 附录：公式与口径")
    lines.append("")
    lines.append("```text")
    lines.append("P_h = Σ_{t=1..7} DPS_t/(1+h)^t + TV_7/(1+h)^7")
    lines.append("TV_7 = EPS_7 × PE_exit           （能源/消费）")
    lines.append("TV_7 = BVPS_7 × PB_exit          （金融）")
    lines.append("EPS_t = Revenue_t × net_margin / shares_t")
    lines.append("shares_t = shares_0 × (1 - buyback)^t")
    lines.append("BVPS_t = (BVPS_0 + Σ EPS_t × (1-payout)) / (1-buyback)^t  （近似）")
    lines.append("当前价 IRR：求解 r，使 P_r = 当前价（二分法）")
    lines.append("```")
    lines.append("")
    lines.append(
        "口径：所有金额为财报币种；价格按期末/当前汇率折算。股息为税前现金股息，"
        "未扣预提税、交易成本和资本利得税。回购通过股本下降进入每股指标，不重复计入现金流。"
    )
    lines.append("")
    lines.append("---")
    lines.append(
        f"*生成时间：{bundle.generated_at.isoformat()}；数据窗口 {_window(bundle.target)}；"
        f"目标公司 {company.name}（{company.key}）。*"
    )
    return "\n".join(lines) + "\n"
