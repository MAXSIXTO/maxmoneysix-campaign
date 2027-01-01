#!/usr/bin/env python3
"""Zero-dependency web view for the MAXMONEYSIX daily campaign.

Standard library only. No keys, no database, no third-party packages.

Endpoints:
  GET /ok                 health check
  GET /                   HTML page with the latest queue markdown
  GET /latest.json        latest queue JSON
  GET /latest.md          latest queue markdown
  GET /dates              list of available queue dates
  GET /queue/YYYY-MM-DD.json or .md
  GET /pack               hand-posting HTML page for today's 120-slot pack
  GET /pack/YYYY-MM-DD    hand-posting HTML page for one day
  GET /pack/latest.md     latest high-volume pack (also .json and .csv)
  GET /pack/latest-x.csv  X posts CSV only (120 rows)
  GET /pack/latest-pinterest.csv  Pinterest pins CSV only (120 rows)
  GET /pack/latest-video.csv      video scripts and captions CSV only (120 rows)
  GET /pack/YYYY-MM-DD.md, .json, .csv, -x.csv, -pinterest.csv, -video.csv
  GET /products           products.json
  GET /actors             actors.json
  GET /status             last /run result
  POST /run               build today's queue (optional ?date=, ?product=, ?actor=)
  POST /daily             run the daily job now: scan trends + build today's queue
  GET /trends/latest      latest trend scan JSON
  GET /schedule           24/7 scheduler state and last daily job

  GET /youtube/login       start OAuth consent (redirects to Google)
  GET /youtube/callback    OAuth landing page; shows the refresh token once
  GET /youtube/status      which YouTube secrets are present (booleans only)
  GET /youtube/verify      prove refresh renewal, channel identity, analytics

The scheduler thread runs the daily job once per UTC day (see jobs.py).

A failed run never deletes the last good queue. The page shows the error and
keeps serving the last good queue until a later run succeeds.
"""

from __future__ import annotations

import html
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import jobs
import manual
import pack
import presend
import youtube
import reina_scout
SCOUT_ONLY = os.getenv("MM6_MODE","scout") != "campaign"

HERE = Path(__file__).resolve().parent
QUEUE_DIR = HERE / "queue"
TRENDS_DIR = HERE / "trends"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.(md|json)$")
PACK_FILES = {
    "md": ("{day}.pack.md", "text/markdown; charset=utf-8"),
    "json": ("{day}.pack.json", "application/json; charset=utf-8"),
    "csv": ("{day}.pack.csv", "text/csv; charset=utf-8"),
}
PACK_BUILD_LOCK = threading.Lock()
ID_RE = re.compile(r"^[a-z0-9-]+$")

STATE_LOCK = threading.Lock()
LAST_RUN: dict | None = None

YOUTUBE_STATES: dict[str, float] = {}
OAUTH_LOCK = threading.Lock()
MANUAL_RUN_LOCK = threading.Lock()


class RunError(Exception):
    def __init__(self, message: str, steps: list[dict] | None = None):
        super().__init__(message)
        self.steps = steps or []


def set_last_run(result: dict) -> None:
    global LAST_RUN
    with STATE_LOCK:
        LAST_RUN = result


def get_last_run() -> dict | None:
    with STATE_LOCK:
        return dict(LAST_RUN) if LAST_RUN else None


def queue_dates() -> list[str]:
    if not QUEUE_DIR.exists():
        return []
    dates = {p.stem for p in QUEUE_DIR.glob("*.md") if DATE_RE.match(p.stem)}
    return sorted(dates, reverse=True)


def latest_date() -> str | None:
    dates = queue_dates()
    return dates[0] if dates else None


def latest_pack_day() -> str | None:
    if not QUEUE_DIR.exists():
        return None
    dates = {p.name[:10] for p in QUEUE_DIR.glob("*.pack.json") if DATE_RE.match(p.name[:10])}
    return max(dates) if dates else None


