#!/usr/bin/env python3
"""Download the vendored omkarcloud/tiktok-scraper (MIT) files at a fixed commit.

Used by the Dockerfile so the repo does not store third-party code.
Run from the app folder:  python3 scripts/fetch_vendor.py [out_dir]
"""

from __future__ import annotations

import io
import pathlib
import sys
import tarfile
import urllib.request

COMMIT = "127209e86ae663e2427baf171b8f92933fa12d02"
REPO = "omkarcloud/tiktok-scraper"
KEEP_FILES = {"fastjson.py", "config.py", "egress.py", "scraper_errors.py", "schema_fields.py", "LICENSE", "README.md"}
KEEP_DIRS = {"tiktok", "scraper_utils"}


def main() -> int:
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "vendor/tiktok_scraper")
    url = f"https://codeload.github.com/{REPO}/tar.gz/{COMMIT}"
    blob = urllib.request.urlopen(url, timeout=90).read()
    out.mkdir(parents=True, exist_ok=True)
    count = 0
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            parts = pathlib.PurePosixPath(member.name).parts
            if len(parts) < 2:
                continue
            rel = pathlib.PurePosixPath(*parts[1:])
            name = rel.name
            if not ((rel.parts[0] in KEEP_DIRS) or name in KEEP_FILES):
                continue
            if name.startswith("test_") or name.endswith(".http"):
                continue
            dest = out / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            handle = tf.extractfile(member)
            if handle is not None:
                dest.write_bytes(handle.read())
                count += 1
    print(f"Wrote {count} files to {out}")
    return 0 if count else 1


if __name__ == "__main__":
    sys.exit(main())
