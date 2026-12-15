"""Strict official share-table parsing. All counts distinguish gross, treasury and net."""
import calendar
import re
from datetime import datetime, timedelta

VERSION = "hkex-share-tables-4 / 2026-12-14"


class ShareEvidenceError(ValueError):
    def __init__(self, reason, kind="ambiguous"):
        super().__init__(reason)
        self.kind = kind


def require(condition, reason, kind="ambiguous"):
    if not condition:
        raise ShareEvidenceError(reason, kind)


def english_date(value):
    return datetime.strptime(value.strip(), "%d %B %Y").date()


def normalized(value):
    return re.sub(r"[^a-z0-9]", "", value.lower())


def completion(pages, identity):
    """Narrow completed-placing grammar; unsupported events fail closed, never match by date alone."""
    text = re.sub(r"\s+", " ", " ".join(pages))
    require(identity.get("ORG_NAME_EN") and normalized(identity["ORG_NAME_EN"]) in normalized(text),
            "完成公告发行人名称不符", "conflict")
    code = identity["STR_CODEH"].split(".")[0]
    require(re.search(r"Stock Code:\s*" + code + r"\b", text, re.I), "完成公告H代码不符", "conflict")
    kinds = set(re.findall(r"COMPLETION OF PLACING OF NEW ([AH]) SHARES", text))
    require(len(kinds) == 1, "完成公告缺唯一股份类别或不支持的事件类型", "conflict")
    kind = kinds.pop()
    dates = re.findall(r"took place on (\d+ \w+ \d{4})", text)
    require(len(dates) == 1, "完成公告缺唯一实际完成日", "conflict")
    n = r"(\d[\d,]*)"
    matches = re.findall(r"number of total issued ([AH]) Shares has increased from " + n + r" [AH] Shares to " + n + r" [AH] Shares", text)
    require(len(matches) == 1 and matches[0][0] == kind, "完成公告类别/变动前后股数缺失或歧义", "conflict")
    before, after = [int(v.replace(',', '')) for v in matches[0][1:]]
    issued = re.findall(r"a total of " + n + r" Placing Shares have been successfully placed", text)
    require(len(issued) == 1 and after > before and int(issued[0].replace(',', '')) == after-before,
            "完成公告实际配售数量与前后股份差额不一致", "conflict")
    other = 'A' if kind == 'H' else 'H'
    unchanged = re.findall(r"number of " + other + r" Shares remains unchanged at " + n + r" " + other + r" Shares", text)
    require(len(unchanged) == 1, "完成公告另一股份类别的未变动证据缺失", "conflict")
    total = re.findall(r"number of total issued Shares of the Company has increased from " + n + r" Shares to " + n + r" Shares", text)
    other_count = int(unchanged[0].replace(',', ''))
    require(len(total) == 1 and tuple(int(v.replace(',', '')) for v in total[0]) == (before+other_count,after+other_count),
            "完成公告总额与类别前后数量不符", "conflict")
    return dict(kind=kind, direction="increase", before=before, after=after, delta=after-before,
                unchanged={other:other_count}, observed_at=english_date(dates[0]).isoformat(),
                pages=list(range(1,len(pages)+1)), raw_pages={str(i):p for i,p in enumerate(pages,1)},
                parser_version=VERSION, template="Completed placing with reconciled issued counts")


def link_completions(notices, events, monthly):
    used = set()
    for notice in notices:
        matches = []
        for i,event in enumerate(events):
            k = notice['kind']; start=event['opening'].get(k); end=event['counts'].get(k)
            if event['observed_at'] != notice['observed_at'] or not start or not end:
                continue
            if (start['issued'],end['issued']) == (notice['before'],notice['after']) and end['net']-start['net'] == notice['delta'] and end['treasury']==start['treasury']:
                matches.append(i)
        require(len(matches)==1 and matches[0] not in used,
                "完成公告与翌日披露无法逐事件唯一关联：需同类别、事件日、方向及前后数量一致", "conflict")
        index=matches[0];used.add(index)
        for other,count in notice['unchanged'].items():
            before = monthly['counts'][other]['issued']
            require(before == count and all(e['counts'].get(other, {}).get('issued',count) == count
                    for e in events if e['observed_at'] <= notice['observed_at']),
                    "完成公告未变动类别与月报/同期变动表不一致", "conflict")
        notice['matched_event_url']=events[index]['source_url']


