"""Call a local RapidOCR API and match OSD text to configured source names.

T-Cast has no HDMI inventory. After power-on or ``select_source``, the
integration screenshots the OSD and POSTs it to RapidOCRAPI
(``POST /ocr``, ``image_file`` multipart). Matched names become
``media_player.source``.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse, urlunparse
from urllib.request import Request, urlopen

DEFAULT_OCR_DELAY = 2.0
DEFAULT_OCR_POWER_ON_DELAY = 5.0
MAX_OCR_DELAY = 30.0
OCR_HTTP_TIMEOUT = 30.0
OCR_CONNECT_WAIT = 45.0
_BOUNDARY = "----TclTvRapidOcr7a3f"


class OcrError(Exception):
    """RapidOCR HTTP or payload failure."""


def parse_ocr_delay(raw: Any, default: float) -> float:
    if raw is None or raw == "":
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    if value < 0:
        return 0.0
    if value > MAX_OCR_DELAY:
        return MAX_OCR_DELAY
    return value


def normalize_ocr_url(raw: Any) -> str | None:
    """Return a RapidOCR ``/ocr`` URL, or ``None`` when OCR is disabled.

    Raises ``ValueError`` when the field is non-empty but not an http(s) URL.
    """
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError("ocr_url_invalid")
    text = raw.strip()
    if not text:
        return None
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("ocr_url_invalid")
    path = parsed.path or "/"
    if path in {"", "/"}:
        parsed = parsed._replace(path="/ocr")
    return urlunparse(parsed)


def fold_label(text: str) -> str:
    """Lowercase alphanumerics so ``HDMI 1`` matches ``hdmi1``."""
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def texts_from_payload(payload: Any) -> list[str]:
    """Extract recognition strings from RapidOCRAPI JSON (and common forks)."""
    if payload is None:
        return []
    if isinstance(payload, str):
        text = payload.strip()
        return [text] if text else []
    if isinstance(payload, dict):
        if "rec_txt" in payload:
            text = str(payload.get("rec_txt") or "").strip()
            return [text] if text else []
        numbered: list[tuple[int, str]] = []
        leftover: list[str] = []
        for key, value in payload.items():
            if key in {"message", "detail", "error"}:
                continue
            chunk = texts_from_payload(value)
            if not chunk:
                continue
            try:
                numbered.append((int(key), chunk[0]))
                leftover.extend(chunk[1:])
            except (TypeError, ValueError):
                leftover.extend(chunk)
        if numbered:
            numbered.sort()
            return [text for _, text in numbered] + leftover
        for key in ("data", "result", "results"):
            if key in payload:
                return texts_from_payload(payload[key])
        return leftover
    if isinstance(payload, (list, tuple)):
        out: list[str] = []
        for item in payload:
            if isinstance(item, str):
                text = item.strip()
                if text:
                    out.append(text)
            elif isinstance(item, (list, tuple)) and item:
                if isinstance(item[0], str):
                    text = item[0].strip()
                    if text:
                        out.append(text)
                elif len(item) >= 2 and isinstance(item[1], str):
                    text = item[1].strip()
                    if text:
                        out.append(text)
                else:
                    out.extend(texts_from_payload(item))
            else:
                out.extend(texts_from_payload(item))
        return out
    return []


def match_source(names: list[str], texts: list[str]) -> str | None:
    """Pick the configured source name that best matches OCR lines.

    Longer names win so ``HDMI 1`` does not steal a hit meant for ``HDMI 11``.
    """
    lines = [fold_label(text) for text in texts if fold_label(text)]
    blob = "".join(lines)
    best: tuple[int, int, str] | None = None
    for name in names:
        key = fold_label(name)
        if not key:
            continue
        if key in lines:
            rank = (3, len(key), name)
        elif key == blob or (len(key) >= 3 and key in blob):
            rank = (2, len(key), name)
        else:
            continue
        if best is None or rank[:2] > best[:2]:
            best = rank
    return None if best is None else best[2]


def _image_headers(data: bytes) -> tuple[str, str]:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if data.startswith(b"\xff\xd8"):
        return "image/jpeg", "jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif", "gif"
    return "application/octet-stream", "bin"


def saved_ocr_options(draft: dict[str, Any]) -> dict[str, Any]:
    """Persist RapidOCR URL and delays; omit the section when OCR is off."""
    try:
        url = normalize_ocr_url(draft.get("ocr_url"))
    except ValueError:
        return {}
    if not url:
        return {}
    return {
        "ocr_url": url,
        "ocr_delay": parse_ocr_delay(draft.get("ocr_delay"), DEFAULT_OCR_DELAY),
        "ocr_power_on_delay": parse_ocr_delay(
            draft.get("ocr_power_on_delay"), DEFAULT_OCR_POWER_ON_DELAY
        ),
    }


def recognize_image(api_url: str, image: bytes, *, timeout: float = OCR_HTTP_TIMEOUT) -> list[str]:
    """POST ``image_file`` to RapidOCRAPI and return recognized strings."""
    url = normalize_ocr_url(api_url)
    if not url:
        return []
    if not image:
        raise OcrError("empty screenshot")
    content_type, ext = _image_headers(image)
    filename = f"screenshot.{ext}"
    preamble = (
        f"--{_BOUNDARY}\r\n"
        f'Content-Disposition: form-data; name="image_file"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n"
        f"\r\n"
    ).encode("utf-8")
    body = preamble + image + f"\r\n--{_BOUNDARY}--\r\n".encode("utf-8")
    request = Request(url, data=body, method="POST")
    request.add_header("Content-Type", f"multipart/form-data; boundary={_BOUNDARY}")
    request.add_header("Accept", "application/json")
    try:
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 — user-configured LAN OCR
            raw = response.read()
    except HTTPError as err:
        detail = err.read().decode("utf-8", "replace")[:200]
        raise OcrError(f"RapidOCR HTTP {err.code}: {detail}") from err
    except URLError as err:
        raise OcrError(f"RapidOCR unreachable: {err.reason}") from err
    except TimeoutError as err:
        raise OcrError("RapidOCR timed out") from err
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as err:
        raise OcrError("RapidOCR returned non-JSON") from err
    return texts_from_payload(payload)
