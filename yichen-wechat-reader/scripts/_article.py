"""Read a single public WeChat article and render Markdown, including image posts."""

from __future__ import annotations

import hashlib
import html
import http.client
import json
import re
import socket
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


ROUTE_BACKEND = "yichen-wechat-reader"
ARTICLE_HOST = "mp.weixin.qq.com"
DIRECT_BACKEND = "wechat-direct"
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
DIRECT_HEADERS = {
    "User-Agent": BROWSER_USER_AGENT,
    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
}
# Only hosts actually seen serving article body images (live run 2026-10-31).
# Without this Referer the CDN answers with a 140x140 placeholder instead.
IMAGE_HOSTS = frozenset({"mmbiz.qpic.cn"})
IMAGE_HEADERS = {
    "User-Agent": BROWSER_USER_AGENT,
    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    "Referer": f"https://{ARTICLE_HOST}/",
}
# SVG is left out on purpose: a local SVG can carry script.
IMAGE_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/pjpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
    "image/avif": ".avif",
}
IMAGE_MAGIC = (
    (b"\xff\xd8\xff", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"GIF87a", ".gif"),
    (b"GIF89a", ".gif"),
    (b"BM", ".bmp"),
)
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGES_PER_ARTICLE = 200
# Query parameter names that could carry a credential or signature; anything
# else (wx_fmt, from, tp, wxfrom, ...) is kept when an image link is recorded.
SENSITIVE_QUERY_NAME_RE = re.compile(
    r"(?i)^(?:key|uin|sid|sig|sign|signature|token|ticket|secret|password|cookie|"
    r"exportkey|session|credential|auth|.*(?:_token|token_|_ticket|_key|_sign|_secret|session|auth).*)$"
)

MAX_HTML_BYTES = 12 * 1024 * 1024
MAX_URL_LENGTH = 4096
DEFAULT_TIMEOUT = 20
MIN_TIMEOUT = 5
MAX_TIMEOUT = 60
MIN_BODY_TEXT_CHARS = 30
MAX_SIGNAL_CHARS = 50000

SHORT_PATH_RE = re.compile(r"/s/(?P<id>[A-Za-z0-9_-]{8,64})/?")
LOCATOR_VALIDATORS = {
    "__biz": re.compile(r"[A-Za-z0-9+/]{4,64}={0,2}"),
    "mid": re.compile(r"\d{1,20}"),
    "idx": re.compile(r"\d{1,3}"),
    "sn": re.compile(r"[0-9A-Fa-f]{8,64}"),
}
REQUIRED_LOCATOR_PARAMS = ("__biz", "mid", "idx", "sn")
CHKSM_RE = re.compile(r"[0-9A-Fa-f]{8,256}")

MD_ESCAPE_RE = re.compile(r"[\\`*_\[\]<>~|]")
SAFE_LANG_RE = re.compile(r"[A-Za-z0-9_+#.-]{1,20}")
# Zero-width spaces, BOM and bidi overrides; ZWJ/ZWNJ stay so emoji survive.
INVISIBLE_CHARS = dict.fromkeys(
    map(ord, "\u200b\ufeff\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"),
    None,
)

# Page-state markers are only consulted after extraction failed, and only
# against text outside #js_content, so article bodies quoting these phrases
# can never turn a real article into a failure.
PAGE_STATE_MARKERS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    # A migrated account serves an interstitial pointing at the article's new
    # URL; it is not a deleted article, so it gets its own final reason.
    ("account_migrated", ("该公众号已迁移", "账号已迁移")),
    (
        "deleted_or_unavailable",
        (
            "该内容已被发布者删除",
            "此内容因违规无法查看",
            "此内容被多人投诉",
            "因涉嫌违反相关法律法规",
            "该公众号已被屏蔽",
            "此帐号已被屏蔽",
            "此账号已被屏蔽",
            "该内容已被删除",
            "此内容已被删除",
            "此内容发送失败无法查看",
            "此内容无法查看",
            "已停止访问该网页",
        ),
    ),
    ("link_invalid_or_expired", ("参数错误", "链接已过期", "页面不存在")),
    (
        "blocked_or_verification",
        (
            "环境异常",
            "完成验证",
            "去验证",
            "访问过于频繁",
            "请求过于频繁",
            "操作过于频繁",
            "访问频繁",
            "安全验证",
            "人机验证",
        ),
    ),
    (
        "login_required",
        ("请在微信客户端打开", "扫码登录", "请登录", "登录后查看", "微信登录"),
    ),
)
# The migration interstitial names the new article URL in a page variable.
TRANSFER_TARGET_PATTERNS = (
    re.compile(r"var\s+transferTargetLink\s*=\s*'([^'\\\n]{1,2000})'"),
    re.compile(r'var\s+transferTargetLink\s*=\s*"([^"\\\n]{1,2000})"'),
)
REASON_MESSAGES = {
    "invalid_url": "只接受公开 HTTPS mp.weixin.qq.com 文章链接",
    "unsupported_url": "只支持单篇文章链接；账号主页、历史消息、合集或主页等容器不支持",
    "http_error": "微信公开页返回了非 200 状态",
    "rate_limited": "微信公开页限流（HTTP 429）",
    "timeout": "请求超时",
    "network_error": "网络连接失败",
    "response_too_large": "响应超过大小上限",
    "unexpected_content_type": "响应不是 HTML",
    "unexpected_redirect": "跳转到了非文章地址，已停止",
    "parse_failed": "页面 HTML 无法解析",
    "blocked_or_verification": "遇到环境异常、验证或访问频繁页面，未取得正文",
    "login_required": "页面要求登录或在微信客户端打开，未取得正文",
    "deleted_or_unavailable": "文章已删除、因违规不可查看或账号已屏蔽",
    "account_migrated": "公众号已迁移到新账号，原链接只剩迁移说明页；新文章链接见 migrated_to，未自动跟随，需用户确认后作为新的已知链接处理",
    "link_invalid_or_expired": "链接参数错误或已过期",
    "missing_content": "页面没有 #js_content 正文，也没有可识别的图文页文字或图片",
    "content_too_short": "#js_content 正文过短，不视为成功",
    "target_mismatch": "页面文章标识与输入链接不一致",
    "write_failed": "正文文件写入失败",
    "image_download_partial": "正文已保存，但部分图片没有存到本地（见 failed_images，Markdown 对这些图片保留原链接）",
    "image_host_not_allowed": "图片不在微信图片 CDN 白名单主机上，未下载",
    "image_limit_exceeded": f"超过单篇 {MAX_IMAGES_PER_ARTICLE} 张图片上限，未下载",
    "image_redirect_rejected": "图片跳转到了白名单之外的地址，已停止",
    "image_http_error": "图片 CDN 返回了非 200 状态",
    "image_timeout": "图片请求超时",
    "image_network_error": "图片网络连接失败",
    "image_too_large": f"图片超过 {MAX_IMAGE_BYTES // (1024 * 1024)} MiB 上限",
    "image_empty": "图片响应为空",
    "image_incomplete": "图片字节数与 Content-Length 不一致",
    "image_unexpected_type": "响应不是支持的位图类型（jpg/png/gif/webp/bmp/avif）",
    "image_write_failed": "图片文件写入失败",
}

