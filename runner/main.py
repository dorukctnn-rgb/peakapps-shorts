"""Daily short-video runner.

    python -m runner.main            # auth checks; posts only when PUBLISH=true

Each run: read-only auth check per enabled platform, then (PUBLISH=true only) at most one new post per
platform per Istanbul day, taking the next queue item for that platform and rotating apps.
Results go to ledger/ledger.json. Exit code 1 when anything failed (the workflow turns that into at most
one GitHub issue per day).
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from . import instagram_pub, x_pub, youtube_pub
from .config import DAILY_CAP, LEDGER, PAGES_BASE, QUEUE, RAW_BASE, ROOT, enabled_platforms, publish_enabled

TZ = ZoneInfo("Europe/Istanbul")
PUB = {"youtube": youtube_pub, "instagram": instagram_pub, "x": x_pub}


def _load(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _save(path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _today() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d")


def _posted(ledger: list, item_id: str, platform: str) -> bool:
    return any(e["item"] == item_id and e["platform"] == platform and e.get("ok") for e in ledger)


def _next_item(queue: list, ledger: list, platform: str) -> dict | None:
    now = datetime.now(TZ).isoformat()
    pending = [it for it in queue if it.get("status", "ready") == "ready"
               and platform in it.get("platforms", list(PUB))
               and not it.get("slot")  # slot items have their own lane
               and it.get("not_before", "") <= now
               and not _posted(ledger, it["id"], platform)]
    if not pending:
        return None
    last = next((e for e in reversed(ledger) if e["platform"] == platform and e.get("ok")), None)
    last_app = next((it.get("app") for it in queue if last and it["id"] == last["item"]), None)
    return next((it for it in pending if it.get("app") != last_app), pending[0])  # rotate apps


def _slot_item(queue: list, ledger: list, platform: str) -> dict | None:
    """Viral-format lane (17 Dec 2026): items with an exact "slot" time (ISO, Istanbul offset).
    Instagram posts once the slot has passed. YouTube uploads up to 36 h early as private with publishAt=slot,
    so the Short goes public on time even when a GitHub cron run is late. Slot posts do not count toward DAILY_CAP."""
    now = datetime.now(TZ)
    due = []
    for it in queue:
        if it.get("status", "ready") != "ready" or not it.get("slot") or platform not in it.get("platforms", list(PUB)):
            continue
        if _posted(ledger, it["id"], platform):
            continue
        slot = datetime.fromisoformat(it["slot"])
        horizon = 36 * 3600 if platform == "youtube" else 0
        if (slot - now).total_seconds() <= horizon:
            due.append((slot, it))
    return min(due, key=lambda x: x[0])[1] if due else None


def _public_url(rel: str) -> str:
    """Instagram pulls the file itself: GitHub Pages serves video/mp4; raw.githubusercontent is the fallback."""
    for base in (PAGES_BASE, RAW_BASE):
        url = f"{base}/{rel}"
        try:
            r = requests.head(url, timeout=20, allow_redirects=True)
            if r.ok:
                return url
        except requests.RequestException:
            pass
    raise RuntimeError(f"video not reachable on GitHub Pages or raw: {rel}")


SECRET_NAMES = ("META_PAGE_TOKEN", "YT_REFRESH_TOKEN", "YT_CLIENT_SECRET", "X_CLIENT_SECRET", "X_REFRESH_TOKEN",
                "X_VAULT_KEY")


def _scrub(text: str) -> str:
    """Never let a secret reach the summary, the log or a failure issue (issues are not masked by GitHub)."""
    for n in SECRET_NAMES:
        v = os.getenv(n, "").strip()
        if len(v) > 8:
            text = text.replace(v, "***")
    return text


def _post_one(p: str, item: dict, ledger: list, today: str, lines: list, lane: str = "daily") -> bool:
    entry = {"item": item["id"], "app": item.get("app"), "platform": p, "day": today,
             "at": datetime.now(TZ).isoformat(timespec="seconds")}
    if lane != "daily":
        entry["lane"] = lane
    try:
        path = str(ROOT / item["file"])
        it = dict(item)
        if p == "youtube" and item.get("slot"):
            slot = datetime.fromisoformat(item["slot"])
            if (slot - datetime.now(TZ)).total_seconds() > 600:
                it["_publish_at"] = slot.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
                entry["publish_at"] = item["slot"]
        res = PUB[p].publish(_public_url(item["file"]) if p == "instagram" else path, it)
        entry.update(ok=True, **res)
        lines.append(f"- {p}: posted {item['id']} ({lane}) {res.get('url')}")
        ok = True
    except Exception as e:
        entry.update(ok=False, error=f"{type(e).__name__}: {str(e)[:300]}")
        lines.append(f"- {p}: post FAILED {item['id']} ({lane}): {entry['error']}")
        print(_scrub(traceback.format_exc()))
        ok = False
    ledger.append(entry)
    return ok


def main() -> int:
    queue_doc = _load(QUEUE, {"items": []})
    queue = queue_doc["items"]
    ledger = _load(LEDGER, [])
    platforms = enabled_platforms()
    publish = publish_enabled()
    lines = [f"# Run {datetime.now(TZ):%Y-%m-%d %H:%M} (Istanbul)", f"PUBLISH={str(publish).lower()}",
             f"platforms: {', '.join(platforms)}", ""]
    failed = False
    ready = {}

    for p in platforms:
        try:
            info = PUB[p].check()
            ready[p] = True
            lines.append(f"- {p}: auth OK " + json.dumps({k: v for k, v in info.items() if k != "ok"}, ensure_ascii=False))
            if info.get("warning"):
                lines.append(f"  WARNING: {info['warning']}")
                failed = True
        except Exception as e:
            failed = True
            lines.append(f"- {p}: auth FAILED {type(e).__name__}: {str(e)[:300]}")

    if publish:
        today = _today()
        for p in platforms:
            if not ready.get(p):
                continue
            slot_item = _slot_item(queue, ledger, p)
            if slot_item:
                _post_one(p, slot_item, ledger, today, lines, lane="slot")
            done_today = sum(1 for e in ledger if e["platform"] == p and e.get("ok") and e["day"] == today
                             and e.get("lane") != "slot")
            if done_today >= DAILY_CAP[p]:
                lines.append(f"- {p}: daily cap reached ({done_today})")
                continue
            item = _next_item(queue, ledger, p)
            if not item:
                lines.append(f"- {p}: queue empty")
                continue
            if not _post_one(p, item, ledger, today, lines):
                failed = True

        # Clean up: a video posted everywhere it was meant to go leaves the repo (the ledger keeps the record).
        for it in queue:
            targets = [p for p in it.get("platforms", list(PUB)) if p in platforms]
            if it.get("status", "ready") == "ready" and targets and all(_posted(ledger, it["id"], p) for p in targets):
                it["status"] = "done"
                f = ROOT / it["file"]
                if f.exists():
                    f.unlink()
                    lines.append(f"- cleanup: removed {it['file']}")
        _save(LEDGER, ledger)
        _save(QUEUE, queue_doc)
    else:
        pending = {p: (_next_item(queue, ledger, p) or {}).get("id") for p in platforms}
        lines.append("")
        lines.append(f"dry run: nothing posted. next per platform: {json.dumps(pending)}")

    report = _scrub("\n".join(lines))
    print(report)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(report + "\n")
    (ROOT / "last-run.txt").write_text(report + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
