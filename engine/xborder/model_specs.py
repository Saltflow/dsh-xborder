"""Model metadata shared by controls, formula explanations and chart axes.

This is a registry of reviewed Python calculators, not an expression evaluator.
Changing formulas or metadata changes the replay version automatically.
"""
from functools import lru_cache
from .model_versions import fingerprint

SCENARIOS = ("low", "base", "high")
LABELS = {
    "first_remittance": "首年剩余持股净回款", "remittance_growth": "此后年度净回款增速",
    "extra_investment": "预测期额外注资", "opening_cash": "期初净现金（净债务填负）",
    "revenue_growth": "收入增速", "net_margin": "净利率",
    "reinvestment_roe": "再投资ROE", "price_factor": "售价/基期售价",
    "gas_price_factor": "气价/基期气价", "cost_factor": "成本/基期成本",
    "volume_growth": "销量增速（油气为相对基期产量变化）",
    "reserve_replacement": "新增储量 / 当期实际开采量", "finding_cost_cny_boe": "每新增桶勘探预算",
    "other_cash_scale": "非上游现金系数", "other_exit_years": "非上游期末回收倍数",
    "incremental_tax_rate": "增量所得税率", "nim": "净息差",
    "credit_cost": "信用成本率（集团减值代理）", "asset_growth": "资产增速",
    "roe": "集团归母ROE", "payout": "派息率",
    "sales_tonnes": "年销量", "realization_wan_t": "平均每吨实现售价", "cash_outlay_wan_t": "归母现金口径每吨综合支出",
    "pc_cor": "财险综合成本率", "life_margin": "寿险净利润/保险服务收入",
    "health_margin": "健康险净利润/保险服务收入",
    "fcf_conversion": "利润到现金的历史转换系数（代理）",
    "tariff_factor": "电价/基期电价", "utilization_factor": "利用小时/基期小时",
    "issue_price_fin": "假设增发价", "available_cash_fin": "期初可用资金",
    "loan_rate": "借款利率", "debt_fraction": "建设借款比例",
    "perpetual_growth": "终值增长率", "transition_years": "过渡期观察数",
}
FACTOR_KEYS = {"price_factor", "gas_price_factor", "cost_factor", "tariff_factor",
               "utilization_factor", "fcf_conversion"}
