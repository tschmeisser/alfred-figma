#!/usr/bin/env python3
"""Alfred Script Filter backend for Figma Search.

Reads files.json (from Alfred's workflow cache) and emits Alfred items for each
file, then for each page inside those files, plus a "Resync" item. Each item's
arg is a figma:// deep link so the desktop app opens it.

First-run behaviour: if the list is empty but a token + team id are configured,
a background sync is kicked off automatically (non-blocking) so the workflow
populates itself the first time it's used. The explicit "Resync" action is
unchanged and always available.
"""
import json
import os
import re
import subprocess
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# Regenerable data lives in Alfred's cache dir, never inside the workflow bundle.
# Falls back to a local .cache/ when run directly from the repo (no Alfred env).
CACHE = os.environ.get("alfred_workflow_cache") or os.path.join(HERE, ".cache")
FILES = os.path.join(CACHE, "files.json")
SYNC = os.path.join(HERE, "sync_files.py")
LOCK = os.path.join(CACHE, ".sync.lock")
SYNC_TIMEOUT = 180  # seconds a sync is assumed to still be running
ICON = {"path": "results.png"}  # bundled image, relative to the workflow dir

WEB_PREFIXES = (
    "https://www.figma.com",
    "https://figma.com",
    "http://www.figma.com",
)


def to_deeplink(url):
    """Convert a figma.com web URL into a figma:// desktop deep link."""
    url = (url or "").strip()
    if url.startswith("figma://"):
        return url
    for prefix in WEB_PREFIXES:
        if url.startswith(prefix):
            return "figma:/" + url[len(prefix):]
    return url


def load_files():
    try:
        with open(FILES) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def is_archived(entry):
    """True for files in an "Archived" folder (any level) or named "archive(d)"."""
    folders = (entry.get("subtitle") or "").lower().split(" / ")
    if "archived" in (f.strip() for f in folders):
        return True
    return bool(re.search(r"\barchived?\b", entry.get("name") or "", re.I))


def creds_present():
    def has(name):
        return bool(os.environ.get(name) or os.environ.get(name.upper()))
    return has("figma_token") and has("figma_team_id")


def sync_running():
    try:
        return (time.time() - os.path.getmtime(LOCK)) < SYNC_TIMEOUT
    except OSError:
        return False


def start_background_sync():
    """Fire-and-forget sync that survives this script exiting."""
    try:
        os.makedirs(CACHE, exist_ok=True)
        open(LOCK, "w").close()
        subprocess.Popen(
            ["/usr/bin/python3", SYNC],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True
    except OSError:
        return False


def file_item(entry):
    url = entry.get("url", "")
    if not url:
        return None
    name = entry.get("name") or url
    return {
        "title": name,
        "subtitle": entry.get("subtitle")
        or "↩ open in Figma desktop   ·   ⌘↩ open in browser",
        "arg": to_deeplink(url),
        "match": name,
        "valid": True,
        "icon": ICON,
        "mods": {"cmd": {"subtitle": "Open in browser", "arg": url}},
    }


def page_items(entry):
    """One item per page; opens the file at that page via ?node-id=."""
    url = entry.get("url", "")
    if not url:
        return []
    file_name = entry.get("name") or url
    path = entry.get("subtitle")
    where = f"{file_name}   ·   {path}" if path else file_name
    items = []
    for page in entry.get("pages") or []:
        if not isinstance(page, dict) or not page.get("id"):
            continue
        name = page.get("name") or page["id"]
        page_url = f"{url}?node-id={page['id'].replace(':', '-')}"
        items.append({
            "title": name,
            "subtitle": f"Page in {where}",
            "arg": to_deeplink(page_url),
            "match": name,
            "valid": True,
            "icon": ICON,
            "mods": {"cmd": {"subtitle": "Open page in browser",
                             "arg": page_url}},
        })
    return items


def empty_state_item():
    """Shown when there are no files yet — drives the first-run auto-sync."""
    if sync_running():
        return {
            "title": "Syncing your Figma files…",
            "subtitle": "This takes about a minute — search again shortly",
            "valid": False,
            "icon": ICON,
        }
    if creds_present():
        start_background_sync()
        return {
            "title": "Fetching your Figma files now…",
            "subtitle": "First-time sync started — search again in a moment",
            "valid": False,
            "icon": ICON,
        }
    return {
        "title": "Add your Figma token to begin",
        "subtitle": "Open the workflow config ([𝓍]) and set your token + team id",
        "valid": False,
        "icon": ICON,
    }


def main():
    files = [e for e in load_files() if isinstance(e, dict)]
    entries = [e for e in files if not is_archived(e)]
    items = [it for it in (file_item(e) for e in entries) if it]
    # Pages after files, so a file name match stays on top.
    if items:
        items += [it for e in entries for it in page_items(e)]

    if not files:
        items.append(empty_state_item())

    items.append({
        "title": "Resync files from Figma",
        "subtitle": "↩ refresh the file list from your team",
        "arg": "resync",
        "match": "resync refresh reload sync update",
        "valid": True,
        "icon": ICON,
    })

    print(json.dumps({"items": items}))


if __name__ == "__main__":
    main()
