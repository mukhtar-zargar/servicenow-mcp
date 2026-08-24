from servicenow_mcp.config import Settings, load_settings
from servicenow_mcp.tools.analytics import _normalize_groups
from servicenow_mcp.tools.similar import _overlap, _tokenize

import pytest


def test_normalize_groups_sorts_desc_and_casts_int():
    raw = [
        {"groupby_fields": [{"display_value": "Network"}], "stats": {"count": "3"}},
        {"groupby_fields": [{"display_value": "Hardware"}], "stats": {"count": "10"}},
        {"groupby_fields": [{"display_value": ""}], "stats": {"count": "1"}},
    ]
    groups = _normalize_groups(raw)
    assert [g["group"] for g in groups] == ["Hardware", "Network", "(empty)"]
    assert groups[0]["count"] == 10


def test_normalize_groups_handles_ungrouped():
    assert _normalize_groups({"stats": {"count": "42"}})[0]["count"] == 42


def test_tokenize_drops_stopwords_and_short_tokens():
    assert _tokenize("The VPN is not connecting") == {"vpn", "connecting"}


def test_overlap_counts_shared_tokens():
    a = _tokenize("email server outage in datacenter")
    b = _tokenize("datacenter email latency")
    assert _overlap(a, b) == 2  # email, datacenter


def test_clamp_limit():
    s = Settings(instance_url="https://x.service-now.com", default_limit=20, max_limit=100)
    assert s.clamp_limit(None) == 20
    assert s.clamp_limit(5) == 5
    assert s.clamp_limit(9999) == 100
    assert s.clamp_limit(0) == 1


def test_load_settings_requires_instance(monkeypatch):
    monkeypatch.delenv("SERVICENOW_INSTANCE_URL", raising=False)
    # Prevent a real .env in the cwd from repopulating the var during the test.
    monkeypatch.setattr("servicenow_mcp.config.load_dotenv", lambda *a, **k: None)
    with pytest.raises(RuntimeError):
        load_settings()


def test_load_settings_requires_https(monkeypatch):
    monkeypatch.setenv("SERVICENOW_INSTANCE_URL", "http://insecure.example.com")
    with pytest.raises(RuntimeError):
        load_settings()