def triple(values):
    net, treasury, gross = [int(v.replace(",", "")) for v in values]
    require(net > 0 and treasury >= 0 and gross == net + treasury,
            "官方已发行/库存/净股数不满足总额=净额+库存")
    return dict(issued=gross, treasury=treasury, net=net)


def parse(pages, identity, event=False):
    """Parse labelled English forms, never the authorised/registered-capital table."""
    text = "\n".join(pages)
    require(len(text.strip()) > 100, "扫描件或缺可抽取文字；未使用OCR", "scanned")
    name = identity.get("ORG_NAME_EN")
    require(name and normalized(name) in normalized(text), "官方公司名与结构化法定英文名不符", "identity")
    if not event and "FF301" in text and "II. Movements in Issued Shares" in text:
        return legacy_monthly(pages, identity)
    h = identity["STR_CODEH"].split(".")[0]
    require(re.search(r"Stock code:\s*" + h + r"\b", text), "官方H代码缺失或不符", "identity")
    submitted = re.search(r"Submission date:\s*(\d+ \w+ \d{4})", text)
    require(submitted, "缺提交日期或不支持的官方模板")
    submitted = english_date(submitted[1])
    if event:
        require("Share Capital Movement" in text, "不支持的翌日披露模板")
        observed = None
    else:
        month = re.search(r"Monthly balance of (\w+) (\d{4})", text)
        require(month, "缺月报观察月份或不支持的官方模板")
        first = datetime.strptime(" ".join(month.groups()), "%B %Y").date()
        observed = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    classes, opening, used, active, classification, excluded = {}, {}, [], None, {}, []
    number = r"(\d[\d,]*)"
    for n, page in enumerate(pages, 1):
        flat=re.sub(r'\s+',' ',page)
        require(active!='P' or 'Type of shares' not in page,'优先股尚缺已发行/库存表，不能切换类别')
        types = re.findall(r"Type of shares\s+Class ([A-Z])\b", page)
        require(len(types) <= 1, "同页出现多个股份类别，不能确定表格归属")
        if types:
            active = types[0]
            require(active in {"A", "H"}, "不支持的普通股以外或额外股份类别")
        elif re.search(r'Class of shares\s+Preference shares\s+Type of shares\s+Not applicable',page):
            active='P';excluded.append(dict(legal_class='Preference shares',class_page=n,status='pending'))
            used.append(n)
        elif re.search(r"Type of shares\s+Not applicable", page):
            labels = re.findall(r'Shares listed on (SEHK|Shanghai Stock Exchange) \("(Hong Kong Shares|RMB Shares)"\)', page)
            if not labels:
                # Movement forms skip authorised capital (A) and start at issued shares (B).
                # HKEX 2026121400899 pp.1–2. Require the listed stock code as well as
                # the class header, issuer and exchange, never infer from "Not applicable".
                movement = re.findall(
                    r"Stock code \(if listed\) (\d{5}) Listed on the exchange Yes "
                    r"Description Hong Kong Shares B\. Issued shares and / or treasury shares", flat)
                if event and movement == [h] and flat.count("Listed on the exchange") == 1:
                    labels=[('SEHK','Hong Kong Shares')]
                elif re.search(r'Listed on the exchange\s+Yes\s+Description\s+Hong Kong Shares\s+A\.',flat):
                    labels=[('SEHK','Hong Kong Shares')]
                elif re.search(r'Listed on the exchange\s+No\s+Description\s+The common shares of the Company listed on the Science and Technology Innovation Board of the Shanghai Stock Exchange, which are subscribed in RMB by investors in the PRC\.',flat):
                    labels=[('Shanghai Stock Exchange','RMB Shares')]
            require(len(labels) == 1, "市场标签缺失或歧义，不能将Not applicable猜作A/H")
            market, label = labels[0]
            active = {('SEHK', 'Hong Kong Shares'): 'H', ('Shanghai Stock Exchange', 'RMB Shares'): 'A'}.get((market, label))
            require(active, "市场与股份描述不一致", "conflict")
            expected = identity.get('STR_CODE' + active, '').split('.')[0]
            codes = re.findall(r'(\d{5,6})\s*\|\s*Ordinary shares', page)
            require(expected and codes and set(codes) == {expected}, "市场分类证券代码缺失或不符", "identity")
            require(re.search(r'Class of shares\s+Ordinary shares', page), "原法律类别缺失")
            classification[active] = dict(legal_class='Ordinary shares', legal_type='Not applicable',
                market=market, description=label, code=expected, page=n, mapping='上市市场映射；不改写法律类别')
            used.append(n)
        elif 'Type of shares' in page:
            raise ShareEvidenceError("股份类别缺失或不支持，未沿用上一类别")
        if "Number of treasury" not in flat or "Number of issued shares (excluding treasury" not in flat:
            continue
        if active=='P':
            closes=re.findall(r'Closing balance\s+'+number+r'\s+'+number+r'\s+'+number,page)
            starts=re.findall(r'Opening balance\s+'+number+r'\s+'+number+r'\s+'+number,page)
            require(len(closes)==len(starts)==1 and all(int(v.replace(',',''))==0 for v in (*starts[0],*closes[0])),
                    '优先股已发行/库存不是明确零或表格歧义；不能当普通股忽略','conflict')
            excluded[-1].update(status='zero_issued_verified',issued=0,treasury=0,net=0,balance_page=n,
                reason='优先股期初期末已发行及库存均为零；授权股本不计入普通股分母')
            used.append(n);active=None
            continue
        require(active in {"A", "H"}, "已发行表无法确定A/H类别")
        closes = re.findall(r"Closing balance\s+" + number + r"\s+" + number + r"\s+" + number, page)
        require(len(closes) == 1 and active not in classes, "已发行期末表缺失、重复或歧义")
        classes[active] = triple(closes[0])
        used.append(n)
        if event:
            start = re.search(r"Opening balance\s+Closing balance as at (\d+ \w+ \d{4})\s+"
                              + number + r"\s+" + number + r"\s+" + number, page)
            dates = re.findall(r"(?:^|\n)(\d+ \w+ \d{4})\s+Opening balance", page)
            require(start and len(dates) == 1, "翌日披露缺明确期初股数或变动日期")
            stamp = english_date(dates[0])
            require(observed in (None, stamp), "同份翌日披露包含不同事件日，需逐事件证据")
            observed = stamp
            opening[active] = dict(**triple(start.groups()[1:]), as_of=english_date(start[1]).isoformat())
    require(active!='P', '优先股缺已发行/库存表，不能仅凭授权股本排除')
    require(classes and (event or set(classes) == {"A", "H"}), "月报缺A/H已发行或库存股表")
    require(observed and observed <= submitted, "观察日未知或晚于提交日")
    return dict(observed_at=observed.isoformat(), submitted_at=submitted.isoformat(),
                counts=classes, opening=opening, pages=used, parser_version=VERSION,
                template="Share Capital Movement" if event else "Monthly Confirmation",
                issuer_name=name, h_listing=identity["STR_CODEH"], classification=classification, excluded_classes=excluded,
                raw_pages={str(n): pages[n-1] for n in used})


