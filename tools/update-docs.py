#!/usr/bin/env python3
"""Keep the TrustPager API docs and help center articles on this computer, as plain files.

When to use:
- Before answering "how do I ..." or "can TrustPager ..." questions: the answer is usually in a
  file here, and searching files is faster and more exact than guessing.
- Any time: it downloads only what changed, so running it often costs nothing.

What it gives you (under ~/.claude/bos-docs/):
- api-docs/      every API resource and endpoint as one small Markdown file, the same pages as
                 https://docs.trustpager.com. Start at api-docs/README.md.
- help-center/   every help center article as one Markdown file, the same articles as
                 https://www.trustpager.com/help-center. Start at help-center/README.md.

Search them with grep, for example:
    grep -ril "recurring invoice" ~/.claude/bos-docs/help-center/articles | head
    grep -rl "MCP tool:.*create_contact" ~/.claude/bos-docs/api-docs/api

How it stays current: TrustPager publishes both packs with a small version file. This script reads
that file and downloads a pack only when its fingerprint differs from the copy on this computer.
No API key is used: the docs are public.

Usage:
    python tools/update-docs.py            update whatever changed (quiet when nothing did)
    python tools/update-docs.py --status   show what is installed, change nothing
    python tools/update-docs.py --force    download both packs again
    python tools/update-docs.py --json     print the result as JSON
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trustpager_api import (  # noqa: E402
    BOSError,
    emit_error_and_exit,
    emit_json,
    force_utf8_stdout,
)

VERSION_URL = "https://downloads.trustpager.net/kit/version.json"
DOWNLOAD_HOST = "https://downloads.trustpager.net/"
DOCS_DIR = Path(os.environ.get("BOS_DOCS_DIR") or (Path.home() / ".claude" / "bos-docs"))
STATE_FILE = "installed.json"
PACKS = ("api-docs", "help-center")
ALLOWED_SUFFIXES = {".md", ".txt", ".json"}
MAX_PACK_BYTES = 60 * 1024 * 1024      # a pack is a few megabytes; refuse anything wildly bigger
MAX_UNPACKED_BYTES = 300 * 1024 * 1024
MAX_FILES = 20000


def _is_offline() -> bool:
    return os.environ.get("BOS_OFFLINE", "").strip().lower() in {"1", "true", "yes", "on"}


def _fetch(url: str, limit: int) -> bytes:
    if not url.startswith(DOWNLOAD_HOST):
        raise BOSError(f"Refusing to download from an unexpected address: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "BusinessOperatingSystem/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read(limit + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise BOSError(f"Could not download {url}. Check your internet connection. ({e})") from None
    if len(data) > limit:
        raise BOSError(f"{url} is larger than expected; nothing was installed.")
    return data


def _installed() -> dict:
    try:
        data = json.loads((DOCS_DIR / STATE_FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _safe_members(z: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """Only plain text files with ordinary relative names. Anything else stops the install."""
    members = [m for m in z.infolist() if not m.is_dir()]
    if len(members) > MAX_FILES:
        raise BOSError("The docs pack holds far more files than expected; nothing was installed.")
    total = 0
    for m in members:
        name = PurePosixPath(m.filename)
        if (name.is_absolute() or ".." in name.parts or "\\" in m.filename or ":" in m.filename
                or name.suffix.lower() not in ALLOWED_SUFFIXES):
            raise BOSError(f"The docs pack holds an unexpected file ({m.filename}); nothing was installed.")
        total += m.file_size
    if total > MAX_UNPACKED_BYTES:
        raise BOSError("The docs pack is far larger than expected; nothing was installed.")
    return members


def _install(name: str, data: bytes) -> int:
    """Unpack into a fresh folder beside the old one, then swap, so a failed download never leaves
    half a set of docs behind."""
    fresh = DOCS_DIR / f".{name}.new"
    old = DOCS_DIR / f".{name}.old"
    final = DOCS_DIR / name
    for leftover in (fresh, old):
        if leftover.exists():
            shutil.rmtree(leftover)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        members = _safe_members(z)
        for m in members:
            target = fresh.joinpath(*PurePosixPath(m.filename).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(m))
    if final.exists():
        final.rename(old)
    fresh.rename(final)
    if old.exists():
        shutil.rmtree(old, ignore_errors=True)
    return len(members)


def update(force: bool = False) -> dict:
    if _is_offline():
        raise BOSError("BOS is in offline mode (BOS_OFFLINE is set); the docs were not checked.")
    try:
        version = json.loads(_fetch(VERSION_URL, 1024 * 1024))
    except json.JSONDecodeError:
        raise BOSError("The docs version file could not be read; nothing was changed.") from None
    packs = version.get("packs") if isinstance(version, dict) else None
    if not isinstance(packs, dict):
        raise BOSError("The docs version file is not in the expected shape; nothing was changed.")
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    state = _installed()
    result: dict = {"folder": str(DOCS_DIR), "updated": [], "unchanged": []}
    for name in PACKS:
        want = packs.get(name) or {}
        sha, url = str(want.get("sha256") or ""), str(want.get("url") or "")
        if len(sha) != 64 or not url:
            raise BOSError(f"The docs version file has no usable entry for {name}; nothing was changed.")
        have = (state.get(name) or {}).get("sha256")
        if not force and have == sha and (DOCS_DIR / name / "README.md").exists():
            result["unchanged"].append(name)
            continue
        data = _fetch(url, MAX_PACK_BYTES)
        if hashlib.sha256(data).hexdigest() != sha:
            raise BOSError(f"The {name} download did not match its fingerprint; it was not installed. Try again in a few minutes.")
        files = _install(name, data)
        state[name] = {"sha256": sha, "files": files, "published_at": version.get("published_at")}
        (DOCS_DIR / STATE_FILE).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        result["updated"].append({"pack": name, "files": files})
    return result


def status() -> dict:
    state = _installed()
    return {
        "folder": str(DOCS_DIR),
        "installed": {n: state.get(n) for n in PACKS if (DOCS_DIR / n / "README.md").exists()},
        "missing": [n for n in PACKS if not (DOCS_DIR / n / "README.md").exists()],
    }


def main() -> None:
    force_utf8_stdout()
    ap = argparse.ArgumentParser(description="Keep the TrustPager API docs and help articles on this computer as plain files.")
    ap.add_argument("--status", action="store_true", help="show what is installed, change nothing")
    ap.add_argument("--force", action="store_true", help="download both packs again")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    args = ap.parse_args()
    try:
        out = status() if args.status else update(force=args.force)
    except BOSError as e:
        emit_error_and_exit(str(e))
        return
    if args.json:
        emit_json(out)
        return
    if args.status:
        for name, info in out["installed"].items():
            print(f"{name}: {info.get('files') if info else '?'} files, published {info.get('published_at') if info else '?'}")
        for name in out["missing"]:
            print(f"{name}: not installed. Run: python tools/update-docs.py")
    else:
        for item in out["updated"]:
            print(f"updated {item['pack']}: {item['files']} files")
        if not out["updated"]:
            print("docs are up to date")
    print(f"folder: {out['folder']}")


if __name__ == "__main__":
    main()
