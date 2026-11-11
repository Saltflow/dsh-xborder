import pytest

from xborder.config import resolve_company_key


def test_resolve_a_share_forms():
    assert resolve_company_key("601088") == "601088.SS"
    assert resolve_company_key("601088.SH") == "601088.SS"
    assert resolve_company_key("600036.SS") == "600036.SS"


def test_resolve_dual_listing_preserves_selected_security():
    assert resolve_company_key("01088.HK") == "1088.HK"
    assert resolve_company_key("1088.HK") == "1088.HK"
    assert resolve_company_key("03968.HK") == "3968.HK"


def test_resolve_sg_and_jp():
    assert resolve_company_key("D05.SI") == "D05.SI"
    assert resolve_company_key("8306.T") == "8306.T"


def test_invalid_symbol():
    with pytest.raises(ValueError):
        resolve_company_key("NOT_A_TICKER")
