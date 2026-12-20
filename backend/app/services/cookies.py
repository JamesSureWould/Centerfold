"""Secure management of /config/cookies.txt (Netscape HTTP Cookie File format)."""

from __future__ import annotations

import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_COOKIES_BYTES = 2 * 1024 * 1024  # 2 MiB


def inspect_cookies_text(content: str) -> dict[str, Any]:
    """Validate Netscape cookies.txt structure and summarize domains without leaking cookie values."""
    if not content or not content.strip():
        raise ValueError("cookies.txt content is empty.")

    raw_bytes = content.encode("utf-8")
    if len(raw_bytes) > MAX_COOKIES_BYTES:
        raise ValueError("cookies.txt exceeds maximum size of 2 MB.")

    lines = content.splitlines()
    cookie_count = 0
    domains: set[str] = set()
    invalid_lines: list[int] = []

    for line_no, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        # Netscape comments start with #, except #HttpOnly_ cookie rows
        if stripped.startswith("#") and not stripped.startswith("#HttpOnly_"):
            continue

        normalized_line = stripped[len("#HttpOnly_") :] if stripped.startswith("#HttpOnly_") else raw_line
        parts = normalized_line.split("\t")
        if len(parts) < 7:
            invalid_lines.append(line_no)
            continue

        domain = parts[0].strip().lstrip(".").lower()
        if not domain or " " in domain:
            invalid_lines.append(line_no)
            continue

        cookie_count += 1
        domains.add(domain)

    if cookie_count == 0:
        raise ValueError(
            "No valid Netscape tab-delimited cookie entries found. "
            "Export cookies in Netscape cookies.txt format (7 tab-separated columns)."
        )

    sorted_domains = sorted(domains)
    return {
        "valid": True,
        "cookie_count": cookie_count,
        "domain_count": len(sorted_domains),
        "domains": sorted_domains[:50],
        "skipped_malformed_lines": len(invalid_lines),
        "size_bytes": len(raw_bytes),
    }


def get_cookies_status(cookies_path: Path) -> dict[str, Any]:
    """Return safe status metadata for /config/cookies.txt without exposing raw cookie secrets."""
    resolved = cookies_path.resolve()
    if not resolved.is_file():
        return {
            "exists": False,
            "path": str(resolved),
            "size_bytes": 0,
            "cookie_count": 0,
            "domain_count": 0,
            "domains": [],
            "modified_at": None,
        }

    stat = resolved.stat()
    modified_at = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        content = resolved.read_text(encoding="utf-8", errors="replace")
        summary = inspect_cookies_text(content)
        return {
            "exists": True,
            "path": str(resolved),
            "size_bytes": int(stat.st_size),
            "cookie_count": summary["cookie_count"],
            "domain_count": summary["domain_count"],
            "domains": summary["domains"],
            "modified_at": modified_at,
        }
    except ValueError:
        return {
            "exists": True,
            "path": str(resolved),
            "size_bytes": int(stat.st_size),
            "cookie_count": 0,
            "domain_count": 0,
            "domains": [],
            "modified_at": modified_at,
        }


def save_cookies_file(cookies_path: Path, content: str) -> dict[str, Any]:
    """Validate Netscape cookies.txt content and write atomically to /config/cookies.txt with 0600 mode."""
    inspect_cookies_text(content)
    resolved = cookies_path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)

    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.startswith("# Netscape HTTP Cookie File") and not normalized.startswith("# HTTP Cookie File"):
        normalized = f"# Netscape HTTP Cookie File\n{normalized}"
    if not normalized.endswith("\n"):
        normalized = f"{normalized}\n"

    fd, tmp_name = tempfile.mkstemp(prefix=".cookies_", dir=str(resolved.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        tmp_path.write_text(normalized, encoding="utf-8")
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, resolved)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return get_cookies_status(resolved)


def delete_cookies_file(cookies_path: Path) -> dict[str, Any]:
    """Delete /config/cookies.txt if present."""
    resolved = cookies_path.resolve()
    resolved.unlink(missing_ok=True)
    return get_cookies_status(resolved)
