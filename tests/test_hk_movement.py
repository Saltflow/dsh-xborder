"""Condensed terms and values from HKEX 2026121400899 pp.1–2 (00981)."""
import json
from datetime import date
from pathlib import Path

import pytest
from xborder.share_documents import ShareEvidenceError, combine, parse


def test_market_class_continues_from_monthly():
    prior = json.loads((Path(__file__).parent / 'fixtures/smic_monthly_identity.json').read_bytes())
    issuer = prior['identity']
    month = parse(prior['pages'], issuer)
    title = f"""Share Capital Movement {issuer['ORG_NAME_EN']}
Stock code: 00981 Submission date: 14 December 2026
00981 | Ordinary shares Class of shares Ordinary shares Type of shares Not applicable
Stock code (if listed) 00981 Listed on the exchange Yes Description Hong Kong Shares
B. Issued shares and / or treasury shares"""
    table = """Number of issued shares (excluding treasury shares) Number of treasury shares
14 December 2026
Opening balance Closing balance as at 30 November 2026
6,014,700,894 0 6,014,700,894
Closing balance 6,014,727,714 0 6,014,727,714"""
    event = parse([title, table], issuer, event=True)
    event['published_at'] = '2026-12-14'
    counts, day = combine(month, [event], date(2026, 12, 14))
    assert day == '2026-12-14'
    assert counts['H']['net'] - month['counts']['H']['net'] == 26820
    assert counts['A'] == month['counts']['A']
    assert sum(c['net'] for c in counts.values()) == 8562503696
    for fault in [title.replace('Yes', 'No'), title.replace('Hong Kong', 'Other'),
                  title.replace('listed) 00981', 'listed) 00982'), title.replace('00981 |', '00982 |')]:
        with pytest.raises(ShareEvidenceError):
            parse([fault, table], issuer, event=True)
    event['opening']['H']['net'] += 1
    with pytest.raises(ShareEvidenceError, match='无法衔接'):
        combine(month, [event], date(2026, 12, 14))
