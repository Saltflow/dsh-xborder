"""One classification ledger drives cash normalization and trend eligibility."""
import csv
import re
from decimal import Decimal

# Auditable categories: only these nonrecurring types exclude adjacent ratios.
ADJUSTMENT_RULES = {
    "opening_cash": ("期初现金", True),
    "reserve_release": ("预留释放", False), "reserve_build": ("预留计提", False),
    "maintenance_capex": ("维护性资本支出", False), "working_capital": ("营运资金变动", False),
    "one_off_*": ("一次性项目", True), "unclassified": ("未拆分科目", False),
    "prior_available": ("前期可供分配", False),
}
CONFIDENCE_DOWNGRADE = {"medium": "low", "low": "very_low"}
LABELS = {"opening_cash": "期初现金(?:余额|调增|剔除)",
          "reserve_release": "(?:预留释放|释放预留)", "reserve_build": "(?:预留计提|计提预留)",
          "maintenance_capex": "维护性资本(?:性)?支出", "working_capital": "(?:营运资金(?:变动|变化)|应收和应付项目的变动)",
          "one_off_disposal": "处置收益", "one_off_subsidy": "补贴回收",
          "one_off_insurance": "保险赔偿", "prior_available": "前期可供分配金额"}
NUMBER = r"(-?\d[\d,]*(?:\.\d+)?)"


def classify(item):
    if item.get("classification_basis") in ("system_inferred", "assumption"):
        item = {**item, "inferred_category": item.get("inferred_category", item.get("category")),
                "category": "unclassified", "classification_status": "pending_verification"}
    category = item.get("category", "unclassified")
    key = "one_off_*" if category.startswith("one_off_") else category
    if key not in ADJUSTMENT_RULES:
        category = key = "unclassified"
    label, excludes = ADJUSTMENT_RULES[key]
    nonzero = item.get("amount") is None or Decimal(str(item["amount"])) != 0
    return {**item, "category": category, "category_label": label,
            "excludes_ratio": excludes and nonzero,
            "unclassified_adjustment": key == "unclassified" and nonzero}


def adjustment_items(detail):
    """Account for each adjustment row, including unknown labels and missing amounts."""
    if detail.get("adjustment_items"):
        return [classify(item) for item in detail["adjustment_items"]]
    text = re.split(r"注[：:]", detail.get("bridge") or "", maxsplit=1)[0]
    # Exclude profit/EBITDA and distribution totals, not adjustment rows.
    if "调增项" in text or "调减项" in text:
        text = re.split(r"调[增减]项", text, maxsplit=1)[1]
    text = text.split("本期可供分配金额", 1)[0]
    # Page headers may occur inside a wrapped label; their digits are not money.
    text = re.sub(r"[\u4e00-\u9fffA-Za-z]*\d{4}年第[1-4]季度报告(?:第\d+页共\d+页|\d+)", "", text)
    source = detail.get("bridge_source") or detail.get("source")
    items = []
    rows = re.split(r"调[增减]项|(?<![\d.,])\d+[.、-](?=[\u4e00-\u9fff])|[\n；;]", text)
    for row in rows:
        matches = list(re.finditer(r"([^\d]+?)" + NUMBER, row))
        for match in matches:
            label, value = match.group(1).strip(" -：:"), match.group(2).replace(",", "")
            if not re.search(r"[\u4e00-\u9fff]", label):
                continue
            category, basis = "unclassified", "未识别或聚合披露，不能按示例词拆分"
            if not re.search(r"其他|其它|调整项", label):
                if "未来合理相关支出预留" in label:
                    category = "reserve_release" if Decimal(value) >= 0 else "reserve_build"
                    basis = "预留项目净额按调增/调减方向分类，未拆分其维护及费用构成"
                else:
                    category = next((key for key, pattern in LABELS.items()
                                     if re.fullmatch(pattern + r"[：:、\s]*", label)), "unclassified")
                    if category != "unclassified":
                        basis = "独立科目及金额"
            items.append({"category": category, "amount": value, "label": match.group(0).strip(),
                          "source": source, "classification_basis": basis})
        if not matches and re.search(r"[\u4e00-\u9fff]", row) and not row.rstrip().endswith("--"):
            items.append({"category": "unclassified", "amount": None, "label": row.strip(),
                          "source": source, "classification_basis": "调整行金额未解析，待核"})
    return [classify(item) for item in items]


def adjustment_coverage(items):
    """Coverage of monetary/pending rows; '--' empty cells are not monetary rows."""
    total = len(items)
    identified = sum(item["category"] != "unclassified" and item.get("amount") is not None for item in items)
    return {"total_rows": total, "classified_rows": identified, "unclassified_rows": total - identified,
            "ratio": identified / total if total else None}


def sourced_classifications(code, detail, as_of):
    """Exact source/period/amount matching; observations are frozen in calculation evidence."""
    from .config import MANUAL_DIR
    items = adjustment_items(detail)
    path = MANUAL_DIR / "reit_adjustment_classifications.csv"
    if not path.exists():
        return items
    with path.open(encoding="utf-8", newline="") as stream:
        records = list(csv.DictReader(stream))
    for record in records:
        if record["code"] != code or record["period_end"] != detail["end"] or record["known_on"] > as_of:
            continue
        for index, item in enumerate(items):
            if (item["category"] == "unclassified" and (item.get("source") or {}).get("url") == record["source_url"]
                    and item.get("amount") is not None and Decimal(str(item["amount"])) == Decimal(record["amount"])):
                items[index] = classify({**item, "category": record["category"],
                    "classification_basis": record["basis"], "classification_note": record["note"],
                    "classification_known_on": record["known_on"]})
    return items
