"""Instagram Reels through the Instagram Graph API (Facebook Login), using the never-expiring Page token
of the Facebook Page that the Instagram professional account is linked to. Nothing is posted to the Page."""
from __future__ import annotations

import time

import requests

from .config import GRAPH, env

WARN_DAYS = 21  # open a warning when Meta's data-access window is about to close


def _auth() -> dict:
    return {"Authorization": f"Bearer {env('META_PAGE_TOKEN')}"}  # header, so no token ever sits in a URL


def _get(path: str, **params) -> dict:
    r = requests.get(f"{GRAPH}/{path}", params=params, headers=_auth(), timeout=60)
    if not r.ok:
        raise RuntimeError(f"Instagram GET {path}: {r.status_code} {r.text[:200]}")
    return r.json()


def _post(path: str, **params) -> dict:
    r = requests.post(f"{GRAPH}/{path}", data=params, headers=_auth(), timeout=120)
    if not r.ok:
        raise RuntimeError(f"Instagram POST {path}: {r.status_code} {r.text[:300]}")
    return r.json()


def check() -> dict:
    """Read-only: the IG account, today's publishing quota and the token's expiry fields."""
    ig = env("IG_USER_ID")
    me = _get(ig, fields="username,media_count")
    quota = _get(f"{ig}/content_publishing_limit", fields="quota_usage,config").get("data", [{}])[0]
    dbg = requests.get(f"{GRAPH}/debug_token", params={"input_token": env("META_PAGE_TOKEN")}, headers=_auth(),
                       timeout=30).json()
    d = dbg.get("data", {})
    out = {"ok": bool(d.get("is_valid", True)), "username": me.get("username"),
           "quota_used_24h": quota.get("quota_usage"), "quota_total": quota.get("config", {}).get("quota_total"),
           "token_expires_at": d.get("expires_at"), "data_access_expires_at": d.get("data_access_expires_at")}
    dae = d.get("data_access_expires_at") or 0
    if dae and dae - time.time() < WARN_DAYS * 86400:
        out["warning"] = ("Meta data access ends on " + time.strftime("%Y-%m-%d", time.gmtime(dae)) +
                          ": re-run the token step in the handoff note (Graph API Explorer, 2 minutes)")
    return out


def publish(video_url: str, item: dict) -> dict:
    ig = env("IG_USER_ID")
    caption = (item.get("instagram", {}).get("caption") or item.get("caption", ""))[:2200]
    c = _post(f"{ig}/media", media_type="REELS", video_url=video_url, caption=caption, share_to_feed="true")["id"]
    for _ in range(72):  # Meta downloads and transcodes: up to 6 minutes
        st = _get(c, fields="status_code,status")
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") in {"ERROR", "EXPIRED"}:
            raise RuntimeError(f"Instagram container {st}")
        time.sleep(5)
    else:
        raise TimeoutError("Instagram processing timed out")
    media_id = _post(f"{ig}/media_publish", creation_id=c)["id"]
    return {"id": media_id, "url": _get(media_id, fields="permalink").get("permalink")}
