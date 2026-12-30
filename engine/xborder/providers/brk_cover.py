"""BRK.B valuation uses same-day Class A and B counts and SEC economic rights."""
import hashlib
import json
import re
from datetime import date

from lxml import etree

from ..cache import DataUnavailable, sec_user_agent
from .us import SEC_SUBMISSIONS

CIK = "0001067983"
FIELD = "dei:EntityCommonStockSharesOutstanding"
CONVERSION = "brka:NumberOfSharesObtainableFromConvertingOneShareFromOneClassToAnotherClass"
# SEC split announcement, independently confirmed by 2026 Q3 10-Q Note 18.
SPLIT = dict(effective_from="2010-01-21", b_per_a=1500,
             url="https://www.sec.gov/Archives/edgar/data/1067983/000115752310000241/a6150737ex99_1.htm",
             sha256="164966cc4a48a65164ac993a6148f7ac4b6fbe2427a77c60fc2a52b50c48a01e")
MAX_AGE_DAYS = 45  # Retain the existing official share observation limit (share_bridge.select).
NS = {"ix": "http://www.xbrl.org/2013/inlineXBRL", "x": "http://www.xbrl.org/2003/instance",
      "d": "http://xbrl.org/2006/xbrldi", "h": "http://www.w3.org/1999/xhtml"}
MONTHS = "January February March April May June July August September October November December".split()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _text(node):
    return " ".join("".join(node.itertext()).split())


def _english(iso):
    require(iso, "缺少封面日期")
    day = date.fromisoformat(iso)
    return f"{MONTHS[day.month - 1]} {day.day}, {day.year}"


