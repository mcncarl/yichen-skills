"""Turn one public WeChat Official Account article into faithful Markdown.

Only exact article links are accepted: ``/s/<id>`` or ``/s?__biz=&mid=&idx=&sn=``. Account pages, history and
albums are refused, nothing is searched, and the WeChat client is never touched. The page is read anonymously.
A deleted, blocked, migrated or verification page is never reported as an article. An image post keeps its caption
and ordered pictures. Embedded videos leave a visible placeholder and are not downloaded.
"""

from __future__ import annotations

import html
import re
import time
import unicodedata
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .files import INVISIBLE_CHARS, SaveError, fence
from .net import allowed, recorded

ARTICLE_HOST = "mp.weixin.qq.com"
MAX_URL_LENGTH = 4096
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
}
BLOCKING = frozenset({"blocked_or_verification", "rate_limited"})
REASONS = {
    "unsupported_url": "只支持单篇文章链接；账号主页、历史消息和合集不支持",
    "http_error": "微信公开页返回了非 200 状态",
    "rate_limited": "微信公开页限流，稍后再试",
    "unexpected_type": "响应不是 HTML",
    "unexpected_redirect": "跳转到了非文章地址，已停止",
    "parse_failed": "页面 HTML 无法解析",
    "blocked_or_verification": "遇到环境异常或验证页面，未取得正文",
    "login_required": "页面要求登录或在微信客户端打开，未取得正文",
    "deleted_or_unavailable": "文章已删除、因违规不可查看或账号已屏蔽",
    "account_migrated": "公众号已迁移，新文章链接见 migrated_to，确认后再作为新链接保存",
    "link_invalid_or_expired": "链接参数错误或已过期",
    "missing_content": "页面没有正文，也没有可识别的图文页内容",
    "content_too_short": "正文过短，不视为成功",
    "target_mismatch": "页面文章标识与输入链接不一致",
}


MIN_BODY_TEXT_CHARS = 30

MAX_SIGNAL_CHARS = 50000

MAX_DEPTH = 1000  # real articles nest a few dozen elements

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

TRANSFER_TARGET_PATTERNS = (
    re.compile(r"var\s+transferTargetLink\s*=\s*'([^'\\\n]{1,2000})'"),
    re.compile(r'var\s+transferTargetLink\s*=\s*"([^"\\\n]{1,2000})"'),
)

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
        "video", "mpvoice", "mp-common-mpaudio", "mpvideo", "qqmusic", "mp-common-profile",
        "mp-miniprogram", "mp-common-videosnap",
    }
)

VIDEO_TAGS = frozenset({"iframe", "video", "mpvideo", "mp-common-videosnap"})
AUDIO_TAGS = frozenset({"mpvoice", "mp-common-mpaudio", "qqmusic", "audio"})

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

IMAGE_POST_SHOW_TYPE = 8

ITEM_SHOW_TYPE_PATTERNS = (
    re.compile(r'var\s+item_show_type\s*=\s*"(\d{1,3})"'),
    re.compile(r"window\.item_show_type\s*=\s*'(\d{1,3})'"),
)

CGI_DATA_RE = re.compile(r"window\.cgiDataNew\s*=\s*\{")

MAX_CGI_DATA_CHARS = 2 * 1024 * 1024

MAX_JS_LITERAL_DEPTH = 32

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


@dataclass(frozen=True)
class KnownArticle:
    canonical_url: str
    form: str
    identity: Tuple[str, ...]
    dropped_param_count: int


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
    audios: List[str] = field(default_factory=list)
    problems: List[str] = field(default_factory=list)


