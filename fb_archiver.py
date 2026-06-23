#!/usr/bin/env python3
"""
WACD Facebook Page Archiver
============================
Polls the WACD Facebook page via the Graph API and saves a complete
snapshot of all posts and comments to a timestamped JSON file.

Run daily (e.g. via cron or GitHub Actions). Each snapshot is a
standalone, self-describing record. The folder of snapshots, committed
to a Git repository, provides a cryptographically verifiable chain of
evidence for PRA responses.

Requirements:
    pip install requests python-dotenv

Setup:
    1. Create a .env file (see README.md) with your credentials.
    2. Run once manually to verify: python fb_archiver.py
    3. Schedule daily via cron or GitHub Actions.

Author: Generated for WACD PRA compliance archiving
"""

import os
import json
import hashlib
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

load_dotenv()

PAGE_ID          = os.getenv("FB_PAGE_ID")          # numeric page ID
PAGE_ACCESS_TOKEN = os.getenv("FB_PAGE_ACCESS_TOKEN") # long-lived page token
ARCHIVE_DIR      = os.getenv("ARCHIVE_DIR", "./archive")
GRAPH_API_VER    = "v21.0"
BASE_URL         = f"https://graph.facebook.com/{GRAPH_API_VER}"

# Fields to capture per post
POST_FIELDS = (
    "id,message,story,created_time,updated_time,"
    "permalink_url,full_picture,attachments,"
    "from,is_hidden,is_expired"
)

# Fields to capture per comment (and nested replies)
COMMENT_FIELDS = (
    "id,message,created_time,from,like_count,"
    "is_hidden,can_hide,parent"
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Graph API helpers
# ---------------------------------------------------------------------------

def _get(endpoint: str, params: dict) -> dict:
    """GET a Graph API endpoint, raising on HTTP or API errors."""
    params["access_token"] = PAGE_ACCESS_TOKEN
    url = f"{BASE_URL}/{endpoint}"
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"Graph API error: {data['error']}")
    return data


def paginate(endpoint: str, params: dict) -> list:
    """Follow Graph API pagination cursors and return all items."""
    items = []
    data = _get(endpoint, params)
    items.extend(data.get("data", []))
    while "next" in data.get("paging", {}).get("cursors", {}):
        after = data["paging"]["cursors"]["after"]
        data = _get(endpoint, {**params, "after": after})
        items.extend(data.get("data", []))
    # Handle next-URL pagination (older style)
    while "next" in data.get("paging", {}):
        next_url = data["paging"]["next"]
        resp = requests.get(next_url, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        items.extend(data.get("data", []))
    return items


# ---------------------------------------------------------------------------
# Data collection
# ---------------------------------------------------------------------------

def fetch_comments(post_id: str) -> list:
    """Fetch all comments (and nested replies) for a post."""
    comments = paginate(
        f"{post_id}/comments",
        {
            "fields": COMMENT_FIELDS,
            "filter": "stream",   # includes hidden comments
            "limit": 100,
        }
    )
    # Fetch replies for each comment
    for comment in comments:
        replies = paginate(
            f"{comment['id']}/comments",
            {"fields": COMMENT_FIELDS, "limit": 100}
        )
        if replies:
            comment["replies"] = replies
    return comments


def fetch_posts() -> list:
    """Fetch all posts from the page feed."""
    log.info("Fetching posts from page %s …", PAGE_ID)
    posts = paginate(
        f"{PAGE_ID}/posts",
        {"fields": POST_FIELDS, "limit": 100}
    )
    log.info("Found %d posts. Fetching comments …", len(posts))
    for i, post in enumerate(posts, 1):
        post_id = post["id"]
        try:
            post["comments"] = fetch_comments(post_id)
            log.info(
                "  [%d/%d] %s — %d comment(s)",
                i, len(posts), post_id, len(post["comments"])
            )
        except Exception as exc:
            log.warning("  Could not fetch comments for %s: %s", post_id, exc)
            post["comments"] = []
            post["_comment_error"] = str(exc)
    return posts


# ---------------------------------------------------------------------------
# Snapshot assembly & storage
# ---------------------------------------------------------------------------

def sha256_of(obj) -> str:
    """Return SHA-256 hex digest of a JSON-serialised object."""
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_snapshot(posts: list) -> dict:
    """Wrap posts in a metadata envelope."""
    captured_at = datetime.now(timezone.utc).isoformat()
    snapshot = {
        "schema_version": "1.0",
        "agency": "Washington Association of Conservation Districts (WACD)",
        "page_id": PAGE_ID,
        "captured_at_utc": captured_at,
        "graph_api_version": GRAPH_API_VER,
        "post_count": len(posts),
        "total_comments": sum(len(p.get("comments", [])) for p in posts),
        "posts": posts,
    }
    # Add content hash AFTER the posts are embedded
    snapshot["content_sha256"] = sha256_of(posts)
    return snapshot


def save_snapshot(snapshot: dict) -> Path:
    """Write snapshot to a date-stamped JSON file. Returns the file path."""
    archive_path = Path(ARCHIVE_DIR)
    archive_path.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"wacd_fb_{ts}.json"
    out_path = archive_path / filename

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2, ensure_ascii=False)

    log.info("Snapshot saved → %s  (SHA-256: %s)",
             out_path, snapshot["content_sha256"])
    return out_path


# ---------------------------------------------------------------------------
# Integrity log
# ---------------------------------------------------------------------------

def append_to_manifest(snapshot: dict, file_path: Path):
    """
    Append a one-line entry to manifest.jsonl — a running log of every
    snapshot ever taken. This file is the quick-reference chain of custody.
    """
    manifest_path = Path(ARCHIVE_DIR) / "manifest.jsonl"
    entry = {
        "file": file_path.name,
        "captured_at_utc": snapshot["captured_at_utc"],
        "post_count": snapshot["post_count"],
        "total_comments": snapshot["total_comments"],
        "content_sha256": snapshot["content_sha256"],
    }
    with open(manifest_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
    log.info("Manifest updated → %s", manifest_path)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    if not PAGE_ID or not PAGE_ACCESS_TOKEN:
        log.error(
            "FB_PAGE_ID and FB_PAGE_ACCESS_TOKEN must be set in .env or environment."
        )
        sys.exit(1)

    posts    = fetch_posts()
    snapshot = build_snapshot(posts)
    out_path = save_snapshot(snapshot)
    append_to_manifest(snapshot, out_path)

    log.info(
        "Done. %d posts, %d total comments archived.",
        snapshot["post_count"],
        snapshot["total_comments"],
    )


if __name__ == "__main__":
    main()
