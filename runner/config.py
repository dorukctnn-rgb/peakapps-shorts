"""Settings for the cloud runner. Every secret comes from environment variables (GitHub encrypted secrets)."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT / "videos" / "queue.json"
LEDGER = ROOT / "ledger" / "ledger.json"
VAULT = ROOT / "ledger" / "x_vault.bin"  # rotated X refresh token, encrypted with X_VAULT_KEY

REPO = os.getenv("GITHUB_REPOSITORY", "dorukctnn-rgb/peakapps-shorts")
BRANCH = os.getenv("GITHUB_REF_NAME", "main")
OWNER, NAME = REPO.split("/", 1)
PAGES_BASE = f"https://{OWNER.lower()}.github.io/{NAME}"
RAW_BASE = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}"

GRAPH = "https://graph.facebook.com/v23.0"

# One post per platform per day (format research, 2 Dec 2026). The workflow runs three times a day;
# the later runs only retry what failed or was skipped earlier.
DAILY_CAP = {"youtube": 1, "instagram": 1, "x": 1}
# Platforms the runner may post to. Facebook Page is deliberately absent (Doruk, 2 Dec 2026):
# the Page token exists only because Instagram's publishing API needs it.
PLATFORMS = ("youtube", "instagram", "x")


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def flag(name: str, default: bool = False) -> bool:
    return env(name, "true" if default else "false").lower() in {"1", "true", "yes", "on"}


def publish_enabled() -> bool:
    return flag("PUBLISH", False)


def enabled_platforms() -> list[str]:
    """PLATFORMS minus the ones switched off with e.g. X_ENABLED=false (X stays off until credits exist)."""
    out = []
    for p in PLATFORMS:
        if flag(f"{p.upper()}_ENABLED", p != "x"):
            out.append(p)
    return out
