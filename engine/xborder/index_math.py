"""End-of-year index distributions, followed by one ex-distribution value."""


def discount(flows, rate, *, sale=None, perpetual=None):
    if (sale is None) == (perpetual is None):
        raise ValueError("期末只能选择卖出或继续收取分红")
    if perpetual is not None:
        if perpetual >= rate:
            raise ValueError(f"永续分红增速 {perpetual:.2%} 须低于折现率 {rate:.2%}")
        sale = flows[-1] * (1 + perpetual) / (rate - perpetual)
    pv = [v / (1 + rate)**t for t, v in enumerate(flows, 1)]
    tail = sale / (1 + rate)**len(flows)
    return dict(pv=pv, dividends=sum(pv), residual=sale,
                terminal_pv=tail, price=sum(pv) + tail)
