"""Official captured issuer list plus synthetic identity-boundary counterexamples."""
import gzip
import hashlib
import json
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from xborder.share_documents import ShareEvidenceError
from xborder.share_source import issuer_row_codes


@pytest.mark.parametrize('html,accepted', [
    ('00883<br/>80883', True), ('<span>00883</span><span>80883</span>', True),
    ('00883<br/>80883<br/>00728', False), ('80883', False), ('00883', True),
    ('0088380883', False), ('00883<br/>80001', False), ('00883<br/>123456', False),
    ('00883<br/>00001', False), ('00883<br/>80883<br/>80001', False)])
def test_dual_counter_token_boundaries(html, accepted):
    stock=BeautifulSoup('<td>'+html+'</td>','lxml').td
    if accepted:
        assert '00883' in issuer_row_codes(stock,'00883')
    else:
        with pytest.raises(ShareEvidenceError) as error:issuer_row_codes(stock,'00883')
        assert error.value.kind=='identity'


def test_real_cnooc_response_and_mutated_row():
    path=Path(__file__).parent/'fixtures/hkex_00883_titlesearch.html.gz'
    raw=gzip.decompress(path.read_bytes())
    receipt=json.loads(path.with_suffix('.json').read_text(encoding='utf8'))
    assert hashlib.sha256(raw).hexdigest()==receipt['uncompressed_sha256']
    soup=BeautifulSoup(raw,'lxml'); rows=soup.select('.stock-short-code')
    assert rows
    assert any('0088380883' in stock.get_text() for stock in rows)
    for stock in rows:assert issuer_row_codes(stock,'00883')==['00883','80883']
    rows[0].append(BeautifulSoup('<span>00728</span>','lxml').span)
    with pytest.raises(ShareEvidenceError):issuer_row_codes(rows[0],'00883')


def test_pair_in_another_row_cannot_supply_missing_target():
    rows=BeautifulSoup('<table><tr><td>00883</td></tr><tr><td>80883</td></tr></table>','lxml').select('td')
    assert issuer_row_codes(rows[0],'00883')==['00883']
    with pytest.raises(ShareEvidenceError):issuer_row_codes(rows[1],'00883')
