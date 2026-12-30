"""Per-research A/H observations. The shared package owns listing and close rules."""
from datetime import datetime, timezone

from ..ah_quotes import (
    EAST_HISTORY,
    KLINE,
    east_prices,
    resolve_close,
    session_cutoff,
    tencent_symbol,
)
from ..cache import DataUnavailable
from ..quote_policy import NAMES, QuoteChain, safe_reason
from .hk_close import closing_chart, cutoff
from .yahoo import CHART, Bar, Chart


class QuoteUnavailable(DataUnavailable):
    """A caller decides whether this listing is required or a comparison."""

    def __init__(self, symbol, day, reason, chain=None):
        self.symbol, self.day, self.reason = symbol, str(day or "未知"), reason
        self.trace = chain.receipt() if chain else dict(
            attempts=[], retry_count=0, cooldown_until=None, selected_provider=None, recovered=False)
        super().__init__(f"[ah_close] {symbol} {self.day} 行情不可用，{reason}")

    def conditional(self):
        """Only a failed transport can suppress a comparison. Conflicts still stop."""
        attempts = self.trace["attempts"]
        return bool(attempts) and self.day != "未知" and all(
            a.get("failure_kind") in {"connection", "timeout", "http_transient", "http_refused", "transport"}
            for a in attempts)

    def failure(self, key=None):
        text = f"{self.symbol} 请求收盘日 {self.day} 行情不可用，{self.reason}。已暂停估价，未沿用旧价格。"
        notice = dict(code="AH_UNAVAILABLE", severity="error", action="pause_valuation",
                      status="missing", user_text=text, reason=self.reason, original_input=self.symbol,
                      replacement_input=None, source="未取得合格收盘价", as_of="未知",
                      requested_as_of=self.day, affected=["目标", "股价", "估价", "历史全收益"], **self.trace)
        return dict(ok=False, status="error", code="ah_quote_unavailable", error="ah_quote_unavailable",
                    message=text, target=dict(company=key or self.symbol), valuation_basis="unavailable",
                    valuations={}, caveats=[notice])


class ListingQuotes:
    def __init__(self, cache, yahoo):
        self.cache, self.yahoo = cache, yahoo
        self.observed = datetime.now(timezone.utc)
        self.sessions = {}
        self.results = {}
        self.traces = {}
        self.notices = []

    def lookup(self, symbol, currency):
        key = (symbol, currency)
        if key in self.results and not self.cache.force:
            return self.results[key]
        self.results.pop(key, None)
        self.traces.pop(symbol, None)
        market = "HK" if symbol.endswith(".HK") else "A"
        try:
            if market not in self.sessions:
                self.sessions[market] = session_cutoff(market, self.observed)
            day, close = self.sessions[market]
            requested = cutoff(symbol)
        except (ValueError, LookupError, RuntimeError, ImportError) as exc:
            raise QuoteUnavailable(symbol, None, safe_reason(exc)) from exc
        if requested and requested != day:
            raise QuoteUnavailable(symbol, requested, f"请求收盘日 {requested} 与最新收盘日 {day} 不符")

        def eastmoney():
            code = tencent_symbol(symbol)
            price, bars = east_prices(code, day, self.cache.get_json)
            return Chart(symbol, currency, price, day, [Bar(k, v, None) for k, v in bars.items()])

        chain = QuoteChain(self.cache.root, symbol, close)
        while True:
            sources = iter(NAMES)
            try:
                chart, _ = resolve_close(
                    symbol, currency, day,
                    lambda: closing_chart(self.cache, symbol, day),
                    lambda: self.yahoo.chart(symbol, verify_close=True),
                    eastmoney,
                    attempt=lambda: chain.candidate(self.cache, next(sources), close),
                )
                break
            except ValueError as exc:
                if not self.cache.offline and chain.recover():
                    continue
                reason = chain.reasons(1) or safe_reason(exc)
                if chain.round == 2:
                    reason += f"。延迟重试仍未取得合格行情，{chain.reasons(2)}"
                if chain.stop:
                    reason += "。" + chain.stop
                raise QuoteUnavailable(symbol, day, reason, chain) from exc
        label = "港股" if market == "HK" else "A 股"
        prefix = f"{label}行情 {symbol} "
        if chain.round == 2:
            prefix += f"首轮{chain.reasons(1)}。延迟 {chain.delay:.1f} 秒重试后"
        reasons = chain.reasons(chain.round)
        prefix += f"{reasons}，改用" if reasons else "采用"
        if chain.selected == "eastmoney":
            detail = (f"{prefix}东方财富 {day} {currency} 收盘及同源不复权日线汇总的月线。"
                      "无复权序列，不提供历史全收益。")
            source = "eastmoney_backup"
        elif chain.selected == "yahoo":
            detail = f"{prefix} Yahoo {day} {currency} 收盘及月线。复权数据仅按可得记录展示。"
            source = "yahoo_backup"
        else:
            detail = (f"{prefix}腾讯证券 {day} {currency} 收盘和不复权月线。"
                      "未取得复权序列，不提供历史全收益。")
            source = "tencent_ah_close"
        cached = [r for r in chain.attempts if r["provider"] == chain.selected
                  and r["round"] == chain.round and r["outcome"] == "cache"]
        for row in cached:
            period = "日线" if row["series"] == "day" else "月线"
            detail += f"{period}使用通过收盘和有效期校验的缓存，取数时间 {row['retrieved_at']}。"
        self.traces[symbol] = chain.receipt()
        self.results[key] = chart, {"price_provider": source, "price": detail}
        return self.results[key]

    def disclose(self, symbol, day, purpose, notes, *, has_tsr=None):
        source = notes.get("price_provider")
        urls = {"tencent_ah_close": KLINE, "yahoo_backup": CHART.format(symbol=symbol),
                "eastmoney_backup": EAST_HISTORY}
        if source not in urls:
            return
        backup = source != "tencent_ah_close"
        trace = self.traces.get(symbol, {})
        warning = backup or trace.get("recovered")
        message = notes["price"]
        if source == "yahoo_backup":
            message += {True: "历史全收益可用。", False: "缺少合格复权记录，不提供历史全收益。",
                        None: "此项比较不计算历史全收益。"}[has_tsr]
        self.notices.append(dict(
            code="AH_SOURCE", severity="warning" if warning else "info", **trace,
            action="use_backup" if backup else "use_closed_session",
            status="substituted" if backup else "observed", reason=message,
            original_input={"symbol": symbol, "source": KLINE},
            replacement_input={"symbol": symbol, "provider": source},
            source=urls[source], as_of=day.isoformat(),
            affected=[purpose, "股价", "历史倍数", "历史全收益"], user_text=purpose + " " + message))

    def omitted(self, symbol, purpose, exc):
        trace = {}
        cause = safe_reason(exc)
        if isinstance(exc, QuoteUnavailable):
            trace = dict(**exc.trace, requested_as_of=exc.day)
            cause = f"请求收盘日 {exc.day}，{exc.reason}"
        text = f"{purpose} {symbol} 资料不可用（{cause}），已跳过该证券，省略本项比较，不影响合格目标估价。"
        self.notices.append(dict(
            code="AH_SKIP", severity="warning", action="omit_comparison", status="missing",
            user_text=text, reason=cause, original_input=symbol, replacement_input=None, **trace,
            source="比较资料未取得", as_of="未知", affected=[purpose]))
        return text