@dataclass
class ImagePost:
    markdown: str
    images: List[str]
    text_chars: int
    videos: List[Dict[str, Any]]
    account_name: Optional[str]
    author: Optional[str]
    published_at: Optional[str]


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
        raise SaveError("invalid_url", "只接受单个公开 HTTPS 公众号文章链接")
    try:
        parsed = urllib.parse.urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise SaveError("invalid_url", "公众号文章链接无法解析") from exc
    if parsed.scheme.lower() not in {"http", "https"}:  # older shares use http. The request is always https
        raise SaveError("invalid_url", "只接受公开的公众号文章链接")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise SaveError("invalid_url", "公众号文章链接不得包含内嵌凭证")
    if port is not None:
        raise SaveError("invalid_url", "公众号文章链接不得指定端口")
    if parsed.netloc.lower().rstrip(".") != ARTICLE_HOST:
        raise SaveError("invalid_url", "只接受 mp.weixin.qq.com 的文章链接")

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
        raise SaveError("unsupported_url", REASONS["unsupported_url"])

    values: Dict[str, str] = {}
    chksm: Optional[str] = None
    dropped = 0
    for name, param_value in pairs:
        if name in LOCATOR_VALIDATORS:
            if name in values and values[name] != param_value:
                raise SaveError("invalid_url", f"文章定位参数 {name} 出现多个不同值")
            values[name] = param_value
        elif name == "chksm" and chksm is None and CHKSM_RE.fullmatch(param_value):
            chksm = param_value
        else:
            dropped += 1
    if any(name not in values for name in REQUIRED_LOCATOR_PARAMS):
        raise SaveError(
            "unsupported_url",
            "长链接必须同时包含 __biz、mid、idx、sn；账号或容器链接不支持",
        )
    for name in REQUIRED_LOCATOR_PARAMS:
        if not LOCATOR_VALIDATORS[name].fullmatch(values[name]):
            raise SaveError("invalid_url", f"文章定位参数 {name} 格式不正确")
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
    if (parsed.hostname or "").lower() == ARTICLE_HOST:  # an author's own session parameters are not part of the article
        return recorded(url.replace("&amp;", "&"))  # page source sometimes escapes the separators twice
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
        self.audios: List[str] = []
        self.svg_depth = 0
        self.svg_text = 0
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
        elif tag in AUDIO_TAGS and not self.skip_depth and not self.pre_depth:
            self._audio(attr_map)
        skip = (
            self.skip_depth > 0
            or tag in CONTENT_SKIP_TAGS
            or _hidden(attr_map)
            or (tag == "ul" and "code-snippet__line-index" in attr_map.get("class", ""))
        )
        if len(self.stack) >= MAX_DEPTH:
            raise SaveError("parse_failed", REASONS["parse_failed"])
        frame = _Frame(tag, skip=skip)
        self.stack.append(frame)
        self.svg_depth += tag == "svg"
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
            self.svg_depth -= frame.tag == "svg"
            if frame.skip:
                self.skip_depth -= 1
                continue
            self._close(frame)
        if not self.stack:
            self.closed = True

    def text(self, data: str) -> None:
        if self.skip_depth:
            if self.svg_depth and not any(frame.tag in {"style", "script", "title", "desc"} for frame in self.stack[-2:]):
                self.svg_text += _visible_len(data)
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
            # A bar inside a cell ends it, even within code or a link.
            cell = re.sub(r"(?<!\\)\|", r"\\|", " ".join("".join(self.inline[marker:]).split()))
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
            self._wrap_code(frame)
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

    def _audio(self, attrs: Dict[str, str]) -> None:
        name = clean_meta_text(attrs.get("name") or attrs.get("data-title") or attrs.get("music_name") or attrs.get("title"), 120)
        self.audios.append(name or "")
        self.inline.append(f"\n[音频：{escape_md(name)}，未下载]\n" if name else "\n[音频，未下载]\n")

    def _wrap_code(self, frame: _Frame) -> None:
        content = "".join(self.inline[frame.marker:]) if frame.marker is not None else ""
        marks = fence(content, 1)
        pad = " " if len(marks) > 1 else ""
        self._wrap(frame, marks + pad, pad + marks)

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
                self._wrap_code(frame)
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
        marks = fence(code, 3)
        self._emit([marks + self.pre_lang, *code.split("\n"), marks])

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

    # Emoji arrive as two escapes. Apart, they could not even be written to a file.
    return _join_surrogates(re.sub(r"\\(x[0-9A-Fa-f]{2}|u[0-9A-Fa-f]{4}|.)", replace, value))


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
        except SaveError:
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
        value = decode_js_string(match.group(1))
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
        if allowed(url, ("mmbiz.qpic.cn", "res.wx.qq.com")):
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
        raise SaveError("parse_failed", REASONS["parse_failed"]) from None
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
        texts.append(html.unescape(decode_js_string(og_description)))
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
        raise SaveError("parse_failed", REASONS["parse_failed"]) from None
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
        page.audios = builder.audios
        page.problems = (["audio_not_saved"] if builder.audios else []) + (["svg_text_skipped"] if builder.svg_text else [])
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
        except SaveError:
            return None
    return None


def failure_error(reason: str, html_text: str) -> SaveError:
    details = {"migrated_to": migration_target(html_text)} if reason == "account_migrated" else {}
    return SaveError(reason, REASONS[reason], **details)


def verify_identity(article: KnownArticle, page: PageExtraction) -> None:
    if not page.page_canonical_url:
        return
    try:
        reported = normalize_article_url(page.page_canonical_url)
    except SaveError:
        return
    if reported.form == article.form and reported.identity != article.identity:
        raise SaveError("target_mismatch", REASONS["target_mismatch"])


def read(url: str, session: Any) -> Tuple[KnownArticle, PageExtraction]:
    """Fetch one article page once. Raise SaveError with the page's own reason when it holds no article."""
    article = normalize_article_url(url)
    response = session.get(article.canonical_url, dict(HEADERS))
    final = urllib.parse.urlsplit(response.url)
    if "captcha" in final.path.lower():
        raise SaveError("blocked_or_verification", REASONS["blocked_or_verification"])
    if response.status == 429:
        raise SaveError("rate_limited", REASONS["rate_limited"])
    if response.status != 200:
        code = "server_error" if response.status >= 500 else "http_error"
        raise SaveError(code, REASONS["http_error"], http_status=response.status)
    if (final.hostname or "").lower().rstrip(".") != ARTICLE_HOST or not re.fullmatch(r"/s(?:/[\w-]+)?/?", final.path):
        raise SaveError("unexpected_redirect", REASONS["unexpected_redirect"])
    content_type = response.headers.get("content-type", "").lower()
    if content_type and "html" not in content_type:
        raise SaveError("unexpected_type", REASONS["unexpected_type"])
    html_text = response.text()
    page = extract_page(html_text)
    reason = page_failure(page, html_text)
    if reason:
        raise failure_error(reason, html_text)
    verify_identity(article, page)
    return article, page


def localized(page: PageExtraction, mapping: Dict[str, str]) -> str:
    """Point stored images at their local copy. The others keep a link without signature parameters."""
    markdown = page.markdown
    for src in page.images:
        target = mapping.get(src) or recorded(src)
        if target != src:
            markdown = markdown.replace(f"]({_md_url(src)})", f"]({_md_url(target)})")
    return markdown
