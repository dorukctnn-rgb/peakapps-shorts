"""X (Twitter) video post with OAuth 2.0 user context (apps created after 1 Dec 2026 have no OAuth 1.0a).

X rotates the refresh token on every refresh, so the newest one is kept encrypted in ledger/x_vault.bin
(key: X_VAULT_KEY secret). The first one comes from the X_REFRESH_TOKEN secret.
X API is pay-per-use: a post that contains a URL costs more than one without (see the handoff note).
"""
from __future__ import annotations

import time
from pathlib import Path

import requests
from cryptography.fernet import Fernet

from .config import VAULT, env

API = "https://api.x.com/2"


def _refresh_token() -> str:
    if VAULT.exists() and env("X_VAULT_KEY"):
        return Fernet(env("X_VAULT_KEY").encode()).decrypt(VAULT.read_bytes()).decode()
    return env("X_REFRESH_TOKEN")


def _access_token() -> str:
    r = requests.post(f"{API}/oauth2/token", auth=(env("X_CLIENT_ID"), env("X_CLIENT_SECRET")), timeout=30,
                      data={"grant_type": "refresh_token", "refresh_token": _refresh_token(),
                            "client_id": env("X_CLIENT_ID")})
    if not r.ok:
        raise RuntimeError(f"X token refresh: {r.status_code} {r.text[:200]}")
    body = r.json()
    if body.get("refresh_token"):  # rotated: persist before anything else can fail
        VAULT.write_bytes(Fernet(env("X_VAULT_KEY").encode()).encrypt(body["refresh_token"].encode()))
    return body["access_token"]


def check() -> dict:
    tok = _access_token()
    r = requests.get(f"{API}/users/me", headers={"Authorization": f"Bearer {tok}"}, timeout=30)
    if not r.ok:
        raise RuntimeError(f"X users/me: {r.status_code} {r.text[:200]}")
    return {"ok": True, "username": r.json()["data"]["username"]}


def publish(video_path: str, item: dict) -> dict:
    tok = _access_token()
    h = {"Authorization": f"Bearer {tok}"}
    data = Path(video_path).read_bytes()
    init = requests.post(f"{API}/media/upload/initialize", headers=h, timeout=60, json={
        "media_type": "video/mp4", "total_bytes": len(data), "media_category": "tweet_video"})
    if not init.ok:
        raise RuntimeError(f"X media init: {init.status_code} {init.text[:200]}")
    mid = init.json()["data"]["id"]
    chunk = 4 * 1024 * 1024
    for i in range(0, len(data), chunk):
        r = requests.post(f"{API}/media/upload/{mid}/append", headers=h, timeout=120,
                          files={"media": data[i:i + chunk]}, data={"segment_index": i // chunk})
        if not r.ok:
            raise RuntimeError(f"X media append: {r.status_code} {r.text[:200]}")
    fin = requests.post(f"{API}/media/upload/{mid}/finalize", headers=h, timeout=60)
    if not fin.ok:
        raise RuntimeError(f"X media finalize: {fin.status_code} {fin.text[:200]}")
    info = fin.json().get("data", {}).get("processing_info")
    for _ in range(60):
        if not info or info.get("state") == "succeeded":
            break
        if info.get("state") == "failed":
            raise RuntimeError(f"X media processing failed: {info}")
        time.sleep(info.get("check_after_secs", 3))
        info = requests.get(f"{API}/media/upload", headers=h, timeout=30,
                            params={"command": "STATUS", "media_id": mid}).json().get("data", {}).get("processing_info")
    # Doruk, 2 Dec 2026: the smart link goes in the main post together with the video.
    text = item.get("x", {}).get("text") or item.get("caption", "")
    link = item.get("link")
    if link and link not in text:
        text = f"{text}\n{link}"
    r = requests.post(f"{API}/tweets", headers=h, timeout=60, json={"text": text[:280], "media": {"media_ids": [mid]}})
    if not r.ok:
        raise RuntimeError(f"X post: {r.status_code} {r.text[:200]}")
    pid = r.json()["data"]["id"]
    return {"id": pid, "url": f"https://x.com/i/web/status/{pid}"}
