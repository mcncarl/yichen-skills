"""Anonymous HTTPS requests. Every address must belong to the platform being read."""

from __future__ import annotations

import http.client
import http.cookiejar
import json
import os
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from functools import lru_cache
from typing import Any, Callable, Dict, NamedTuple, Optional, Tuple

from .files import SaveError

DESKTOP = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
MOBILE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 "
          "(KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1")
MAX_PAGE = 16 * 1024 * 1024
MAX_HOPS = 5
TRANSIENT = frozenset({"network_error", "timeout", "incomplete_download", "certificate_error", "server_error"})
# Query names that identify a page or an image variant. Any other one may be a signature, a session or a sharer's
# identity. Those are used in memory only and never written down.
_KEPT = frozenset({"__biz", "mid", "idx", "sn", "chksm", "action", "album_id", "p", "v", "format", "name", "wx_fmt", "xsec_token",
                   "xsec_source"})


class Response(NamedTuple):
    status: int
    url: str
    headers: Dict[str, str]
    body: bytes

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        try:
            return json.loads(self.text())
        except ValueError:
            return None


def allowed(url: Any, hosts: Tuple[str, ...]) -> Optional[str]:
    """The https address to request, or None when it lies outside these hosts.

    HTTPS with certificate checks on a fixed list of hosts also keeps requests away from private addresses.
    """
    if not isinstance(url, str) or not url.strip() or re.search(r"[\s\x00-\x1f\\]", url.strip()):
        return None
    value = url.strip()
    if value.startswith("//"):
        value = "https:" + value
    try:
        parts = urllib.parse.urlsplit(value)
        port = parts.port
    except ValueError:
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if (parts.scheme.lower() not in {"http", "https"} or "@" in parts.netloc or port not in {None, 80, 443}
            or not any(host == suffix or host.endswith("." + suffix) for suffix in hosts)):
        return None
    # Some hosts put readable names into the path. HTTP needs them percent-encoded.
    path, query = (urllib.parse.quote(part, safe="/%:@!$&'()*+,;=~?-._") for part in (parts.path, parts.query))
    return urllib.parse.urlunsplit(("https", host, path or "/", query, ""))


def recorded(url: Any) -> str:
    """An address as written to disk and shown to the user."""
    try:
        parts = urllib.parse.urlsplit(url if isinstance(url, str) else "")
    except ValueError:
        return ""
    kept = [chunk for chunk in parts.query.split("&") if urllib.parse.unquote(chunk.partition("=")[0]) in _KEPT]
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc.rpartition("@")[2], parts.path, "&".join(kept), ""))


class _EveryStatus(urllib.request.HTTPErrorProcessor):
    """Hand back redirects and errors as ordinary answers, so each hop can be checked first."""

    def http_response(self, request: Any, response: Any) -> Any:
        return response

    https_response = http_response


@lru_cache(maxsize=1)
def _certificates() -> ssl.SSLContext:
    context = ssl.create_default_context()
    if not context.cert_store_stats()["x509_ca"] and os.path.exists("/etc/ssl/cert.pem"):
        context.load_verify_locations("/etc/ssl/cert.pem")  # python.org builds for macOS start without certificates
    return context


def failure(exc: BaseException) -> SaveError:
    reason = exc.reason if isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, BaseException) else exc
    if isinstance(reason, ssl.SSLCertVerificationError):
        return SaveError("certificate_error", "证书校验没有通过。先检查系统时间和代理，再确认这个 Python 装好了根证书。")
    if isinstance(reason, (socket.timeout, TimeoutError)):
        return SaveError("timeout", "对方没有在时限内答复。")
    return SaveError("network_error", "网络没有连上。境外平台需要能访问它们的网络。")


class Session:
    """Requests to one platform. Cookies it sets stay in memory. No browser, account or saved login is used."""

    def __init__(self, hosts: Tuple[str, ...]) -> None:
        self.hosts = hosts
        self.memory: Dict[str, Any] = {}  # what a reader wants to remember until the run ends
        self._jar = http.cookiejar.CookieJar()

    def open(self, url: str, headers: Dict[str, str], data: Optional[bytes], timeout: float) -> Any:
        """Network seam. Tests replace this method. The proxy is the one Python finds in the system or environment."""
        opener = urllib.request.build_opener(
            _EveryStatus(), urllib.request.HTTPCookieProcessor(self._jar), urllib.request.HTTPSHandler(context=_certificates()))
        return opener.open(urllib.request.Request(url, headers=headers, data=data), timeout=timeout)

    def start(self, url: str, hosts: Tuple[str, ...], headers: Dict[str, str], data: Optional[bytes] = None,
              timeout: float = 20.0, follow: bool = True) -> Any:
        """An open answer. Redirects are followed only inside the given hosts."""
        for _ in range(MAX_HOPS + 1):
            target = allowed(url, hosts)
            if target is None:
                raise SaveError("host_not_allowed", "地址不在这个平台自己的服务器上，已停下。")
            try:
                answer = self.open(target, {"User-Agent": DESKTOP, **headers}, data, timeout)
            except (OSError, http.client.HTTPException) as exc:
                raise failure(exc) from None
            place = answer.headers.get("Location")
            if not follow or answer.status not in {301, 302, 303, 307, 308} or not place:
                return answer
            answer.close()
            url, data = urllib.parse.urljoin(target, place), data if answer.status in {307, 308} else None
        raise SaveError("unexpected_redirect", "跳转次数太多，已停下。")

    def get(self, url: str, headers: Optional[Dict[str, str]] = None, data: Optional[bytes] = None, timeout: float = 20.0,
            follow: bool = True, hosts: Optional[Tuple[str, ...]] = None) -> Response:
        """One complete page in memory."""
        with self.start(url, hosts or self.hosts, {"Accept-Encoding": "gzip", **(headers or {})}, data, timeout, follow) as answer:
            try:
                body = answer.read(MAX_PAGE + 1)
            except (OSError, http.client.HTTPException) as exc:
                raise failure(exc) from None
            fields = {name.lower(): value for name, value in answer.headers.items()}
            final = getattr(answer, "url", None) or url
        announced, whole = (fields.get("content-length") or "").strip(), True
        if announced.isdigit() and len(body) < min(int(announced), MAX_PAGE):
            whole = False  # Python hands over a page that broke off in the middle without a word
        elif (fields.get("content-encoding") or "").strip().lower() in {"gzip", "x-gzip"} and body:
            try:
                worker = zlib.decompressobj(31)
                body = worker.decompress(body, MAX_PAGE + 1)
                whole = worker.eof or len(body) > MAX_PAGE
            except zlib.error:
                whole = False
        if not whole:
            raise SaveError("incomplete_download", "页面没有传完整。")
        if len(body) > MAX_PAGE:
            raise SaveError("unexpected_response", "页面大得不正常，已停下。")
        return Response(answer.status, final, fields, body)


def retry(call: Callable[[], Any], pauses: Tuple[float, ...] = (1.0,)) -> Any:
    """Repeat a free read after a dropped connection. A refusal is final, and a slow host gets one second chance."""
    for number, pause in enumerate((*pauses, None)):
        try:
            return call()
        except SaveError as exc:
            if pause is None or exc.code not in TRANSIENT or (number and exc.code == "timeout"):
                raise
            time.sleep(pause)
