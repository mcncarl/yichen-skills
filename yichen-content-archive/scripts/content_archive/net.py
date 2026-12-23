"""Anonymous HTTPS requests. Every address must belong to the platform being read."""

from __future__ import annotations

import base64
import http.client
import http.cookiejar
import json
import os
import re
import select
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from functools import lru_cache
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

from .files import SaveError

DESKTOP = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
MOBILE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 "
          "(KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1")
MAX_PAGE = 16 * 1024 * 1024
MAX_HOPS = 5
IDLE = 15.0  # seconds an unused connection is trusted to be still there
TRANSIENT = frozenset({"network_error", "timeout", "incomplete_download", "certificate_error", "server_error"})
# Query names that identify a page or an image variant. Any other one may be a signature, a session or a sharer's
# identity. Those are used in memory only and never written down.
_KEPT = frozenset({"__biz", "mid", "idx", "sn", "chksm", "action", "album_id", "p", "v", "format", "name", "wx_fmt", "xsec_token",
                   "xsec_source"})


# Names that only mean something inside one network, and bare numbers, are nothing a public site may send us to.
_PUBLIC = re.compile(r"(?:[a-z0-9_-]+\.)+(?!(?:local|localhost|internal|intranet|lan|home|corp|arpa)$)[a-z][a-z0-9-]+")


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


def allowed(url: Any, hosts: Optional[Tuple[str, ...]]) -> Optional[str]:
    """The https address to request, or None when it lies outside these hosts. Without hosts, any public name will do.

    HTTPS with certificate checks for a public name also keeps requests away from private addresses.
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
            or not (_PUBLIC.fullmatch(host) if hosts is None else any(host == suffix or host.endswith("." + suffix) for suffix in hosts))):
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


class _Answer:
    """An answer on a connection that serves the next request once this one was read to its end."""

    def __init__(self, response: http.client.HTTPResponse, url: str, line: http.client.HTTPConnection, leave: Callable[[bool], None]) -> None:
        self.status, self.headers, self.url = response.status, response.headers, url
        self._response, self._line, self._leave = response, line, leave

    def read(self, size: int = -1) -> bytes:
        try:
            return self._response.read(None if size < 0 else size)
        except (OSError, http.client.HTTPException):
            self._response.will_close = True  # nobody knows where this connection stands now
            raise

    def close(self) -> None:
        response = self._response
        try:
            if not response.will_close and not response.isclosed() and response.length is not None and response.length < 65536:
                if self._line.sock:
                    self._line.sock.settimeout(2.0)
                self.read()  # the rest of a redirect takes less time than a new connection
        except (OSError, http.client.HTTPException):
            pass
        leave, self._leave = self._leave, lambda _: None
        leave(response.isclosed() and not response.will_close)

    def __enter__(self) -> "_Answer":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()


def _quiet(line: http.client.HTTPConnection) -> bool:
    """Whether nothing came in on an idle connection. An unasked word is a farewell and never the next answer."""
    try:
        return line.sock is not None and not select.select([line.sock], [], [], 0)[0]
    except (OSError, ValueError):
        return False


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
        self._idle: Dict[str, List[Tuple[float, http.client.HTTPConnection]]] = {}  # host -> connections nobody uses right now
        self._lock = threading.Lock()  # pictures are fetched side by side

    def _connect(self, host: str, timeout: float) -> http.client.HTTPConnection:
        """A new connection. The proxy is the one Python finds in the environment or the system."""
        proxy = "" if urllib.request.proxy_bypass(host) else (urllib.request.getproxies().get("https") or "").strip()
        if not proxy:
            return http.client.HTTPSConnection(host, 443, timeout=timeout, context=_certificates())
        try:
            parts = urllib.parse.urlsplit(proxy if "://" in proxy else "http://" + proxy)
            place, port = parts.hostname or "", parts.port or 80
        except ValueError:
            place, port = "", 0
        if not place or parts.fragment:  # an unescaped # cuts the address short
            raise SaveError("network_error", "代理地址看不懂，请检查 HTTPS_PROXY 或系统的代理设置。")
        line = http.client.HTTPSConnection(place, port, timeout=timeout, context=_certificates())
        name = ":".join(urllib.parse.unquote(part or "") for part in (parts.username, parts.password))
        line.set_tunnel(host, 443, {"Proxy-Authorization": "Basic " + base64.b64encode(name.encode()).decode()} if parts.username else {})
        return line

    def _waiting(self, host: str) -> Optional[http.client.HTTPConnection]:
        """An idle connection to this host. Those that waited for too long are closed, whichever host they lead to."""
        with self._lock:
            now = time.monotonic()
            for lines in self._idle.values():
                while lines and now - lines[0][0] >= IDLE:
                    lines.pop(0)[1].close()
            while self._idle.get(host):
                line = self._idle[host].pop()[1]
                if _quiet(line):
                    return line
                line.close()
        return None

    def close(self) -> None:
        with self._lock:
            for _, line in [one for lines in self._idle.values() for one in lines]:
                line.close()
            self._idle.clear()

    def open(self, url: str, headers: Dict[str, str], data: Optional[bytes], timeout: float) -> Any:
        """Network seam. Tests replace this method.

        Connections are used again. Greeting a server takes longer than a small picture does, and through a proxy it is
        what stalls most often.
        """
        request = urllib.request.Request(url, headers=headers, data=data)
        self._jar.add_cookie_header(request)
        if data is not None and not request.has_header("Content-type"):  # the spelling urllib gives every header
            request.add_header("Content-type", "application/x-www-form-urlencoded")
        host, fields = request.host, dict(request.header_items())
        line = self._waiting(host) if data is None else None
        while True:
            used, line = line is not None, line or self._connect(host, timeout)
            try:
                if line.sock:
                    line.sock.settimeout(timeout)
                line.request(request.get_method(), request.selector, data, fields)
                response = line.getresponse()
                break
            except (OSError, http.client.HTTPException) as exc:
                line.close()
                if not used or isinstance(exc, (socket.timeout, TimeoutError)):
                    raise
                line = None  # the other side had hung up in the meantime
        self._jar.extract_cookies(response, request)

        def leave(usable: bool, line: http.client.HTTPConnection = line) -> None:
            if not usable:
                line.close()
                return
            with self._lock:
                self._idle.setdefault(host, []).append((time.monotonic(), line))
        return _Answer(response, url, line, leave)

    def start(self, url: str, hosts: Tuple[str, ...], headers: Dict[str, str], data: Optional[bytes] = None,
              timeout: float = 20.0, follow: bool = True, onward: bool = False) -> Any:
        """An open answer. Redirects are followed only inside the given hosts. With onward, these hosts may also hand the
        request on to others. Cookies stay behind either way."""
        for hop in range(MAX_HOPS + 1):
            target = allowed(url, None if onward and hop else hosts)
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
