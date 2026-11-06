"""Manual annual-report supplements for gaps the structured feeds cannot fill."""

from __future__ import annotations

import csv
from pathlib import Path

from ..models import FiscalYear
from ..util import parse_date


def load_manual_csv(path: Path) -> list[FiscalYear]:
    if not path.exists():
        return []
    rows: list[FiscalYear] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            period_end = parse_date(row.get("period_end"))
            if period_end is None:
                continue
            revenue = float(row["revenue"]) if row.get("revenue") else None
            net_income = float(row["net_income"]) if row.get("net_income") else None
            eps = float(row["eps"]) if row.get("eps") else None
            bvps = float(row["bvps"]) if row.get("bvps") else None
            dps = float(row["dps"]) if row.get("dps") else None
            roe = float(row["roe"]) if row.get("roe") else None
            shares = float(row["shares"]) if row.get("shares") else None
            source = row.get("source_url", "")
            note = row.get("source_note", "")
            rows.append(
                FiscalYear(
                    year=int(row["fiscal_year"]),
                    period_end=period_end,
                    currency=row.get("currency", "SGD"),
                    revenue=revenue,
                    net_income=net_income,
                    eps=eps,
                    bvps=bvps,
                    equity=(bvps * shares) if bvps and shares else None,
                    shares=shares,
                    dps=dps,
                    roe=roe,
                    payout=(dps / eps) if dps and eps else None,
                    sources={
                        "revenue": f"manual:{note}",
                        "net_income": f"manual:{note}",
                        "eps": f"manual:{note}",
                        "bvps": f"manual:{note}",
                        "dps": f"manual:{note}",
                        "roe": f"manual:{note}",
                        "shares": f"manual:{note}",
                    },
                    flags=[f"手动补充：{note}（{source}）"],
                )
            )
    return rows
