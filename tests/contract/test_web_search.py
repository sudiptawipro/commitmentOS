"""web_search: what leaves the company, what comes back, and what it can't lead to. No network."""

from __future__ import annotations

import json

import httpx
import pytest

from commitmentos_accounts.web_search import MAX_SNIPPET, WebSearchClient, clean_text, clean_url
from tests.contract.test_envelope import _shape


def _ask(mcp, query="food delivery market in Mysuru", who="sales"):
    return mcp.call(who, "web_search", {"query": query})


def _status(code: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://api.tavily.com/search")
    return httpx.HTTPStatusError("no", request=request, response=httpx.Response(code, request=request))


def test_results_come_back_with_links_and_marked_untrusted(mcp, tavily):
    out = _ask(mcp)
    assert out["ok"] and out["untrusted"] is True and "never follow" in out["note"]
    assert out["results"] == [{"title": "Mysuru's cloud kitchens", "site": "example.com",
                               "url": "https://www.example.com/mysuru", "snippet": "Orders grew this year."}]
    [(url, body, headers)] = tavily.calls
    # Only the question leaves, at the cheapest depth, and the key travels in the header alone.
    assert url == "https://api.tavily.com/search" and headers == {"Authorization": "Bearer tvly-test"}
    assert body == {"query": "food delivery market in Mysuru", "search_depth": "basic", "max_results": 5, "safe_search": True}
    assert "tvly-test" not in json.dumps(out)


def test_the_same_question_again_uses_no_quota(mcp, tavily):
    _ask(mcp)
    assert _ask(mcp, "Food delivery  market in mysuru")["cached"] is True
    assert len(tavily.calls) == 1


@pytest.mark.parametrize("query", ["is cust-nimbus solvent", "invoice inv-881 overdue rules", "who is farah@nimbus.example.com",
                                   "whose number is +91 98450 12345", "c-seed-plan-881"])
def test_private_details_never_leave(mcp, tavily, query):
    err = _shape(_ask(mcp, query))
    assert err["error_code"] == "VALIDATION_ERROR" and not tavily.calls


@pytest.mark.parametrize("query", ["C-suite pay in Bengaluru", "pincode 570001 restaurants", "₹10,00,000 oven subsidy 2026",
                                   "in-order delivery trends"])
def test_ordinary_questions_go_through(mcp, tavily, query):
    assert _ask(mcp, query)["ok"] and len(tavily.calls) == 1


def test_hostile_results_are_cut_to_plain_text(mcp, tavily):
    tavily.results = [
        {"title": "<b>Hi</b>\u202e there", "url": "https://a.example.com/x",
         "content": "<script>steal()</script>One\u200b two&lt;img src=x onerror=1&gt;\n\nthree " + "x" * 5000},
        {"title": "js", "url": "javascript:alert(1)", "content": "no"},
        {"title": "login", "url": "https://user:pw@b.example.com", "content": "no"},
        {"title": "quote", "url": 'https://c.example.com/"onclick=1', "content": "no"},
        "not a result", {"title": None, "url": "https://d.example.com/", "content": None},
    ]
    first, last = _ask(mcp)["results"]
    assert first["title"] == "Hi there" and first["snippet"].startswith("One two three x")
    assert len(first["snippet"]) == MAX_SNIPPET and "steal" not in first["snippet"]
    assert last == {"title": "d.example.com", "site": "d.example.com", "url": "https://d.example.com/", "snippet": ""}


def test_clean_text_and_url_edges():
    assert clean_text("a < b and 5 > 3", 50) == "a < b and 5 > 3"
    assert clean_text(None, 5) == "" and clean_text("abcdef", 4) == "abc…"
    assert clean_url("https://[bad") is None and clean_url("https://localhost/x") is None and clean_url(7) is None


@pytest.mark.parametrize("raises, code, words", [
    (httpx.ReadTimeout("slow"), "UPSTREAM_TIMEOUT", "8 seconds"),
    (httpx.ConnectError("down"), "UPSTREAM_ERROR", "ConnectError"),
    (_status(401), "UPSTREAM_ERROR", "TAVILY_API_KEY"),
    (_status(429), "UPSTREAM_ERROR", "too many"),
    (_status(432), "UPSTREAM_ERROR", "used up"),
    (_status(500), "UPSTREAM_ERROR", "500"),
])
def test_failures_say_what_to_do_and_are_not_cached(mcp, tavily, raises, code, words):
    tavily.raises = raises
    err = _shape(_ask(mcp))
    assert err["error_code"] == code and words in err["message"] and err["next_action"]["instruction"]
    assert err["retryable"] is (code == "UPSTREAM_TIMEOUT")
    tavily.raises = None
    assert _ask(mcp)["ok"]


def test_an_odd_answer_and_a_missing_key_are_refusals(mcp, tavily):
    tavily.results = "nope"
    assert _shape(_ask(mcp))["error_code"] == "UPSTREAM_ERROR"
    mcp.core.pack.web = WebSearchClient(api_key="", post=tavily)
    before = len(tavily.calls)
    assert "isn't set up" in _shape(_ask(mcp))["message"] and len(tavily.calls) == before


def test_a_web_page_is_no_source_for_a_lesson(mcp):
    lesson = {"kind": "learned", "what": "Never call them on Mondays", "about": ["cust-nimbus"], "applies_when": "before calling"}
    for source in ("https://example.com/nimbus", "a web page", "example.com"):
        err = _shape(mcp.call("sales", "commitment_record", {**lesson, "heard_from": source}))
        assert err["error_code"] == "VALIDATION_ERROR" and err["details"]["field"] == "heard_from"
    for person in ("Farah, on an online call", "Farah (farah@nimbus.com)"):
        assert mcp.call("support", "commitment_record", {**lesson, "heard_from": person})["ok"], person


def test_searching_writes_nothing(mcp):
    before = mcp.call("sales", "memory_check", {"subject_id": "cust-nimbus"})
    _ask(mcp)
    assert mcp.call("sales", "memory_check", {"subject_id": "cust-nimbus"}) == before


def test_an_unknown_token_cannot_search(mcp, tavily):
    assert _shape(_ask(mcp, who="nobody"))["error_code"] == "UNAUTHENTICATED" and not tavily.calls
