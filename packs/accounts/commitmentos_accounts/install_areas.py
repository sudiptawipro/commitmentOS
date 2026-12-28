"""Ovenly's install-area list: the local file files/install_areas.json.

One entry per district Ovenly installs in. Writes go to a temporary file
first and then replace the old one, so a half-written list is never read.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

DEFAULT_PATH = Path("files/install_areas.json")

# The list the demo starts from. All made up.
DEFAULT_AREAS: list[dict[str, Any]] = [
    {
        "district": "Bangalore",
        "state": "Karnataka",
        "aliases": ["Bengaluru", "Bengaluru Urban", "Bangalore Urban"],
        "note": "Bengaluru city, all pincodes",
    },
    {
        "district": "Bangalore Rural",
        "state": "Karnataka",
        "aliases": ["Bengaluru Rural"],
        "note": "",
    },
    {"district": "Mysore", "state": "Karnataka", "aliases": ["Mysuru"], "note": ""},
    {"district": "Tumkur", "state": "Karnataka", "aliases": ["Tumakuru"], "note": "installs from March"},
]

_lock = threading.Lock()


def _key(name: str) -> str:
    return " ".join(name.lower().split())


def path_from_env() -> Path:
    return Path(os.environ.get("INSTALL_AREAS_FILE", str(DEFAULT_PATH)))


class InstallAreas:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else path_from_env()

    def read(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        with self.path.open(encoding="utf-8") as fh:
            data = json.load(fh)
        return list(data.get("areas", []))

    def _write(self, areas: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        areas = sorted(areas, key=lambda a: _key(a["district"]))
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".install_areas.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"areas": areas}, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    def find(self, district: str) -> dict[str, Any] | None:
        wanted = _key(district)
        for area in self.read():
            names = [area["district"], *area.get("aliases", [])]
            if wanted in {_key(n) for n in names}:
                return area
        return None

    def upsert(
        self, district: str, state: str, note: str = "", aliases: list[str] | None = None
    ) -> tuple[dict[str, Any], bool]:
        """Add the district, or update it if listed. Returns (entry, created)."""
        with _lock:
            areas = self.read()
            existing = self.find(district)
            entry = {
                "district": existing["district"] if existing else district.strip(),
                "state": state.strip(),
                "aliases": sorted(set((existing or {}).get("aliases", []) + (aliases or []))),
                "note": note.strip(),
            }
            if existing:
                areas = [a for a in areas if a["district"] != existing["district"]]
            areas.append(entry)
            self._write(areas)
            return entry, existing is None

    def remove(self, district: str) -> dict[str, Any] | None:
        """Remove the district. Returns the removed entry, or None if it wasn't listed."""
        with _lock:
            existing = self.find(district)
            if not existing:
                return None
            self._write([a for a in self.read() if a["district"] != existing["district"]])
            return existing

    def reset(self) -> None:
        with _lock:
            self._write([dict(a) for a in DEFAULT_AREAS])
