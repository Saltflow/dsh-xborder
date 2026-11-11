"""Validated evidence and explicit annual assumptions for a single research call."""

import hashlib
import math
from copy import deepcopy
from datetime import date

from .business import classify_business, required_inputs
from .contract import unit_for
from .identity import normalize_listing


class ResearchGap(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def finite(value, label):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ResearchGap("invalid_input", f"{label}: finite number required")
    return float(value)


def iso_date(value, label):
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        raise ResearchGap("missing_date", f"{label}: ISO date required") from None


def source_span(body, quote):
    """Map layout-only whitespace to original text; never join numeric columns."""

    def cjk(char):
        return bool(char) and "\u3400" <= char <= "\u9fff"

    def normalized(text):
        chars, positions = [], []
        index = 0
        while index < len(text):
            if not text[index].isspace():
                chars.append(text[index])
                positions.append(index)
                index += 1
                continue
            end = index
            while end < len(text) and text[end].isspace():
                end += 1
            left = text[index - 1] if index else ""
            right = text[end] if end < len(text) else ""
            if chars and end < len(text) and not (cjk(left) and cjk(right)):
                chars.append(" ")
                positions.append(index)
            index = end
        return "".join(chars), positions

    if quote in body:
        return quote
    text, positions = normalized(body)
    needle, _ = normalized(quote)
    offset = text.find(needle) if needle else -1
    if offset < 0:
        return None
    return body[positions[offset] : positions[offset + len(needle) - 1] + 1]


def validate_context(raw, symbol=None):
    if not isinstance(raw, dict):
        raise ResearchGap("invalid_context", "research context must be an object")
    ctx = deepcopy(raw)
    if ctx.get("schema_version") != 1:
        raise ResearchGap(
            "invalid_context", "research context schema_version must be 1"
        )
    today = date.today()
    as_of = iso_date(ctx.get("as_of"), "as_of")
    if as_of > today:
        raise ResearchGap("invalid_context", "research date is in the future")
    identity = ctx.get("identity", {})
    listing = identity.get("listing", {})
    if not identity.get("issuer_id") or not identity.get("canonical_name"):
        raise ResearchGap("identity_unresolved", "issuer identity is missing")
    ticker = normalize_listing(listing.get("ticker", ""))
    if symbol and ticker != normalize_listing(symbol):
        raise ResearchGap("listing_mismatch", "research changed the selected security")
    listing["ticker"] = ticker
    sources = {}
    for source in ctx.get("sources", []):
        sid = source.get("id")
        if not sid or sid in sources:
            raise ResearchGap("invalid_source", "source ids must be unique")
        body = source.get("text", "")
        if not body or not source.get("url") or not source.get("locator"):
            raise ResearchGap(
                "missing_source", f"{sid}: source body and locator required"
            )
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        if source.get("text_sha256") != digest:
            raise ResearchGap("source_integrity", f"{sid}: text hash mismatch")
        source_date = (
            source.get("retrieved_at")
            if source.get("source_kind") == "structured_financials"
            else source.get("published_at")
        )
        if iso_date(source_date, sid) > as_of:
            raise ResearchGap("future_source", f"{sid}: disclosed after research date")
        sources[sid] = source
    if not sources:
        raise ResearchGap("missing_source", "no primary report body available")

    evidence = {}
    for item in ctx.get("evidence", []):
        eid = item.get("id")
        src = sources.get(item.get("source_id"))
        if not src:
            raise ResearchGap(
                "missing_evidence_source",
                f"{eid}: source {item.get('source_id')} is absent or excluded; "
                "an unaccepted source cannot support research evidence",
            )
        quote = item.get("quote", "")
        matched = (
            source_span(src["text"], quote)
            if src and isinstance(quote, str) and quote
            else None
        )
        if not eid or eid in evidence or not src or not quote or matched is None:
            raise ResearchGap(
                "invalid_evidence", f"{eid}: quotation must match source text"
            )
        if matched != quote:
            item["extracted_quote"] = quote
            item["quote"] = matched
            item["match_basis"] = "layout_whitespace_mapped_to_original"
        if not item.get("period") or not item.get("locator"):
            raise ResearchGap("invalid_evidence", f"{eid}: period and locator required")
        evidence[eid] = item

    def refs(values, label):
        if not values or any(value not in evidence for value in values):
            raise ResearchGap(
                "missing_evidence", f"{label}: valid evidence references required"
            )

    if ctx.get("gaps"):
        error = ResearchGap(
            "research_incomplete", "; ".join(str(gap) for gap in ctx["gaps"])
        )
        error.verified_evidence = list(evidence.values())
        raise error

    refs(identity.get("evidence_ids"), "issuer identity")
    years = ctx.get("years", [])
    if not years or any(isinstance(y, bool) or not isinstance(y, int) for y in years):
        raise ResearchGap("invalid_path", "explicit forecast years required")
    first_year = as_of.year + (as_of.month == 12 and as_of.day == 31)
    if years != list(range(first_year, first_year + len(years))):
        raise ResearchGap(
            "invalid_path",
            "forecast must start with the remaining current period, then consecutive years",
        )
    if not ctx.get("financial_currency") or not listing.get("quote_currency"):
        raise ResearchGap(
            "missing_currency", "financial and quotation currencies required"
        )

    def curve(raw_curve, label):
        if not isinstance(raw_curve, dict) or not raw_curve.get("unit"):
            raise ResearchGap(
                "missing_input", f"{label}: a path with a unit is required"
            )
        if raw_curve.get("basis") not in {
            "actual",
            "guidance",
            "historical_estimate",
            "assumption",
        }:
            raise ResearchGap("invalid_basis", f"{label}: unknown assumption basis")
        refs(raw_curve.get("evidence_ids"), label)
        if not raw_curve.get("rationale"):
            raise ResearchGap("missing_rationale", label)
        values = raw_curve.get("values", [])
        if len(values) != len(years):
            raise ResearchGap(
                "missing_path",
                f"{label}: {len(years)} annual values required; no implicit extrapolation",
            )
        raw_curve["values"] = [finite(v, label) for v in values]
        bases = raw_curve.get("year_basis", [raw_curve["basis"]] * len(years))
        if len(bases) != len(years) or any(
            b not in {"guidance", "historical_estimate", "assumption"} for b in bases
        ):
            raise ResearchGap(
                "invalid_basis",
                f"{label}: future values cannot be labelled actual; year_basis must describe every year",
            )
        if any(
            b == "guidance" and year not in raw_curve.get("guidance_years", [])
            for year, b in zip(years, bases)
        ):
            raise ResearchGap(
                "guidance_horizon",
                f"{label}: each guidance year requires an explicit disclosed horizon; later years must be assumptions",
            )
        if "historical_estimate" in bases and (
            not raw_curve.get("sample_periods")
            or not raw_curve.get("estimation_method")
        ):
            raise ResearchGap(
                "historical_basis",
                f"{label}: historical estimates require sample periods and estimation method",
            )

    segments = ctx.get("segments", [])
    if not segments or len({s.get("id") for s in segments}) != len(segments):
        raise ResearchGap("business_unresolved", "unique business segments required")
    selections = []
    for segment in segments:
        if not segment.get("id"):
            raise ResearchGap("business_unresolved", "segment id required")
        refs(segment.get("evidence_ids"), segment.get("id"))
        if any(
            sources[evidence[eid]["source_id"]].get("source_kind")
            in {"structured_financials", "market_data"}
            for eid in segment["evidence_ids"]
        ):
            raise ResearchGap(
                "business_source",
                "business models require primary report evidence, not provider financial or price data",
            )
        # Only evidence text is classified: no model id or ticker from the LLM is trusted.
        text = " ".join(evidence[eid]["quote"] for eid in segment["evidence_ids"])
        profiles = classify_business(text)
        if len(profiles) != 1:
            raise ResearchGap(
                "business_ambiguous",
                f"{segment['id']}: split business evidence into a single segment; candidates={profiles}",
            )
        profile = profiles[0]
        segment["profile"] = profile
        if segment.get("basis") != "proportionate":
            raise ResearchGap(
                "unsupported_basis",
                "segments must use disclosed proportionate ownership basis",
            )
        ownership = finite(segment.get("ownership"), "ownership")
        if not 0 < ownership <= 1:
            raise ResearchGap("invalid_ownership", segment["id"])
        for scenario in ("low", "base", "high"):
            paths = segment.get("paths", {}).get(scenario, {})
            expected = set(required_inputs(profile))
            if set(paths) != expected:
                raise ResearchGap(
                    "missing_input",
                    f"{segment['id']}/{scenario}: missing={sorted(expected - set(paths))}, unknown={sorted(set(paths) - expected)}",
                )
            for key, path in paths.items():
                curve(path, f"{segment['id']}/{scenario}/{key}")
                if path["unit"] != unit_for(key, profile):
                    raise ResearchGap(
                        "unit_mismatch",
                        f"{profile}/{key}: expected {unit_for(key, profile)}",
                    )
                signed = {
                    "working_capital_change",
                    "equity_allocation",
                    "investment_yield",
                    "insurance_liability_change",
                    "channel_inventory_change",
                    "reserve_additions",
                }
                if key not in signed and any(value < 0 for value in path["values"]):
                    raise ResearchGap(
                        "invalid_assumption", f"{key}: negative physical quantity/cost"
                    )
        if profile in {"nuclear", "coal_power", "hydro", "wind", "solar"}:
            iso_date(segment.get("commercial_date"), f"{segment['id']}/commercial_date")
            if segment.get("asset_granularity") not in {"unit", "project", "fleet"}:
                raise ResearchGap(
                    "missing_input",
                    "power assets require explicit unit/project/fleet granularity",
                )
        opening = segment.get("opening", {})
        finite(opening.get("equity"), f"{segment['id']}/opening/equity")
        if (
            profile in {"beverage", "appliances"}
            and finite(opening.get("channel_inventory"), "opening/channel_inventory")
            < 0
        ):
            raise ResearchGap(
                "channel_inventory", "opening channel inventory must be nonnegative"
            )
        for key in (
            {"earning_assets"}
            if profile == "bank"
            else {"investment_assets"}
            if profile.startswith("insurance_")
            else set()
        ):
            finite(opening.get(key), f"{segment['id']}/opening/{key}")
        selections.append(
            {
                "segment_id": segment["id"],
                "profile": profile,
                "model_id": f"{profile}:1",
                "evidence_ids": segment["evidence_ids"],
            }
        )
    for scenario in ("low", "base", "high"):
        finance = ctx.get("finance", {}).get(scenario, {})
        expected = {
            "new_debt",
            "debt_repayment",
            "equity_cash",
            "shares_issued",
            "buyback_cash",
            "shares_bought",
            "payout",
            "head_office_cost",
            "intersegment_revenue",
            "intersegment_cost",
            "intersegment_cashflow",
            "terminal_multiple",
        }
        if set(finance) != expected:
            raise ResearchGap(
                "missing_input",
                f"finance/{scenario}: missing={sorted(expected - set(finance))}, unknown={sorted(set(finance) - expected)}",
            )
        for key, path in finance.items():
            curve(path, f"finance/{scenario}/{key}")
            if path["unit"] != unit_for(key):
                raise ResearchGap(
                    "unit_mismatch", f"finance/{key}: expected {unit_for(key)}"
                )
    for key in ("cash", "debt", "equity", "shares", "other_net_assets"):
        finite(ctx.get("opening", {}).get(key), f"opening/{key}")
    refs(ctx.get("opening", {}).get("evidence_ids"), "opening balance sheet")
    if iso_date(ctx["opening"].get("date"), "opening/date") != as_of:
        raise ResearchGap(
            "opening_date",
            "opening balances must be dated at research as_of; bridge older disclosures explicitly",
        )
    if ctx["opening"].get("basis") not in {"actual", "estimate"} or not ctx[
        "opening"
    ].get("rationale"):
        raise ResearchGap(
            "opening_basis",
            "opening balances require actual/estimate basis and reconciliation rationale",
        )
    if ctx["opening"]["shares"] <= 0:
        raise ResearchGap("invalid_input", "positive opening shares required")
    if ctx.get("terminal_basis") != "sum_of_parts":
        raise ResearchGap("invalid_basis", "terminal_basis must be sum_of_parts")
    quote = ctx.get("quote", {})
    for key in ("price", "fx_quote_to_fin", "units_per_share"):
        if finite(quote.get(key), f"quote/{key}") <= 0:
            raise ResearchGap("invalid_quote", key)
    iso_date(quote.get("date"), "quote/date")
    if iso_date(quote["date"], "quote/date") > as_of:
        raise ResearchGap("future_quote", "quotation date is after research date")
    refs(quote.get("evidence_ids"), "quote")
    for tx in ctx.get("transactions", []):
        refs(tx.get("evidence_ids"), "transaction")
        if tx.get("status") not in {"closed", "pending"}:
            raise ResearchGap(
                "invalid_transaction", "explicit transaction status required"
            )
        if (
            tx.get("status") == "closed"
            and iso_date(tx.get("close_date"), "close_date") > as_of
        ):
            raise ResearchGap(
                "invalid_transaction", "closed transaction date is in the future"
            )
        if tx.get("status") == "closed" and not tx.get("opening_includes_transaction"):
            raise ResearchGap(
                "opening_reconciliation",
                "historical completed transaction must already be in opening balances",
            )
        if tx.get("status") == "pending":
            if tx.get("opening_includes_transaction"):
                raise ResearchGap(
                    "invalid_transaction",
                    "pending assets cannot already be in opening balances",
                )
            for key in ("low", "base", "high"):
                if (
                    iso_date(tx.get("scenario_dates", {}).get(key), f"{key}/close_date")
                    <= as_of
                ):
                    raise ResearchGap(
                        "invalid_transaction",
                        "pending scenario dates must be after research date",
                    )
        for name in ("listed_history", "asset_history", "pro_forma_history"):
            if name not in tx or not isinstance(tx[name], list):
                raise ResearchGap("missing_transaction_history", name)
            for observation in tx[name]:
                refs(observation.get("evidence_ids"), name)
                if not observation.get("period"):
                    raise ResearchGap(
                        "missing_transaction_history",
                        f"{name}: observation period missing",
                    )
        if not tx["asset_history"]:
            raise ResearchGap(
                "missing_transaction_history", "acquired asset audited history required"
            )
        for field in (
            "cash_consideration",
            "acquired_cash",
            "goodwill",
            "equity_consideration",
            "retained_earnings_effect",
            "assumed_debt",
            "acquired_net_assets",
            "purchase_shares",
            "placement_cash",
            "placement_shares",
        ):
            finite(tx.get(field), f"transaction/{field}")
        net_effect = (
            tx["acquired_cash"]
            + tx["acquired_net_assets"]
            + tx["goodwill"]
            - tx["assumed_debt"]
            - tx["cash_consideration"]
        )
        if not math.isclose(
            net_effect,
            tx["equity_consideration"] + tx["retained_earnings_effect"],
            rel_tol=1e-7,
            abs_tol=1e-5,
        ):
            raise ResearchGap(
                "transaction_reconciliation",
                "net acquired/disposed assets and consideration do not reconcile to equity and retained earnings",
            )
        if (
            tx["purchase_shares"] < 0
            or tx["placement_shares"] < 0
            or tx["placement_cash"] < 0
        ):
            raise ResearchGap(
                "invalid_transaction",
                "issued shares and placement proceeds must not be negative",
            )
        if (tx["purchase_shares"] > 0) != (tx["equity_consideration"] > 0):
            raise ResearchGap(
                "transaction_reconciliation",
                "issued purchase shares require explicit equity consideration",
            )
        placement = iso_date(tx.get("placement_date"), "placement_date")
        if (tx["placement_cash"] or tx["placement_shares"]) and (
            placement <= as_of
        ) != bool(tx.get("opening_includes_placement")):
            raise ResearchGap(
                "opening_reconciliation",
                "placement date and inclusion in opening balances disagree",
            )
        if tx.get("opening_includes_transaction") not in {True, False}:
            raise ResearchGap(
                "invalid_transaction",
                "state whether opening balances already include the transaction",
            )
    transaction_ids = [tx.get("id") for tx in ctx.get("transactions", [])]
    if any(not key for key in transaction_ids) or len(set(transaction_ids)) != len(
        transaction_ids
    ):
        raise ResearchGap(
            "invalid_transaction", "transaction ids must be nonempty and unique"
        )
    for segment in segments:
        if segment.get("transaction_id") and segment.get("transaction_role") not in {
            "acquired",
            "disposed",
        }:
            raise ResearchGap(
                "invalid_transaction",
                "linked segment must specify acquired or disposed",
            )
    ctx["model_selection"] = {
        "status": "ready",
        "segments": selections,
        "basis": "proportionate segment cash flows; parent-equivalent balance sheet",
    }
    return ctx
