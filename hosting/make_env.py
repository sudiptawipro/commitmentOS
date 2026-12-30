"""Writes .env.hosted: fresh random secrets for the online copy, with gaps for the Aura values.

    python3 hosting/make_env.py

It prints no secret and never replaces an existing file. Git ignores .env.hosted.
"""

import os
import secrets
import sys
from pathlib import Path

NAMES = ("SALES_TOKEN", "SUPPORT_TOKEN", "BILLING_TOKEN", "INSTALL_TOKEN", "AUDITOR_TOKEN",
         "SALES_HEAD_TOKEN", "SUPPORT_HEAD_TOKEN", "FINANCE_HEAD_TOKEN", "INSTALL_LEAD_TOKEN",
         "ADMIN_TOKEN", "SESSION_SECRET")


def main() -> int:
    path = Path(__file__).resolve().parents[1] / ".env.hosted"
    lines = ["# From the credentials file Aura gave you when you created the database",
             "NEO4J_URI=", "NEO4J_USERNAME=", "NEO4J_PASSWORD=", "NEO4J_DATABASE=", "",
             "# Made for the online copy only. Keep them private.",
             *(f"{name}={secrets.token_urlsafe(32)}" for name in NAMES), "", "PINCODE_SOURCE=india_post", ""]
    try:
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print(f"{path} is already there, so nothing was changed.")
        return 1
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        out.write("\n".join(lines))
    print(f"Wrote {path}. Fill in the four NEO4J lines, then paste the file into Vercel's environment variables.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
