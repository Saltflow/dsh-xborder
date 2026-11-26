"""Model metadata shared by controls, formula explanations and chart axes.

This is a registry of reviewed Python calculators, not an expression evaluator.
Changing formulas or metadata changes the replay version automatically.
"""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

SCENARIOS = ("low", "base", "high")
LABELS = {
    "revenue_growth": "收入增速", "net_margin": "净利率",
    "reinvestment_roe": "再投资ROE", "price_factor": "售价/基期售价",
    "gas_price_factor": "气价/基期气价", "cost_factor": "成本/基期成本",
    "volume_growth": "销量增速（油气为相对基期产量变化）",
    "reserve_replacement": "新增储量 / 当期实际开采量", "finding_cost_cny_boe": "每新增桶勘探预算",
    "other_cash_scale": "非上游现金系数", "other_exit_years": "非上游期末回收倍数",
    "incremental_tax_rate": "增量所得税率", "nim": "净息差",
    "provision_ratio": "拨贷比压力代理", "asset_growth": "资产增速",
    "roe": "集团归母ROE", "payout": "派息率",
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
    "statement": dict(name="盈利与再投资股东现金代理", required="同口径收入、归母利润、权益、现金、股本",
        keys=("revenue_growth", "net_margin", "reinvestment_roe", *FUNDING,
              "transition_years", "perpetual_growth"),
        paths=("revenue_growth", "net_margin", "reinvestment_roe", "issue_price_fin"),
        axes=("net_margin", "revenue_growth", .01, .02),
        formulas=["收入[t] = 收入[t−1] × (1 + 增速[t])；首期使用TTM/年报起点",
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
            "煤炭现金 = 实际产量 × 单位现金；加回已含开发款，扣除计划开发款，另计非煤现金",
            "煤炭尾期按剩余储量有限开采，非煤尾值为预测期末一次性约定资产价值",
            "FCFF 扣有息负债加现金并除股本；FCFE 除股本；每股股息不重复转换"]),
    "bank": dict(name="银行NIM与拨备压力代理", required="收入、利润、权益、股本、净息差",
        keys=("nim", "provision_ratio", "asset_growth", "payout", "perpetual_growth"),
        paths=("nim", "provision_ratio", "asset_growth", "payout"),
        axes=("nim", "provision_ratio", .002, .002),
        formulas=["基线利润 = 基期利润 × NIM/基期NIM × 累计资产变化",
            "额外拨备 = max(拨贷比−基期拨贷比, 0) × 基期权益×7×累计资产变化",
            "归母利润 = 基线利润 − 额外拨备×(1−税率)；分红 = max(利润,0)×派息率",
            "期末权益 = 期初权益 + 利润 − 分红；末期每股分红进入永续终值"]),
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
    root = Path(__file__).parent
    data = root.parent / "data"
    files = sorted(root.rglob("*.py")) + sorted(data.glob("*.yaml"))
    return sha256(b"".join(p.relative_to(root.parent).as_posix().encode() + p.read_bytes()
                           for p in files)).hexdigest()[:16]


def catalog():
    result = {}
    for key, spec in SPECS.items():
        parameters = []
        for name in spec["keys"]:
            unit = "倍" if name in FACTOR_KEYS else "%"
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