def ensure_pack(day: str) -> bool:
    """Build and write the day's pack if it is missing. No scan, no network."""
    path = QUEUE_DIR / f"{day}.pack.json"
    if path.is_file():
        return True
    with PACK_BUILD_LOCK:
        if path.is_file():
            return True
        try:
            payload = pack.build_pack(date.fromisoformat(day))
            pack.write_pack(payload, QUEUE_DIR)
        except Exception:
            return False
    return path.is_file()


def resolve_pack_day(day: str | None = None) -> str | None:
    """Return a day that has a pack JSON. Builds today's pack on demand."""
    today = date.today().isoformat()
    explicit = day is not None
    target = day or today
    if not DATE_RE.match(target):
        return None
    if not (QUEUE_DIR / f"{target}.pack.json").is_file() and target == today and not SCOUT_ONLY:
        ensure_pack(target)
    if (QUEUE_DIR / f"{target}.pack.json").is_file():
        return target
    if not explicit:
        return latest_pack_day()
    return None


def pack_file(day: str, kind: str) -> tuple[Path, str] | None:
    entry = PACK_FILES.get(kind)
    if not entry:
        return None
    template, ctype = entry
    return QUEUE_DIR / template.format(day=day), ctype


def latest_trends() -> bytes | None:
    if not TRENDS_DIR.is_dir():
        return None
    files = sorted((p for p in TRENDS_DIR.glob("*.json") if DATE_RE.match(p.stem)), reverse=True)
    if not files:
        return None
    try:
        return files[0].read_bytes()
    except OSError:
        return None


def read_queue(name: str) -> bytes | None:
    if not NAME_RE.match(name):
        return None
    path = QUEUE_DIR / name
    if not path.is_file():
        return None
    return path.read_bytes()


def queue_summary(day: str) -> dict:
    raw = read_queue(f"{day}.json")
    if not raw:
        return {}
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeError):
        return {}
    product = payload.get("product", {})
    actor = payload.get("actor", {})
    return {
        "product": product.get("name", ""),
        "actor": actor.get("name", ""),
        "link": product.get("link", ""),
        "warnings": payload.get("warnings", []),
    }


