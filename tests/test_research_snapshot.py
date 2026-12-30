from types import SimpleNamespace

import pytest
from xborder.cache import Cache, DataUnavailable, research_snapshot

URL = "https://example.org/source"


@pytest.fixture
def requests_seen(monkeypatch):
    calls = []

    def request(self, url, **kwargs):
        calls.append(url)
        number = len(calls)
        return SimpleNamespace(
            status_code=200, text=str(number), raise_for_status=lambda: None,
            json=lambda: {"nested": [number]},
        )

    monkeypatch.setattr("requests.Session.get", request)
    return calls


def test_identity_and_valuation_share_one_refresh(tmp_path, requests_seen):
    with research_snapshot():
        identity = Cache(tmp_path, force=True)
        first = identity.get_json(URL, params={"a": 1, "b": 2})
        first.payload["nested"].clear()
        valuation = Cache(tmp_path, force=True)
        valuation.include_receipts(identity.manifest())
        again = valuation.get_json(URL, params={"b": 2, "a": 1})
        assert again.payload == {"nested": [1]}
        assert again.retrieved_at == first.retrieved_at
        assert valuation.manifest() == identity.manifest()
        assert valuation.get_text(URL, params={"a": 1, "b": 2}).payload == "2"
        assert valuation.get_json(URL, params={"a": 2}).payload == {"nested": [3]}
        assert len(requests_seen) == 3
    with research_snapshot():
        fresh = Cache(tmp_path, force=True)
        assert fresh.manifest() == []
        assert fresh.get_json(URL, params={"a": 1, "b": 2}).payload == {"nested": [4]}


def test_rejected_candidate_and_nested_research(tmp_path, requests_seen):
    with research_snapshot():
        cache = Cache(tmp_path, force=True)
        with pytest.raises(ValueError), cache.candidate():
            cache.get_json(URL)
            raise ValueError("invalid candidate")
        assert cache.manifest() == []
        assert cache.get_json(URL).payload == {"nested": [2]}
        with research_snapshot():
            assert Cache(tmp_path, force=True).get_json(URL).payload == {"nested": [3]}
        assert cache.get_json(URL).payload == {"nested": [2]}
        assert len(requests_seen) == 3


def test_failed_refresh_is_not_pinned(tmp_path, requests_seen, monkeypatch):
    Cache(tmp_path).get_text(URL)
    with research_snapshot():
        cache = Cache(tmp_path, force=True)
        with monkeypatch.context() as patch:
            def failure(*args, **kwargs):
                raise TimeoutError()

            patch.setattr(cache.session, "get", failure)
            with pytest.raises(DataUnavailable), cache.candidate(require_fresh=True):
                cache.get_text(URL)
        assert cache.get_text(URL).payload == "2"
        assert len(requests_seen) == 2
