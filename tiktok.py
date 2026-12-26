#!/usr/bin/env python3
"""TikTok inbox upload for the MAXMONEYSIX daily video.

Standard library only. The app uses the sandbox scope `video.upload`:
the video goes to the TikTok inbox as a draft. The user opens TikTok,
checks the draft and posts it.

TikTok does not accept a caption from the API for video inbox drafts.
So this module returns the ready caption from the day's queue (it has
"Paid link." and the lareina.homes store link) for the user to paste in
TikTok before posting.

Env vars:
  TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET, TIKTOK_REDIRECT_URI
  TIKTOK_REFRESH_TOKEN   saved by /tiktok/callback (or shown once there)
  RENDER_API_KEY         optional; with RENDER_SERVICE_ID, the rotated
                         refresh token is saved to the Render service so it
                         survives restarts and deploys
  RENDER_SERVICE_ID      optional; the Render service id
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
STATE_DIR = HERE / "state"
TOKEN_FILE = STATE_DIR / "tiktok_token.json"
LATEST_FILE = STATE_DIR / "tiktok_latest.json"
QUEUE_DIR = HERE / "queue"
VIDEOS_DIR = HERE / "videos"

TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
INBOX_INIT_URL = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
STATUS_URL = "https://open.tiktokapis.com/v2/post/publish/status/fetch/"
RENDER_ENV_URL = "https://api.render.com/v1/services/{service}/env-vars/TIKTOK_REFRESH_TOKEN"

DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MIME_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}
MAX_VIDEO_SIZE = 4 * 1024 * 1024 * 1024        # TikTok limit: 4 GB
SINGLE_CHUNK_LIMIT = 64 * 1000 * 1000          # 64 MB or less: one chunk
MULTI_CHUNK_SIZE = 32 * 1000 * 1000            # bigger files: 32 MB chunks
TOKEN_MARGIN_SECONDS = 90
ALLOWED_HOSTS = ("lareina.homes", "www.lareina.homes")
CAPTION_NOTE = (
    "TikTok inbox drafts do not take a caption from the API. "
    "Open the draft in TikTok and paste this caption before you post."
)

_LOCK = threading.Lock()


class TikTokError(Exception):
    pass


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _urlopen(request: urllib.request.Request, timeout: int = 60):
    return urllib.request.urlopen(request, timeout=timeout)


def _read_json(response) -> dict:
    raw = response.read()
    if not raw:
        return {}
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError):
        raise TikTokError("TikTok sent an unreadable reply.") from None
    return data if isinstance(data, dict) else {}


def _error_from_body(exc: urllib.error.HTTPError) -> TikTokError:
    code = getattr(exc, "code", 0)
    detail = ""
    try:
        raw = exc.read()
        data = json.loads(raw.decode("utf-8")) if raw else {}
        err = data.get("error")
        if isinstance(err, dict):
            detail = str(err.get("message") or err.get("code") or "")
        elif isinstance(err, str):
            detail = str(data.get("error_description") or err)
    except Exception:
        detail = ""
    message = f"TikTok request failed (HTTP {code})"
    if detail:
        message += f": {detail}"
    return TikTokError(message)


def _load_state() -> dict:
    try:
        data = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_state(state: dict) -> None:
    try:
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = TOKEN_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, TOKEN_FILE)
    except OSError:
        pass


def _save_latest(result: dict) -> None:
    try:
        LATEST_FILE.parent.mkdir(parents=True, exist_ok=True)
        LATEST_FILE.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError:
        pass


def latest() -> dict | None:
    try:
        data = json.loads(LATEST_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def configured() -> bool:
    return bool(
        os.environ.get("TIKTOK_CLIENT_KEY")
        and os.environ.get("TIKTOK_CLIENT_SECRET")
        and os.environ.get("TIKTOK_REDIRECT_URI")
    )


def connected() -> bool:
    return bool(_load_state().get("refresh_token") or os.environ.get("TIKTOK_REFRESH_TOKEN"))


def _oauth_post(fields: dict) -> dict:
    body = urllib.parse.urlencode(fields).encode("utf-8")
    request = urllib.request.Request(
        TOKEN_URL,
        data=body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Cache-Control": "no-cache",
        },
        method="POST",
    )
    try:
        with _urlopen(request, 20) as response:
            data = _read_json(response)
    except urllib.error.HTTPError as exc:
        raise _error_from_body(exc) from None
    except (urllib.error.URLError, OSError) as exc:
        raise TikTokError("Could not reach TikTok. " + str(getattr(exc, "reason", exc))) from None
    if data.get("error") or not data.get("access_token"):
        detail = data.get("error_description") or data.get("error") or "no access token"
        raise TikTokError("TikTok login failed: " + str(detail))
    return data


def _save_oauth(data: dict) -> dict:
    now = time.time()
    state = _load_state()
    state["access_token"] = data.get("access_token")
    state["expires_at"] = now + int(data.get("expires_in") or 0)
    if data.get("open_id"):
        state["open_id"] = data.get("open_id")
    if data.get("scope"):
        state["scope"] = data.get("scope")
    if data.get("refresh_token"):
        state["refresh_token"] = data.get("refresh_token")
        state["refresh_expires_at"] = now + int(data.get("refresh_expires_in") or 0)
    _write_state(state)
    return state


def _sync_refresh_to_render(refresh_token: str) -> bool:
    """Save the rotated refresh token to the Render service without a deploy."""
    api_key = os.environ.get("RENDER_API_KEY", "")
    service_id = os.environ.get("RENDER_SERVICE_ID", "")
    if not api_key or not service_id:
        return False
    body = json.dumps({"value": refresh_token}).encode("utf-8")
    request = urllib.request.Request(
        RENDER_ENV_URL.format(service=service_id),
        data=body,
        headers={
            "Authorization": "Bearer " + api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="PUT",
    )
    try:
        with _urlopen(request, 20) as response:
            response.read()
        return True
    except Exception:
        return False


def connect_with_code(code: str) -> dict:
    """Exchange a TikTok login code for tokens and store them."""
    if not configured():
        raise TikTokError("TikTok app keys are not set in Render.")
    data = _oauth_post({
        "client_key": os.environ.get("TIKTOK_CLIENT_KEY", ""),
        "client_secret": os.environ.get("TIKTOK_CLIENT_SECRET", ""),
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": os.environ.get("TIKTOK_REDIRECT_URI", ""),
    })
    if not data.get("refresh_token"):
        raise TikTokError("TikTok did not send a refresh token.")
    with _LOCK:
        state = _save_oauth(data)
        if state.get("refresh_token"):
            _sync_refresh_to_render(state["refresh_token"])
    return state


def access_token() -> str:
    """Return a valid access token. Refresh it with the stored refresh token."""
    if not configured():
        raise TikTokError(
            "TikTok app keys are not set. Add TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET "
            "and TIKTOK_REDIRECT_URI in Render."
        )
    with _LOCK:
        state = _load_state()
        token = state.get("access_token")
        expires = float(state.get("expires_at") or 0)
        if token and expires > time.time() + TOKEN_MARGIN_SECONDS:
            return str(token)
        old_refresh = state.get("refresh_token") or os.environ.get("TIKTOK_REFRESH_TOKEN", "")
        if not old_refresh:
            raise TikTokError("TikTok is not connected. Open /tiktok/login and approve.")
        try:
            data = _oauth_post({
                "client_key": os.environ.get("TIKTOK_CLIENT_KEY", ""),
                "client_secret": os.environ.get("TIKTOK_CLIENT_SECRET", ""),
                "grant_type": "refresh_token",
                "refresh_token": old_refresh,
            })
        except TikTokError as exc:
            raise TikTokError(
                "TikTok connection needs a new login. Open /tiktok/login and approve. (" + str(exc) + ")"
            ) from None
        new_state = _save_oauth(data)
        new_refresh = new_state.get("refresh_token") or old_refresh
        if new_refresh != old_refresh:
            _sync_refresh_to_render(new_refresh)
        return str(new_state.get("access_token"))


def _api_post(url: str, payload: dict, token: str) -> dict:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json; charset=UTF-8",
        },
        method="POST",
    )
    try:
        with _urlopen(request, 30) as response:
            data = _read_json(response)
    except urllib.error.HTTPError as exc:
        raise _error_from_body(exc) from None
    except (urllib.error.URLError, OSError) as exc:
        raise TikTokError("Could not reach TikTok. " + str(getattr(exc, "reason", exc))) from None
    error = data.get("error")
    if isinstance(error, dict) and error.get("code") not in (None, "", "ok"):
        raise TikTokError("TikTok refused the request: " + str(error.get("message") or error.get("code")))
    result = data.get("data")
    return result if isinstance(result, dict) else {}


def choose_chunks(video_size: int) -> tuple[int, int]:
    """Return (chunk_size, total_chunk_count) that follow TikTok's rules.

    Files up to 64 MB go in one chunk. Bigger files use 32 MB chunks, and
    total_chunk_count is floor(video_size / chunk_size). The last chunk then
    carries the rest, up to 64 MB.
    """
    if video_size <= 0:
        raise TikTokError("The video file is empty.")
    if video_size > MAX_VIDEO_SIZE:
        raise TikTokError("The video is larger than 4 GB.")
    if video_size <= SINGLE_CHUNK_LIMIT:
        return video_size, 1
    count = video_size // MULTI_CHUNK_SIZE
    if count > 1000:
        raise TikTokError("The video needs more than 1000 chunks.")
    return MULTI_CHUNK_SIZE, count


def init_inbox_upload(token: str, video_size: int) -> tuple[str, str]:
    chunk_size, count = choose_chunks(video_size)
    data = _api_post(
        INBOX_INIT_URL,
        {
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": video_size,
                "chunk_size": chunk_size,
                "total_chunk_count": count,
            }
        },
        token,
    )
    upload_url = data.get("upload_url")
    publish_id = data.get("publish_id")
    if not upload_url or not publish_id:
        raise TikTokError("TikTok did not return an upload link.")
    return str(upload_url), str(publish_id)


def upload_file(upload_url: str, path: Path, mime: str, video_size: int) -> None:
    chunk_size, count = choose_chunks(video_size)
    with path.open("rb") as handle:
        for index in range(count):
            start = index * chunk_size
            length = chunk_size if index < count - 1 else video_size - start
            blob = handle.read(length)
            if len(blob) != length:
                raise TikTokError("The video file changed while TikTok upload was running.")
            end = start + length - 1
            request = urllib.request.Request(
                upload_url,
                data=blob,
                headers={
                    "Content-Type": mime,
                    "Content-Length": str(length),
                    "Content-Range": f"bytes {start}-{end}/{video_size}",
                },
                method="PUT",
            )
            try:
                with _urlopen(request, 120) as response:
                    status = getattr(response, "status", None) or getattr(response, "code", 200)
                    response.read()
            except urllib.error.HTTPError as exc:
                raise _error_from_body(exc) from None
            except (urllib.error.URLError, OSError) as exc:
                raise TikTokError("Could not send the video to TikTok. " + str(getattr(exc, "reason", exc))) from None
            if status not in (200, 201, 206):
                raise TikTokError(f"TikTok upload failed (HTTP {status}).")


def fetch_status(token: str, publish_id: str) -> dict:
    return _api_post(STATUS_URL, {"publish_id": publish_id}, token)


def upload_video(path: Path, caption: str = "", day: str = "") -> dict:
    """Send one video file to the TikTok inbox as a draft.

    Returns a result dict. The caption is not sent to TikTok (the inbox video
    API has no caption field); it is returned for the user to paste.
    """
    path = Path(path)
    if not path.is_file():
        raise TikTokError("Video file not found.")
    mime = MIME_TYPES.get(path.suffix.lower())
    if not mime:
        raise TikTokError("Video must be MP4, MOV or WebM.")
    video_size = path.stat().st_size
    choose_chunks(video_size)
    token = access_token()
    upload_url, publish_id = init_inbox_upload(token, video_size)
    upload_file(upload_url, path, mime, video_size)
    try:
        status_data = fetch_status(token, publish_id)
        status = str(status_data.get("status") or "SEND_TO_USER_INBOX")
    except TikTokError:
        status_data = {}
        status = "PROCESSING_UPLOAD"
    if status == "FAILED":
        result = {
            "ok": False,
            "uploaded": False,
            "date": day,
            "publish_id": publish_id,
            "status": status,
            "error": str(status_data.get("fail_reason") or "TikTok could not process the video."),
            "caption": caption,
            "caption_note": CAPTION_NOTE,
            "video": path.name,
            "uploaded_at": _now_iso(),
        }
    else:
        result = {
            "ok": True,
            "uploaded": True,
            "date": day,
            "publish_id": publish_id,
            "status": status,
            "caption": caption,
            "caption_note": CAPTION_NOTE,
            "video": path.name,
            "uploaded_at": _now_iso(),
        }
    _save_latest(result)
    return result


def find_video(day: str, video_dir: Path | None = None) -> Path | None:
    base = Path(video_dir) if video_dir else VIDEOS_DIR
    for ext in (".mp4", ".mov", ".webm"):
        path = base / f"{day}{ext}"
        if path.is_file():
            return path
    return None


def caption_for(day: str, queue_dir: Path | None = None) -> tuple[str, str]:
    base = Path(queue_dir) if queue_dir else QUEUE_DIR
    try:
        payload = json.loads((base / f"{day}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise TikTokError(f"No queue file for {day}. Build the queue first.") from None
    product = payload.get("product") or {}
    video = payload.get("video") or {}
    caption = str(video.get("caption") or "").strip()
    link = str(product.get("link") or "").strip()
    host = (urlparse(link).hostname or "").lower()
    if not link.startswith("https://") or host not in ALLOWED_HOSTS:
        raise TikTokError("The caption link must go to the MAXMONEYSIX store (lareina.homes).")
    if caption.count(link) != 1:
        raise TikTokError("The queue caption must contain the store link.")
    if "paid link" not in caption.lower():
        raise TikTokError("The queue caption must disclose 'Paid link'.")
    return caption, link


def _skip(day: str, reason: str) -> dict:
    return {"ok": True, "uploaded": False, "skipped": True, "date": day, "reason": reason}


def upload_day(day: str, video_dir: Path | None = None, queue_dir: Path | None = None) -> dict:
    """Upload videos/YYYY-MM-DD.mp4 to the TikTok inbox with the day's caption."""
    if not DAY_RE.match(day or ""):
        return {"ok": False, "uploaded": False, "date": str(day), "error": "date must be YYYY-MM-DD"}
    video = find_video(day, video_dir)
    if not configured():
        return _skip(day, "TikTok app keys are not set in Render.")
    if not connected():
        return _skip(day, "TikTok is not connected. Open /tiktok/login and approve.")
    if video is None:
        return _skip(day, f"No daily video file yet. Add videos/{day}.mp4.")
    try:
        caption, link = caption_for(day, queue_dir)
        result = upload_video(video, caption, day)
        result["store_link"] = link
        _save_latest(result)
        return result
    except (TikTokError, OSError, ValueError) as exc:
        result = {"ok": False, "uploaded": False, "date": day, "error": str(exc), "video": video.name}
        _save_latest(result)
        return result
