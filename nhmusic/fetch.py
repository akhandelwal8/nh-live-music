"""Small HTTP helpers on the standard library (no dependencies)."""
from __future__ import annotations

import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config


class FetchError(Exception):
    pass


def _open(req: urllib.request.Request, timeout: int, retries: int) -> tuple:
    last = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                charset = resp.headers.get_content_charset() or "utf-8"
                return body, charset
        except urllib.error.HTTPError as e:
            last = FetchError(f"HTTP {e.code} from {req.full_url.split('?')[0]}")
            if e.code not in (429, 500, 502, 503, 504):
                raise last from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            reason = getattr(e, "reason", e)
            last = FetchError(f"could not reach {req.full_url.split('?')[0]} ({reason})")
        if attempt < retries:
            time.sleep(2 * (attempt + 1))
    raise last


def get(url: str, headers: dict | None = None, timeout: int = 30, retries: int = 2) -> str:
    h = {"User-Agent": config.USER_AGENT, "Accept-Encoding": "gzip",
         "Accept": "text/html,application/json,text/calendar,*/*;q=0.8"}
    h.update(headers or {})
    body, charset = _open(urllib.request.Request(url, headers=h), timeout, retries)
    return body.decode(charset, errors="replace")


def get_json(url: str, headers: dict | None = None, **kw):
    text = get(url, headers={"Accept": "application/json", **(headers or {})}, **kw)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise FetchError(f"{url.split('?')[0]} did not return JSON") from None


def post_form(url: str, form: dict, headers: dict, timeout: int = 30, retries: int = 1) -> dict:
    h = {"Content-Type": "application/x-www-form-urlencoded", "User-Agent": config.USER_AGENT}
    h.update(headers)
    req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode(), headers=h, method="POST")
    body, charset = _open(req, timeout, retries)
    return json.loads(body.decode(charset, errors="replace"))


def post_json(url: str, payload: dict, headers: dict, timeout: int = 180, retries: int = 2) -> dict:
    h = {"Content-Type": "application/json", "User-Agent": config.USER_AGENT}
    h.update(headers)
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=h, method="POST")
    body, charset = _open(req, timeout, retries)
    return json.loads(body.decode(charset, errors="replace"))
