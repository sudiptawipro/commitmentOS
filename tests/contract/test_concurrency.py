"""Two agents claiming the same work at the same moment: exactly one wins."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor


def test_one_handler_wins_a_race(mcp):
    def claim(who):
        return mcp.call(who, "commitment_record", {
            "kind": "handling", "what": f"{who} is chasing invoice 881", "about": ["inv-881"],
        })

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(claim, ["support", "account", "collections"]))
    codes = sorted((r["ok"], r.get("error", {}).get("error_code")) for r in results)
    assert codes == [(False, "ALREADY_HANDLED"), (False, "ALREADY_HANDLED"), (True, None)]
