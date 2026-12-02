"""One-time X OAuth 2.0 consent on the PC (run once X credits exist).

    python -m runner.x_connect <path-to-.env>

Needs X_CLIENT_ID and X_CLIENT_SECRET in that .env and http://127.0.0.1:8765/callback registered as the
app's callback URL (X console > app > User authentication settings, type "Web App", Read and write).
Opens the consent page, waits for the redirect and writes X_REFRESH_TOKEN back into the .env. Prints no secret.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import secrets
import sys
import webbrowser
from urllib.parse import parse_qs, urlencode, urlparse

import requests
from dotenv import dotenv_values, set_key

REDIRECT = "http://127.0.0.1:8765/callback"
SCOPES = "tweet.read tweet.write users.read media.write offline.access"


def main(env_path: str) -> None:
    cfg = dotenv_values(env_path)
    cid, csec = cfg["X_CLIENT_ID"], cfg["X_CLIENT_SECRET"]
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    got: dict = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            got.update({k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("X bağlandı, bu sekmeyi kapatabilirsin.".encode())

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 8765), H)
    webbrowser.open("https://x.com/i/oauth2/authorize?" + urlencode({
        "response_type": "code", "client_id": cid, "redirect_uri": REDIRECT, "scope": SCOPES, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"}))
    while "code" not in got and "error" not in got:
        srv.handle_request()
    if got.get("state") != state or "code" not in got:
        raise SystemExit(f"consent failed: {got.get('error', 'state mismatch')}")
    r = requests.post("https://api.x.com/2/oauth2/token", auth=(cid, csec), timeout=30, data={
        "grant_type": "authorization_code", "code": got["code"], "redirect_uri": REDIRECT,
        "code_verifier": verifier, "client_id": cid})
    r.raise_for_status()
    tok = r.json()
    set_key(env_path, "X_REFRESH_TOKEN", tok["refresh_token"], quote_mode="never")
    me = requests.get("https://api.x.com/2/users/me", headers={"Authorization": f"Bearer {tok['access_token']}"},
                      timeout=30).json()
    print("connected as @" + me.get("data", {}).get("username", "?"))


if __name__ == "__main__":
    main(sys.argv[1])
