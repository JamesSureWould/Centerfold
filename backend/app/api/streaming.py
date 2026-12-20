"""HTTP 206 Range-capable file streaming helper for smooth video scrubbing and cached hover previews."""

from __future__ import annotations

import mimetypes
import re
from pathlib import Path
from typing import Iterator

from fastapi import HTTPException, Request, status
from fastapi.responses import StreamingResponse

_RANGE_HEADER_RE = re.compile(r"^bytes=(\d*)-(\d*)$")
_CHUNK_SIZE = 256 * 1024  # 256 KiB streaming chunks


def _iter_file_range(file_path: Path, start: int, length: int) -> Iterator[bytes]:
    with open(file_path, "rb") as handle:
        handle.seek(start)
        remaining = length
        while remaining > 0:
            chunk = handle.read(min(_CHUNK_SIZE, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


def build_range_response(
    file_path: Path,
    request: Request,
    *,
    media_type: str | None = None,
    cache_control: str = "private, max-age=3600",
) -> StreamingResponse:
    """Serve a confined file with full HTTP 206 Partial Content Range support."""
    if not file_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found.")

    file_size = file_path.stat().st_size
    resolved_mime = media_type or mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    range_header = request.headers.get("range")

    if not range_header:
        headers = {
            "Accept-Ranges": "bytes",
            "Content-Length": str(file_size),
            "Cache-Control": cache_control,
        }
        return StreamingResponse(
            _iter_file_range(file_path, 0, file_size),
            status_code=status.HTTP_200_OK,
            media_type=resolved_mime,
            headers=headers,
        )

    match = _RANGE_HEADER_RE.match(range_header.strip())
    if not match:
        raise HTTPException(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            detail="Malformed Range header.",
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    start_raw, end_raw = match.groups()
    if not start_raw and not end_raw:
        raise HTTPException(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            detail="Empty byte range.",
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    if start_raw:
        start = int(start_raw)
        end = int(end_raw) if end_raw else file_size - 1
    else:
        suffix_length = int(end_raw)
        start = max(0, file_size - suffix_length)
        end = file_size - 1

    if start >= file_size or end < start or start < 0:
        raise HTTPException(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            detail="Requested range exceeds file size.",
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    end = min(end, file_size - 1)
    content_length = end - start + 1

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Content-Length": str(content_length),
        "Cache-Control": cache_control,
    }
    return StreamingResponse(
        _iter_file_range(file_path, start, content_length),
        status_code=status.HTTP_206_PARTIAL_CONTENT,
        media_type=resolved_mime,
        headers=headers,
    )
