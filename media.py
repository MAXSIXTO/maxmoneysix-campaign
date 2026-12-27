import json,re
from pathlib import Path
from urllib.parse import urlparse
class MediaError(Exception): pass
HERE = Path(__file__).resolve().parent
QUEUE_DIR = HERE / "queue"
VIDEOS_DIR = HERE / "videos"
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MIME_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}
ALLOWED_HOSTS = ("lareina.homes", "www.lareina.homes")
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
        raise MediaError(f"No queue file for {day}. Build the queue first.") from None
    product = payload.get("product") or {}
    video = payload.get("video") or {}
    caption = str(video.get("caption") or "").strip()
    link = str(product.get("link") or "").strip()
    host = (urlparse(link).hostname or "").lower()
    if not link.startswith("https://") or host not in ALLOWED_HOSTS:
        raise MediaError("The caption link must go to the MAXMONEYSIX store (lareina.homes).")
    if caption.count(link) != 1:
        raise MediaError("The queue caption must contain the store link.")
    if "paid link" not in caption.lower():
        raise MediaError("The queue caption must disclose 'Paid link'.")
    return caption, link