VOID_TAGS = frozenset(
    {
        "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "param", "source", "track", "wbr",
    }
)
CONTENT_SKIP_TAGS = frozenset(
    {
        "script", "style", "noscript", "template", "svg", "iframe", "nav",
        "button", "select", "textarea", "form", "object", "canvas", "audio",
        "video", "mpvoice", "mpvideo", "qqmusic", "mp-common-profile",
        "mp-miniprogram", "mp-common-videosnap",
    }
)
# Embedded videos are still not downloaded, but each one leaves a visible
# placeholder and an identifier instead of vanishing from the article.
# WeChat's editor only allows iframes for video players.
VIDEO_TAGS = frozenset({"iframe", "video", "mpvideo", "mp-common-videosnap"})
VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_.:=+/-]{1,160}")
OUTSIDE_SKIP_TAGS = frozenset({"script", "style", "noscript", "template", "svg"})
BLOCK_TAGS = frozenset(
    {
        "p", "div", "section", "article", "header", "footer", "aside", "main",
        "figure", "figcaption", "center", "address", "dl", "dt", "dd",
        "tbody", "thead", "tfoot", "caption",
    }
)
HEADING_TAGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
CAPTURE_IDS = frozenset({"activity-name", "js_name", "publish_time"})
GENERIC_PAGE_TITLES = frozenset({"微信公众平台", "Weixin Official Accounts Platform"})

JS_STRING_PATTERNS = {
    "nickname": (
        re.compile(r'var\s+nickname\s*=\s*htmlDecode\(\s*"((?:[^"\\\n]|\\.){1,400})"'),
        re.compile(r'var\s+nickname\s*=\s*"((?:[^"\\\n]|\\.){1,400})"'),
    ),
    "msg_title": (
        re.compile(r"var\s+msg_title\s*=\s*'((?:[^'\\\n]|\\.){1,600})'"),
        re.compile(r'var\s+msg_title\s*=\s*"((?:[^"\\\n]|\\.){1,600})"'),
    ),
    "msg_link": (re.compile(r'var\s+msg_link\s*=\s*"((?:[^"\\\n]|\\.){1,2000})"'),),
}
TIMESTAMP_PATTERNS = (
    re.compile(r'var\s+ct\s*=\s*"(\d{9,11})"'),
    re.compile(r'var\s+create_time\s*=\s*"(\d{9,11})"'),
)
PUBLISH_DATE_PATTERN = re.compile(r'var\s+publish_time\s*=\s*"(\d{4}-\d{2}-\d{2})"')
DATE_ONLY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
EARLIEST_TIMESTAMP = 1325376000  # 2012-01-01, before the first public articles.

# Image posts ("图片消息"; the page's ITEM_SHOW_TYPE_MAP calls 8 IMG_SHARE_PAGE)
# are rendered client-side from the ``window.cgiDataNew`` object literal, so
# they carry no #js_content. Other share types (5 video, 6 music, 7 audio,
# 10 text, 17 short content) have not been sampled and stay missing_content.
IMAGE_POST_SHOW_TYPE = 8
ITEM_SHOW_TYPE_PATTERNS = (
    re.compile(r'var\s+item_show_type\s*=\s*"(\d{1,3})"'),
    re.compile(r"window\.item_show_type\s*=\s*'(\d{1,3})'"),
)
CGI_DATA_RE = re.compile(r"window\.cgiDataNew\s*=\s*\{")
MAX_CGI_DATA_CHARS = 2 * 1024 * 1024
MAX_JS_LITERAL_DEPTH = 32
# Read one by one only when the whole object literal could not be parsed.
IMAGE_POST_FIELDS = (
    "item_show_type",
    "picture_page_info_list",
    "content_noencode",
    "desc",
    "nick_name",
    "author",
    "ori_create_time",
    "ori_send_time",
)
IMAGE_POST_TEXT_ROOT = "image-post-text"
WINDOW_CT_PATTERN = re.compile(r"window\.ct\s*=\s*'(\d{9,11})'")


