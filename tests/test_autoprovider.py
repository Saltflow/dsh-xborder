import pytest

from xborder.autoprovider import (
    _classify,
    _is_hk_input,
    _normalize_a_share,
    _normalize_hk,
)


def test_normalize_a_share_forms():
    assert _normalize_a_share("600900")[:2] == ("600900", "600900.SH")
    assert _normalize_a_share("600900.SS")[:2] == ("600900", "600900.SH")
    assert _normalize_a_share("000001.SZ")[:2] == ("000001", "000001.SZ")


def test_auto_classification():
    assert _classify("公用事业-电力-水电")[0] == "energy"
    assert _classify("银行-股份制银行")[0] == "financial"
    assert _classify("食品饮料-白酒")[0] == "consumer"
    assert _classify("钢铁-普钢")[0] == "generic"


def test_auto_rejects_non_a_share_with_clear_message():
    with pytest.raises(ValueError, match="不是可自动识别的 A 股代码"):
        _normalize_a_share("00700.HK")


def test_normalize_hk_forms():
    assert _normalize_hk("00700") == ("00700", "0700.HK", "0700.HK")
    assert _normalize_hk("0700.HK") == ("00700", "0700.HK", "0700.HK")
    assert _normalize_hk("00939.HK") == ("00939", "0939.HK", "0939.HK")
    assert _is_hk_input("00700") is True
    assert _is_hk_input("600900") is False


def test_hk_classification():
    assert _classify("通讯服务-媒体与娱乐-互动媒体与服务")[0] == "generic"
    assert _classify("金融-银行-商业银行-综合性银行")[0] == "financial"
