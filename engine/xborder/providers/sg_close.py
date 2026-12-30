
"""TEK passes a completed official bar, never a live tick or a synthetic close."""
import json
import os
from datetime import datetime

from ..ah_quotes import sgx_receipt
from ..cache import DataUnavailable


def verified(symbol, record):
    try:
        receipt = sgx_receipt(symbol, record["row"], record["cutoff"], record["retrieved"])
        stamp = datetime.fromisoformat(receipt["cutoff"])
        if receipt == record and stamp.weekday() < 5:
            return receipt
    except (ValueError, TypeError, KeyError, OverflowError):
        pass
    raise DataUnavailable("SGX 收盘凭据与柜台、日期、价格或来源不符")


def supplied(symbol):
    raw = os.getenv("XBORDER_SGX_CLOSE")
    if raw is not None:
        return verified(symbol, json.loads(raw))


def close_label(receipt):
    return ("SGX 官方收市快照（历史日线尚未更新，已核昨收）"
            if receipt["row"].get("timestamp_kind") == "delayed_market_snapshot"
            else "SGX 官方日线收盘")
