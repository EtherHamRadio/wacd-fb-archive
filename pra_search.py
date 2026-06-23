#!/usr/bin/env python3
"""
WACD Facebook Archive — PRA Search Tool
=========================================
Search the local archive for posts and comments matching a date range,
keyword, or both. Outputs a human-readable report suitable for attaching
to a PRA response.

Usage:
    python pra_search.py --start 2024-01-01 --end 2024-03-31
    python pra_search.py --keyword "wetlands"
    python pra_search.py --start 2024-01-01 --end 2024-03-31 --keyword "grant"
    python pra_search.py --start 2024-01-01 --end 2024-03-31 --output report.txt

Options:
    --start     Start date (YYYY-MM-DD), inclusive
    --end       End date  (YYYY-MM-DD), inclusive
    --keyword   Case-insensitive keyword to search in post/comment text
    --archive   Path to archive directory (default: ./archive)
    --output    Write report to this file (default: print to stdout)
    --snapshot  Search a specific snapshot file instead of all files
"""

import argparse
import json
import sys
from datetime import datetime, timezone, date
from pathlib import Path


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def parse_date(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def fb_timestamp_to_date(ts: str) -> date:
    """Parse Facebook's ISO-8601 UTC timestamp to a local date."""
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return dt.date()


def text_of(item: dict) -> str:
    """Return the displayable text of a post or comment."""
    return item.get("message") or item.get("story") or ""


def matches_keyword(item: dict, keyword: str) -> bool:
    if not keyword:
        return True
    kw = keyword.lower()
    if kw in text_of(item).lower():
        return True
    # Also search nested replies / comments
    for comment in item.get("comments", []):
        if kw in text_of(comment).lower():
            return True
        for reply in comment.get("replies", []):
            if kw in text_of(reply).lower():
                return True
    return False


def in_date_range(item: dict, start: date | None, end: date | None) -> bool:
    ts = item.get("created_time", "")
    if not ts:
        return True  # include if no timestamp (shouldn't happen)
    item_date = fb_timestamp_to_date(ts)
    if start and item_date < start:
        return False
    if end and item_date > end:
        return False
    return True


# ---------------------------------------------------------------------------
# Snapshot loading
# ---------------------------------------------------------------------------

def load_snapshots(archive_dir: Path, snapshot_file: str | None) -> list[dict]:
    """Load one or all snapshot files from the archive directory."""
    if snapshot_file:
        paths = [Path(snapshot_file)]
    else:
        paths = sorted(archive_dir.glob("wacd_fb_*.json"))

    if not paths:
        print(f"No snapshot files found in {archive_dir}", file=sys.stderr)
        sys.exit(1)

    snapshots = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            snapshots.append((p.name, json.load(f)))
    return snapshots


def deduplicate_posts(snapshots: list[tuple]) -> dict:
    """
    Return a dict of post_id → post from the MOST RECENT snapshot containing
    each post. This gives us the latest known state of every post.
    """
    posts_by_id = {}
    for _filename, snapshot in snapshots:
        for post in snapshot.get("posts", []):
            posts_by_id[post["id"]] = post
    return posts_by_id


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------

def format_comment(c: dict, indent: int = 4) -> str:
    pad = " " * indent
    who = c.get("from", {}).get("name", "Unknown")
    ts  = c.get("created_time", "")[:10]
    msg = text_of(c)
    hidden = "  [HIDDEN]" if c.get("is_hidden") else ""
    lines = [f"{pad}► {who} ({ts}){hidden}: {msg}"]
    for reply in c.get("replies", []):
        lines.append(format_comment(reply, indent + 4))
    return "\n".join(lines)


def build_report(
    matching_posts: list[dict],
    start: date | None,
    end: date | None,
    keyword: str | None,
    generated_at: str,
    snapshot_count: int,
) -> str:
    lines = [
        "=" * 72,
        "WASHINGTON ASSOCIATION OF CONSERVATION DISTRICTS (WACD)",
        "Facebook Public Records Archive — PRA Response Report",
        "=" * 72,
        f"Generated:        {generated_at}",
        f"Snapshots searched: {snapshot_count}",
        f"Date range:       {start or 'all'} → {end or 'all'}",
        f"Keyword filter:   {keyword or 'none'}",
        f"Posts matched:    {len(matching_posts)}",
        "-" * 72,
        "",
    ]

    if not matching_posts:
        lines.append("No posts matched the specified criteria.")
        return "\n".join(lines)

    for i, post in enumerate(matching_posts, 1):
        ts   = post.get("created_time", "")
        url  = post.get("permalink_url", "")
        msg  = text_of(post)
        comments = post.get("comments", [])

        lines += [
            f"POST {i} of {len(matching_posts)}",
            f"  ID:       {post['id']}",
            f"  Date:     {ts}",
            f"  URL:      {url}",
            f"  Text:     {msg}",
            f"  Comments: {len(comments)}",
        ]

        if comments:
            lines.append("  Comment thread:")
            for c in comments:
                lines.append(format_comment(c))

        lines.append("-" * 72)

    lines += [
        "",
        "END OF REPORT",
        "This report was generated from cryptographically hashed daily snapshots",
        "of the WACD Facebook page. See manifest.jsonl for chain-of-custody.",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Search WACD Facebook archive for PRA response.")
    ap.add_argument("--start",    help="Start date YYYY-MM-DD")
    ap.add_argument("--end",      help="End date YYYY-MM-DD")
    ap.add_argument("--keyword",  help="Keyword to search (case-insensitive)")
    ap.add_argument("--archive",  default="./archive", help="Archive directory")
    ap.add_argument("--output",   help="Write report to file instead of stdout")
    ap.add_argument("--snapshot", help="Search a specific snapshot file")
    args = ap.parse_args()

    start   = parse_date(args.start) if args.start else None
    end     = parse_date(args.end)   if args.end   else None
    keyword = args.keyword

    archive_dir = Path(args.archive)
    snapshots   = load_snapshots(archive_dir, args.snapshot)

    # Use deduplicated latest-state view of all posts
    all_posts = deduplicate_posts(snapshots)

    # Filter
    matching = [
        post for post in all_posts.values()
        if in_date_range(post, start, end) and matches_keyword(post, keyword)
    ]

    # Sort chronologically
    matching.sort(key=lambda p: p.get("created_time", ""))

    report = build_report(
        matching_posts  = matching,
        start           = start,
        end             = end,
        keyword         = keyword,
        generated_at    = datetime.now(timezone.utc).isoformat(),
        snapshot_count  = len(snapshots),
    )

    if args.output:
        Path(args.output).write_text(report, encoding="utf-8")
        print(f"Report written to {args.output}")
    else:
        print(report)


if __name__ == "__main__":
    main()