def parse_cover(body, form, period, *, with_rights=False):
    root = etree.fromstring(body, parser=etree.XMLParser(resolve_entities=False, no_network=True))

    def one(nodes):
        require(len(nodes) == 1, "SEC 封面字段缺失或不唯一")
        return nodes[0]

    def facts(name):
        return root.findall(f".//ix:nonNumeric[@name='dei:{name}']", NS)

    def context(fact, letter):
        ctx = one(root.xpath("//x:context[@id=$ref]", namespaces=NS, ref=fact.get("contextRef")))
        require(ctx.findtext("x:entity/x:identifier", namespaces=NS) == CIK, "封面 CIK 冲突")
        member = one(ctx.findall("x:entity/x:segment/d:explicitMember", NS))
        require(member.get("dimension") == "us-gaap:StatementClassOfStockAxis"
                and member.text == f"us-gaap:CommonClass{letter}Member", "封面股类与行标签不一致")
        return ctx

    for name, expected in (("EntityCentralIndexKey", CIK), ("DocumentType", form),
                           ("DocumentPeriodEndDate", _english(period))):
        require(_text(one(facts(name))) == expected, f"SEC 封面 {name} 与申报记录冲突")
    symbol = one([f for f in facts("TradingSymbol") if _text(f) == "BRK.B"])
    context(symbol, "B")
    for name, expected in (("Security12bTitle", "Class B Common Stock"),
                           ("SecurityExchangeName", "New York Stock Exchange")):
        field = one([f for f in facts(name) if f.get("contextRef") == symbol.get("contextRef")])
        require(_text(field) == expected, "BRK.B 证券名称或交易所不符")

    classes, lines, dates = {}, {}, set()
    for fact in root.findall(f".//ix:nonFraction[@name='{FIELD}']", NS):
        row = one(fact.xpath("ancestor::h:tr[1]", namespaces=NS))
        line, number = _text(row), _text(fact)
        letter = one(re.findall(r"\bClass ([AB])\b", line))
        ctx = context(fact, letter)
        observed = one(ctx.findall("x:period/x:instant", NS)).text
        stamp = _english(observed)
        unit = one(root.xpath("//x:unit[@id=$ref]", namespaces=NS, ref=fact.get("unitRef")))
        require(len(unit) == 1 and unit.findtext("x:measure", namespaces=NS) == "xbrli:shares"
                and fact.get("format") == "ixt:num-dot-decimal" and not fact.get("{http://www.w3.org/2001/XMLSchema-instance}nil")
                and fact.get("decimals") == "INF" and fact.get("scale", "0") == "0"
                and not fact.get("sign") and re.fullmatch(r"[1-9]\d{0,2}(,\d{3})*", number),
                "股数单位、精度或数值不符")
        if form == "10-Q":
            heading = one(row.xpath("ancestor::h:table[1]/preceding-sibling::*[1]", namespaces=NS))
            require(_text(heading) == f"Number of shares of common stock outstanding as of {stamp}:"
                    and line == f"Class {letter} — {number} shares", "10-Q 股类、原文或日期不符")
        else:
            require(re.fullmatch(rf"{stamp}—Class {letter} common stock, \$[\d.]+ par value {number} shares",
                                 line), "10-K 股类、原文或日期不符")
        require(letter not in classes, "重复股类")
        classes[letter], lines[letter] = int(number.replace(",", "")), line
        dates.add(observed)
    require(set(classes) == {"A", "B"} and len(dates) == 1, "缺少同日 A/B 类发行在外股数")
    result = dict(classes=classes, raw_lines=lines, record_period=dates.pop())
    if not with_rights:
        return result

    # The conversion fact also occurs in the EPS note. Every occurrence must agree.
    ratios = []
    for fact in root.findall(f".//ix:nonFraction[@name='{CONVERSION}']", NS):
        ctx = context(fact, "B")
        unit = one(root.xpath("//x:unit[@id=$ref]", namespaces=NS, ref=fact.get("unitRef")))
        require(one(ctx.findall("x:period/x:instant", NS)).text == period
                and len(unit) == 1 and unit.findtext("x:measure", namespaces=NS) == "xbrli:shares"
                and not fact.get("{http://www.w3.org/2001/XMLSchema-instance}nil")
                and fact.get("decimals") == "INF" and fact.get("scale", "0") == "0"
                and not fact.get("sign") and fact.get("format") == "ixt:num-dot-decimal"
                and re.fullmatch(r"[1-9]\d{0,2}(,\d{3})*", _text(fact)),
                "Class B 转换比例的期间、单位或精度冲突")
        ratios.append(int(_text(fact).replace(",", "")))
    text = " ".join(" ".join(root.itertext()).split())
    rights = re.findall(r"Class B common stock possesses dividend and distribution rights "
                        r"equal to one-fifteen-hundredth \(1/(\d{1,3}(?:,\d{3})*)\) of such rights of Class A common stock", text)
    require(ratios and len(rights) == 1, "缺少或无法唯一确认转换比例及经济分配权")
    headings = re.findall(r"(?:Note (\d+)\.|\((\d+)\)) Common stock\b",
                          text.split("Class B common stock possesses dividend")[0])
    require(headings, "未找到普通股权利附注")
    result["ratio"] = dict(conversion_b_per_a=one(list(set(ratios))),
                           distribution_b_per_a=int(rights[0].replace(",", "")),
                           note=int("".join(headings[-1])), field=CONVERSION, split=dict(SPLIT))
    return result


def _latest(submission):
    exchanges = [exchange for ticker, exchange in zip(submission["tickers"], submission["exchanges"], strict=True)
                 if ticker == "BRK-B"]
    require(submission["cik"] == CIK and exchanges == ["NYSE"], "SEC 发行人或上市身份冲突")
    recent = submission["filings"]["recent"]
    rows = [(date.fromisoformat(recent["filingDate"][i]), i) for i, form in enumerate(recent["form"])
            if form in ("10-Q", "10-K", "10-Q/A", "10-K/A")]
    require(rows, "SEC 缺少 10-Q/10-K")
    filed, i = max(rows)
    require(recent["form"][i] in ("10-Q", "10-K"), "最新定期申报为修订件，未回退原封面")
    require(sum(day == filed for day, _ in rows) == 1, "同日申报不唯一")
    accession, document = recent["accessionNumber"][i], recent["primaryDocument"][i]
    require(re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession)
            and re.fullmatch(r"[\w-]+\.html?", document), "SEC 申报编号或主文档无效")
    url = f"https://www.sec.gov/Archives/edgar/data/{int(CIK)}/{accession.replace('-', '')}/{document}"
    return dict(form=recent["form"][i], filed=filed.isoformat(), accession=accession,
                period=recent["reportDate"][i], url=url)


