"""Signed, short-lived links to Kids Studio media (pictures, clips, voices, renders) under storage `kidsniche/`."""

import base64
import hashlib
import hmac
import mimetypes
import time
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import Response, StreamingResponse

from app.api.media import parse_range
from app.core.config import get_settings
from app.services.storage import get_storage

router = APIRouter(prefix="/kids", tags=["kids-media"])
PREFIX = "kidsniche/"


def _sig(key: str, exp: int) -> str:
    mac = hmac.new(get_settings().secret_key.encode(), f"kids:{key}:{exp}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:24]).decode().rstrip("=")


def url(key: str | None, ttl_s: int | None = None, download: str | None = None) -> str | None:
    if not key:
        return None
    exp = int(time.time()) + (ttl_s or get_settings().media_url_ttl_s)
    u = f"/api/kids/media?k={quote(key)}&exp={exp}&sig={_sig(key, exp)}"
    return u + (f"&dl={quote(download)}" if download else "")


@router.get("/media")
def get_media(request: Request, k: str = Query(..., max_length=300), exp: int = Query(...),
              sig: str = Query(..., max_length=64),
              dl: str | None = Query(None, max_length=120, pattern=r"^[\w .()&-]+$")):  # fmt: skip
    if (
        not k.startswith(PREFIX)
        or ".." in k
        or exp < time.time()
        or not hmac.compare_digest(_sig(k, exp), sig)
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid or expired media link")
    storage = get_storage()
    if not storage.exists(k):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    size = storage.size(k)
    mime = mimetypes.guess_type(k)[0] or "application/octet-stream"
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff",
               "Content-Disposition": f'attachment; filename="{dl}"' if dl else "inline"}  # fmt: skip
    try:
        rng = parse_range(request.headers.get("range"), size)
    except ValueError:
        return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{size}"})
    start, end = rng or (0, size - 1)
    return StreamingResponse(storage.iter_range(k, start, end), status_code=206 if rng else 200, media_type=mime,
                             headers={**headers, "Content-Length": str(end - start + 1),
                                      **({"Content-Range": f"bytes {start}-{end}/{size}"} if rng else {})})  # fmt: skip
