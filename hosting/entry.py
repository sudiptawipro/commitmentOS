"""Vercel's entry point (see [tool.vercel] in pyproject.toml)."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for folder in ("src", "packs/accounts", "hosting"):
    sys.path.insert(0, str(ROOT / folder))

from commitmentos_hosting.app import app_from_env  # noqa: E402

app = app_from_env(os.environ)