def _identity(company):
    identity = company.identity_metadata
    listing = identity["listing"]
    require(company.key == company.sec_ticker == company.yahoo == listing["ticker"] == "BRK-B"
            and company.market == "US" and identity["cik"] == CIK
            and company.exchange == listing["exchange"] == "NYSE"
            and listing["share_class"] in ("Class B Shares", "Class B")
            and company.price_currency == company.financial_currency == listing["quote_currency"] == "USD",
            "BRK-B 发行人、Class B、NYSE 或 USD 身份冲突")
    require(not any(r.get("stale") or r.get("refresh_failed") for r in identity["sources"]),
            "BRK-B 身份来源过期或刷新失败")


def _receipt(response):
    return dict(url=response.url, retrieved_at=response.retrieved_at, from_cache=response.from_cache,
                cache_sha256=response.sha256, stale=response.stale, refresh_failed=response.refresh_failed)


def _check_dates(evidence, quote, fixed=False):
    observed = date.fromisoformat(evidence["record_period"])
    require(date.fromisoformat(evidence["period"]) <= observed <= date.fromisoformat(evidence["filed"]) <= quote,
            "SEC 报告期、观察日、申报日或报价日顺序不符")
    evidence.update(age_days=(quote - observed).days, max_age_days=MAX_AGE_DAYS)
    require(fixed or evidence["age_days"] <= MAX_AGE_DAYS, f"封面股数距报价日超过 {MAX_AGE_DAYS} 天，已过期")


def equivalent_shares(evidence, quote, *, fixed=False):
    """Validate the frozen inputs too. No provider reads on replay."""
    _check_dates(evidence, quote, fixed)
    accession = evidence["accession"]
    prefix = f"https://www.sec.gov/Archives/edgar/data/{int(CIK)}/{accession.replace('-', '')}/"
    require(re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession) and evidence["url"].startswith(prefix)
            and evidence["quote_date"] == quote.isoformat() and evidence["cik"] == CIK
            and str(evidence["companyfacts"]["cik"]).zfill(10) == CIK
            and evidence["share_class"] == "B" and evidence["field"] == FIELD
            and evidence["form"] in ("10-Q", "10-K")
            and not evidence["stale"] and not evidence["refresh_failed"]
            and re.fullmatch("[a-f0-9]{64}", evidence["sha256"]),
            "Class B 封面来源、日期或身份冲突")
    for origin in (evidence["companyfacts"], evidence["submissions"]):
        require(not origin["stale"] and not origin["refresh_failed"], "封面依据过期或刷新失败")
    ratio = evidence["ratio"]
    n = ratio["conversion_b_per_a"]
    require(ratio["field"] == CONVERSION and ratio["split"] == SPLIT
            and type(n) is int and n == ratio["distribution_b_per_a"] == SPLIT["b_per_a"]
            and ratio["effective_from"] == SPLIT["effective_from"] <= evidence["record_period"]
            and ratio["source"] == evidence["url"] and ratio["note"] > 0,
            "转换比例与分配权、来源或生效日期冲突")
    a, b = evidence["classes"]["A"], evidence["classes"]["B"]
    require(all(type(v) is int and v > 0 for v in (a, b)), "缺少有效的 Class A/B 股数")
    return b + a * n


def _disclosure(evidence):
    a, b = evidence["classes"]["A"], evidence["classes"]["B"]
    ratio, total = evidence["ratio"], evidence["value"]
    return (f"SEC {evidence['form']}（{evidence['filed']} 申报）封面 {evidence['record_period']} "
            f"Class A {a:,} 股、Class B {b:,} 股，按附注 {ratio['note']} 的 1 A = {ratio['conversion_b_per_a']:,} B"
            f"（{ratio['effective_from']} 起）折算为 Class B 等价权益 {total:,} 股。投票权比例不用于估值。"
            f"观察日距报价日 {evidence['quote_date']} 共 {evidence['age_days']} 天，上限 {MAX_AGE_DAYS} 天。"
            f"集团价值不变时，相对折算前分母，每股值下降 {1-b/total:.2%}（分母敏感性）。")


