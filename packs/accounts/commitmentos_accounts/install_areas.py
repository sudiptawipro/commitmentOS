"""Ovenly's install-area list: the local file files/install_areas.json.

One entry per district Ovenly installs in. Writes go to a temporary file
first and then replace the old one, so a half-written list is never read.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from commitmentos.errors import Refusal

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

_lock = threading.RLock()

# A place name: letters first, then letters, marks, spaces, dots, apostrophes, brackets or hyphens.
_PLACE = re.compile(r"^[^\W\d_][^\d_/\\<>{}\[\]\"]{1,59}$")

NOTE_MAX = 200  # every agent that looks up a pincode reads the note


def _note(value: str) -> str:
    note = " ".join(value.split())
    if len(note) > NOTE_MAX:
        raise Refusal(
            "VALIDATION_ERROR",
            f"The note is {len(note):,} characters long; {NOTE_MAX} is the most.",
            instruction="Shorten the note, such as 'installs from March', then call the tool again.",
            details={"field": "note", "max": NOTE_MAX},
        )
    return note


def _place(value: str, field: str) -> str:
    name = " ".join((value or "").split())
    if not _PLACE.match(name):
        raise Refusal(
            "VALIDATION_ERROR",
            f"{value!r} is not a {field} name.",
            instruction=f"Send the {field}'s name as India Post spells it, such as "
                        f"{'Karnataka' if field == 'state' else 'Mysore'}, then call the tool again.",
            details={"field": field},
        )
    return name


def _key(name: str) -> str:
    return " ".join(name.lower().split())


def path_from_env() -> Path:
    return Path(os.environ.get("INSTALL_AREAS_FILE", str(DEFAULT_PATH)))


class InstallAreas:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else path_from_env()

    def read(self) -> list[dict[str, Any]]:
        """The list. A missing or damaged file is an error, never an empty list: an empty
        list would say Ovenly installs nowhere."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            areas = data["areas"]
            if not isinstance(areas, list) or not all(isinstance(a["district"], str) for a in areas):
                raise TypeError("areas")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            state = "missing" if isinstance(exc, FileNotFoundError) else "damaged"
            raise Refusal(
                "INTERNAL_ERROR",
                f"The install-area list ({self.path}) is {state}, so nobody can tell where Ovenly installs.",
                instruction="Stop. Don't promise or refuse an installation from this. Tell the person the "
                            "install-area file must be put back first.",
                details={"file": str(self.path), "state": state},
            ) from None
        return list(areas)

    @contextmanager
    def undo_on_error(self) -> Iterator[None]:
        """Put the list back as it was if the block fails, so the file and the shared memory agree."""
        with _lock:
            before = self.read()
            try:
                yield
            except BaseException:
                self._write(before)
                raise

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
        self, district: str, state: str, note: str | None = None, aliases: list[str] | None = None
    ) -> tuple[dict[str, Any], bool]:
        """Add the district, or update it if listed. Returns (entry, created).
        On an update, leaving note out keeps the note there is."""
        district, state = _place(district, "district"), _place(state, "state")
        aliases = [_place(a, "alias") for a in aliases or []]
        note = None if note is None else _note(note)
        with _lock:
            areas = self.read()
            existing = self.find(district)
            for alias in aliases:
                other = self.find(alias)
                if other and (existing is None or other["district"] != existing["district"]):
                    raise Refusal(
                        "VALIDATION_ERROR",
                        f"{alias} already means {other['district']} on the list, so it can't be another "
                        f"name for {district}.",
                        instruction="Leave that alias out, then call the tool again.",
                        details={"field": "aliases", "listed_as": other["district"]},
                    )
            entry = {
                "district": existing["district"] if existing else district,
                "state": state,
                "aliases": sorted(set((existing or {}).get("aliases", []) + aliases)),
                "note": (existing or {}).get("note", "") if note is None else note,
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
