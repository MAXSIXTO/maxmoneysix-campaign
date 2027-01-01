#!/usr/bin/env python3
"""Upload videos/YYYY-MM-DD.mp4 to YouTube. Standard library only.

A Cloudflare D1 ledger blocks duplicates. With no ledger, nothing is uploaded.
The pre-send gate (presend.py) must pass for the day's pack before any upload
starts. Secrets come from the environment and are never logged.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import media  # shared video lookup and caption/store-link checks
import presend  # pre-send gate: no upload without a passing pack

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
SCOPE = " ".join([
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
])
LEDGER_URL = "https://mm6-ledger.maxmmoney78.workers.dev/"
DEFAULT_REDIRECT = "https://maxmoneysix-campaign.onrender.com/youtube/callback"

NAMES = {
    "client_id": ("YOUTUBE_CLIENT_ID", "CLIENT_ID"),
    "client_secret": ("YOUTUBE_CLIENT_SECRET", "CLIENT_SECRET"),
    "refresh_token": ("YOUTUBE_REFRESH_TOKEN", "YOUTUBE_AUTH"),
    "ledger_secret": ("LEDGER_SECRET",),
}


class YouTubeError(Exception):
    pass


def env(key: str) -> str:
    for name in NAMES[key]:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


def status() -> dict:
    """Which settings are present (true/false only, never values)."""
    return {NAMES[key][0]: bool(env(key)) for key in NAMES}


def redirect_uri() -> str:
    return os.environ.get("YOUTUBE_REDIRECT_URI", "").strip() or DEFAULT_REDIRECT


def login_url(state: str) -> str:
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": env("client_id"), "redirect_uri": redirect_uri(), "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state,
    })


def _urlopen(request, timeout: int = 60):
    return urllib.request.urlopen(request, timeout=timeout)


def _send(request, what: str, timeout: int = 60):
    """Return (json body, headers). Errors never include request data."""
    try:
        with _urlopen(request, timeout) as response:
            raw = response.read()
            headers = response.headers
        return (json.loads(raw) if raw else {}), headers
    except urllib.error.HTTPError as exc:
        try:
            error = json.loads(exc.read()).get("error")
            detail = error.get("message") if isinstance(error, dict) else error
        except Exception:
            detail = ""
        raise YouTubeError(f"{what} failed (HTTP {exc.code}) {detail or ''}".strip()) from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise YouTubeError(f"{what} failed: {type(exc).__name__}") from None


def _token(fields: dict) -> dict:
    body = urllib.parse.urlencode(
        {"client_id": env("client_id"), "client_secret": env("client_secret"), **fields}
    ).encode()
    return _send(urllib.request.Request(TOKEN_URL, data=body, method="POST"), "Google login")[0]


def refresh_token_from_code(code: str) -> str:
    data = _token({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri()})
    if not data.get("refresh_token"):
        raise YouTubeError("Google sent no refresh token. Open /youtube/login again.")
    return data["refresh_token"]


def _d1(sql: str, params: list) -> dict:
    request = urllib.request.Request(
        LEDGER_URL, data=json.dumps({"sql": sql, "params": params}).encode(), method="POST",
        headers={"Authorization": "Bearer " + env("ledger_secret"), "Content-Type": "application/json",
                 "User-Agent": "mm6-campaign"},
    )
    data = _send(request, "D1 ledger", 20)[0]
    if not data.get("success") or not data.get("result"):
        raise YouTubeError("D1 ledger query failed")
    return data["result"][0]


def claim(day: str, digest: str) -> bool:
    """True only if neither this date nor this exact file was claimed before."""
    _d1("CREATE TABLE IF NOT EXISTS youtube_uploads "
        "(day TEXT PRIMARY KEY, sha256 TEXT UNIQUE, video_id TEXT)", [])
    done = _d1("INSERT OR IGNORE INTO youtube_uploads (day, sha256) VALUES (?, ?)", [day, digest])
    return done.get("meta", {}).get("changes") == 1


def release(day: str) -> None:
    _d1("DELETE FROM youtube_uploads WHERE day = ? AND video_id IS NULL", [day])


def start_session(access: str, path: Path, title: str, description: str,
                  privacy: str = "public", tags: list[str] | None = None) -> str:
    if privacy not in ("public", "unlisted", "private"):
        privacy = "public"
    snippet: dict = {"title": title, "description": description, "categoryId": "22"}
    clean_tags: list[str] = []
    if tags:
        total = 0
        for tag in tags:
            tag = str(tag).strip().replace("<", "").replace(">", "")[:60]
            cost = len(tag) + (1 if clean_tags else 0)
            if not tag or total + cost > 500 or len(clean_tags) >= 30:
                break
            clean_tags.append(tag)
            total += cost
    if clean_tags:
        snippet["tags"] = clean_tags
    metadata = {
        "snippet": snippet,
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": os.environ.get("YOUTUBE_SYNTHETIC", "1") != "0",
        },
    }
    request = urllib.request.Request(
        UPLOAD_URL, data=json.dumps(metadata).encode(), method="POST",
        headers={
            "Authorization": "Bearer " + access,
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": media.MIME_TYPES[path.suffix],
            "X-Upload-Content-Length": str(path.stat().st_size),
        },
    )
    location = _send(request, "YouTube upload start")[1].get("Location", "")
    if not location.startswith("https://www.googleapis.com/"):
        raise YouTubeError("YouTube sent no upload address")
    return location


def send_file(location: str, access: str, path: Path) -> dict:
    with path.open("rb") as handle:
        request = urllib.request.Request(
            location, data=handle, method="PUT",
            headers={
                "Authorization": "Bearer " + access,
                "Content-Type": media.MIME_TYPES[path.suffix],
                "Content-Length": str(path.stat().st_size),
            },
        )
        data = _send(request, "YouTube upload", 600)[0]
    if not data.get("id"):
        raise YouTubeError("YouTube returned no video id")
    return data


def upload_day(day: str, video_dir: Path | None = None, queue_dir: Path | None = None) -> dict:
    base = {"ok": True, "uploaded": False, "date": day}
    if not media.DAY_RE.match(day or ""):
        return {**base, "ok": False, "error": "date must be YYYY-MM-DD"}
    missing = [name for name, present in status().items() if not present]
    if missing:
        return {**base, "skipped": True, "reason": "Missing in Render: " + ", ".join(missing)}
    path = media.find_video(day, video_dir)
    if path is None:
        return {**base, "skipped": True, "reason": f"No video file. Add videos/{day}.mp4."}
    blocked = {**base, "ok": False, "blocked": True}
    claimed = sending = False
    try:
        caption, link = media.caption_for(day, queue_dir)
        folder = Path(queue_dir) if queue_dir else media.QUEUE_DIR
        payload = json.loads((folder / f"{day}.json").read_text(encoding="utf-8"))
        # Pre-send gate: the day's pack must pass before any upload starts.
        pack_path = folder / f"{day}.pack.json"
        if not pack_path.is_file():
            return {**blocked, "reason": f"Pre-send blocked: missing {pack_path.name}"}
        try:
            pack_payload = json.loads(pack_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {**blocked, "reason": "Pre-send blocked: pack file unreadable"}
        gate = presend.check_pack(pack_payload)
        if not gate["ok"]:
            detail = "; ".join(err for failure in gate["failures"] for err in failure["errors"])[:300]
            return {**blocked, "reason": "Pre-send blocked: " + detail}
        approved_links = {str((item.get("product") or {}).get("link") or "") for item in pack_payload.get("items", [])}
        if link not in approved_links:
            return {**blocked, "reason": "Pre-send blocked: product link is not in the approved pack"}
        name = str((payload.get("product") or {}).get("name") or "MAXMONEYSIX")
        md = payload.get("metadata") or {}
        title = str(md.get("title") or name).replace("<", "").replace(">", "").replace("\n", " ")[:100]
        description = str(md.get("description") or caption).replace("<", "").replace(">", "")[:5000]
        tags = md.get("tags") if isinstance(md.get("tags"), list) else None
        claimed = claim(day, hashlib.sha256(path.read_bytes()).hexdigest())
        if not claimed:
            return {**base, "skipped": True, "reason": "Duplicate: date or file already in the ledger."}
        access = _token({"grant_type": "refresh_token", "refresh_token": env("refresh_token")}).get("access_token")
        if not access:
            raise YouTubeError("Google sent no access token")
        verify_channel(access)
        location = start_session(access, path, title, description,
                                 os.environ.get("MM6_UPLOAD_PRIVACY") or "public",
                                 tags=tags)
        sending = True
        data = send_file(location, access, path)
    except (YouTubeError, media.MediaError, OSError, ValueError) as exc:
        error = str(exc)
        if claimed and not sending:
            try:
                release(day)
            except YouTubeError:
                error += " (ledger claim not released)"
        elif sending:
            error += " (check the channel before retrying; the date stays locked)"
        return {**base, "ok": False, "error": error}
    result = {
        **base, "uploaded": True, "url": f"https://youtu.be/{data['id']}",
        "privacy": (data.get("status") or {}).get("privacyStatus", "unknown"), "store_link": link,
    }
    try:
        _d1("UPDATE youtube_uploads SET video_id = ? WHERE day = ?", [data["id"], day])
    except YouTubeError:
        result["warning"] = "Uploaded, but the ledger did not save the video id."
    return result


def api(access, resource, params, body=None):
    url = "https://www.googleapis.com/youtube/v3/" + resource + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + access, "Content-Type": "application/json"},
        method="PUT" if body else "GET", data=json.dumps(body).encode() if body else None)
    return _send(request, resource)[0]


def verify_channel(access):
    def ids(**filters):
        result = api(access, "channels", dict(part="id", **filters))
        return [item["id"] for item in result.get("items", [])]
    owned = ids(mine="true")
    if len(owned) != 1 or owned != ids(forHandle="@maxmoneysix"):
        raise YouTubeError("Channel mismatch")
    return owned[0]


def _analytics(access: str, channel: str) -> int:
    end = date.today()
    start = end - timedelta(days=7)
    url = "https://youtubeanalytics.googleapis.com/v2/reports?" + urllib.parse.urlencode({
        "ids": "channel==" + channel, "metrics": "views",
        "startDate": start.isoformat(), "endDate": end.isoformat(),
    })
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + access})
    data = _send(request, "YouTube Analytics", 30)[0]
    rows = data.get("rows") or []
    return int(rows[0][0]) if rows else 0


def verify_access() -> dict:
    """Prove refresh-token renewal, channel identity and analytics access."""
    if not env("refresh_token"):
        raise YouTubeError("Missing in Render: YOUTUBE_REFRESH_TOKEN")
    access = _token({"grant_type": "refresh_token", "refresh_token": env("refresh_token")}).get("access_token")
    if not access:
        raise YouTubeError("Google sent no access token")
    channel = verify_channel(access)
    return {"ok": True, "channel_id": channel, "analytics": True, "views_7d": _analytics(access, channel)}


def update(video_id, title=None, description=None, product_url=None, apply=False):
    import re
    if not re.fullmatch(r"[\w-]{11}", video_id, re.ASCII):
        raise ValueError("Invalid video ID")
    access = _token({"grant_type":"refresh_token", "refresh_token":env("refresh_token")})["access_token"]
    channel = verify_channel(access)
    def read():
        items = api(access, "videos", dict(part="snippet", id=video_id)).get("items", [])
        if len(items) != 1 or items[0]["snippet"]["channelId"] != channel:
            raise YouTubeError("Video does not belong to channel")
        return items[0]["snippet"]
    before = read()
    snippet = {k:before[k] for k in ("title","description","categoryId","tags","defaultLanguage","defaultAudioLanguage") if k in before}
    if title is not None:
        snippet["title"] = title
    desc = before.get("description","") if description is None else description
    if product_url:
        if product_url not in Path(__file__).with_name("looks.txt").read_text().splitlines():
            raise ValueError("Use a reviewed product URL from looks.txt")
        pattern = r"https://lareina\.homes/products/\S+"
        if len(re.findall(pattern, desc)) > 1:
            raise ValueError("Multiple product links. Supply a complete description")
        desc = re.sub(pattern, product_url, desc) if re.search(pattern, desc) else desc + "\n" + product_url
    if "https://lareina.homes/" not in desc.split():
        desc += "\nhttps://lareina.homes/"
    snippet["description"] = desc
    if not 1 <= len(snippet["title"].strip()) <= 100 or len(desc.encode()) > 5000 or re.search("[<>]", desc+snippet["title"]):
        raise ValueError("Invalid metadata")
    if apply:
        import tempfile
        folder = Path.home()/".mm6-backups"
        folder.mkdir(mode=0o700,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w",dir=folder,prefix=video_id,suffix=".json",delete=False) as backup:
            json.dump(before,backup)
        if read() != before:
            raise YouTubeError("Concurrent edit detected")
        api(access,"videos",dict(part="snippet"),dict(id=video_id,snippet=snippet))
        after = read()
        if any(after.get(k)!=v for k,v in snippet.items()):
            raise YouTubeError("Metadata verification failed")
    return dict(applied=apply, id=video_id, snippet=snippet)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("command",choices=["update"])
    parser.add_argument("--video-id",required=True)
    for option in ("title","description","product-url"):
        parser.add_argument("--"+option)
    parser.add_argument("--apply", action="store_true")
    args = vars(parser.parse_args())
    args.pop("command")
    print(json.dumps(update(**args),indent=2))