def run_campaign(query: dict) -> dict:
    day = (query.get("date") or [date.today().isoformat()])[0]
    if not DATE_RE.match(day):
        raise RunError("date must be YYYY-MM-DD")
    try:
        date.fromisoformat(day)
    except ValueError:
        raise RunError("date must be a real YYYY-MM-DD date") from None
    cmd = [sys.executable, str(HERE / "campaign.py"), "--date", day]
    product = (query.get("product") or [""])[0]
    actor = (query.get("actor") or [""])[0]
    if product:
        if not ID_RE.match(product):
            raise RunError("product id must use lowercase letters, numbers and dashes")
        cmd += ["--product", product]
    if actor:
        if not ID_RE.match(actor):
            raise RunError("actor id must use lowercase letters, numbers and dashes")
        cmd += ["--actor", actor]
    logs: list[dict] = []
    try:
        proc = subprocess.run(cmd, cwd=str(HERE), capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        logs.append({"script": "campaign.py", "exit_code": 124, "output": "", "error": "timed out after 60 seconds"})
        raise RunError("campaign.py timed out after 60 seconds", logs) from None
    logs.append({
        "script": "campaign.py",
        "exit_code": proc.returncode,
        "output": proc.stdout[-2000:],
        "error": proc.stderr[-2000:],
    })
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        reason = detail[-1] if detail else f"exit code {proc.returncode}"
        raise RunError(f"Queue build failed: {reason}", logs)
    summary = queue_summary(day)
    return {
        "ok": True,
        "date": day,
        "queue_json": f"/queue/{day}.json",
        "queue_md": f"/queue/{day}.md",
        "product": summary.get("product", ""),
        "actor": summary.get("actor", ""),
        "link": summary.get("link", ""),
        "warnings": summary.get("warnings", []),
        "steps": logs,
    }


def json_file(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b"{}"


class Handler(BaseHTTPRequestHandler):
    server_version = "MaxMoneySixCampaign/1.0"

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("%s - %s\n" % (self.address_string(), urlparse(self.path).path))

    def send_bytes(self, body: bytes, content_type: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        self.send_bytes(body, "application/json; charset=utf-8", status)

    def send_html(self, body: str, status: int = 200) -> None:
        self.send_bytes(body.encode("utf-8"), "text/html; charset=utf-8", status)

    def send_redirect(self, url: str) -> None:
        self.send_response(302)
        self.send_header("Location", url)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"

        if path == "/ok":
            self.send_json({"ok": True})
            return

        if path == "/status":
            self.send_json({"last_run": get_last_run(), "latest_queue": latest_date()})
            return

        if path == "/products":
            self.send_bytes(json_file(HERE / "products.json"), "application/json; charset=utf-8")
            return

        if path == "/actors":
            self.send_bytes(json_file(HERE / "actors.json"), "application/json; charset=utf-8")
            return

        if path in ("/", "/index.html"):
            day = latest_date()
            md = ""
            if day:
                raw = read_queue(f"{day}.md")
                md = raw.decode("utf-8", "replace") if raw else ""
            last = get_last_run()
            banner = ""
            if last and not last.get("ok"):
                failed_day = html.escape(str(last.get("date", "")))
                error = html.escape(str(last.get("error", "unknown error")))
                kept = f"Showing the last good queue for <b>{html.escape(day)}</b>." if day else "No earlier queue is available yet."
                banner = (
                    "<div style='background:#fdecea;border:1px solid #f5c2c0;color:#7a1c16;"
                    "padding:1rem;border-radius:8px;margin-bottom:1rem'>"
                    f"<b>Last run failed for {failed_day}.</b><br>{error}<br>{kept}"
                    "</div>"
                )
            elif last and last.get("ok"):
                banner = (
                    "<div style='background:#e8f5e9;border:1px solid #b7dfba;color:#1b5e20;"
                    "padding:0.75rem 1rem;border-radius:8px;margin-bottom:1rem'>"
                    f"Last run succeeded for <b>{html.escape(str(last.get('date', '')))}</b>."
                    "</div>"
                )
            page = (
                "<!doctype html><html><head><meta charset='utf-8'>"
                "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                "<title>MAXMONEYSIX Campaign</title>"
                "<style>body{font-family:system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;line-height:1.5;background:#0b0b0b;color:#f5e6b8}"
                "pre{white-space:pre-wrap;background:#151515;padding:1rem;border-radius:8px;border:1px solid #5a4a1f;color:#f5e6b8}"
                "a{color:#e8c766}h1{color:#e8c766}</style></head><body>"
                "<h1>MAXMONEYSIX Daily Campaign</h1>"
                + banner
                + (
                    f"<p>Latest queue: <b>{html.escape(day)}</b> "
                    f"<a href='/latest.md'>markdown</a> · <a href='/latest.json'>JSON</a></p>"
                    f"<p><a href='/pack'><b>Open the manual post pack (120 slots)</b></a> · "
                    f"<a href='/pack/latest.md'>full pack</a> · "
                    f"<a href='/pack/latest-x.csv'>X CSV</a> · "
                    f"<a href='/pack/latest-pinterest.csv'>Pinterest CSV</a> · "
                    f"<a href='/pack/latest-video.csv'>video scripts CSV</a> · "
                    f"<a href='/dates'>all dates</a> · <a href='/products'>products</a> · "
                    f"<a href='/actors'>actors</a> · <a href='/status'>run status</a></p>"
                    if day
                    else "<p>No queue files yet. Run <code>/run</code>.</p>"
                )
                + f"<pre>{html.escape(md)}</pre></body></html>"
            )
            self.send_bytes(page.encode("utf-8"), "text/html; charset=utf-8")
            return

        if path == "/dates":
            self.send_json({"dates": queue_dates()})
            return

        if path in ("/latest.json", "/latest.md"):
            day = latest_date()
            if not day:
                self.send_json({"error": "no queue files yet"}, 404)
                return
            ext = path.rsplit(".", 1)[1]
            raw = read_queue(f"{day}.{ext}")
            ctype = "application/json; charset=utf-8" if ext == "json" else "text/markdown; charset=utf-8"
            self.send_bytes(raw or b"", ctype)
            return

        if path.startswith("/queue/"):
            name = path[len("/queue/"):]
            raw = read_queue(name)
            if raw is None:
                self.send_json({"error": "queue file not found"}, 404)
                return
            ctype = "application/json; charset=utf-8" if name.endswith(".json") else "text/markdown; charset=utf-8"
            self.send_bytes(raw, ctype)
            return

        if path in ("/pack", "/pack/latest"):
            self.handle_pack_page(None)
            return

        if path.startswith("/pack/"):
            rest = path[len("/pack/"):]
            if DATE_RE.match(rest):
                self.handle_pack_page(rest)
                return
            day_text: str | None = None
            if rest.startswith("latest."):
                kind = rest[len("latest."):]
            elif rest.startswith("latest-"):
                kind = rest[len("latest-"):]
            else:
                match = re.match(r"^(\d{4}-\d{2}-\d{2})(?:-(x\.csv|pinterest\.csv|video\.csv)|\.(md|json|csv))$", rest)
                if match:
                    day_text = match.group(1)
                    kind = match.group(2) or match.group(3)
                else:
                    kind = ""
            if kind not in PACK_FILES and kind not in manual.SPLIT_FIELDS:
                self.send_json({"error": "pack file not found"}, 404)
                return
            day = resolve_pack_day(day_text)
            if not day:
                self.send_json({"error": "pack file not found"}, 404)
                return
            if kind in manual.SPLIT_FIELDS:
                try:
                    payload = json.loads((QUEUE_DIR / f"{day}.pack.json").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    self.send_json({"error": "pack file not found"}, 404)
                    return
                text = manual.split_csv(payload, kind)
                self.send_bytes(text.encode("utf-8"), "text/csv; charset=utf-8")
                return
            entry = pack_file(day, kind)
            if not entry:
                self.send_json({"error": "pack file not found"}, 404)
                return
            path_obj, ctype = entry
            try:
                raw = path_obj.read_bytes()
            except OSError:
                raw = None
            if raw is None:
                self.send_json({"error": "pack file not found"}, 404)
                return
            self.send_bytes(raw, ctype)
            return

        if path == "/run":
            self.send_json({"error": "use POST /run"}, 405)
            return

        if path == "/trends/latest":
            if SCOUT_ONLY:
                payload = reina_scout.latest()
                self.send_json(payload or {"error":"No scout snapshot"}, 200 if payload else 404)
                return
            raw = latest_trends()
            if raw is None:
                self.send_json({"error": "no trend scan files yet"}, 404)
                return
            self.send_bytes(raw, "application/json; charset=utf-8")
            return

        if path == "/schedule":
            if SCOUT_ONLY:
                self.send_json({"scheduler":dict(reina_scout.STATE)})
                return
            self.send_json({"scheduler": jobs.scheduler_state(), "last_daily": jobs.load_last()})
            return

        if path == "/youtube/login":
            self.handle_youtube_login()
            return

        if path == "/youtube/callback":
            self.handle_youtube_callback(parse_qs(parsed.query))
            return

        if path == "/youtube/status":
            self.send_json({"settings": youtube.status(), "redirect_uri": youtube.redirect_uri()})
            return

        if path == "/youtube/verify":
            try:
                self.send_json(youtube.verify_access())
            except youtube.YouTubeError as exc:
                self.send_json({"ok": False, "error": str(exc)}, 503)
            return


        self.send_json({"error": "not found"}, 404)

    def admin_authorized(self) -> bool:
        expected = os.environ.get("MM6_ADMIN_TOKEN", "")
        supplied = self.headers.get("Authorization", "")
        return bool(expected) and secrets.compare_digest(supplied.encode(), ("Bearer " + expected).encode())

    def do_POST(self) -> None:
        if SCOUT_ONLY:
            self.send_json({"error":"Research only"},403)
            return
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        if not self.admin_authorized():
            self.send_json({"error": "unauthorized"}, 401)
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(min(length, 65536))
        if path == "/run":
            self.handle_run(parse_qs(parsed.query))
            return
        if path == "/daily":
            self.handle_daily(parse_qs(parsed.query))
            return
        if path == "/youtube/upload":
            day = (parse_qs(parsed.query).get("date") or [datetime.now(timezone.utc).date().isoformat()])[0]
            result = youtube.upload_day(day)
            self.send_json(result, 200 if result.get("ok") else 500)
            return
        self.send_json({"error": "not found"}, 404)

    def handle_pack_page(self, day_text: str | None) -> None:
        day = resolve_pack_day(day_text)
        if not day:
            self.send_html("<p>No daily pack is available yet. Try again in a moment.</p>", 404)
            return
        try:
            raw = (QUEUE_DIR / f"{day}.pack.json").read_text(encoding="utf-8")
            payload = json.loads(raw)
        except (OSError, ValueError):
            self.send_html("<p>The daily pack file is not readable.</p>", 500)
            return
        gate = presend.check_pack(payload)
        self.send_html(manual.render_pack_page(payload, gate, day))

    def handle_youtube_login(self) -> None:
        if not youtube.env("client_id") or not youtube.env("client_secret"):
            self.send_html("<p>Add YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET in Render.</p>", 400)
            return
        state = secrets.token_urlsafe(32)
        with OAUTH_LOCK:
            now = time.monotonic()
            for old in list(YOUTUBE_STATES):
                if YOUTUBE_STATES[old] <= now:
                    del YOUTUBE_STATES[old]
            if len(YOUTUBE_STATES) >= 100:
                self.send_json({"error": "too many pending logins"}, 429)
                return
            YOUTUBE_STATES[state] = now + 600
        self.send_redirect(youtube.login_url(state))

    def handle_youtube_callback(self, query: dict) -> None:
        state = (query.get("state") or [""])[0]
        code = (query.get("code") or [""])[0]
        with OAUTH_LOCK:
            expires = YOUTUBE_STATES.pop(state, 0)
        if not state or expires <= time.monotonic() or not code:
            self.send_html("<p>Login not completed. Open /youtube/login again.</p>", 403)
            return
        try:
            token = youtube.refresh_token_from_code(code)
        except youtube.YouTubeError as exc:
            self.send_html("<p>" + html.escape(str(exc)) + "</p>", 400)
            return
        # Shown only, never stored here: uploads use the token saved in Render.
        self.send_html(
            "<p>Copy into Render as <b>YOUTUBE_REFRESH_TOKEN</b> (group MM6). Keep it private.</p>"
            f"<textarea readonly rows='4' cols='60' onclick='this.select()'>{html.escape(token)}</textarea>"
        )

    def handle_daily(self, query: dict) -> None:
        day_text = (query.get("date") or [date.today().isoformat()])[0]
        if not DATE_RE.match(day_text):
            self.send_json({"ok": False, "error": "date must be YYYY-MM-DD"}, 400)
            return
        try:
            day = date.fromisoformat(day_text)
        except ValueError:
            self.send_json({"ok": False, "error": "date must be a real YYYY-MM-DD date"}, 400)
            return
        product = (query.get("product") or [""])[0] or None
        actor = (query.get("actor") or [""])[0] or None
        result = jobs.run_daily(day, product, actor)
        self.send_json(result, 200 if result.get("ok") else 500)

    def handle_run(self, query: dict) -> None:
        day = (query.get("date") or [date.today().isoformat()])[0]
        finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            result = run_campaign(query)
            result["finished_at"] = finished_at
            set_last_run(result)
            self.send_json(result)
        except Exception as exc:
            steps = getattr(exc, "steps", [])
            failure = {
                "ok": False,
                "date": day,
                "error": str(exc),
                "finished_at": finished_at,
                "kept_queue_date": latest_date(),
                "steps": steps,
            }
            set_last_run(failure)
            self.send_json(failure, 500)


def main() -> None:
    port = int(os.environ.get("PORT", "10000"))
    if SCOUT_ONLY:
        if os.getenv("ENABLE_SCHEDULER","1") != "0":
            threading.Thread(target=reina_scout.watch,daemon=True).start()
    else:
        jobs.start_scheduler()
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"MAXMONEYSIX Campaign server on 0.0.0.0:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
