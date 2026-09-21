from carryscope.security import redact


def test_redaction_is_recursive() -> None:
    payload = {
        "authorization": "Bearer secret",
        "nested": [{"api_key": "secret", "safe": "visible"}],
        "internal_path": "/private/evidence.json",
    }
    result = redact(payload)
    assert result["authorization"] == "[REDACTED]"
    assert result["nested"][0]["api_key"] == "[REDACTED]"
    assert result["nested"][0]["safe"] == "visible"
    assert result["internal_path"] == "[REDACTED]"
