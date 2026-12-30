"""Request-scoped official share acquisition, bounded per request, no background IO."""
import base64
import hashlib
import io
import json
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from .share_documents import ShareEvidenceError, require, parse, combine, due_month, completion, link_completions, conversion, conversion_event

HKEX = "https://www1.hkexnews.hk"
CALENDAR = "https://www.1823.gov.hk/common/ical/en.json"
COUNTER_RULE = "https://www.hkex.com.hk/-/media/HKEX-Market/Services/Trading/Securities/Overview/Trading-Mechanism/HKDRMB-Dual-Counter/Dual-Counter-Model-FAQ_E.pdf"


def issuer_row_codes(stock, code):
    """Only within one row of the uniquely resolved issuer list: HKEX FAQ Q11, 0XXXX/8XXXX.

    Exceptional nonmatching suffix pairs are not inferred. Never split a contiguous
    ten-digit string into guessed codes or allow unrelated codes beside the target.
    """
    tokens = re.findall(r"[0-9]+", stock.get_text(" ", strip=True))
    allowed = {code}
    if re.fullmatch(r"0[0-9]{4}", code):
        allowed.add("8" + code[1:])
    require(tokens and all(len(t) == 5 for t in tokens) and code in tokens and set(tokens) <= allowed,
            "公告列表出现另一证券或目标代码缺失；仅允许同发行人同一行的港交所0XXXX/8XXXX配对柜台", "identity")
    return sorted(set(tokens))


# The 2026-12-15 server replay timed out within 60s during a forced HKEX
# refresh. Allow two 30s reads per phase (issuer/list, calendar, filings),
# sharing one deadline across documents, peers and retries. This leaves the
# rest of TEK's 600s job available for prices, accounts and export.
SHARE_READ_SECONDS = 30
SHARE_BUDGET_SECONDS = 3 * 2 * SHARE_READ_SECONDS


