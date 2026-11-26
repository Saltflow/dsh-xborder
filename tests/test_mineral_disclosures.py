from dataclasses import replace
from datetime import date

import pytest
from xborder.autoprovider import resolve_target
from xborder.config import Settings
from xborder.industry import curated_company_entry, profile_for
from xborder.mineral import disclosed_mineral_plan


@pytest.mark.parametrize("industry,activity,expected", [
    ("有色金属矿采选业", "", "mineral_mining"),
    ("黑色金属矿采选业", "", "mineral_mining"),
    ("磷矿石开采", "", "mineral_mining"),
    ("放射性金属矿采选", "", "mineral_mining"),
    ("金属冶炼", "主营自有铜矿开采及铜冶炼", "mineral_mining"),
    ("金属冶炼", "外购精矿冶炼", "resource_downstream"),
    ("非金属矿物制品", "采购矿粉生产石膏板", "resource_downstream"),
    ("珠宝首饰", "采购黄金首饰零售", "resource_downstream"),
    ("石油天然气开采设备", "", "resource_downstream"),
    ("石油化工", "", "resource_downstream"),
    ("天然气分销", "", "resource_downstream"),
    ("煤炭贸易", "", "resource_downstream"),
    ("Oil & Gas Equipment & Services", "", "resource_downstream"),
    ("Oil & Gas E&P", "", "oil_gas"),
    ("油气开采", "", "oil_gas"),
    ("煤炭发电", "", "coal_power"),
])
def test_classification_follows_operations(industry, activity, expected):
    template, _ = resolve_target("000893.SZ", Settings(offline=True))
    company = replace(template, key="UNLISTED", subsector=industry, description=activity)
    assert profile_for(company) == expected


def mine_plan(key, day, scenario="base"):
    return disclosed_mineral_plan(curated_company_entry(key)["mineral_disclosures"],
                                 date.fromisoformat(day), scenario, 7)


def test_gold_and_copper_have_independent_reserves_and_one_group_dividend():
    issuer, _ = resolve_target("02099.HK", Settings(offline=True))
    assert (issuer.financial_currency, issuer.price_currency) == ("USD", "HKD")
    plan = mine_plan("02099.HK", "2026-11-26")
    gold, copper = plan["deposits"]
    assert (gold["unit_label"], copper["unit_label"]) == ("金矿入堆原矿吨", "多金属原矿处理吨")
    assert gold["reserves_tonnes"] == pytest.approx(13627000-5877738-5877738*12/9*57/365)
    assert copper["reserves_tonnes"] == pytest.approx(651240000-2874526-8428260*12/9*57/365)
    rates = [mine["annual_plan"][0]["coal_cash_per_tonne"] for mine in (gold, copper)]
    assert 10299404*rates[0] + 11838916*rates[1] == pytest.approx(0.35)
    assert plan["basis"] == "dps_per_share" and plan["noncoal_tail_value"] == 0
    assert all(row["noncoal_cash"] == 0 for row in plan["annual_plan"])
    assert mine_plan("2099.HK", "2026-08-13")["deposits"][1]["reserves_tonnes"] < 336830000
    with pytest.raises(ValueError, match="早于"):
        mine_plan("2099.HK", "2026-03-01")


def test_potash_uses_two_licences_without_converting_resources_to_reserves():
    plan = mine_plan("000893.SZ", "2026-11-26")
    first, second = plan["deposits"]
    assert [mine["expiry"] for mine in (first, second)] == ["2039-01-18", "2043-01-04"]
    assert all(mine["reserve_basis"] == "license_capacity" and "reserves_tonnes" not in mine
               for mine in (first, second))
    assert sum(mine["annual_plan"][0]["production_tonnes"] for mine in (first, second)) == pytest.approx(2160800*12/9)
    assert first["annual_plan"][0]["coal_cash_per_tonne"] * 2011500 == pytest.approx(0.11)
    assert plan["currency"] == "CNY"


def test_mining_peer_filter_requires_a_common_primary_product():
    from xborder.repository import ResearchRepository

    potash, _ = resolve_target("000893.SZ", Settings(offline=True))
    metals, _ = resolve_target("02099.HK", Settings(offline=True))
    copper = replace(metals, key="UNLISTED", subsector="铜矿开采")
    peers, notes = ResearchRepository(Settings(offline=True))._screen_candidates(
        metals, [potash, copper], "mineral_mining")
    assert peers == [copper] and "主营矿产品" in " ".join(notes)