def conversion(pages, identity):
    """Chinese cumulative convertible conversion notice; no ownership-table counts inferred."""
    text = re.sub(r'\s+', '', ''.join(pages))
    require(identity.get('ORG_NAME') and identity['ORG_NAME'] in text, '转股公告法定名称不符', 'identity')
    require(identity.get('ORG_NAME_EN') and normalized(identity['ORG_NAME_EN']) in normalized(''.join(pages)),
            '转股公告英文发行人不符', 'identity')
    a = identity['STR_CODEA']
    require(re.search(r'证券代码[：:]' + re.escape(a) + r'(?!\d)', text), '转股公告A代码不符', 'identity')
    n = r'(\d[\d,]*)'
    matches = re.findall(r'(\d{4})年(\d{1,2})月(\d{1,2})日，因.{0,40}?转股导致公司A股股份数增加' + n
                        + r'股，公司总股本由' + n + r'股（进入转股期前）增加至' + n + r'股', text)
    require(len(matches) == 1, '转股公告缺唯一观察日、A股增量或总股本前后数', 'conflict')
    y, m, d, delta, before, after = matches[0]
    delta, before, after = [int(v.replace(',', '')) for v in (delta, before, after)]
    require(delta > 0 and before > 0 and before + delta == after, '转股公告表内总股本算术不符', 'conflict')
    return dict(observed_at=datetime(int(y), int(m), int(d)).date().isoformat(),
        kind='A', cumulative_delta=delta, conversion_start_total=before, issued_total=after,
        pages=list(range(1, len(pages)+1)), raw_pages={str(i):p for i,p in enumerate(pages,1)},
        parser_version=VERSION, template='Chinese cumulative convertible conversion')