class Acquisition:
    def __init__(self, cache):
        self.cache = cache
        if "_share_request_memo" not in cache.__dict__:
            cache._share_request_memo = {}
            cache._share_deadline = time.monotonic() + SHARE_BUDGET_SECONDS
        self.deadline, self.memo, self.receipts = cache._share_deadline, cache._share_request_memo, []

    def check_budget(self):
        require(time.monotonic() < self.deadline, f"股份自动取证超过{SHARE_BUDGET_SECONDS}秒预算（边界检查；单页extract_text不可中断；12MB/30页上限，非硬墙钟保证）", "technical")

    def get(self, url, params=None):
        self.check_budget()
        key = self.cache._key(url, params) + "-share-raw"
        if key in self.memo:
            self.receipts.append(dict(self.memo[key][1], reused_in_request=True))
            return self.memo[key]
        cached = self.cache._read(key)
        if cached and not self.cache.force and self.cache._text_fresh(cached[1]):
            payload, meta = cached
            raw = base64.b64decode(payload["base64"], validate=True)
            require(hashlib.sha256(raw).hexdigest() == payload["sha256"], "原件缓存哈希不符", "conflict")
            receipt = dict(payload["receipt"], from_cache=True, cache_retrieved_at=meta["retrieved_at"])
        else:
            require(not self.cache.offline, "离线无有效官方证据缓存", "technical")
            for attempt in range(2):
                remain = self.deadline - time.monotonic()
                require(remain > 0, f"股份自动取证超过{SHARE_BUDGET_SECONDS}秒预算", "technical")
                started = datetime.now(timezone.utc).isoformat()
                try:
                    with self.cache.session.get(url, params=params, timeout=min(SHARE_READ_SECONDS, remain), stream=True) as response:
                        self.check_budget()
                        receipt = dict(url=response.url, requested_at=started, http_status=response.status_code,
                                       attempt=attempt + 1, from_cache=False)
                        response.raise_for_status()
                        chunks, size = [], 0
                        chunks_iter = iter(response.iter_content(65536))
                        while True:
                            self.check_budget()
                            try:
                                chunk = next(chunks_iter)
                            except StopIteration:
                                break
                            self.check_budget()
                            size += len(chunk)
                            require(size <= 12 * 1024 * 1024, "股份文件超过12MB限制", "unsupported")
                            chunks.append(chunk)
                        raw = b"".join(chunks)
                    self.check_budget()
                    receipt.update(retrieved_at=datetime.now(timezone.utc).isoformat(), sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
                    self.cache._write(key, url, params, dict(base64=base64.b64encode(raw).decode(), sha256=receipt["sha256"], receipt=receipt))
                    break
                except requests.RequestException as error:
                    self.receipts.append(dict(url=url, params=params, requested_at=started, attempt=attempt+1, error=str(error)))
                    if attempt:
                        raise ShareEvidenceError(f"官方来源技术失败：{url}：{error}", "technical") from error
        self.receipts.append(receipt)
        self.check_budget()
        self.memo[key] = raw, receipt
        return raw, receipt

    def pdf(self, row, identity, event=False):
        self.check_budget()
        require(row["url"].startswith((HKEX + "/", "https://www.hkexnews.hk/")), "股份原件链接不在已核实官方域名", "identity")
        raw, receipt = self.get(row["url"])
        require(raw.startswith(b"%PDF"), "官方链接未返回PDF原件", "technical")
        try:
            from pypdf import PdfReader
        except ImportError as error:
            raise ShareEvidenceError("pypdf解析器不可用", "technical") from error
        try:
            reader = PdfReader(io.BytesIO(raw))
            self.check_budget()
            require(len(reader.pages) <= 30, "股份表超过30页；未扫描整套报告", "unsupported")
            pages = []
            for p in reader.pages:
                self.check_budget()
                pages.append(p.extract_text() or "")
                self.check_budget()
        except ShareEvidenceError:
            raise
        except Exception as error:
            raise ShareEvidenceError(f"PDF损坏或不可解析：{error}", "ambiguous") from error
        self.check_budget()
        parser = {'completion': completion, 'conversion': conversion}.get(event)
        if event == "ordinary_movement":
            from .providers.hk_close import ordinary_confirmation
            parsed = ordinary_confirmation(pages, identity["STR_CODEH"].split(".")[0], True)
        elif event == "single":
            from .providers.hk_close import monthly_ordinary
            parsed = monthly_ordinary(pages, identity)
        else:
            parsed = parser(pages, identity) if parser else parse(pages, identity, event)
        self.check_budget()
        require(parsed.get("submitted_at", parsed["observed_at"]) <= row["published_at"][:10], "提交/事件日晚于公开时间", "conflict")
        folder = self.cache.root / "official-share-pdfs"
        folder.mkdir(exist_ok=True)
        path = folder / (receipt["sha256"] + ".pdf")
        if not path.exists():
            path.write_bytes(raw)
        require(hashlib.sha256(path.read_bytes()).hexdigest() == receipt["sha256"], "已保存官方原件哈希不符", "conflict")
        parsed.update(source_url=row["url"], published_at=row["published_at"], sha256=receipt["sha256"],
                      retrieved_at=receipt["retrieved_at"], original_path=str(path), origin=receipt)
        return parsed


def listing_rows(fetch, raw, code, cutoff, result):
    soup = BeautifulSoup(raw, "lxml")
    fetch.check_budget()
    rows = []
    for tr in soup.select("tr"):
        stamp, stock = tr.select_one(".release-time"), tr.select_one(".stock-short-code")
        if not stamp or not stock:
            continue
        value = re.search(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}", stamp.get_text())
        require(value, "公告列表公开时间格式不明")
        published = datetime.strptime(value[0], "%d/%m/%Y %H:%M").isoformat() + "+08:00"
        codes = issuer_row_codes(stock, code)
        if codes not in result["listing_identity"]["verified_code_sets"]:
            result["listing_identity"]["verified_code_sets"].append(codes)
        if published[:10] > cutoff.isoformat():
            continue
        heading = tr.select_one(".headline")
        for link in tr.select(".doc-link a[href]"):
            rows.append(dict(url=urljoin(HKEX, link["href"]), title=link.get_text(" ", strip=True),
                             category=heading.get_text(" ", strip=True) if heading else "", published_at=published))
    require(rows, "没有报价日以前的有效公告列表", "technical")
    return rows


def conversion_reminder(title):
    return bool(re.search(r"即[将將]停止[轉转]股.*提示性公告$", title)
                and not re.search(r"股本|新增|[變变][動动]|[結结]果|[進进]展|累[計计]", title))


def month_label(title):
    label=re.search(r"\b(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{4})\b",title,re.I)
    require(label,"月报列表标题缺月份，不能确定最新一期")
    return datetime.strptime(label[1][:3].title()+' '+label[2],'%b %Y').date().isoformat()[:7]


def acquire(cache, identity, cutoff, *, single=False):
    fetch = Acquisition(cache)
    result = dict(mode="automatic", requests=fetch.receipts, status="rejected",
                  budget=dict(seconds=SHARE_BUDGET_SECONDS, enforcement="request/chunk/page/parser boundaries", hard_wall_clock=False,
                              uninterruptible="single extract_text call", max_bytes=12*1024*1024, max_pages=30))
    try:
        code = identity["STR_CODEH"].split(".")[0]
        raw, _ = fetch.get(HKEX + "/search/prefix.do", dict(lang="EN", type="A", name=code, market="SEHK", callback="callback"))
        match = re.fullmatch(r"\s*callback\((.*)\);?\s*", raw.decode("utf-8-sig"), re.S)
        require(match, "发行人检索未返回有效JSONP", "technical")
        issuers = [r for r in json.loads(match[1])["stockInfo"] if r["code"] == code]
        require(len(issuers) == 1, "港交所发行人代码匹配不唯一", "identity")
        result["listing_identity"] = dict(target_code=code, issuer_stock_id=issuers[0]["stockId"],
            rule_source=COUNTER_RULE, rule="同一发行人列表、同一行；目标代码必有；仅普通0XXXX/8XXXX配对，无例外推断", verified_code_sets=[])
        raw, listing_origin = fetch.get(HKEX + "/search/titlesearch.xhtml", dict(category=0, lang="EN", market="SEHK", stockId=issuers[0]["stockId"]))
        fetch.check_budget()
        rows = listing_rows(fetch, raw, code, cutoff, result)
        # Preserve annual report metadata from the same verified HKEX list.
        # No PDF download and no inference from the fiscal year-end.
        result["annual_reports"] = [
            dict(r, code=code, listing_sha256=listing_origin["sha256"])
            for r in rows if "[Annual Report]" in r["category"]
        ]
        monthly = sorted([r for r in rows if "Monthly Return" in r["category"] or re.search(r"Monthly (Return|Confirmation)", r["title"], re.I)], key=lambda r: r["published_at"], reverse=True)
        require(monthly, "未取得应披露月报；不得沿用旧回执", "due_missing")
        # A correction to an older month must not displace a newer observed month.
        for row in monthly:
            row["month_label"] = month_label(row['title'])
        monthly.sort(key=lambda r:(r["month_label"],r["published_at"]),reverse=True)
        result["latest_discovered"] = monthly[0]
        month = fetch.pdf(monthly[0], identity, "single" if single else False)
        require(month["observed_at"][:7] == monthly[0]["month_label"], "月报标题月份与原件观察月份冲突", "conflict")
        require(min(r["published_at"][:10] for r in rows) <= month["observed_at"], "公告列表分页未覆盖月末；不能证明变动链完整", "incomplete")
        raw, calendar_origin = fetch.get(CALENDAR)
        holidays = {datetime.strptime(e["dtstart"][0], "%Y%m%d").date()
                    for e in json.loads(raw.decode("utf-8-sig"))["vcalendar"][0]["vevent"]}
        due, deadline = due_month(cutoff, holidays)
        result.update(calendar=calendar_origin, due_month=due.isoformat(), disclosure_deadline=deadline.isoformat(), monthly=month,
                      timing_status="not_yet_due" if cutoff < deadline else "due_published")
        require(month["observed_at"] >= due.isoformat(), "应披露月份已到期但未取得；旧月报不视为最新", "due_missing")
        observed = datetime.fromisoformat(month["observed_at"]).date()
        require(observed <= cutoff and (cutoff-observed).days <= 45, "月报观察日晚于报价日或超过45天", "expired")
        candidates = [r for r in rows if r["published_at"][:10] > month["observed_at"] and
                      re.search(r"Next Day Disclosure|Share Capital Movement", r["category"] + " " + r["title"], re.I)]
        require(len({r["url"] for r in candidates}) == len(candidates), "翌日披露链接重复，须去除歧义")
        if single:
            if candidates and all("Share Buyback" in r["category"] for r in candidates):
                # Latest complete balance, not a sum of overlapping daily returns.
                latest = max(candidates, key=lambda r: r["published_at"])
                movement = fetch.pdf(latest, identity, "ordinary_movement")
                issuer = movement["issuer"]
                require(movement.get("repurchase") and movement["issued"] == month["issued"]
                        and (issuer == month["issuer"] or (issuer.startswith(month["issuer"] + " ")
                             and re.fullmatch(r"[\u3400-\u9fff]+", issuer[len(month["issuer"])+1:])))
                        and month["observed_at"] <= movement["start"] and movement["observed_at"] <= cutoff.isoformat()
                        and all(r is latest or r["published_at"][:10] <= movement["observed_at"] for r in candidates),
                        "最新回购余额、日期或发行人冲突")
                movement.pop("original_path", None)
                result["latest_balance"] = movement
            elif candidates:
                require(len(candidates) == 1 and "opening" in month, "月报后有待核实股份变动")
                movement = fetch.pdf(candidates[0], identity, "ordinary_movement")
                require(movement["start"] == (observed.replace(day=1) - timedelta(days=1)).isoformat()
                        and movement["observed_at"] <= month["observed_at"]
                        and all(movement[k] == month[k] for k in ("code", "issuer", "opening", "issued", "treasury", "net")),
                        "翌日披露未完整包含于当月股本，须重核")
                movement.pop("original_path", None)
                month["included_movement"] = movement
            require(not any(
                r["published_at"][:10] > month["observed_at"] and
                re.search(r"repurchase|placing|conversion|issue of shares|share split|consolidation of shares", r["title"], re.I)
                for r in rows), "月报后有待核实股份变动")
            month.pop("original_path", None)
            result.update(status="single_verified")
            return result
        events = [fetch.pdf(r, identity, True) for r in candidates]
        fetch.check_budget()
        counts, observed_at = combine(month, events, cutoff)
        fetch.check_budget()
        notices = []
        for row in rows:
            if row["published_at"][:10] > month["observed_at"] and re.search(r"complet.*(placing|issue|repurchase)|(placing|issue|repurchase).*complet", row["title"], re.I):
                notices.append(fetch.pdf(row, identity, "completion"))
        fetch.check_budget()
        link_completions(notices, events, month)
        fetch.check_budget()
        chinese = []
        try:
            raw, zh_origin = fetch.get(HKEX + '/search/titlesearch.xhtml',
                dict(category=0, lang='ZH', market='SEHK', stockId=issuers[0]['stockId']))
            zh_rows = listing_rows(fetch, raw, code, cutoff, result)
            require(min(r['published_at'][:10] for r in zh_rows) <= month['observed_at'],
                    '中文公告列表未覆盖月末，不能证明变动链完整', 'incomplete')
            result['chinese_listing'] = dict(status='ok', origin=zh_origin)
            recent = [r for r in zh_rows if r['published_at'][:10] > month['observed_at']]
            chinese = [r for r in recent if re.search(r'轉股|转股', r['title'])]
            reminders = [r for r in chinese if conversion_reminder(r['title'])]
            result['chinese_listing']['reminders'] = reminders
            chinese = [r for r in chinese if r not in reminders]
            require(not chinese or not any(re.search(r'回購|回购|庫存|库存', r['title']) for r in recent),
                    '转股期间存在库存/回购公告，不能沿用库存状态', 'conflict')
        except ShareEvidenceError as error:
            if error.kind != 'technical':
                raise
            result['chinese_listing'] = dict(status='technical_failed', reason=str(error),
                disclosure='中文公告检索失败，未取得公告；仅按已取得月报与3%跨来源政策核验，未声称变动链完整')
        for row in sorted(chinese, key=lambda r: r['published_at']):
            notice = fetch.pdf(row, identity, 'conversion')
            require(notice['observed_at'] > observed_at, '转股公告与已有事件重复或顺序歧义', 'conflict')
            event = conversion_event(notice, counts, observed_at, month['observed_at'])
            events.append(event)
            counts, observed_at = combine(month, events, cutoff)
        fetch.check_budget()
        official = dict(a_listing=identity["SECUCODE"], h_listing=identity["STR_CODEH"], legal_name=identity["ORG_NAME"],
            org_code=identity["ORG_CODE"], observed_at=observed_at, published_at=max([month["published_at"], *[e["published_at"] for e in events]]),
            source_url=month["source_url"], sha256=month["sha256"], pages=month["pages"], counts=counts,
            classes={k: v["net"] for k,v in counts.items()}, total_shares=sum(v["net"] for v in counts.values()),
            issued_total=sum(v["issued"] for v in counts.values()), treasury_shares=sum(v["treasury"] for v in counts.values()),
            scope="issued_ordinary_shares_excluding_treasury", monthly=month, events=events, completions=notices,
            retrieved_at=month["retrieved_at"], parser_version=month["parser_version"])
        official['chinese_listing'] = result['chinese_listing']
        fetch.check_budget()
        result.update(status="collected", official=official, reason="已自动取得官方月报及月末后股份变动证据")
    except (ShareEvidenceError, ValueError, KeyError, TypeError) as error:
        result.update(status="rejected", trigger=getattr(error, "kind", "ambiguous"), reason=str(error))
        if result.get("latest_discovered") and result["trigger"] == "technical" and "预算" not in str(error):
            result["trigger"] = "new_document_failed"
    return result
