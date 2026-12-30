"""Pincode lookup: the district and state for an Indian pincode.

Live source: the public India Post pincode API, no key needed.
Offline source: a small built-in table of the demo's pincodes, for when the
live API can't be reached (set PINCODE_SOURCE=offline).

Timeout 3 seconds, results cached for a day. PINCODE_FAULT=timeout makes
every uncached lookup fail on purpose, for a planned take in the video.
"""

from __future__ import annotations

import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from commitmentos.errors import Refusal

INDIA_POST_URL = "https://api.postalpincode.in/pincode/{pincode}"
PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")
CACHE_SECONDS = 24 * 60 * 60

# Demo pincodes only; the live API covers the whole country.
OFFLINE_TABLE: dict[str, tuple[str, str, list[str]]] = {
    "560034": ("Bangalore", "Karnataka", ["Koramangala VI Bk", "Koramangala", "St. John's Medical College"]),
    "560001": ("Bangalore", "Karnataka", ["Bangalore G.P.O.", "Museum Road", "Vidhana Soudha"]),
    "560102": ("Bangalore", "Karnataka", ["HSR Layout"]),
    "562110": ("Bangalore Rural", "Karnataka", ["Devanahalli"]),
    "570001": ("Mysore", "Karnataka", ["Mysore H.O.", "Mysore Fort"]),
    "572101": ("Tumkur", "Karnataka", ["Tumkur H.O."]),
    "600001": ("Chennai", "Tamil Nadu", ["Chennai G.P.O.", "Parrys"]),
}


@dataclass
class PincodeResult:
    pincode: str
    district: str
    state: str
    post_offices: list[str]
    source: str
    cached: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "pincode": self.pincode,
            "district": self.district,
            "state": self.state,
            "post_offices": self.post_offices[:5],
            "source": self.source,
            "cached": self.cached,
        }


Fetcher = Callable[[str, float], Any]


def _http_fetch(url: str, timeout: float) -> Any:
    resp = httpx.get(url, timeout=timeout, headers={"Accept": "application/json"})
    resp.raise_for_status()
    return resp.json()


@dataclass
class PincodeClient:
    source: str = field(default_factory=lambda: os.environ.get("PINCODE_SOURCE", "india_post"))
    fault: str = field(default_factory=lambda: os.environ.get("PINCODE_FAULT", ""))
    timeout: float = 3.0
    fetch: Fetcher = _http_fetch
    clock: Callable[[], float] = time.monotonic
    _cache: dict[str, tuple[float, PincodeResult]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def validate(self, pincode: str) -> str:
        pin = (pincode or "").strip().replace(" ", "")
        if not PINCODE_RE.match(pin):
            raise Refusal(
                "VALIDATION_ERROR",
                f"{pincode!r} is not a pincode: it must be 6 digits and not start with 0.",
                details={"field": "pincode"},
            )
        return pin

    def cached(self, pincode: str) -> PincodeResult | None:
        with self._lock:
            hit = self._cache.get(pincode)
            if hit and self.clock() - hit[0] < CACHE_SECONDS:
                r = hit[1]
                return PincodeResult(r.pincode, r.district, r.state, list(r.post_offices), r.source, True)
        return None

    def lookup(self, pincode: str) -> PincodeResult:
        pin = self.validate(pincode)
        hit = self.cached(pin)
        if hit:
            return hit
        result = self._offline(pin) if self.source == "offline" else self._india_post(pin)
        with self._lock:
            self._cache[pin] = (self.clock(), result)
        return result

    def _timeout(self, pin: str) -> Refusal:
        return Refusal(
            "UPSTREAM_TIMEOUT",
            f"The pincode service didn't answer within {self.timeout:g} seconds.",
            tool="pincode_lookup",
            arguments={"pincode": pin},
            instruction=(
                "Retry once with the same pincode. If it fails again, tell the person the lookup is down "
                "and don't promise free installation until it is checked."
            ),
            details={"source": self.source},
        )

    def _offline(self, pin: str) -> PincodeResult:
        if self.fault == "timeout":
            raise self._timeout(pin)
        if pin not in OFFLINE_TABLE:
            raise Refusal(
                "NOT_FOUND",
                f"Pincode {pin} is not in the offline table.",
                instruction="Ask the person to check the pincode, or switch PINCODE_SOURCE to india_post.",
                details={"pincode": pin, "source": "offline"},
            )
        district, state, offices = OFFLINE_TABLE[pin]
        return PincodeResult(pin, district, state, list(offices), "offline")

    def _india_post(self, pin: str) -> PincodeResult:
        if self.fault == "timeout":
            raise self._timeout(pin)
        try:
            data = self.fetch(INDIA_POST_URL.format(pincode=pin), self.timeout)
        except httpx.TimeoutException:
            raise self._timeout(pin) from None
        except (httpx.HTTPError, ValueError) as exc:
            raise Refusal(
                "UPSTREAM_ERROR",
                f"The pincode service failed: {type(exc).__name__}.",
                instruction="Tell the person the lookup failed; don't guess the district.",
                details={"source": "india_post"},
            ) from None
        try:
            block = data[0]
            offices = block.get("PostOffice") or []
            if block.get("Status") != "Success" or not offices:
                raise Refusal(
                    "NOT_FOUND",
                    f"India Post has no post office for pincode {pin}.",
                    instruction="Ask the person to check the pincode.",
                    details={"pincode": pin},
                )
            first = offices[0]
            if not str(first.get("District") or "").strip():
                raise KeyError("District")
            return PincodeResult(
                pin,
                str(first.get("District", "")).strip(),
                str(first.get("State", "")).strip(),
                [str(o.get("Name", "")).strip() for o in offices],
                "india_post",
            )
        except (KeyError, IndexError, TypeError, AttributeError):
            raise Refusal(
                "UPSTREAM_ERROR",
                "The pincode service sent an answer in an unexpected shape.",
                instruction="Tell the person the lookup failed; don't guess the district.",
                details={"source": "india_post"},
            ) from None
