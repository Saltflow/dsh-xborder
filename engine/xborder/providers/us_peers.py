"""Bounded, user-triggered US peer discovery from the linked industry page."""

import math
import re
from time import perf_counter

from bs4 import BeautifulSoup

from .us import SEC_LIST, USResolutionError, _read, normalize_us, resolve_us

MAX_CANDIDATES = 20
MIN_PEERS = 3
SCALE_DIVISOR = 20


def _capitalization(value):
    match = re.fullmatch(r"([\d,.]+)([TBMK]?)", value.strip())
    if not match:
        return None
    amount = float(match[1].replace(",", "")) * {"": 1, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}[match[2]]
    return amount if math.isfinite(amount) and amount > 0 else None


def industry_rows(html):
    for table in BeautifulSoup(html, "html.parser").select("table"):
        headers = [cell.get_text(" ", strip=True) for cell in table.select("thead th")]
        if not {"Symbol", "Market Cap"}.issubset(headers):
            continue
        result = {}
        for row in table.select("tbody tr"):
            cells = row.find_all("td")
            if len(cells) != len(headers):
                continue
            fields = dict(zip(headers, (cell.get_text(" ", strip=True) for cell in cells)))
            try:
                ticker = normalize_us(fields["Symbol"])
            except USResolutionError:
                continue
            result[ticker] = _capitalization(fields["Market Cap"])
        return result
    raise ValueError("行业页缺少 Symbol / Market Cap 表格")


def _page(cache, url, evidence, kind):
    if not re.fullmatch(rf"https://stockanalysis\.com/stocks/{kind}/[a-z0-9-]+/", url):
        raise USResolutionError(f"{kind}_link_missing", f"公司页未披露有效 {kind} 链接")
    try:
        return industry_rows(_read(cache, url, evidence, text=True))
    except ValueError as exc:
        code = f"{kind}_page_invalid"
        if isinstance(exc, USResolutionError):
            response = getattr(getattr(exc.__cause__, "__cause__", None), "response", None)
            suffix = "page_not_found" if exc.code == "profile_not_found" else "source_unavailable"
            if response is not None and response.status_code == 429:
                suffix = "rate_limited"
            code = f"{kind}_{suffix}"
        raise USResolutionError(code, f"{url}：{exc}") from exc


