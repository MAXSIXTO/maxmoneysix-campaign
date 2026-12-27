"""In-process credential loader for local pipeline runs.

Reads YouTube/ledger secrets from the Render API into os.environ only:
never printed, never written to disk, never logged. Falls back silently
when RENDER_API_KEY is absent - callers then see youtube.status() as
incomplete and skip the stage.
"""
from __future__ import annotations

import json
import os
import urllib.request

SERVICE = "srv-dcmtt16k1f9s73f315j0"
GROUP = "evg-dcn0js3tqb8s73bhbgv0"
NEEDED = ["YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN", "LEDGER_SECRET"]


def _get(url: str, key: str) -> dict:
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + key})
    return json.load(urllib.request.urlopen(request, timeout=30))


def load_render_env() -> bool:
    """Pull missing YouTube env vars from Render into this process. True if complete."""
    import youtube
    if all(youtube.status().values()):
        return True
    key = os.environ.get("RENDER_API_KEY", "").strip()
    if not key:
        return False
    try:
        values: dict[str, str] = {}
        svc = _get(f"https://api.render.com/v1/services/{SERVICE}/env-vars", key)
        for item in (svc if isinstance(svc, list) else svc.get("envVars", [])):
            env_var = item.get("envVar", item)
            values[env_var.get("key")] = env_var.get("value")
        group = _get(f"https://api.render.com/v1/env-groups/{GROUP}", key)
        env_group = group.get("envGroup", group)
        for item in (env_group.get("envVars") or []):
            env_var = item.get("envVar", item)
            values[env_var.get("key")] = env_var.get("value")
        for name in NEEDED:
            if values.get(name):
                os.environ[name] = values[name]
    except Exception:
        return False
    return all(youtube.status().values())
