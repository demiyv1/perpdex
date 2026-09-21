import json
from pathlib import Path

from carryscope.providers import (
    FixtureProvider,
    content_hash,
    schema_fingerprint,
    variational_schema_fingerprint,
)


def test_fixture_files_are_frozen_and_anonymous() -> None:
    root = Path(__file__).parent / "fixtures"
    assert {path.name for path in root.glob("*.json")} == {
        "funding_history.json",
        "hyperliquid_contexts.json",
        "variational_metadata.json",
        "variational_live_stats.json",
    }
    serialized = " ".join(path.read_text(encoding="utf-8") for path in root.glob("*.json"))
    assert "api_key" not in serialized.lower()
    assert "authorization" not in serialized.lower()


def test_schema_fingerprint_changes_on_removal_or_rename() -> None:
    original = {"data": [{"rate": "0.1", "timestamp": "fixture"}]}
    removed = {"data": [{"timestamp": "fixture"}]}
    renamed = {"data": [{"funding_rate": "0.1", "timestamp": "fixture"}]}
    assert schema_fingerprint(original) != schema_fingerprint(removed)
    assert schema_fingerprint(original) != schema_fingerprint(renamed)


def test_content_hash_is_key_order_independent() -> None:
    assert content_hash({"a": 1, "b": 2}) == content_hash({"b": 2, "a": 1})


def test_variational_contract_fingerprint_ignores_optional_quote_presence() -> None:
    root = Path(__file__).parent / "fixtures" / "variational_live_stats.json"
    with_quotes = json.loads(root.read_text(encoding="utf-8"))
    without_quotes = json.loads(json.dumps(with_quotes))
    without_quotes["listings"][0].pop("quotes", None)
    assert variational_schema_fingerprint(with_quotes) == variational_schema_fingerprint(
        without_quotes
    )


def test_variational_contract_fingerprint_tracks_unknown_fields() -> None:
    root = Path(__file__).parent / "fixtures" / "variational_live_stats.json"
    original = json.loads(root.read_text(encoding="utf-8"))
    changed = json.loads(json.dumps(original))
    changed["listings"][0]["future_official_field"] = "value"
    assert variational_schema_fingerprint(original) != variational_schema_fingerprint(changed)


def test_fixture_adapter_exposes_all_contracts() -> None:
    provider = FixtureProvider()
    assert provider.discover()["fixture"] is True
    assert provider.observations()["fixture"] is True
    assert provider.funding_history()["fixture"] is True
