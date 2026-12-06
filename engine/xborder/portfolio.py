"""Fixed-weight account ledger. No valuation imports, selection or optimizer."""
from __future__ import annotations

from copy import deepcopy
from datetime import date, timedelta
from math import floor

from .portfolio_data import PORTFOLIO, SECURITIES, Ineligible, digest, number, validate
from .portfolio_tax import charges, dividend_rate, investor_return, performance


class Ledger:
    def __init__(self, bundle, start, end, weights=None, capital=None):
        self.weights = {s: x["weight"] for s, x in SECURITIES.items()} if weights is None else weights
        capital = PORTFOLIO["initial_capital"] if capital is None else capital
        self.withdrawal_fraction = PORTFOLIO["dividend_withdrawal_fraction"]
        for value in self.weights.values():
            number(value, "weight", positive=True)
        if abs(sum(self.weights.values()) - 1) > 1e-10:
            raise Ineligible("fixed weights must sum to one")
        number(capital, "capital", positive=True)
        self.rows = validate(bundle, start, end, self.weights)
        self.bundle, self.start, self.end = bundle, start, end
        self.cash = self.capital = self.units = capital
        self.lots, self.claims, self.unsettled = [], [], []
        self.fills, self.events, self.daily, self.positions = [], [], [], []
        self.pool, self.pending, self.budgets, self.forced = {}, {}, {}, set()
        self.withdrawn = self.dividends = self.taxes = 0.
        self.reserve = 0.
        self.last_quarter = None
        self.peak = 1.
        self.drawdown_active = False
        self.impaired = set()
        self.costs = dict(commission=0., stamp=0., other=0., fx_cost=0.)
        self.action_ids = set()
        self.decision_date = (date.fromisoformat(start) - timedelta(days=1)).isoformat()

    def holding(self, symbol):
        return sum(lot["qty"] for lot in self.lots if lot["symbol"] == symbol)

    def earmarked(self):
        return sum(self.pool.values())

    def claim_rate(self, claim, today):
        lot = self.lots[claim["lot"]]
        return dividend_rate(SECURITIES[lot["symbol"]]["market"], lot["date"], claim["disposed"] or today, claim["ex"]) if claim["taxable"] else 0.

    def claim_value(self, claim, row):
        symbol = self.lots[claim["lot"]]["symbol"]
        fx = claim["fx"] if claim["paid"] else row["quotes"][symbol]["fx"]
        return (claim["gross"] - claim.get("tax_base", claim["gross"]) * self.claim_rate(claim, row["date"])) * fx

    def equity(self, row):
        stocks = sum(self.holding(s) * row["quotes"][s]["close"] * row["quotes"][s]["fx"] for s in self.weights)
        receivable = sum(self.claim_value(c, row) for c in self.claims if not c["paid"])
        return self.cash + stocks + receivable + sum(p["amount"] for p in self.unsettled) - self.reserve

    def event(self, kind, day, symbol=None, **detail):
        self.events.append(dict(kind=kind, date=day, symbol=symbol, **detail))

    def update_claims(self, row):
        day = row["date"]
        self.reserve = 0.
        for c in self.claims:
            lot = self.lots[c["lot"]]
            rate = self.claim_rate(c, day)
            if not c["paid"] and day >= c["pay"]:
                c["fx"] = row["quotes"][lot["symbol"]]["fx_sell"]
                c["paid"] = True
                # H withholding, historical A initial 5%, or tax already fixed by sale.
                upfront = rate if SECURITIES[lot["symbol"]]["market"] == "H" or c["disposed"] or c["ex"] < "2013-01-01" else (min(.05, rate) if c["ex"] < "2015-09-08" else 0.)
                c["withheld"] = c.get("tax_base", c["gross"]) * c["fx"] * upfront
                gross = c["gross"] * c["fx"]
                self.cash += gross - c["withheld"]
                self.taxes += c["withheld"]
                self.dividends += gross if c["taxable"] else 0.
                quote = row["quotes"][lot["symbol"]]
                self.costs["fx_cost"] += c["gross"] * (1 - upfront) * (quote["fx"] - quote["fx_sell"])
            if not c["paid"]:
                continue
            due = c.get("tax_base", c["gross"]) * c["fx"] * rate
            if c["disposed"] and due > c["withheld"]:
                delta = due - c["withheld"]
                self.cash -= delta
                self.taxes += delta
                c["withheld"] = due
            self.reserve += max(0., due - c["withheld"])
            available = max(0., c["gross"] * c["fx"] - max(due, c["withheld"]))
            delta = available - c["available"]
            if delta < -1e-6:
                raise Ineligible("tax reserve understated; do not rewrite past withdrawals")
            if c["taxable"]:
                year = int(day[:4])
                self.pool[year] = self.pool.get(year, 0.) + max(0., delta) * self.withdrawal_fraction
            c["available"] = available

    def actions(self, row):
        day = row["date"]
        events = [e for e in self.bundle.get("actions", []) if e["date"] == day and e["symbol"] in self.weights]
        # Entitlements are measured before ex-day trades and same-day splits.
        for e in sorted(events, key=lambda e: e["kind"] not in {"dividend", "rights_cash"}):
            if e["id"] in self.action_ids:
                raise Ineligible("duplicate company action")
            self.action_ids.add(e["id"])
            symbol = e["symbol"]
            if e["kind"] in {"dividend", "rights_cash"}:
                for index, lot in enumerate(self.lots):
                    if lot["symbol"] == symbol and lot["qty"] > 0:
                        self.claims.append(dict(lot=index, gross=lot["qty"] * e["amount"], tax_base=lot["qty"] * e.get("tax_amount", e["amount"]), ex=e.get("record_date", day), pay=e["pay_date"],
                                                taxable=e["kind"] == "dividend", disposed=None, paid=False, fx=None,
                                                withheld=0., available=0., action=e["id"]))
            elif e["kind"] == "forced_sale" and self.holding(symbol) > 0:
                self.forced.add(symbol)
                self.event("forced_sale", day, symbol, reason=e.get("reason", "external requirement"), executed=False)
            elif e["kind"] == "delist_cash" and self.holding(symbol) > 0:
                self.event("delisting", day, symbol, reason=e.get("reason", "cash recovery"), pay_date=e["pay_date"], recovery_per_share=e["amount"])
                for index, lot in enumerate(self.lots):
                    if lot["symbol"] != symbol or lot["qty"] <= 0:
                        continue
                    for claim in self.claims:
                        if claim["lot"] == index and claim["disposed"] is None:
                            claim["disposed"] = day
                    self.claims.append(dict(lot=index, gross=lot["qty"] * e["amount"], ex=day, pay=e["pay_date"],
                                            taxable=False, disposed=day, paid=False, fx=None, withheld=0., available=0., action=e["id"]))
                    lot.update(qty=0., closed=day)
                self.pending.pop(symbol, None)
                self.budgets.pop(symbol, None)
        for e in events:
            if e["kind"] == "split":
                for lot in self.lots:
                    if lot["symbol"] == e["symbol"]:
                        lot["qty"] *= e["factor"]
                if e["symbol"] in self.pending:
                    self.pending[e["symbol"]] *= e["factor"]

    def sell(self, symbol, qty, row):
        q, day = row["quotes"][symbol], row["date"]
        price = q["open"]
        costs = charges(SECURITIES[symbol]["market"], day, "sell", qty, price, q)
        remaining = qty
        for index, lot in enumerate(self.lots):
            if lot["symbol"] != symbol or lot["qty"] <= 0 or day < lot["sellable"]:
                continue
            take = min(remaining, lot["qty"])
            fraction = take / lot["qty"]
            for c in list(self.claims):
                if c["lot"] != index or c["disposed"] is not None:
                    continue
                part = deepcopy(c)
                for key in ("gross", "withheld", "available", "tax_base"):
                    if key not in c:
                        continue
                    part[key] *= fraction
                    c[key] -= part[key]
                part["disposed"] = day
                self.claims.append(part)
            lot["qty"] -= take
            if lot["qty"] < 1e-8:
                lot["closed"] = day
            lot["recovered"] += costs["cash"] * take / qty
            remaining -= take
            if remaining < 1e-8:
                break
        if remaining > 1e-6:
            raise Ineligible("attempted sale of unavailable shares")
        settle = q["sell_settle"]
        if settle <= day:
            self.cash += costs["cash"]
        else:
            self.unsettled.append(dict(date=settle, amount=costs["cash"]))
        self.record_fill(symbol, "sell", qty, price, row, costs, settle)

    def record_fill(self, symbol, side, qty, price, row, costs, settle):
        for key in self.costs:
            self.costs[key] += costs[key]
        self.fills.append(dict(date=row["date"], symbol=symbol, side=side, shares=qty, price=price,
                               settlement=settle, decision_date=self.decision_date, **costs))

    def trade(self, row):
        day = row["date"]
        quarter = (int(day[:4]), (int(day[5:7]) - 1) // 3)
        if quarter != self.last_quarter and day != self.end and any(row["quotes"][s]["state"] == "open" for s in self.weights):
            prior = self.daily[-1]["assets"] if self.daily else self.capital
            self.budgets = {s: max(0., prior - self.earmarked()) * w for s, w in self.weights.items()}
            self.pending = {}
            self.last_quarter = quarter
            self.decision_date = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
        for s in self.weights:
            q = row["quotes"][s]
            if q["state"] != "open":
                continue
            if s in self.forced:
                self.pending[s] = 0.
                self.budgets.pop(s, None)
            elif s in self.budgets and s not in self.pending:
                self.pending[s] = floor(self.budgets[s] / (q["open"] * q["fx"] * q["lot"])) * q["lot"]
            if s not in self.pending or not q["sellable"]:
                continue
            eligible_qty = sum(lot["qty"] for lot in self.lots if lot["symbol"] == s and lot["sellable"] <= day)
            excess = min(max(0., self.holding(s) - self.pending[s]), eligible_qty, .05 * q["volume"])
            qty = floor(excess / q["lot"]) * q["lot"]
            if qty > 0:
                self.sell(s, qty, row)
                self.update_claims(row)
            if s in self.forced and self.holding(s) < 1e-8:
                for e in self.events:
                    if e["kind"] == "forced_sale" and e["symbol"] == s and not e["executed"]:
                        e.update(executed=True, execution_date=day)
        buys = {}
        for s, target in self.pending.items():
            q = row["quotes"][s]
            if q["state"] != "open" or not q["buyable"] or not q["eligible"] or s in self.forced:
                continue
            qty = floor(min(max(0., target - self.holding(s)), .05 * q["volume"]) / q["lot"]) * q["lot"]
            if qty > 0:
                buys[s] = qty
        required = sum(charges(SECURITIES[s]["market"], day, "buy", qty, row["quotes"][s]["open"], row["quotes"][s])["cash"] for s, qty in buys.items())
        free = max(0., self.cash - self.reserve - self.earmarked())
        scale = min(1., free / required) if required else 0.
        # Proportional rationing avoids giving early dictionary entries all cash.
        for s, wanted in buys.items():
            q = row["quotes"][s]
            qty = floor(wanted * scale / q["lot"]) * q["lot"]
            while qty > 0:
                costs = charges(SECURITIES[s]["market"], day, "buy", qty, q["open"], q)
                if costs["cash"] <= self.cash - self.reserve - self.earmarked() + 1e-8:
                    break
                qty -= q["lot"]
            if scale < 1 and not self.unsettled:
                # Do not finance an unfunded old order using a later dividend.
                # Settlement-backed orders may wait for their already owed cash.
                self.pending[s] = self.holding(s) + qty
            if qty <= 0:
                continue
            self.cash -= costs["cash"]
            self.lots.append(dict(symbol=s, date=day, qty=qty, cost=costs["cash"], recovered=0., sellable=q["buy_sellable"]))
            self.record_fill(s, "buy", qty, q["open"], row, costs, day)

    def risk(self, row, nav):
        self.peak = max(self.peak, nav)
        impaired = set()
        distributed = {}
        for claim in self.claims:
            distributed[claim["lot"]] = distributed.get(claim["lot"], 0.) + self.claim_value(claim, row)
        for index, lot in enumerate(self.lots):
            if lot.get("closed", "9999") < row["date"]:
                continue
            q = row["quotes"][lot["symbol"]]
            distributions = distributed.get(index, 0.)
            wealth = lot["qty"] * q["close"] * q["fx"] + lot["recovered"] + distributions
            if wealth <= .4 * lot["cost"] + 1e-8:
                # A closed loss remains one event, not a new event every day.
                impaired.add(lot["symbol"])
                if lot["symbol"] not in self.impaired:
                    self.event("impairment_60", row["date"], lot["symbol"], lot=index, wealth=wealth, cost=lot["cost"])
                    self.impaired.add(lot["symbol"])
        self.impaired = impaired
        breached = nav <= .5 * self.peak
        if breached and not self.drawdown_active:
            self.event("drawdown_50", row["date"], peak=self.peak, nav=nav)
            self.drawdown_active = True
        if self.drawdown_active and nav >= self.peak:
            self.drawdown_active = False
            for e in reversed(self.events):
                if e["kind"] == "drawdown_50" and "recovered_date" not in e:
                    e["recovered_date"] = row["date"]
                    break

    def run(self):
        for row in self.rows:
            day = row["date"]
            self.cash += sum(p["amount"] for p in self.unsettled if p["date"] <= day)
            self.unsettled = [p for p in self.unsettled if p["date"] > day]
            self.actions(row)
            self.update_claims(row)
            self.trade(row)
            self.update_claims(row)
            assets = self.equity(row)
            nav = assets / self.units if self.units > 0 else 0.
            withdrawal = 0.
            if row["withdrawable"]:
                matured = [y for y in self.pool if y < int(day[:4])]
                due = sum(self.pool[y] for y in matured)
                withdrawal = min(due, max(0., self.cash - self.reserve))
                left = withdrawal
                for year in sorted(matured):
                    paid = min(left, self.pool[year])
                    self.pool[year] -= paid
                    left -= paid
                if withdrawal:
                    if nav <= 0:
                        raise Ineligible("cannot redeem units at nonpositive NAV")
                    self.units -= withdrawal / nav
                    self.cash -= withdrawal
                    self.withdrawn += withdrawal
                    assets -= withdrawal
            if self.cash < -1e-6 or assets < -1e-6 or self.cash - self.reserve - self.earmarked() < -1e-5:
                raise Ineligible("cash/tax/withdrawal conservation violated; implicit financing forbidden")
            if abs(assets - nav * self.units) > max(1e-5, abs(assets) * 1e-10):
                raise Ineligible("unit NAV conservation failed")
            self.risk(row, nav)
            exposure = {s: self.holding(s) * row["quotes"][s]["close"] * row["quotes"][s]["fx"] / assets if assets else 0. for s in self.weights}
            clusters = {c: sum(w for s, w in exposure.items() if SECURITIES[s]["cluster"] == c) for c in {SECURITIES[s]["cluster"] for s in self.weights}}
            self.daily.append(dict(date=day, nav=nav, assets=assets, cash=self.cash, tax_reserve=self.reserve,
                                   units=self.units, withdrawal=withdrawal, cumulative_withdrawal=self.withdrawn,
                                   earmarked=self.earmarked(), unsettled=sum(x["amount"] for x in self.unsettled),
                                   dividend_receivable=sum(self.claim_value(c, row) for c in self.claims if not c["paid"]),
                                   single_max=max(exposure.values()), top_five=sum(sorted(exposure.values(), reverse=True)[:5]),
                                   cluster_max=max(clusters.values()), energy=clusters.get("energy", 0.)))
            for s in self.weights:
                q, shares = row["quotes"][s], self.holding(s)
                capacity = .05 * q["adv20"]
                odd = shares % q["lot"] > 1e-8
                exit_days = shares / capacity if capacity and not odd else (0. if shares == 0 else None)
                self.positions.append(dict(date=day, symbol=s, shares=shares, weight=exposure[s],
                                           price_asof=q.get("price_asof", day), stale_days=q.get("stale_days", 0), stale_sessions=q.get("stale_sessions", 0),
                                           fx_asof=q.get("fx_asof", day), fx_stale_days=q.get("fx_stale_days", 0), state=q["state"],
                                           pending_shares=self.pending.get(s),
                                           exit_days=exit_days, odd_lot_unpriced=odd,
                                           stressed_exit_days=2 * exit_days if exit_days is not None else None))
        summary = dict(status="条件回测" if self.bundle.get("allow_assumptions") else "已测（描述性）", label="固定配比历史回测", start=self.start, end=self.end,
                       input_sha256=digest(self.bundle), capital=self.capital, weights=self.weights,
                       portfolio_name=PORTFOLIO["name"], portfolio_note=PORTFOLIO["description"],
                       dividend_withdrawal_fraction=self.withdrawal_fraction,
                       **performance(self.daily, start=self.start), final_assets=self.daily[-1]["assets"],
                       investor_xirr=investor_return(self.daily, self.capital),
                       withdrawals=self.withdrawn, dividend_cash_received=self.dividends, dividend_tax_paid=self.taxes,
                       costs=self.costs, risk_counts={k: sum(e["kind"] == k for e in self.events) for k in ("forced_sale", "delisting", "impairment_60", "drawdown_50")},
                       concentration="固定配比研究不设集中度约束；只展示暴露，不限制仓位",
                       pending_tax=self.reserve, pending_withdrawal=self.earmarked())
        return dict(summary=summary, daily=self.daily, fills=self.fills, positions=self.positions, events=self.events)


def replay(bundle, start, end, weights=None, capital=None):
    return Ledger(bundle, start, end, weights, capital).run()
