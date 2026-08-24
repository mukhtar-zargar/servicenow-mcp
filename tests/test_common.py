from servicenow_mcp.tools.common import eq, join, like, sanitize


def test_sanitize_strips_query_delimiters():
    assert sanitize("net^work=down") == "net work down"
    assert sanitize("  spaced  ") == "spaced"


def test_eq_and_like():
    assert eq("state", "1") == "state=1"
    assert like("short_description", "vpn") == "short_descriptionLIKEvpn"


def test_join_drops_empty_clauses():
    assert join("a=1", "", None, "b=2") == "a=1^b=2"
    assert join() == ""


def test_injection_neutralized_in_clause():
    # A malicious value cannot inject an extra clause.
    assert like("short_description", "x^ORpriority=1") == "short_descriptionLIKEx ORpriority 1"