def discover_us_peers(target, cache):
    started = perf_counter()
    notes, peers = [], []
    evidence = dict(status="pending", sources=[], excluded=[], candidate_limit=MAX_CANDIDATES,
                    examined=0, sector_triggered=False,
                    trigger_rule="过滤后同业 < 3 家，或最大市值 < 目标市值 / 20")
    target.identity_metadata["peer_discovery"] = evidence
    resolved, pages = {}, {}
    try:
        identified = target if target.identity_metadata.get("cik") else resolve_us(target.key, cache)
        profile = identified.identity_metadata["company_page"]
        url = profile.get("Industry URL", "")
        evidence["industry_page"] = url
        rows = pages[url] = _page(cache, url, evidence, "industry")
        evidence["listed_count"] = len(rows)
        listings = _read(cache, SEC_LIST, evidence)["data"]
        listing_map = {str(row[2]).upper(): (str(row[0]).zfill(10), row[3]) for row in listings}
        target_cik = identified.identity_metadata["cik"]
        target_cap = rows.get(normalize_us(target.key))
        threshold = target_cap / SCALE_DIVISOR if target_cap else None

        def screen(pool, selection_url, kind):
            candidates, valid, seen = [], [], {target_cik}
            for ticker, cap in pool.items():
                cik, exchange = listing_map.get(ticker, (None, None))
                if cik == target_cik:
                    continue
                if not cik or str(exchange).upper() not in {"NYSE", "NASDAQ", "CBOE", "TXSE"}:
                    evidence["excluded"].append(dict(ticker=ticker, reason="SEC 名单未覆盖或不支持的交易所/OTC"))
                    continue
                distance = abs(math.log(cap / target_cap)) if cap and target_cap else math.inf
                candidates.append((exchange != identified.exchange, distance, ticker, cik, cap))
            for _, _, ticker, cik, cap in sorted(candidates):
                if cik in seen:
                    continue
                if len(valid) >= 5:
                    # Do not declare a scale mismatch while a larger eligible listing remains unchecked.
                    maximum = max((p.identity_metadata["peer_evidence"]["market_cap"] or 0 for p in valid), default=0)
                    if kind != "industry" or not threshold or maximum >= threshold:
                        break
                    if cap is not None and cap < threshold:
                        continue
                try:
                    if ticker not in resolved:
                        if evidence["examined"] >= MAX_CANDIDATES:
                            break
                        evidence["examined"] += 1
                        try:
                            resolved[ticker] = resolve_us(ticker, cache)
                        except USResolutionError as exc:
                            resolved[ticker] = exc
                    peer = resolved[ticker]
                    if isinstance(peer, USResolutionError):
                        raise peer
                    metadata, company_page = peer.identity_metadata, peer.identity_metadata["company_page"]
                    label = "Industry" if kind == "industry" else "Sector"
                    if not company_page.get(label) or company_page[label] != profile.get(label):
                        raise USResolutionError(f"{kind}_conflict", f"候选公司页 {label} 与目标不一致")
                    if metadata["cik"] != cik:
                        raise USResolutionError("source_conflict", "候选 CIK 与 SEC 名单不一致")
                    own_industry = company_page.get("Industry URL", "")
                    if kind == "sector":
                        if own_industry not in pages:
                            pages[own_industry] = _page(cache, own_industry, evidence, "industry")
                        if ticker not in pages[own_industry]:
                            raise USResolutionError("industry_unverified", "候选所属行业页未收录该证券")
                    cross = company_page.get("Industry") != profile.get("Industry")
                    basis = f"跨细分行业 + sector={profile.get('Sector')}" if cross else "同细分行业"
                    metadata["peer_evidence"] = dict(industry_page=own_industry or url,
                        selection_page=selection_url, market_cap=cap, target_market_cap=target_cap,
                        sic=metadata["sec"].get("sic"), industry=company_page.get("Industry"),
                        sector=company_page.get("Sector"), comparison_scope="cross_industry" if cross else "same_industry")
                    metadata["source_notes"]["peer_selection"] = (
                        f"{basis}；{selection_url}；行业页 {own_industry or url}；"
                        f"Industry={company_page.get('Industry')}；SEC SIC={metadata['sec'].get('sic')}；"
                        "同交易所优先，其次按来源页市值比距排序；市值为页面快照")
                    seen.add(cik)
                    valid.append(peer)
                except USResolutionError as exc:
                    evidence["excluded"].append(dict(ticker=ticker, code=exc.code, reason=str(exc)))
            return valid

        industry_peers = screen(rows, url, "industry")
        caps = [p.identity_metadata["peer_evidence"]["market_cap"] for p in industry_peers]
        maximum = max((cap for cap in caps if cap is not None), default=None)
        size_mismatch = bool(threshold and caps and all(cap is not None for cap in caps) and maximum < threshold)
        too_few = len(industry_peers) < MIN_PEERS
        evidence.update(industry_candidates=[dict(ticker=p.key, **p.identity_metadata["peer_evidence"]) for p in industry_peers],
                        industry_count=len(industry_peers), industry_max_cap=maximum, target_market_cap=target_cap,
                        scale_threshold=threshold, size_mismatch=size_mismatch, too_few=too_few)
        notes.append(f"放宽规则：{evidence['trigger_rule']}；本次核验同业 {len(industry_peers)} 家，"
                     f"最大市值={maximum}，目标市值/20={threshold}（均为来源页口径）。")
        if size_mismatch or too_few:
            evidence["sector_triggered"] = True
            reason = "；".join(text for test, text in [(size_mismatch, "最大市值 < 目标市值/20"),
                                                     (too_few, "同细分行业不足 3 家")] if test)
            evidence["trigger_reason"] = reason
            notes.append(f"同细分行业无规模可比，改取同 sector；触发原因：{reason}。原行业页证据保留：{url}")
            sector_url = profile.get("Sector URL", "")
            evidence["sector_page"] = sector_url
            sector_rows = _page(cache, sector_url, evidence, "sector")
            peers = screen(sector_rows, sector_url, "sector")[:5]
        else:
            notes.append("未触发 sector 放宽，保留同细分行业。")
            peers = industry_peers[:5]
        evidence["status"] = "ok" if len(peers) >= MIN_PEERS else "peers_insufficient"
    except USResolutionError as exc:
        evidence.update(status=exc.code, reason=str(exc))
        notes.append(str(exc))
    for rank, peer in enumerate(peers, 1):
        peer.identity_metadata["peer_evidence"]["rank"] = rank
        notes.append(f"同行 {peer.key}：{peer.identity_metadata['source_notes']['peer_selection']}；"
                     f"公司页 {peer.identity_metadata['sources'][-1]['url']}")
    if evidence["examined"] >= MAX_CANDIDATES:
        notes.append(f"已达两阶段合计 {MAX_CANDIDATES} 个候选核验上限；未扫描剩余候选。")
    if len(peers) < MIN_PEERS:
        notes.append(f"[peers_insufficient] 仅 {len(peers)} 家同行，少于 3 家；不以无关公司补齐。")
    for excluded in evidence["excluded"]:
        notes.append(f"排除 {excluded['ticker']}：{excluded['reason']}")
    evidence.update(selected=[peer.key for peer in peers], elapsed_seconds=round(perf_counter() - started, 3))
    target.identity_metadata.setdefault("source_notes", {})["peer_discovery"] = "；".join(notes)
    return peers, notes
