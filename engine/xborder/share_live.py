"""Live repository integration only; saved snapshots never acquire new evidence."""
import json
from datetime import timedelta

from .cache import DataUnavailable
from .share_source import acquire
from .share_bridge import manual_receipt, RECEIPTS


def apply(history, provider):
    company, notes = history.company, history.source_notes
    if company.market not in {"A", "HK"}:
        return
    evidence = json.loads(notes.get("share_bridge_evidence") or "{}")
    if not evidence and not company.dual_listing:
        return  # No confirmed A/H pairing; never infer one from sector/model.
    try:
        if not evidence:
            h = (company.dual_listing if company.market == "A" else company.key).split(".")[0].zfill(5)
            h_notes = provider._hk_share_notes(company, h)
            evidence = json.loads(h_notes.get("share_bridge_evidence") or "{}")
            if not evidence:
                raise DataUnavailable("已确认A/H发行人缺可核实的H侧身份/股数证据")
        identities = evidence.get("identity_records") or []
        if len(identities) != 1 or not evidence.get("observations"):
            raise DataUnavailable(evidence.get("reason") or "缺结构化发行人或A侧股数证据")
        # Shared canonical A/H histories reuse one acquisition, selected again at each quote date.
        prior = evidence.get("automatic")
        automatic = prior if prior and prior.get("quote_date") == history.current_price_date.isoformat() else acquire(provider.cache, identities[0], history.current_price_date)
        automatic["quote_date"] = history.current_price_date.isoformat()
        if automatic["status"] == "collected":
            evidence.update(status="collected", official=automatic["official"], reason=automatic["reason"])
        else:
            receipt = {}
            if automatic.get("trigger") == "technical" and not automatic.get("latest_discovered"):
                try:
                    receipt = manual_receipt(identities[0]["STR_CODEH"])
                    evidence.update(manual_official=receipt, manual_registry=str(RECEIPTS))
                except (OSError, ValueError, KeyError) as error:
                    automatic["manual_rejection"] = str(error)
            previous_month = (history.current_price_date.replace(day=1) - timedelta(days=1)).isoformat()
            # Conservative fallback: a current completed-month manual receipt only. It cannot cure identity/source gates.
            allowed = (automatic.get("trigger") == "technical" and not automatic.get("latest_discovered")
                       and receipt.get("observed_at") == previous_month and not receipt.get("events"))
            if allowed:
                automatic.update(status="collected", mode="manual_fallback", official=receipt,
                                 fallback_reason=automatic["reason"], reason="自动取证失败、采用人工核验回执")
                evidence.update(status="collected", official=receipt, reason=automatic["reason"])
            else:
                evidence.update(status="rejected", reason=automatic["reason"])
        evidence["automatic"] = automatic
    except (DataUnavailable, ValueError, KeyError, TypeError) as error:
        evidence.update(status="rejected", reason=f"A/H自动股份证据不可用：{error}",
                        automatic=dict(status="rejected", reason=str(error), trigger="identity_or_source_failed"))
    notes["share_live_required"] = "true"
    notes["share_bridge_evidence"] = json.dumps(evidence, ensure_ascii=False)
