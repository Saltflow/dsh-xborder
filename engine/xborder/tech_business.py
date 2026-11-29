"""Source-text operating-mode inference, independent of security identity."""
import re

RULES = {
    "fabless": r"fabless|无晶圆厂|無晶圓廠|晶圆制造.{0,8}委外|委托.{0,12}晶圆.{0,5}制造",
    "manufacturing": r"自建.{0,8}产线|生产基地|量产基地|生产制造|一体化.{0,8}制造",
    "design_chain": r"研发.{0,12}设计.{0,12}销售|设计.{0,12}研发.{0,12}销售",
}


def classify(fields):
    evidence = []
    for field, text in fields.items():
        for rule, pattern in RULES.items():
            for match in re.finditer(pattern, str(text or ""), re.I):
                evidence.append(dict(field=field, rule=rule, text=match.group()))
    hits = {e["rule"] for e in evidence}
    main = str(fields.get("MAIN_BUSINESS") or fields.get("MAINBUSINESS") or "")
    if {"fabless", "manufacturing"} <= hits:
        mode, basis = "unknown", "自建制造与无晶圆厂证据冲突，可能为混业，需复核"
    elif "fabless" in hits:
        mode, basis = "fabless", "明确无晶圆厂/委外表述"
    elif "manufacturing" in hits:
        mode, basis = "manufacturing", "自建/生产制造表述"
    elif "design_chain" in hits and re.search(r"芯片|处理器|GPU|集成电路", main, re.I) and not re.search(r"生产|制造", main):
        mode, basis = "fabless", "主营设计销售链推断；未明确披露委外，条件分类需复核"
    elif re.search(r"研发.{0,10}生产.{0,10}销售|设计.{0,10}生产.{0,10}销售", main):
        mode, basis = "manufacturing", "主营生产环节推断；自建与外包比例未披露"
        evidence.append(dict(field="MAIN_BUSINESS", rule="production_chain", text=main))
    else:
        mode, basis = "unknown", "模式未识别，资本口径可能失真"
    return dict(mode=mode, basis=basis, evidence=evidence, source_fields=fields,
                source="Eastmoney RPT_F10_BASIC_ORGINFO", inferred="推断" in basis,
                capex_split="维护性/扩张性资本开支拆分缺失；仅有总额，不虚构比例")
