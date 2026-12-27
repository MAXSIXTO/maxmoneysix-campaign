#!/usr/bin/env python3
"""Upload videos/YYYY-MM-DD.mp4 to YouTube. Standard library only.

A Cloudflare D1 ledger blocks duplicates. With no ledger, nothing is uploaded.
Secrets come from the environment and are never logged.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import tiktok  # shared video lookup and caption/store-link checks

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
SCOPE = "https://www.googleapis.com/auth/youtube.upload"
D1_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{database}/query"
DEFAULT_REDIRECT = "https://maxmoneysix-campaign.onrender.com/youtube/callback"

NAMES = {
    "client_id": ("YOUTUBE_CLIENT_ID", "CLIENT_ID"),
    "client_secret": ("YOUTUBE_CLIENT_SECRET", "CLIENT_SECRET"),
    "refresh_token": ("YOUTUBE_REFRESH_TOKEN", "YOUTUBE_AUTH"),
    "cf_account": ("CLOUDFLARE_ACCOUNT_ID",),
    "cf_database": ("D1_DATABASE_ID",),
    "cf_token": ("CLOUDFLARE_API_TOKEN",),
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
    url = D1_URL.format(account=env("cf_account"), database=env("cf_database"))
    request = urllib.request.Request(
        url, data=json.dumps({"sql": sql, "params": params}).encode(), method="POST",
        headers={"Authorization": "Bearer " + env("cf_token"), "Content-Type": "application/json"},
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


def start_session(access: str, path: Path, title: str, description: str) -> str:
    metadata = {
        "snippet": {"title": title, "description": description, "categoryId": "22"},
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": os.environ.get("YOUTUBE_SYNTHETIC", "1") != "0",
        },
    }
    request = urllib.request.Request(
        UPLOAD_URL, data=json.dumps(metadata).encode(), method="POST",
        headers={
            "Authorization": "Bearer " + access,
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": tiktok.MIME_TYPES[path.suffix],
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
                "Content-Type": tiktok.MIME_TYPES[path.suffix],
                "Content-Length": str(path.stat().st_size),
            },
        )
        data = _send(request, "YouTube upload", 600)[0]
    if not data.get("id"):
        raise YouTubeError("YouTube returned no video id")
    return data


def upload_day(day: str, video_dir: Path | None = None, queue_dir: Path | None = None) -> dict:
    base = {"ok": True, "uploaded": False, "date": day}
    if not tiktok.DAY_RE.match(day or ""):
        return {**base, "ok": False, "error": "date must be YYYY-MM-DD"}
    missing = [name for name, present in status().items() if not present]
    if missing:
        return {**base, "skipped": True, "reason": "Missing in Render: " + ", ".join(missing)}
    path = tiktok.find_video(day, video_dir)
    if path is None:
        return {**base, "skipped": True, "reason": f"No video file. Add videos/{day}.mp4."}
    claimed = sending = False
    try:
        caption, link = tiktok.caption_for(day, queue_dir)
        folder = Path(queue_dir) if queue_dir else tiktok.QUEUE_DIR
        payload = json.loads((folder / f"{day}.json").read_text(encoding="utf-8"))
        name = str((payload.get("product") or {}).get("name") or "MAXMONEYSIX")
        title = name.replace("<", "").replace(">", "")[:100]
        description = caption.replace("<", "").replace(">", "")
        claimed = claim(day, hashlib.sha256(path.read_bytes()).hexdigest())
        if not claimed:
            return {**base, "skipped": True, "reason": "Duplicate: date or file already in the ledger."}
        access = _token({"grant_type": "refresh_token", "refresh_token": env("refresh_token")}).get("access_token")
        if not access:
            raise YouTubeError("Google sent no access token")
        location = start_session(access, path, title, description)
        sending = True
        data = send_file(location, access, path)
    except (YouTubeError, tiktok.TikTokError, OSError, ValueError) as exc:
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