class ArchiveError(RuntimeError):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class FetchError(ArchiveError):
    def __init__(
        self,
        reason: str,
        message: Optional[str] = None,
        *,
        http_status: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(reason, message or REASON_MESSAGES.get(reason, reason))
        self.http_status = http_status
        self.details: Dict[str, Any] = dict(details or {})


@dataclass(frozen=True)
class KnownArticle:
    canonical_url: str
    form: str
    identity: Tuple[str, ...]
    dropped_param_count: int


@dataclass
class HttpResponse:
    status: int
    content_type: str
    charset: Optional[str]
    body: bytes


@dataclass
class PageExtraction:
    content_found: bool
    markdown: str
    images: List[str]
    text_chars: int
    title: Optional[str]
    account_name: Optional[str]
    author: Optional[str]
    published_at: Optional[str]
    page_canonical_url: Optional[str]
    signal_text: str
    videos: List[Dict[str, Any]] = field(default_factory=list)
    content_type: str = "article"


@dataclass
class ImagePost:
    markdown: str
    images: List[str]
    text_chars: int
    videos: List[Dict[str, Any]]
    account_name: Optional[str]
    author: Optional[str]
    published_at: Optional[str]


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# URL validation


def _parse_query(query: str) -> List[Tuple[str, str]]:
    pairs: List[Tuple[str, str]] = []
    # Links copied from page source often keep HTML-escaped separators.
    for chunk in query.replace("&amp;", "&").split("&"):
        if not chunk:
            continue
        name, _, raw_value = chunk.partition("=")
        pairs.append((urllib.parse.unquote(name), urllib.parse.unquote(raw_value)))
    return pairs


def normalize_article_url(raw: str) -> KnownArticle:
    """Normalize one exact public article URL, keeping only locator params."""
    value = (raw or "").strip()
    if (
        not value
        or len(value) > MAX_URL_LENGTH
        or any(ch.isspace() or unicodedata.category(ch) == "Cc" for ch in value)
    ):
        raise ArchiveError("invalid_url", "只接受单个公开 HTTPS 公众号文章链接")
    try:
        parsed = urllib.parse.urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise ArchiveError("invalid_url", "公众号文章链接无法解析") from exc
    if parsed.scheme.lower() != "https":
        raise ArchiveError("invalid_url", "只接受 HTTPS 公众号文章链接")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ArchiveError("invalid_url", "公众号文章链接不得包含内嵌凭证")
    if port is not None:
        raise ArchiveError("invalid_url", "公众号文章链接不得指定端口")
    if parsed.netloc.lower().rstrip(".") != ARTICLE_HOST:
        raise ArchiveError("invalid_url", "只接受 mp.weixin.qq.com 的文章链接")

    pairs = _parse_query(parsed.query)
    short = SHORT_PATH_RE.fullmatch(parsed.path)
    if short:
        short_id = short.group("id")
        return KnownArticle(
            canonical_url=f"https://{ARTICLE_HOST}/s/{short_id}",
            form="short",
            identity=(short_id,),
            dropped_param_count=len(pairs),
        )

    if parsed.path not in {"/s", "/s/"}:
        raise ArchiveError("unsupported_url", REASON_MESSAGES["unsupported_url"])

    values: Dict[str, str] = {}
    chksm: Optional[str] = None
    dropped = 0
    for name, param_value in pairs:
        if name in LOCATOR_VALIDATORS:
            if name in values and values[name] != param_value:
                raise ArchiveError("invalid_url", f"文章定位参数 {name} 出现多个不同值")
            values[name] = param_value
        elif name == "chksm" and chksm is None and CHKSM_RE.fullmatch(param_value):
            chksm = param_value
        else:
            dropped += 1
    if any(name not in values for name in REQUIRED_LOCATOR_PARAMS):
        raise ArchiveError(
            "unsupported_url",
            "长链接必须同时包含 __biz、mid、idx、sn；账号或容器链接不支持",
        )
    for name in REQUIRED_LOCATOR_PARAMS:
        if not LOCATOR_VALIDATORS[name].fullmatch(values[name]):
            raise ArchiveError("invalid_url", f"文章定位参数 {name} 格式不正确")
    query = "&".join(
        f"{name}={urllib.parse.quote(values[name], safe='=')}"
        for name in REQUIRED_LOCATOR_PARAMS
    )
    if chksm:
        query += f"&chksm={chksm}"
    return KnownArticle(
        canonical_url=f"https://{ARTICLE_HOST}/s?{query}",
        form="long",
        identity=(values["__biz"], values["mid"], values["idx"]),
        dropped_param_count=dropped,
    )


# ---------------------------------------------------------------------------
# Network


class _ArticleRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow redirects only to exact article URLs, re-normalized first."""

    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        target = urllib.parse.urljoin(req.full_url, newurl)
        parsed = urllib.parse.urlsplit(target)
        same_host = (parsed.hostname or "").lower().rstrip(".") == ARTICLE_HOST
        if same_host and "captcha" in parsed.path.lower():
            fp.close()
            raise FetchError("blocked_or_verification", http_status=code)
        if same_host and parsed.scheme.lower() == "http":
            target = "https" + target[len(parsed.scheme):]
        try:
            article = normalize_article_url(target)
        except ArchiveError:
            fp.close()
            raise FetchError("unexpected_redirect", http_status=code) from None
        return super().redirect_request(req, fp, code, msg, headers, article.canonical_url)


def image_download_url(src: Optional[str]) -> Optional[str]:
    """The https URL to fetch for a body image, or None when its host is not allowlisted."""
    url = safe_http_url(src)
    if not url:
        return None
    parsed = urllib.parse.urlsplit(url)
    try:
        port = parsed.port
    except ValueError:
        return None
    host = (parsed.hostname or "").lower().rstrip(".")
    if host not in IMAGE_HOSTS or port not in {None, 443} or "@" in parsed.netloc:
        return None
    return urllib.parse.urlunsplit(("https", host, parsed.path, parsed.query, ""))


def recorded_image_url(src: str) -> str:
    """Image link as recorded in metadata: sensitive-looking query values removed."""
    try:
        parsed = urllib.parse.urlsplit(src)
    except ValueError:
        return src
    if not parsed.query:
        return src
    kept: List[str] = []
    removed = False
    for chunk in parsed.query.split("&"):
        name = urllib.parse.unquote(chunk.partition("=")[0])
        if name and SENSITIVE_QUERY_NAME_RE.fullmatch(name):
            removed = True
            continue
        kept.append(chunk)
    if not removed:
        return src
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, "&".join(kept), parsed.fragment)
    )


class _ImageRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow image redirects only to allowlisted https CDN hosts."""

    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        target = image_download_url(urllib.parse.urljoin(req.full_url, newurl))
        if target is None:
            fp.close()
            raise FetchError("image_redirect_rejected", http_status=code)
        return super().redirect_request(req, fp, code, msg, headers, target)


# No opener has a cookie processor, so no Cookie header is ever sent.
DIRECT_OPENER = urllib.request.build_opener(_ArticleRedirectHandler())
IMAGE_OPENER = urllib.request.build_opener(_ImageRedirectHandler())


def open_request(opener: urllib.request.OpenerDirector, request: urllib.request.Request, timeout: int):
    """Network seam; tests replace this function."""
    return opener.open(request, timeout=timeout)


def http_get(
    opener: urllib.request.OpenerDirector,
    url: str,
    headers: Dict[str, str],
    timeout: int,
) -> HttpResponse:
    request = urllib.request.Request(url, headers=dict(headers), method="GET")
    try:
        with open_request(opener, request, timeout) as response:
            status = int(getattr(response, "status", None) or response.getcode())
            content_type = response.headers.get("Content-Type", "") or ""
            charset = response.headers.get_content_charset()
            body = response.read(MAX_HTML_BYTES + 1)
    except FetchError:
        raise
    except urllib.error.HTTPError as exc:
        try:
            exc.close()
        except Exception:
            pass
        reason = "rate_limited" if exc.code == 429 else "http_error"
        raise FetchError(reason, f"HTTP {exc.code}", http_status=exc.code) from None
    except (socket.timeout, TimeoutError):
        # Python 3.9: socket.timeout is not a TimeoutError subclass and is not
        # wrapped in URLError while waiting for headers or reading the body.
        raise FetchError("timeout") from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise FetchError("timeout") from None
        raise FetchError("network_error") from None
    except (http.client.HTTPException, OSError):
        raise FetchError("network_error") from None
    if len(body) > MAX_HTML_BYTES:
        raise FetchError("response_too_large", http_status=status)
    return HttpResponse(status=status, content_type=content_type, charset=charset, body=body)


def image_extension(content_type: str, body: bytes) -> Optional[str]:
    """Safe file extension from Content-Type, sniffing only untyped responses."""
    if content_type in IMAGE_EXTENSIONS:
        return IMAGE_EXTENSIONS[content_type]
    if content_type in {"", "application/octet-stream", "binary/octet-stream"}:
        for magic, extension in IMAGE_MAGIC:
            if body.startswith(magic):
                return extension
        if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
            return ".webp"
    return None


def fetch_image(url: str, timeout: int) -> Tuple[str, bytes]:
    """Fetch one allowlisted body image fully into memory under a size cap."""
    request = urllib.request.Request(url, headers=dict(IMAGE_HEADERS), method="GET")
    try:
        with open_request(IMAGE_OPENER, request, timeout) as response:
            status = int(getattr(response, "status", None) or response.getcode())
            headers = response.headers
            raw_length = (headers.get("Content-Length") or "").strip()
            encoding = (headers.get("Content-Encoding") or "").strip().lower()
            declared = int(raw_length) if raw_length.isdigit() and encoding in {"", "identity"} else None
            if declared is not None and declared > MAX_IMAGE_BYTES:
                raise FetchError("image_too_large", http_status=status)
            body = response.read(MAX_IMAGE_BYTES + 1)
            content_type = headers.get_content_type() if headers.get("Content-Type") else ""
    except FetchError:
        raise
    except urllib.error.HTTPError as exc:
        try:
            exc.close()
        except Exception:
            pass
        raise FetchError("image_http_error", f"HTTP {exc.code}", http_status=exc.code) from None
    except (socket.timeout, TimeoutError):
        raise FetchError("image_timeout") from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise FetchError("image_timeout") from None
        raise FetchError("image_network_error") from None
    except (http.client.HTTPException, OSError):
        raise FetchError("image_network_error") from None
    if status != 200:
        raise FetchError("image_http_error", f"HTTP {status}", http_status=status)
    if len(body) > MAX_IMAGE_BYTES:
        raise FetchError("image_too_large", http_status=status)
    if not body:
        raise FetchError("image_empty", http_status=status)
    if declared is not None and len(body) != declared:
        raise FetchError("image_incomplete", http_status=status)
    return content_type.lower(), body


def decode_body(response: HttpResponse) -> str:
    try:
        return response.body.decode(response.charset or "utf-8", errors="replace")
    except LookupError:
        return response.body.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Markdown conversion


def escape_md(text: str) -> str:
    return MD_ESCAPE_RE.sub(r"\\\g<0>", text)


def _escape_line_start(line: str) -> str:
    ordered = re.match(r"(\d{1,9})([.)])(\s|$)", line)
    if ordered:
        return ordered.group(1) + "\\" + line[len(ordered.group(1)):]
    if re.match(r"(#{1,6}(\s|$)|[-+](\s|$)|>|=+\s*$|-+\s*$)", line):
        return "\\" + line
    return line


def _visible_len(text: str) -> int:
    return len("".join(text.split()))


def safe_http_url(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    url = value.strip()
    if url.startswith("//"):
        url = "https:" + url
    if len(url) > MAX_URL_LENGTH or any(
        ch.isspace() or unicodedata.category(ch) == "Cc" for ch in url
    ):
        return None
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    return url


def _video_id(*values: Optional[str]) -> Optional[str]:
    for value in values:
        text = (value or "").strip()
        if text and VIDEO_ID_RE.fullmatch(text):
            return text
    return None


def video_info(tag: str, attrs: Dict[str, str]) -> Dict[str, Any]:
    """Identify an embedded video by public identifiers only; never its media URL."""
    src = attrs.get("data-src") or attrs.get("src") or ""
    try:
        parsed = urllib.parse.urlsplit(html.unescape(src.strip()))
        host = (parsed.hostname or "").lower()
        params = dict(_parse_query(parsed.query))
    except ValueError:
        host, params = "", {}
    vid = _video_id(
        attrs.get("data-mpvid"),
        attrs.get("data-vid"),
        attrs.get("vid"),
        params.get("vid"),
        params.get("mpvid"),
        attrs.get("data-feedid"),
    )
    if tag == "mp-common-videosnap":
        kind = "channels_video"
    elif host == "v.qq.com" or host.endswith(".v.qq.com"):
        kind = "tencent_video"
    elif attrs.get("data-mpvid") or (vid or "").startswith("wxv_") or host == ARTICLE_HOST:
        kind = "wechat_video"
    elif tag == "video":
        kind = "html5_video"
    else:
        kind = "embedded_video"
    info: Dict[str, Any] = {
        "kind": kind,
        "vid": vid,
        "title": clean_meta_text(
            attrs.get("data-title") or attrs.get("data-desc") or attrs.get("title"), 120
        ),
    }
    account = clean_meta_text(attrs.get("data-nickname"), 80)
    if account:
        info["account"] = account
    return info


def _md_url(url: str) -> str:
    return (
        url.replace("(", "%28").replace(")", "%29").replace("<", "%3C").replace(">", "%3E")
    )


def _hidden(attrs: Dict[str, str]) -> bool:
    style = re.sub(r"\s+", "", attrs.get("style", "").lower())
    return "display:none" in style


class _Frame:
    __slots__ = ("tag", "kind", "skip", "marker", "href")

    def __init__(self, tag: str, *, kind: str = "", skip: bool = False) -> None:
        self.tag = tag
        self.kind = kind
        self.skip = skip
        self.marker: Optional[int] = None
        self.href: Optional[str] = None


class MarkdownBuilder:
    """Convert the #js_content subtree into Markdown with only the stdlib."""

    def __init__(self, root_tag: str) -> None:
        self.stack: List[_Frame] = [_Frame(root_tag, kind="block")]
        self.closed = False
        self.blocks: List[Tuple[str, bool, int]] = []
        self.inline: List[str] = []
        self.images: List[str] = []
        self.videos: List[Dict[str, Any]] = []
        self.text_chars = 0
        self.skip_depth = 0
        self.heading: Optional[int] = None
        self.lists: List[Dict[str, Any]] = []
        self.quote_depth = 0
        self.pre_depth = 0
        self.pre_buffer: List[str] = []
        self.pre_lang = ""
        self.table_depth = 0
        self.table_rows: List[List[str]] = []
        self.table_row: Optional[List[str]] = None
        self.bold_depth = 0
        self.italic_depth = 0
        self.strike_depth = 0
        self.code_depth = 0
        self.link_depth = 0

    # -- parser callbacks -------------------------------------------------

    def start(self, tag: str, attrs: Sequence[Tuple[str, Optional[str]]]) -> None:
        attr_map = {name.lower(): (value or "") for name, value in attrs}
        if tag in VOID_TAGS:
            self._void(tag, attr_map)
            return
        if tag in VIDEO_TAGS and not self.skip_depth and not self.pre_depth:
            # Recorded even when styled hidden: players are often revealed by script.
            self._video(tag, attr_map)
        skip = (
            self.skip_depth > 0
            or tag in CONTENT_SKIP_TAGS
            or _hidden(attr_map)
            or (tag == "ul" and "code-snippet__line-index" in attr_map.get("class", ""))
        )
        frame = _Frame(tag, skip=skip)
        self.stack.append(frame)
        if skip:
            self.skip_depth += 1
            return
        self._open(frame, attr_map)

    def end(self, tag: str) -> None:
        if tag in VOID_TAGS:
            return
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index].tag == tag:
                break
        else:
            return
        while len(self.stack) > index:
            frame = self.stack.pop()
            if frame.skip:
                self.skip_depth -= 1
                continue
            self._close(frame)
        if not self.stack:
            self.closed = True

    def text(self, data: str) -> None:
        if self.skip_depth:
            return
        if self.pre_depth:
            self.pre_buffer.append(data)
            self.text_chars += _visible_len(data)
            return
        collapsed = re.sub(r"\s+", " ", data.translate(INVISIBLE_CHARS))
        if not collapsed:
            return
        self.text_chars += _visible_len(collapsed)
        self.inline.append(collapsed if self.code_depth else escape_md(collapsed))

    def finish(self) -> None:
        while self.stack:
            frame = self.stack.pop()
            if frame.skip:
                self.skip_depth -= 1
                continue
            self._close(frame)
        self.closed = True

    def markdown(self) -> str:
        parts: List[str] = []
        previous_list = False
        previous_quote = 0
        for text, is_list_item, quote_depth in self.blocks:
            if parts:
                if is_list_item and previous_list:
                    parts.append("\n")
                elif quote_depth and previous_quote:
                    # Keep consecutive quoted paragraphs inside one blockquote.
                    parts.append("\n" + " ".join([">"] * min(quote_depth, previous_quote)) + "\n")
                else:
                    parts.append("\n\n")
            parts.append(text)
            previous_list = is_list_item
            previous_quote = quote_depth
        body = "".join(parts).strip()
        return body + "\n" if body else ""

    # -- element handling -------------------------------------------------

    def _open(self, frame: _Frame, attrs: Dict[str, str]) -> None:
        tag = frame.tag
        if self.pre_depth:
            if tag == "pre":
                self.pre_depth += 1
                frame.kind = "pre"
            return
        if self.table_depth:
            if tag == "table":
                self.table_depth += 1
                frame.kind = "table"
                return
            if tag == "tr" and self.table_depth == 1:
                self.table_row = []
                frame.kind = "tr"
                return
            if tag in {"td", "th"} and self.table_depth == 1:
                frame.kind = "cell"
                frame.marker = len(self.inline)
                return
            if (
                tag in BLOCK_TAGS
                or tag in HEADING_TAGS
                or tag in {"ul", "ol", "li", "blockquote", "pre", "tr", "td", "th"}
            ):
                self.inline.append(" ")
                frame.kind = "soft"
                return
        if tag in HEADING_TAGS:
            self.flush()
            self.heading = HEADING_TAGS[tag]
            frame.kind = "heading"
        elif tag in {"ul", "ol"}:
            self.flush()
            start = attrs.get("start", "")
            counter = int(start) - 1 if start.isdigit() and int(start) < 10 ** 6 else 0
            self.lists.append(
                {"ordered": tag == "ol", "counter": counter, "prefix": "", "cont": "", "pending": False}
            )
            frame.kind = "list"
        elif tag == "li" and self.lists:
            self.flush()
            current = self.lists[-1]
            current["counter"] += 1
            marker = f"{current['counter']}. " if current["ordered"] else "- "
            indent = self.lists[-2]["cont"] if len(self.lists) > 1 else ""
            current["prefix"] = indent + marker
            current["cont"] = indent + " " * len(marker)
            current["pending"] = True
            frame.kind = "li"
        elif tag == "blockquote":
            self.flush()
            self.quote_depth += 1
            frame.kind = "quote"
        elif tag == "pre":
            self.flush()
            self.pre_depth = 1
            self.pre_buffer = []
            lang = attrs.get("data-lang", "").strip()
            self.pre_lang = lang if SAFE_LANG_RE.fullmatch(lang) else ""
            frame.kind = "pre"
        elif tag == "table":
            self.flush()
            self.table_depth = 1
            self.table_rows = []
            self.table_row = None
            frame.kind = "table"
        elif tag in BLOCK_TAGS or tag == "li":
            self.flush()
            frame.kind = "block"
        elif tag in {"strong", "b"}:
            frame.kind = "bold"
            if self.bold_depth == 0:
                frame.marker = len(self.inline)
            self.bold_depth += 1
        elif tag in {"em", "i"}:
            frame.kind = "italic"
            if self.italic_depth == 0:
                frame.marker = len(self.inline)
            self.italic_depth += 1
        elif tag in {"del", "s", "strike"}:
            frame.kind = "strike"
            if self.strike_depth == 0:
                frame.marker = len(self.inline)
            self.strike_depth += 1
        elif tag == "code":
            frame.kind = "code"
            if self.code_depth == 0:
                frame.marker = len(self.inline)
            self.code_depth += 1
        elif tag == "a":
            frame.kind = "link"
            href = safe_http_url(attrs.get("href"))
            if href and self.link_depth == 0:
                frame.marker = len(self.inline)
                frame.href = href
            self.link_depth += 1

    def _close(self, frame: _Frame) -> None:
        kind = frame.kind
        if kind == "pre":
            self.pre_depth -= 1
            if self.pre_depth == 0:
                self._emit_code()
            return
        if self.pre_depth:
            if frame.tag == "code" or frame.tag in BLOCK_TAGS or frame.tag in {"p", "li"}:
                if self.pre_buffer and not "".join(self.pre_buffer).endswith("\n"):
                    self.pre_buffer.append("\n")
            return
        if kind == "heading":
            self.flush()
            self.heading = None
        elif kind == "list":
            self.flush()
            if self.lists:
                self.lists.pop()
        elif kind == "li":
            self.flush()
            if self.lists:
                self.lists[-1]["pending"] = False
        elif kind == "quote":
            self.flush()
            self.quote_depth = max(0, self.quote_depth - 1)
        elif kind == "table":
            self.table_depth -= 1
            if self.table_depth == 0:
                self._emit_table()
        elif kind == "tr":
            if self.table_row is not None:
                self.table_rows.append(self.table_row)
            self.table_row = None
        elif kind == "cell":
            marker = frame.marker if frame.marker is not None else len(self.inline)
            cell = " ".join("".join(self.inline[marker:]).split())
            del self.inline[marker:]
            if self.table_row is None:
                self.table_row = []
            self.table_row.append(cell)
        elif kind == "soft":
            self.inline.append(" ")
        elif kind == "block":
            self.flush()
        elif kind == "bold":
            self.bold_depth -= 1
            self._wrap(frame, "**", "**")
        elif kind == "italic":
            self.italic_depth -= 1
            self._wrap(frame, "*", "*")
        elif kind == "strike":
            self.strike_depth -= 1
            self._wrap(frame, "~~", "~~")
        elif kind == "code":
            self.code_depth -= 1
            if frame.marker is not None:
                content = "".join(self.inline[frame.marker:])
                fence = "``" if "`" in content else "`"
                pad = " " if fence == "``" else ""
                self._wrap(frame, fence + pad, pad + fence)
        elif kind == "link":
            self.link_depth -= 1
            if frame.marker is not None and frame.href:
                self._wrap(frame, "[", f"]({_md_url(frame.href)})")

    def _void(self, tag: str, attrs: Dict[str, str]) -> None:
        if self.skip_depth:
            return
        if tag == "br":
            if self.pre_depth:
                self.pre_buffer.append("\n")
            elif self.table_depth:
                self.inline.append(" ")
            else:
                self.inline.append("\n")
        elif tag == "img":
            if self.pre_depth or _hidden(attrs):
                return
            src = safe_http_url(attrs.get("data-src")) or safe_http_url(attrs.get("src"))
            if not src:
                return
            if src not in self.images:
                self.images.append(src)
            alt = escape_md(" ".join(attrs.get("alt", "").split()))[:200]
            self.inline.append(f"![{alt}]({_md_url(src)})")
        elif tag == "hr":
            if self.pre_depth or self.table_depth:
                return
            self.flush()
            self._emit(["---"])

    def _video(self, tag: str, attrs: Dict[str, str]) -> None:
        info = video_info(tag, attrs)
        self.videos.append(info)
        label = info.get("title") or info.get("vid")
        note = f"[视频：{escape_md(label)}，未下载]" if label else "[视频，未下载]"
        # On its own line so following "(...)" text can never turn it into a link.
        self.inline.append(f"\n{note}\n")

    def _wrap(self, frame: _Frame, opener: str, closer: str) -> None:
        if frame.marker is None:
            return
        marker = min(frame.marker, len(self.inline))
        content = "".join(self.inline[marker:])
        del self.inline[marker:]
        stripped = content.strip()
        if not stripped:
            self.inline.append(content)
            return
        lead = content[: len(content) - len(content.lstrip())]
        trail = content[len(content.rstrip()):]
        self.inline.append(f"{lead}{opener}{stripped}{closer}{trail}")

    def _open_mark_frames(self) -> List[_Frame]:
        return [
            frame
            for frame in self.stack
            if not frame.skip
            and frame.marker is not None
            and frame.kind in {"bold", "italic", "strike", "code", "link"}
        ]

    def flush(self) -> None:
        if self.table_depth:
            return
        # Inline marks that span a block boundary are closed in this block and
        # reopened (marker reset) for the next one.
        open_marks = self._open_mark_frames()
        for frame in reversed(open_marks):
            if frame.kind == "link":
                self._wrap(frame, "[", f"]({_md_url(frame.href or '')})")
            elif frame.kind == "bold":
                self._wrap(frame, "**", "**")
            elif frame.kind == "italic":
                self._wrap(frame, "*", "*")
            elif frame.kind == "strike":
                self._wrap(frame, "~~", "~~")
            elif frame.kind == "code":
                self._wrap(frame, "`", "`")
        raw = "".join(self.inline)
        self.inline = []
        for frame in open_marks:
            frame.marker = 0
        lines = [" ".join(part.split()) for part in raw.split("\n")]
        lines = [line for line in lines if line]
        if not lines:
            return
        if self.heading:
            self._emit(["#" * self.heading + " " + " ".join(lines)])
            return
        lines = [_escape_line_start(line) for line in lines]
        lines = [line + "  " for line in lines[:-1]] + lines[-1:]
        self._emit(lines)

    def _emit(self, lines: List[str]) -> None:
        list_item = False
        if self.lists and self.lists[-1]["prefix"]:
            current = self.lists[-1]
            if current["pending"]:
                lines = [current["prefix"] + lines[0]] + [current["cont"] + line for line in lines[1:]]
                current["pending"] = False
                list_item = True
            else:
                lines = [current["cont"] + line for line in lines]
        if self.quote_depth:
            quote = "> " * self.quote_depth
            lines = [(quote + line).rstrip() if not line.strip() else quote + line for line in lines]
        self.blocks.append(("\n".join(lines), list_item, self.quote_depth))

    def _emit_code(self) -> None:
        code = "".join(self.pre_buffer)
        self.pre_buffer = []
        code = code.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ").strip("\n")
        if not code.strip():
            return
        longest = max((len(run) for run in re.findall(r"`+", code)), default=0)
        fence = "`" * max(3, longest + 1)
        self._emit([fence + self.pre_lang, *code.split("\n"), fence])

    def _emit_table(self) -> None:
        rows = [row for row in self.table_rows if any(cell for cell in row)]
        self.table_rows = []
        self.table_row = None
        leftover = " ".join("".join(self.inline).split())
        self.inline = []
        if rows:
            width = max(len(row) for row in rows)
            padded = [row + [""] * (width - len(row)) for row in rows]
            lines = ["| " + " | ".join(padded[0]) + " |", "| " + " | ".join(["---"] * width) + " |"]
            lines.extend("| " + " | ".join(row) + " |" for row in padded[1:])
            self._emit(lines)
        if leftover:
            self._emit([_escape_line_start(leftover)])


# ---------------------------------------------------------------------------
# Page parsing


class WechatPageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.builder: Optional[MarkdownBuilder] = None
        self.meta: Dict[str, str] = {}
        self.captured: Dict[str, str] = {}
        self._capture: Optional[List[Any]] = None
        self._skip_depth = 0
        self._in_title = False
        self._title_parts: List[str] = []
        self._signal_parts: List[str] = []
        self._signal_len = 0

    @property
    def _in_content(self) -> bool:
        return self.builder is not None and not self.builder.closed

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if self._in_content:
            self.builder.start(tag, attrs)  # type: ignore[union-attr]
            return
        attr_map = {name.lower(): (value or "") for name, value in attrs}
        if tag == "meta":
            key = (attr_map.get("property") or attr_map.get("name") or "").lower()
            if key and key not in self.meta and "content" in attr_map:
                self.meta[key] = attr_map["content"]
            return
        if (
            self.builder is None
            and tag not in VOID_TAGS
            and attr_map.get("id") == "js_content"
        ):
            self.builder = MarkdownBuilder(tag)
            return
        if self._skip_depth:
            if tag not in VOID_TAGS:
                self._skip_depth += 1
            return
        if tag in OUTSIDE_SKIP_TAGS:
            self._skip_depth = 1
            return
        if tag == "title":
            self._in_title = True
        if tag in VOID_TAGS:
            return
        if self._capture is None:
            element_id = attr_map.get("id", "")
            key = None
            if element_id in CAPTURE_IDS:
                key = element_id
            elif "profile_nickname" in attr_map.get("class", "").split():
                key = "profile_nickname"
            if key and key not in self.captured:
                self._capture = [key, tag, 1, []]
        elif tag == self._capture[1]:
            self._capture[2] += 1

    def handle_endtag(self, tag: str) -> None:
        if self._in_content:
            self.builder.end(tag)  # type: ignore[union-attr]
            return
        if self._skip_depth:
            if tag not in VOID_TAGS:
                self._skip_depth -= 1
            return
        if tag == "title":
            self._in_title = False
        if self._capture is not None and tag == self._capture[1]:
            self._capture[2] -= 1
            if self._capture[2] == 0:
                key, _, _, parts = self._capture
                self.captured[key] = " ".join("".join(parts).split())
                self._capture = None

    def handle_data(self, data: str) -> None:
        if self._in_content:
            self.builder.text(data)  # type: ignore[union-attr]
            return
        if self._skip_depth:
            return
        if self._in_title:
            self._title_parts.append(data)
        if self._capture is not None:
            self._capture[3].append(data)
        if self._signal_len < MAX_SIGNAL_CHARS:
            self._signal_parts.append(data)
            self._signal_len += len(data)

    def close(self) -> None:
        super().close()
        if self.builder is not None and not self.builder.closed:
            self.builder.finish()

    @property
    def title_text(self) -> str:
        return " ".join("".join(self._title_parts).split())

    @property
    def signal_text(self) -> str:
        return " ".join("".join(self._signal_parts).split())


def decode_js_string(value: str) -> str:
    def replace(match: re.Match) -> str:
        escape = match.group(1)
        if escape[0] in {"x", "u"} and len(escape) > 1:
            return chr(int(escape[1:], 16))
        return {"n": "\n", "t": "\t", "r": "\r"}.get(escape, escape)

    return re.sub(r"\\(x[0-9A-Fa-f]{2}|u[0-9A-Fa-f]{4}|.)", replace, value)


def clean_meta_text(value: Optional[str], limit: int = 300) -> Optional[str]:
    if value is None:
        return None
    text = str(value).translate(INVISIBLE_CHARS)
    text = "".join(
        " " if unicodedata.category(ch) in {"Cc", "Zl", "Zp"} else ch for ch in text
    )
    text = " ".join(text.split())
    return text[:limit] or None


def first_text(*values: Optional[str]) -> Optional[str]:
    for value in values:
        cleaned = clean_meta_text(value)
        if cleaned:
            return cleaned
    return None


def js_string_var(html_text: str, name: str) -> Optional[str]:
    for pattern in JS_STRING_PATTERNS[name]:
        match = pattern.search(html_text)
        if match:
            return html.unescape(decode_js_string(match.group(1)))
    return None


def timestamp_iso(value: Any) -> Optional[str]:
    """UTC ISO time for a plausible Unix publish timestamp, else None."""
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    if isinstance(value, str):
        if not re.fullmatch(r"\d{9,11}", value):
            return None
        value = int(value)
    if not EARLIEST_TIMESTAMP <= value <= time.time() + 2 * 86400:
        return None
    return (
        datetime.fromtimestamp(value, timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def extract_published_at(html_text: str, element_text: Optional[str]) -> Optional[str]:
    for pattern in TIMESTAMP_PATTERNS:
        match = pattern.search(html_text)
        if match:
            published = timestamp_iso(match.group(1))
            if published:
                return published
    match = PUBLISH_DATE_PATTERN.search(html_text)
    if match:
        return match.group(1)
    candidate = (element_text or "").strip()
    if DATE_ONLY_RE.fullmatch(candidate):
        return candidate
    return None


def page_article_url(*candidates: Optional[str]) -> Optional[str]:
    for raw in candidates:
        if not raw:
            continue
        value = html.unescape(raw.strip())
        if value.lower().startswith("http://"):
            value = "https://" + value[len("http://"):]
        try:
            return normalize_article_url(value).canonical_url
        except ArchiveError:
            continue
    return None


# -- image posts ------------------------------------------------------------

_JS_SPACE_RE = re.compile(r"\s*")
_JS_KEY_RE = re.compile(r"([A-Za-z_$][A-Za-z0-9_$]*)\s*:")
_JS_STRING_RES = {
    "'": re.compile(r"'((?:[^'\\\n]|\\.)*)'"),
    '"': re.compile(r'"((?:[^"\\\n]|\\.)*)"'),
}
_JS_NUMBER_RE = re.compile(r"-?\d{1,20}(?:\.\d{1,20})?")
_JS_WORD_RE = re.compile(r"(true|false|null|undefined)(?![A-Za-z0-9_$])")
_JS_TIMES_ONE_RE = re.compile(r"\s*\*\s*1(?![0-9.])")
_JS_WORDS = {"true": True, "false": False, "null": None, "undefined": None}


def _join_surrogates(text: str) -> str:
    """Combine \\uD83D\\uDE00-style escape pairs; lone halves become U+FFFD."""
    if not any("\ud800" <= ch <= "\udfff" for ch in text):
        return text
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def _js_number(text: str) -> Any:
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return None


def read_js_literal(text: str, pos: int, depth: int = 0) -> Tuple[Any, int]:
    """Read one value of the object literal WeChat's templates print.

    Only that subset is accepted: objects with bare or quoted keys, arrays,
    quoted strings with JS escapes, numbers, ``'123' * 1`` and
    true/false/null/undefined, trailing commas allowed. Anything else raises
    ValueError; nothing is ever evaluated.
    """
    if depth > MAX_JS_LITERAL_DEPTH:
        raise ValueError("literal nested too deeply")
    pos = _JS_SPACE_RE.match(text, pos).end()
    char = text[pos:pos + 1]
    if char in {"{", "["}:
        closing = "}" if char == "{" else "]"
        container: Any = {} if char == "{" else []
        pos += 1
        while True:
            pos = _JS_SPACE_RE.match(text, pos).end()
            if text[pos:pos + 1] == closing:
                return container, pos + 1
            key = None
            if char == "{":
                bare = _JS_KEY_RE.match(text, pos)
                quoted = _JS_STRING_RES.get(text[pos:pos + 1])
                quoted_match = quoted.match(text, pos) if quoted else None
                if bare:
                    key, pos = bare.group(1), bare.end()
                elif quoted_match:
                    key = decode_js_string(quoted_match.group(1))
                    pos = _JS_SPACE_RE.match(text, quoted_match.end()).end()
                    if text[pos:pos + 1] != ":":
                        raise ValueError("expected ':'")
                    pos += 1
                else:
                    raise ValueError("unexpected object key")
            value, pos = read_js_literal(text, pos, depth + 1)
            if isinstance(container, dict):
                container.setdefault(key, value)
            else:
                container.append(value)
            pos = _JS_SPACE_RE.match(text, pos).end()
            separator = text[pos:pos + 1]
            if separator == ",":
                pos += 1
            elif separator != closing:
                raise ValueError("unexpected separator")
    string_re = _JS_STRING_RES.get(char)
    if string_re:
        match = string_re.match(text, pos)
        if not match:
            raise ValueError("unterminated string")
        value = _join_surrogates(decode_js_string(match.group(1)))
        times_one = _JS_TIMES_ONE_RE.match(text, match.end())
        if times_one:
            return _js_number(value.strip()), times_one.end()
        return value, match.end()
    match = _JS_NUMBER_RE.match(text, pos)
    if match:
        end = match.end()
        times_one = _JS_TIMES_ONE_RE.match(text, end)
        return _js_number(match.group(0)), times_one.end() if times_one else end
    match = _JS_WORD_RE.match(text, pos)
    if match:
        return _JS_WORDS[match.group(1)], match.end()
    raise ValueError("unsupported literal")


def cgi_data_fields(html_text: str) -> Dict[str, Any]:
    """Top-level fields of ``window.cgiDataNew``; {} when absent or unreadable."""
    match = CGI_DATA_RE.search(html_text)
    if not match:
        return {}
    block = html_text[match.end() - 1:match.end() - 1 + MAX_CGI_DATA_CHARS]
    try:
        value, _ = read_js_literal(block, 0)
    except ValueError:
        value = None
    if isinstance(value, dict):
        return value
    # One unexpected token elsewhere in the object must not lose the post:
    # read just the needed fields, each at its first occurrence.
    fields: Dict[str, Any] = {}
    for name in IMAGE_POST_FIELDS:
        found = re.search(rf"(?<![A-Za-z0-9_$]){name}\s*:\s*", block)
        if not found:
            continue
        try:
            fields[name], _ = read_js_literal(block, found.end())
        except ValueError:
            continue
    return fields


def page_item_show_type(html_text: str, fields: Dict[str, Any]) -> Optional[int]:
    value = fields.get("item_show_type")
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    for pattern in ITEM_SHOW_TYPE_PATTERNS:
        match = pattern.search(html_text)
        if match:
            return int(match.group(1))
    return None


def image_post_picture(item: Any) -> Optional[str]:
    """Best image link of one picture_page_info_list entry.

    The entry's own ``cdn_url`` is the full-size (``/0``) picture without the
    watermark; the watermarked copy is only a fallback. ``original_info`` sits
    on a signed non-CDN host and is never used.
    """
    if not isinstance(item, dict):
        return None
    watermark = item.get("watermark_info")
    candidates = [item.get("cdn_url"), watermark.get("cdn_url") if isinstance(watermark, dict) else None]
    urls = [
        url
        for url in (safe_http_url(html.unescape(value)) for value in candidates if isinstance(value, str))
        if url
    ]
    for url in urls:
        if image_download_url(url):
            return url
    return urls[0] if urls else None


class _FragmentParser(HTMLParser):
    """Feed an HTML fragment (an image post's description) into a MarkdownBuilder."""

    def __init__(self, builder: MarkdownBuilder) -> None:
        super().__init__(convert_charrefs=True)
        self.builder = builder

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if not self.builder.closed:
            self.builder.start(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if not self.builder.closed:
            self.builder.end(tag)

    def handle_data(self, data: str) -> None:
        if not self.builder.closed:
            self.builder.text(data)


def image_post_text(text: str) -> MarkdownBuilder:
    """Description text (plain lines plus inline <a> tags) as Markdown paragraphs.

    Blank lines separate paragraphs; a single newline is a line break.
    """
    builder = MarkdownBuilder(IMAGE_POST_TEXT_ROOT)
    parser = _FragmentParser(builder)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    try:
        for paragraph in re.split(r"\n\s*\n", normalized):
            if paragraph.strip():
                parser.feed("<p>" + paragraph.replace("\n", "<br>") + "</p>")
        parser.close()
    except Exception:  # html.parser is lenient; anything else is an unusable page.
        raise FetchError("parse_failed") from None
    builder.finish()
    return builder


def extract_image_post(html_text: str, og_description: Optional[str]) -> Optional[ImagePost]:
    """Text and pictures of an image post page, or None when it is not one."""
    fields = cgi_data_fields(html_text)
    show_type = page_item_show_type(html_text, fields)
    raw_items = fields.get("picture_page_info_list")
    pictures = [
        url
        for url in (image_post_picture(item) for item in (raw_items if isinstance(raw_items, list) else []))
        if url
    ]
    if show_type != IMAGE_POST_SHOW_TYPE and not (show_type is None and pictures):
        return None
    texts = [fields.get("content_noencode")]
    # ``desc`` and og:description hold the same text HTML-escaped once more;
    # og:description also keeps the JS escapes (\x0a, \x26quot;) verbatim.
    if isinstance(fields.get("desc"), str):
        texts.append(html.unescape(fields["desc"]))
    if og_description:
        texts.append(html.unescape(_join_surrogates(decode_js_string(og_description))))
    text = next((value for value in texts if isinstance(value, str) and value.strip()), "")
    builder = image_post_text(text)
    images: List[str] = []
    for src in pictures + builder.images:
        if src not in images:
            images.append(src)
    blocks = [f"![图 {index}]({_md_url(src)})" for index, src in enumerate(pictures, 1)]
    description = builder.markdown().strip()
    if description:
        blocks.append(description)
    markdown = "\n\n".join(blocks)
    published_at = None
    for value in (fields.get("ori_create_time"), fields.get("ori_send_time")):
        published_at = timestamp_iso(value)
        if published_at:
            break
    if not published_at:
        match = WINDOW_CT_PATTERN.search(html_text)
        published_at = timestamp_iso(match.group(1)) if match else None
    nick_name, author = fields.get("nick_name"), fields.get("author")
    return ImagePost(
        markdown=markdown + "\n" if markdown else "",
        images=images,
        text_chars=builder.text_chars,
        videos=list(builder.videos),
        account_name=first_text(nick_name if isinstance(nick_name, str) else None),
        author=first_text(author if isinstance(author, str) else None),
        published_at=published_at,
    )


def extract_page(html_text: str) -> PageExtraction:
    parser = WechatPageParser()
    try:
        parser.feed(html_text)
        parser.close()
    except Exception:  # html.parser is lenient; anything else is an unusable page.
        raise FetchError("parse_failed") from None
    builder = parser.builder
    meta = parser.meta
    html_title = parser.title_text
    title = first_text(
        meta.get("og:title"),
        meta.get("twitter:title"),
        parser.captured.get("activity-name"),
        js_string_var(html_text, "msg_title"),
        None if html_title in GENERIC_PAGE_TITLES else html_title,
    )
    page = PageExtraction(
        content_found=builder is not None,
        markdown=builder.markdown() if builder else "",
        images=list(builder.images) if builder else [],
        text_chars=builder.text_chars if builder else 0,
        title=title,
        account_name=first_text(
            parser.captured.get("js_name"),
            parser.captured.get("profile_nickname"),
            js_string_var(html_text, "nickname"),
        ),
        author=first_text(meta.get("og:article:author"), meta.get("author")),
        published_at=extract_published_at(html_text, parser.captured.get("publish_time")),
        page_canonical_url=page_article_url(
            meta.get("og:url"), js_string_var(html_text, "msg_link")
        ),
        signal_text=f"{html_title} {parser.signal_text}",
        videos=list(builder.videos) if builder else [],
    )
    if builder is not None:
        return page
    # Only a page without #js_content is ever read as an image post, so
    # regular articles keep exactly the extraction above.
    post = extract_image_post(html_text, meta.get("og:description"))
    if post is None:
        return page
    page.content_type = "image_post"
    page.markdown = post.markdown
    page.images = post.images
    page.text_chars = post.text_chars
    page.videos = post.videos
    page.account_name = page.account_name or post.account_name
    page.author = page.author or post.author
    page.published_at = page.published_at or post.published_at
    return page


def page_failure(page: PageExtraction, html_text: str) -> Optional[str]:
    """Return a failure reason, or None when the page holds a real article body."""
    if page.content_found and (
        page.text_chars >= MIN_BODY_TEXT_CHARS or page.images or page.videos
    ):
        return None
    # An image post is mostly pictures with a short caption: any text or
    # picture counts; only a post with neither falls through to missing_content.
    if page.content_type == "image_post" and (page.text_chars or page.images or page.videos):
        return None
    for reason, markers in PAGE_STATE_MARKERS:
        if any(marker in page.signal_text for marker in markers):
            return reason
    if "appmsgcaptcha" in html_text:
        return "blocked_or_verification"
    return "content_too_short" if page.content_found else "missing_content"


def migration_target(html_text: str) -> Optional[str]:
    """Normalized new article URL named by a migration interstitial, if any.

    Only a URL that normalizes to an exact article link is reported; it is
    never fetched here.
    """
    for pattern in TRANSFER_TARGET_PATTERNS:
        match = pattern.search(html_text)
        if not match:
            continue
        raw = html.unescape(match.group(1)).strip()
        if raw.lower().startswith("http://"):
            raw = "https://" + raw[len("http://"):]
        try:
            return normalize_article_url(raw).canonical_url
        except ArchiveError:
            return None
    return None


def failure_error(reason: str, html_text: str, http_status: Optional[int]) -> FetchError:
    details: Dict[str, Any] = {}
    if reason == "account_migrated":
        details["migrated_to"] = migration_target(html_text)
    return FetchError(reason, http_status=http_status, details=details)


def verify_identity(article: KnownArticle, page: PageExtraction) -> None:
    if not page.page_canonical_url:
        return
    try:
        reported = normalize_article_url(page.page_canonical_url)
    except ArchiveError:
        return
    if reported.form == article.form and reported.identity != article.identity:
        raise FetchError("target_mismatch")


# ---------------------------------------------------------------------------
# Fetch orchestration


def fetch_direct(
    article: KnownArticle, *, timeout: int
) -> Tuple[str, PageExtraction]:
    response = http_get(DIRECT_OPENER, article.canonical_url, DIRECT_HEADERS, timeout)
    if response.status != 200:
        raise FetchError("http_error", f"HTTP {response.status}", http_status=response.status)
    content_type = response.content_type.lower()
    if content_type and "html" not in content_type:
        raise FetchError("unexpected_content_type", http_status=response.status)
    html_text = decode_body(response)
    page = extract_page(html_text)
    reason = page_failure(page, html_text)
    if reason:
        raise failure_error(reason, html_text, response.status)
    verify_identity(article, page)
    return html_text, page


def write_text_exclusive(path: Path, text: str) -> None:
    with path.open("x", encoding="utf-8") as handle:
        handle.write(text)


def write_bytes_via_part(path: Path, data: bytes) -> None:
    """Write ``<name>.part`` exclusively, then rename; an existing file is never replaced."""
    partial = path.with_name(f"{path.name}.part")
    with partial.open("xb") as handle:
        handle.write(data)
    if path.exists():
        raise FileExistsError(str(path))
    partial.rename(path)


def localize_images(
    article_dir: Path, page: PageExtraction, *, timeout: int
) -> Tuple[Dict[str, str], List[Dict[str, Any]]]:
    """Download body images into ``article_dir/images``; one failure never stops the rest.

    Returns {original src: relative local path} and one record per image.
    """
    mapping: Dict[str, str] = {}
    records: List[Dict[str, Any]] = []
    images_dir = article_dir / "images"
    for index, src in enumerate(page.images, 1):
        record: Dict[str, Any] = {
            "index": index,
            "source_url": recorded_image_url(src),
            "path": None,
            "status": "failed",
            "reason": None,
        }
        records.append(record)
        if index > MAX_IMAGES_PER_ARTICLE:
            record.update(status="skipped", reason="image_limit_exceeded")
            continue
        url = image_download_url(src)
        if url is None:
            record["reason"] = "image_host_not_allowed"
            continue
        try:
            content_type, body = fetch_image(url, timeout)
        except FetchError as exc:
            record["reason"] = exc.reason
            if exc.http_status is not None:
                record["http_status"] = exc.http_status
            continue
        extension = image_extension(content_type, body)
        if extension is None:
            record["reason"] = "image_unexpected_type"
            continue
        relative = f"images/{index:03d}{extension}"
        try:
            images_dir.mkdir(mode=0o700, exist_ok=True)
            write_bytes_via_part(article_dir / relative, body)
        except OSError:
            record["reason"] = "image_write_failed"
            continue
        record.update(
            status="success",
            path=relative,
            content_type=content_type or None,
            size_bytes=len(body),
            sha256=hashlib.sha256(body).hexdigest(),
        )
        mapping[src] = relative
    return mapping, records


def image_status(records: Sequence[Dict[str, Any]]) -> str:
    if not records:
        return "none"
    return "complete" if all(item["status"] == "success" for item in records) else "partial"


def failed_images(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {"index": item["index"], "reason": item["reason"], "source_url": item["source_url"]}
        for item in records
        if item["status"] != "success"
    ]


def localized_markdown(page: PageExtraction, mapping: Dict[str, str]) -> str:
    """Point downloaded images at their local copy; others keep a sanitized remote link."""
    markdown = page.markdown
    for src in page.images:
        target = mapping.get(src) or recorded_image_url(src)
        if target != src:
            markdown = markdown.replace(f"]({_md_url(src)})", f"]({_md_url(target)})")
    return markdown


def render_article_document(
    page: PageExtraction,
    article: KnownArticle,
    backend_used: str,
    fetched_at: str,
    *,
    markdown: Optional[str] = None,
    local_image_count: Optional[int] = None,
) -> str:
    front_matter: List[Tuple[str, Any]] = [
        ("title", page.title),
        ("account_name", page.account_name),
        ("author", page.author),
        ("published_at", page.published_at),
        ("canonical_url", article.canonical_url),
        ("route_backend", ROUTE_BACKEND),
        ("backend_used", backend_used),
        ("fetched_at", fetched_at),
        ("content_type", page.content_type),
        ("image_count", len(page.images)),
    ]
    if local_image_count is not None:
        front_matter.append(("image_local_count", local_image_count))
    front_matter.append(("video_count", len(page.videos)))
    lines = ["---"]
    lines.extend(f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in front_matter)
    lines.extend(["---", ""])
    if page.title:
        lines.extend([f"# {escape_md(page.title)}", ""])
    lines.append((page.markdown if markdown is None else markdown).strip())
    return "\n".join(lines).rstrip() + "\n"


def article_payload(article: KnownArticle, page: PageExtraction) -> Dict[str, Any]:
    return {
        "title": page.title,
        "account_name": page.account_name,
        "author": page.author,
        "published_at": page.published_at,
        "canonical_url": article.canonical_url,
        "page_canonical_url": page.page_canonical_url,
        "content_type": page.content_type,
        "markdown": localized_markdown(page, {}),
        "images": [recorded_image_url(src) for src in page.images],
        "image_count": len(page.images),
        "images_downloaded": False,
        "video_count": len(page.videos),
        "videos": list(page.videos),
        "text_chars": page.text_chars,
    }