def conversion_event(notice, counts, as_of, treasury_as_of):
    before = sum(v['issued'] for v in counts.values())
    require(notice['conversion_start_total'] <= before < notice['issued_total'],
            '转股累计区间不能与当前官方总股本衔接', 'conflict')
    delta = notice['issued_total'] - before
    start = dict(counts['A'], as_of=as_of)
    end = dict(start, issued=start['issued']+delta, net=start['net']+delta)
    end.pop('as_of')
    return dict(notice, opening={'A': start}, counts={'A': end}, delta=delta,
        treasury_carried_from=treasury_as_of,
        derivation='本公告累计总数减上一官方总数；只增加A股，库存状态沿用已披露起点')


def legacy_monthly(pages, identity):
    text = "\n".join(pages)
    observed = re.search(r"For the month ended:\s*(\d+ \w+ \d{4})", text)
    submitted = re.search(r"Date Submitted:\s*(\d+ \w+ \d{4})", text)
    require(observed and submitted, "FF301缺观察日或提交日")
    observed, submitted = english_date(observed[1]), english_date(submitted[1])
    require(observed <= submitted and observed.day == calendar.monthrange(observed.year, observed.month)[1], "FF301观察日不是有效月末")
    body = text.split("II. Movements in Issued Shares",1)[1].split("III.",1)[0]
    parts = re.split(r"Type of shares\s+([A-Z])\b", body)
    require(len(parts) == 5, "FF301已发行表A/H类别缺失、重复或歧义")
    counts, used = {}, []
    for kind, segment in zip(parts[1::2], parts[2::2]):
        require(kind in {"A","H"} and kind not in counts, "FF301类别不符")
        if kind == 'H':
            require(re.search(r"Stock code \(if listed\)\s*" + identity['STR_CODEH'].split('.')[0] + r"\b",segment), "FF301 H代码不符", "identity")
        flat = re.sub(r"\s+", " ", segment)
        require("(excluding treasury shares) Number of treasury shares Total number of issued shares" in flat, "FF301库存列语义不明")
        found = re.findall(r"Balance at close of the month\s+(\d[\d,]*)\s+(\d[\d,]*)\s+(\d[\d,]*)",segment)
        require(len(found)==1, "FF301期末已发行表缺失或重复")
        counts[kind] = triple(found[0])
        used.extend(n for n,p in enumerate(pages,1) if 'Balance at close of the month' in p and
                    'Number of treasury shares' in p and found[0][0] in p)
    require(set(counts)=={'A','H'}, "FF301缺A/H类别")
    used=sorted(set(used))
    return dict(observed_at=observed.isoformat(),submitted_at=submitted.isoformat(),counts=counts,opening={},
                pages=used,parser_version=VERSION,template='FF301',issuer_name=identity['ORG_NAME_EN'],
                h_listing=identity['STR_CODEH'],raw_pages={str(n):pages[n-1] for n in used})


def combine(monthly, events, cutoff):
    counts = {k: dict(v) for k, v in monthly["counts"].items()}
    last = monthly["observed_at"]
    seen = set()
    for event in sorted(events, key=lambda e: (e["observed_at"], e["published_at"])):
        require(monthly["observed_at"] < event["observed_at"] <= cutoff.isoformat(), "事件日不在月末至报价日期间")
        for kind, end in event["counts"].items():
            start = event["opening"][kind]
            key = (kind, event["observed_at"])
            require(key not in seen, "同日同类多份变动或更正，需消除重复与顺序歧义")
            seen.add(key)
            require(all(start[k] == counts[kind][k] for k in ("issued", "treasury", "net")),
                    "月末后A/H已发行/库存/净股数变动无法衔接", "conflict")
            require(monthly["observed_at"] <= start["as_of"] < event["observed_at"], "事件期初日期不能衔接")
            counts[kind] = dict(end)
        last = event["observed_at"]
    return counts, last


def due_month(cutoff, holidays):
    """Fifth Hong Kong business day; dates here are end-of-day quote cutoffs."""
    require(cutoff.year in {d.year for d in holidays}, "官方假期日历未覆盖报价年份", "calendar_missing")
    first = cutoff.replace(day=1)
    previous = first - timedelta(days=1)
    day, workdays = first, 0
    while workdays < 5:
        if day.weekday() < 5 and day not in holidays:
            workdays += 1
        if workdays < 5:
            day += timedelta(days=1)
    return (previous if cutoff >= day else previous.replace(day=1) - timedelta(days=1)), day