FUNDING = ("issue_price_fin", "available_cash_fin")
# Formula documentation is next to the registered calculator contract. The
# actual substituted inputs and outputs are emitted by that calculator.
SPECS = {
    "holding": dict(name="投资控股 · 净现金与剩余持股回款", required="应占损益、已收股息、经营净现金、最新现金及贷款、处置和期后派息、股本",
        keys=("first_remittance", "remittance_growth", "extra_investment", "opening_cash"),
        paths=("extra_investment",), axes=("first_remittance", "remittance_growth", 1., .01),
        formulas=["首年回款参考 = 年度经营净现金 + 投资活动已收股息 − 已退出资产回款。应占利润只作核对。",
                  "每股现金 = [首年净回款 × (1+增速)^(年序−1) − 本年额外注资] ÷ 股本",
                  "每股价值 = 期初净现金/股 + 各期现金现值 + 期后回款现值。期后不延续额外注资，净现金及其利息不重复计价。"]),
    "statement": dict(name="盈利与再投资股东现金代理", required="同口径收入、归母利润、权益、现金、股本",
        keys=("revenue_growth", "net_margin", "reinvestment_roe", *FUNDING,
              "transition_years", "perpetual_growth"),
        paths=("revenue_growth", "net_margin", "reinvestment_roe", "issue_price_fin"),
        axes=("net_margin", "revenue_growth", .01, .02),
        formulas=["收入[t] = 收入[t−1] × (1 + 增速[t])；常数假设首期使用TTM/年报起点，显式逐年增速从该起点执行第一年",
            "利润[t] = 收入[t] × 净利率[t]",
            "再投资[t] = max(利润[t] − 利润[t−1], 0) ÷ 再投资ROE[t]",
            "融资前现金[t] = 利润[t] − 再投资[t]",
            "缺口先使用可用资金；余额÷发行价新增股本；正现金可分配",
            "终值下一期也按新增利润/ROE扣再投资；不假定萎缩出售资产"]),
    "oil_gas": dict(name="油气有限储量与接续现金代理", required="同口径储量、产量、油气分部、资本支出与股数",
        keys=("price_factor", "gas_price_factor", "cost_factor", "volume_growth",
              "incremental_tax_rate", "fcf_conversion", "reserve_replacement", "finding_cost_cny_boe", "other_cash_scale", "other_exit_years"),
        paths=("price_factor", "gas_price_factor", "cost_factor", "volume_growth", "incremental_tax_rate", "fcf_conversion", "reserve_replacement", "finding_cost_cny_boe", "other_cash_scale"),
        axes=("price_factor", "cost_factor", .05, .05),
        formulas=["油、气收入增量分别等于最近期售价敞口 ×（假设实现价 / 披露实现价 − 1）。敞口来源见当期经营桥",
            "综合油企上游归母利润代理 = 集团归母利润 × 上游经营利润占比。其他分部及总部的利润和现金另列",
            "上游期间利润 = 实采量 / 披露期产量 × [上游基准归母利润 +（油气收入增量 − 成本增量 − 国内特别收益金增量）×（1−税率）×归母占比]",
            "报价日储量 = 上年末探明储量 − 已披露产量 − 过渡期估计产量。首期仅取本年目标尚未生产的部分",
            "期末储量 = 期初储量 − 实采量 + 实采量×接续率。当期支付新增桶预算，下一期可采；预测窗口后停止接续",
            "归母现金代理 =（上游利润 + 其他利润）×现金系数 + 已含勘探预算的归母份额 − 新勘探投入的归母份额。开发开支保留",
            "股权价值 = 期间归母现金与有限储量尾期现值 + 非上游退出价值现值 +（报价日现金−有息债务）×归母占比。未逐项调节利息和税"]),
    "coal": dict(name="煤炭有限储量与非煤现金分部", required="同日可采储量、产量、煤炭/非煤现金计划、非煤尾值及来源",
        keys=(), paths=(), axes=("price_factor", "cost_factor", .05, .05),
        formulas=["期末可采储量 = 期初 + 单列新增 − 核减 − 实际采量；投产只改变可采产能",
            "有接续表时，实际采量 =（既有有效产能 − 退出 + 新矿爬坡）× 随自产实现售价调整的利用率，受剩余储量约束。",
            "接续分红代理：吨煤分配随单位价差变化，新矿按权益计收益，剩余发展投入按归属、股本和派息率折算。",
            "煤炭现金 = 实际产量 × 单位现金；加回已含开发款，扣除计划开发款，另计非煤现金",
            "煤炭尾期按剩余储量有限开采；其他业务按选择的持续分配、一次退出或期后零分配估计",
            "FCFF 扣有息负债加现金并除股本；FCFE 除股本；每股股息不重复转换"]),
    "bank": dict(name="银行NIM频率与信用成本代理", required="收入、利润、权益、披露股数、季度或半年NIM、信用减值与平均贷款、同年CET1及ROE",
        keys=("nim", "credit_cost", "asset_growth", "payout", "perpetual_growth"),
        paths=("nim", "credit_cost", "asset_growth", "payout"),
        axes=("nim", "credit_cost", .002, .002),
        formulas=["单季NIM等权近似 = q×累计NIM[q]−(q−1)×累计NIM[q−1]；假设年内平均生息资产相同，非披露单季值",
            "不足4个连续季度时，至少2个有效H1/FY累计观测按半年频校准；不足则暂停，不回填未来数据",
            "近4季等权近似连续下行时，请求正增长降至0；负增长保留，再执行资本约束",
            "RWA缺失：显式期增长 = min(请求增速, ROE×(1−派息率))；RWA可得：再与RWA增速取最小值；缺失不等于零增长",
            "基线利润 = 基期利润 × NIM/基期NIM × 资本约束后的累计资产变化",
            "增量信用减值 = (情景信用成本率−基期信用成本率×NIM/基期NIM) × 基期平均贷款×累计规模",
            "归母利润 = 基线利润 − 增量信用减值×(1−税率)；分红 = max(利润,0)×派息率",
            "期末权益 = 期初权益 + 利润 − 分红；末期每股分红进入永续终值"]),
    "unit_sales": dict(name="销量、实现售价与每吨现金", required="同年度的实物销量、销售收入、现金流、归母比例和股数",
        keys=("sales_tonnes", "realization_wan_t", "cash_outlay_wan_t"),
        paths=("sales_tonnes", "realization_wan_t", "cash_outlay_wan_t"),
        axes=("realization_wan_t", "cash_outlay_wan_t", 1., 1.),
        formulas=["股东可分配现金估计 = 年销量 ×（每吨实现价 − 每吨综合现金支出）；万元换算为元",
                  "各年按当年股数折成每股现金。末年销量与吨现金延续，长期增长取零"]),
    "insurance_sotp": dict(name="保险30年股息与分部贡献归因", required="同口径集团与子公司损益、归母权益及披露日期/来源、持股、分红及普通股数",
        keys=("pc_cor", "life_margin", "health_margin", "payout"),
        paths=("pc_cor", "life_margin", "health_margin", "payout"),
        axes=("pc_cor", "payout", .01, .01),
        formulas=["财险利润 = 滚动净利润 + 滚动保险服务收入 × (滚动综合成本率 − 情景成本率) × (1 − 增量税率代理)",
                  "寿险及健康险各自利润 = 本分部滚动保险服务收入 × 情景净利率，已含投资与保险负债效应",
                  "当年集团归母利润 =（三家估计净利各乘持股比例 + 滚动集团对账差额）× 当年期初权益 / 起始权益",
                  "期末权益 = 期初权益 + 归母利润 − 分红。每股价值 = 30 年 DPS 现值之和；显式期 30 年、终值 0、期后账面不计",
                  "2026-11-27 用户选择：集团盈利能力不衰减（含对账项），仅为研究假设，不代表分部独立资本回报"]),
    "insurance": dict(name="保险集团ROE与分红代理", required="归母权益、股本、历史ROE和分红",
        keys=("roe", "payout", "perpetual_growth"), paths=("roe", "payout"),
        axes=("roe", "payout", .01, .05),
        formulas=["利润[t] = 期初权益[t] × ROE[t]",
            "分红[t] = max(利润[t],0) × 派息率[t]；期末权益 = 期初权益 + 利润 − 分红",
            "稳态现金 = 期末权益×末期ROE×(1−g/ROE)；未建立偿付能力模型"]),
}
SPECS["mineral_mining"] = dict(name="矿产分矿种有限储量现金流",
    required="各矿种可采储量、计量单位、采量、采矿现金及其他业务独立现金与尾值",
    keys=(), paths=(), axes=("price_factor", "cost_factor", .05, .05),
    formulas=["每种矿产分别按自身单位计算期末可采储量 = 期初 + 新增 − 核减 − 实际开采",
              "各矿现金 = 实际采量 × 单位现金，加回已含开发支出后扣除计划开发支出",
              "股权估值汇总各矿现金与各自有限尾期，其他分部现金与期末价值只计一次"])
