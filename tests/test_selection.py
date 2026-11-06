from xborder.config import settings_for
from xborder.repository import ResearchRepository
from xborder.universe import COMPANIES


def test_energy_peer_selection_covers_a_and_hk():
    repo = ResearchRepository(settings_for(offline=True))
    peers, notes = repo.select_peers(COMPANIES["601088.SS"])
    keys = {peer.key for peer in peers}
    assert "601088.SS" not in keys
    assert "01088.HK" not in keys
    assert 3 <= len(peers) <= 5
    assert {"A", "HK"}.issubset({peer.market for peer in peers})


def test_bank_peer_selection_covers_three_markets():
    repo = ResearchRepository(settings_for(offline=True))
    peers, _ = repo.select_peers(COMPANIES["600036.SS"])
    assert {peer.market for peer in peers} >= {"A", "SG", "JP"}


def test_consumer_peer_selection_includes_us_brand():
    repo = ResearchRepository(settings_for(offline=True))
    peers, _ = repo.select_peers(COMPANIES["600519.SS"])
    assert any(peer.key == "KO" for peer in peers)