def check_frozen(history, evidence):
    _identity(history.company)
    require(evidence["status"] == "ok" and history.current_shares == evidence["value"]
            == evidence["equivalent_b"] == equivalent_shares(evidence, history.current_price_date)
            and evidence["per_share_factor"] == evidence["classes"]["B"] / history.current_shares
            and evidence["disclosure"] == _disclosure(evidence),
            "Class B 等价股本与同日封面不符")


def apply(history, cache, chart):
    evidence = dict(field=FIELD, source="SEC EDGAR BRK-B 双类股封面与权利附注", authority="reported_input",
                    cik=CIK, share_class="B", quote_date=str(history.current_price_date))
    history.current_shares = None
    for key in ("current_shares", "shares_as_of"):
        history.source_notes.pop(key, None)
    try:
        _identity(history.company)
        check = json.loads(history.source_notes["brk_companyfacts"])
        evidence["companyfacts"] = check
        require(str(check["cik"]).zfill(10) == CIK and not check["stale"] and not check["refresh_failed"],
                "SEC companyfacts 发行人冲突、来源过期或刷新失败")
        require(chart.currency == "USD" and chart.symbol == "BRK-B" and isinstance(chart.current_date, date)
                and chart.current_date == history.current_price_date, "BRK-B 行情身份、日期或币种冲突")
        submission = cache.get_json(SEC_SUBMISSIONS.format(cik=CIK), sec=True)
        evidence["submissions"] = _receipt(submission)
        require(not submission.stale and not submission.refresh_failed, "SEC 申报清单过期或刷新失败")
        evidence.update(_latest(submission.payload))
        evidence["source"] += f" {evidence['form']} {evidence['accession']} {evidence['url']}"
        cover = cache.get_text(evidence["url"], headers={"User-Agent": sec_user_agent()})
        require(cover.url == evidence["url"], "SEC 封面与最新申报地址冲突")
        evidence.update(_receipt(cover))
        require(not cover.stale and not cover.refresh_failed, "SEC 封面过期或刷新失败")
        # EDGAR ASCII primary documents round-trip byte for byte. Never hash a cache envelope as HTML.
        body = cover.payload.encode("ascii")
        evidence["sha256"] = hashlib.sha256(body).hexdigest()
        evidence.update(parse_cover(body, evidence["form"], evidence["period"], with_rights=True))
        evidence["ratio"].update(source=evidence["url"], effective_from=SPLIT["effective_from"])
        total = equivalent_shares(evidence, history.current_price_date, fixed=True)
        if evidence["age_days"] > MAX_AGE_DAYS:
            # The current-share gate remains closed. Retain the SEC observation
            # for the separately labelled fixed-denominator reference only.
            evidence.update(fixed_observation=total)
        _check_dates(evidence, history.current_price_date)
        evidence.update(value=total, status="ok")
        total = evidence["value"]
        evidence.update(per_share_factor=evidence["classes"]["B"] / total, equivalent_b=total)
        evidence["disclosure"] = _disclosure(evidence)
        history.current_shares = total
        history.source_notes.update(current_shares=str(history.current_shares), shares_as_of=evidence["record_period"])
    except (DataUnavailable, ValueError, TypeError, KeyError, IndexError, SyntaxError) as exc:
        history.current_shares = None
        evidence.update(status="rejected", reason=f"BRK-B 封面股数未通过核验（{exc}）",
                        disclosure=f"BRK-B 封面核验失败（{exc}），未采用历史股数、加权平均或换算值，已暂停估价。")
    history.source_notes["current_shares_evidence"] = json.dumps(evidence, ensure_ascii=False)
