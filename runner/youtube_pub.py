"""YouTube Shorts upload with a stored OAuth refresh token (youtube.upload + youtube.readonly)."""
from __future__ import annotations

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from .config import env

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"]


def _service():
    creds = Credentials(None, refresh_token=env("YT_REFRESH_TOKEN"), client_id=env("YT_CLIENT_ID"),
                        client_secret=env("YT_CLIENT_SECRET"), token_uri="https://oauth2.googleapis.com/token",
                        scopes=SCOPES)
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def check() -> dict:
    """Read-only: refresh the token and read our own channel."""
    ch = _service().channels().list(part="snippet", mine=True).execute()["items"][0]
    return {"ok": True, "channel": ch["snippet"]["title"], "channel_id": ch["id"]}


def publish(video_path: str, item: dict) -> dict:
    yt = item.get("youtube", {})
    title = (yt.get("title") or item["title"])[:100]
    body = {
        "snippet": {"title": title, "description": (yt.get("description") or item.get("caption", ""))[:5000],
                    "tags": (yt.get("tags") or [])[:30], "categoryId": yt.get("category", "28")},
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }
    if item.get("_publish_at"):  # slot lane: private now, public at the slot time
        body["status"].update(privacyStatus="private", publishAt=item["_publish_at"])
    if item.get("lang"):
        body["snippet"].update(defaultLanguage=item["lang"], defaultAudioLanguage=item["lang"])
    media = MediaFileUpload(video_path, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    req = _service().videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return {"id": resp["id"], "url": f"https://youtube.com/shorts/{resp['id']}"}
