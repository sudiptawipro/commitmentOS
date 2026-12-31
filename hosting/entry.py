"""Vercel's entry point (see [tool.vercel] in pyproject.toml)."""

import os
import sys
import time
from pathlib import Path

# Vercel runs in UTC. The agents are told the time in Bengaluru, and the screens show it.
os.environ["TZ"] = "IST-5:30"
time.tzset()

ROOT = Path(__file__).resolve().parents[1]
for folder in ("src", "packs/accounts", "agent", "controlplane", "hosting"):
    sys.path.insert(0, str(ROOT / folder))

from commitmentos_hosting.app import app_from_env  # noqa: E402

app = app_from_env(os.environ)