for _key, _name in (("nuclear", "核电全生命周期"), ("nuclear_platform", "核电重组平台生命周期")):
    SPECS[_key] = dict(name=_name, required="项目投产表、经营现金、折旧、债务、归母权益及交易桥",
        keys=("utilization_factor", "tariff_factor", *FUNDING, "loan_rate", "debt_fraction"),
        paths=("utilization_factor", "tariff_factor", "issue_price_fin"),
        axes=("tariff_factor", "utilization_factor", .05, .05),
        formulas=["项目收入 = 装机 × 可运营时间 × 利用小时 × 电价；按投产表逐年计算",
            "现金 = 经营现金 + 投资现金收益 − 维护投资 − 建设支出 + 借款 − 利息 − 还本",
            "合并现金按归母比例分配；配套融资进入储备；剩余缺口按发行价增发摊薄",
            "仅折现报价日后至寿命末的每股现金。首期折现年数按报价日至年末天数占全年比例计算，之后每期加一年。寿命末释放剩余储备一次，终值为零"])


@lru_cache(maxsize=1)
def version():
    return fingerprint("stock")


def catalog():
    result = {}
    for key, spec in SPECS.items():
        parameters = []
        for name in spec["keys"]:
            unit = "倍" if name in FACTOR_KEYS else "%"
            if name in SPECS["unit_sales"]["keys"]:
                unit = "吨/年" if name == "sales_tonnes" else "万元/吨"
            if key == "holding" and name != "remittance_growth":
                unit = "亿财报币"
            if name in FUNDING:
                unit = "财报币/股" if name == "issue_price_fin" else "财报币"
            if name == "finding_cost_cny_boe":
                unit = "CNY/boe"
            if name in {"other_cash_scale", "other_exit_years"}:
                unit = "倍"
            if name == "transition_years":
                unit = "期"
            parameters.append(dict(key=name, label=LABELS[name], unit=unit,
                                   path=name in spec["paths"]))
        result[key] = dict(id=key, version=version(), **spec, parameters=parameters,
            charts=["forecast", "dcf", "hurdles", "sensitivity"],
            default_method="来自本次快照的历史统计、现有模型政策及逐参数校准说明；不是公司预测")
    return result


def annual(values, index):
    """Explicit paths persist their final value into the finite lifecycle tail."""
    return {key: (value[min(index, len(value)-1)] if isinstance(value, list) else value)
            for key, value in values.items()}
