/** Select bounded, complete report pages; retain originals outside model prompts. */
export function disclosureQueries(identity, year) {
  const listings = identity.listings || [identity.listing.ticker]
  const queries = []
  for (const market of [...new Set(listings.map(t=>t.endsWith('.HK')?'HK':/\.(SS|SZ|BJ)$/.test(t)?'A':'other'))]) {
    const site = market==='HK' ? 'site:hkexnews.hk' : market==='A' ? 'site:static.cninfo.com.cn' : ''
    const name = market==='HK' ? identity.name_en || identity.canonical_name : identity.canonical_name
    queries.push(`${name} ${year-1} 年度报告 annual report ${site}`, `${name} ${year} 半年度报告 interim report ${site}`)
  }
  queries.push(`${identity.canonical_name} ${year} 最新季度报告 quarterly results`, `${identity.canonical_name} 重大资产重组报告书 置入 标的资产 审计报告`, `${identity.canonical_name} 重组 交割 实施情况 配套融资 最新公告`)
  return queries
}

export function linkedPdfs(text, baseUrl) {
  const links = new Set()
  const candidates = [...text.matchAll(/(?:href|src)\s*=\s*["']([^"']+)["']/gi)].map(m=>m[1])
  candidates.push(...(text.match(/https:\/\/[^\s<>"']+\.pdf(?:\?[^\s<>"']*)?/gi) || []))
  for (const candidate of candidates) {
    try {
      const url = new URL(candidate.replaceAll('&amp;','&'),baseUrl)
      if(url.protocol==='https:' && /\.pdf$/i.test(url.pathname)) {url.hash='';links.add(url.href)}
    } catch { /* Invalid document links remain unusable. */ }
  }
  return [...links].slice(0,8)
}

export function listingCheck(text, identity) {
  // A stock code explicitly printed on the cover is stronger than a search title.
  const codes = [...text.slice(0, 5000).matchAll(/(?:公司代码|公司代碼|证券代码|證券代碼|股票代码|股票代碼|股票代號|股份代號|stock\s+codes?)\s*[:：]?\s*(\d{4,6})/gi)].map(m=>String(Number(m[1])))
  const expected = (identity.listings || [identity.listing?.ticker]).filter(Boolean).map(t=>String(Number(t.split('.')[0])))
  return {listing_codes:[...new Set(codes)],listing_match:codes.length ? codes.some(c=>expected.includes(c)) : null}
}

export function reportPages(source) {
  if (!source.raw_sha256) return []
  return source.text.split(/(?=\[page \d+\]\n)/).filter(Boolean).map(text => ({
    page: Number(text.match(/^\[page (\d+)\]/)?.[1]), text,
  })).filter(p => Number.isInteger(p.page))
}

export function sourceViews(sources, requests = [], metadata = {}, identity = {}) {
  const currentYear = new Date().getFullYear()
  const requested = new Map(requests.map(r => [r.source_id, r.pages]))
  const priority = source => {
    const label = source.title + ' ' + source.url
    const years = label.match(/20\d{2}/g) || []
    const identityText = (source.title + ' ' + source.text.slice(0,20000)).toLowerCase()
    const identityMatch = [identity.canonical_name,identity.name_en,identity.listing?.ticker?.split('.')[0]].filter(n=>n && n.length>=3).some(n=>identityText.includes(n.toLowerCase()))
    return (requested.has(source.id) ? 1000 : 0) + (identityMatch ? 150 : 0)
      + (metadata[source.id]?.primary_source === true ? 100 : 0)
      + (source.raw_sha256 ? 50 : 0)
      + (/annual|interim|年报|年度报告|中期|半年度|重组|审计/i.test(label) ? 20 : 0)
      + (/hkexnews|cninfo|sse\.com|szse\.cn/.test(source.url) ? 10 : 0)
      + Math.max(-10, ...years.map(y => -Math.abs(Number(y) - currentYear)))
  }
  const ranked = sources.filter(s => !['market','structured-financials'].includes(s.id) && (metadata[s.id]?.primary_source !== false || requested.has(s.id)))
    .sort((a,b) => priority(b)-priority(a))
  const selected = [...ranked.filter(s=>s.raw_sha256).slice(0,4), ...ranked.filter(s=>!s.raw_sha256).slice(0,3)]
  const market = sources.find(s=>s.id==='market')
  if (market) selected.push(market)
  const structured = sources.find(s=>s.id==='structured-financials')
  if (structured) selected.push(structured)
  return selected.map(source => {
    const pages = reportPages(source)
    const required = requested.get(source.id) || []
    const limit = source.raw_sha256 ? 30_000 : 6_000
    let text
    if (pages.length) {
      const score = p => {
        if (required.includes(p.page)) return 10000
        if (p.page === 1) return 1000
        let value = 0
        for (const pattern of [/balance sheet|financial position|资产负债表|資產負債表|財務狀況表/gi, /cash flows?|现金流量表|現金流量表/gi, /segment|分部/gi, /reserves|储量|儲量|产量|產量|production|guidance|装机|裝機|利用小时|净息差|保费|保費/gi, /借款|总股本|總股本|share capital|borrowings|dividends|股息/gi, /交割|交易对价|交易對價|置入|备考|備考|consideration|completion/gi, /发布日期|公告日期|董事会|董事會|board of directors|issued on/gi]) {
          value += Math.min(4, (p.text.match(pattern) || []).length) * 3
        }
        if (/table of contents|目\s*录/i.test(p.text)) value -= 100
        return value
      }
      const picked = [], rankedPages = [...pages].sort((a,b)=>score(b)-score(a))
      let size = 0
      for (const p of rankedPages) {
        if (size+p.text.length > limit) continue
        picked.push(p); size+=p.text.length
      }
      text = picked.sort((a,b)=>a.page-b.page).map(p=>p.text).join('\n')
      return {...source, text, pages_available:pages.length, pages_included:picked.map(p=>p.page), excerpt_truncated:picked.length<pages.length}
    }
    text = source.text.slice(0,limit)
    return {...source, text, excerpt_truncated:text.length<source.text.length}
  })
}
