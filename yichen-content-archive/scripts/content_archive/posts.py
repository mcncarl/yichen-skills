"""One work as every reader returns it, and the small parsers the readers share."""

from __future__ import annotations

import html
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterator, List, NamedTuple, Optional, Tuple

from .files import SaveError, plain
from .net import Response


class Work(NamedTuple):
    """What a link names. A short link has no id until it was followed."""
    platform: str
    id: str
    url: str

    @property
    def key(self) -> str:
        return f"{self.platform}:{self.id or self.url}"


@dataclass
class Post:
    id: str
    url: str
    kind: str = "post"
    title: Optional[str] = None
    author: Optional[str] = None
    handle: Optional[str] = None
    published_at: Optional[str] = None
    body: str = ""  # Markdown. An image it places itself stands there as ![](address)
    images: List[str] = field(default_factory=list)
    videos: List[str] = field(default_factory=list)  # direct MP4 addresses
    mirrors: Dict[str, List[str]] = field(default_factory=dict)  # further addresses of the same file
    smaller: Dict[str, List[str]] = field(default_factory=dict)  # lighter versions of a video, best first
    cover: Optional[str] = None
    captions: Optional[str] = None  # the platform's own transcript
    duration: Optional[int] = None  # seconds
    metrics: Dict[str, Any] = field(default_factory=dict)
    tags: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)  # what the work holds and this copy does not
    aliases: List[str] = field(default_factory=list)  # other ids of the same work
    posts: List[str] = field(default_factory=list)  # every post of a thread this copy holds, in order
    localize: Optional[Callable[[Dict[str, str]], str]] = None


def clean(value: Any) -> Optional[str]:
    """Readable text without invisible marks, or None. For names and titles, which are escaped where they are written."""
    if not isinstance(value, str):
        return None
    # Titles are sometimes cut inside an emoji. Half a character cannot be written to a file.
    value = value.encode("utf-16", "surrogatepass").decode("utf-16", "ignore")
    text = re.sub(r"[\u200b\u200e\u200f\u202a-\u202e\u2060-\u2069\ufeff]", "", value).replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch) != "Cc")
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]{2,}", " ", text)).strip() or None


def prose(value: Any) -> Optional[str]:
    """The same for a body of text. Strangers wrote it, so tags are defused before it becomes Markdown."""
    return plain(clean(value)) or None


def count(value: Any) -> Any:
    """A whole number, or the platform's own rounded wording such as 1.2万. Unknown stays absent, never zero."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value) if value == value and value >= 0 else None
    text = str(value).strip()
    if re.fullmatch(r"\d[\d,]*", text):
        return int(text.replace(",", ""))
    return text if re.fullmatch(r"\d[\d.,]*\s?[kKmMbBwW千万亿]\+?", text) else None


def counts(**values: Any) -> Dict[str, Any]:
    found = {name: count(value) for name, value in values.items()}
    return {name: value for name, value in found.items() if value is not None}


def stamp(value: Any) -> Optional[str]:
    """UTC time from Unix seconds, milliseconds or the date line Weibo prints."""
    try:
        if isinstance(value, str) and not value.strip().isdigit():
            moment = datetime.strptime(value.strip(), "%a %b %d %H:%M:%S %z %Y").astimezone(timezone.utc)
        else:
            number = float(value)
            moment = datetime.fromtimestamp(number / 1000 if number > 1e11 else number, timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ") if moment.year >= 2004 else None


def headline(text: Optional[str], chars: int = 60) -> Optional[str]:
    """A short name for a work without a title. Links, thread counters and topic marks at the end carry little."""
    for line in (text or "").replace("&lt;", "<").splitlines():  # a body is escaped, a name is not
        line = re.sub(r"!?\[[^\]]*\]\([^)]*\)|https?://\S+", "", line[:500]).strip(" >-")
        if not re.search(r"\w", line) or re.fullmatch(r"\(?\d+\s*/\s*\d*\)?", line):
            continue
        short = re.sub(r"(?:\s*[#@][^\s#@]+)+\s*$", "", line).strip()
        line = short if len(re.findall(r"\w", short)) >= 4 else line
        return line if len(line) <= chars else line[:chars - 1].rstrip() + "…"
    return None


def joined(parts: List[Tuple[str, str]]) -> str:
    """The (link, text) posts of one thread, numbered and linked. A single post stays as it is."""
    if len(parts) == 1:
        return parts[0][1]
    return "\n\n---\n\n".join(f"[{number}/{len(parts)}]({link})\n\n{text}" for number, (link, text) in enumerate(parts, 1))


def dig(value: Any, *path: Any) -> Any:
    """Follow keys and indexes. None as soon as one is missing."""
    for step in path:
        if isinstance(step, int):
            value = value[step] if isinstance(value, list) and -len(value) <= step < len(value) else None
        else:
            value = value.get(step) if isinstance(value, dict) else None
    return value


def rows(value: Any) -> List[Dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def addresses(*values: Any) -> List[str]:
    """Every distinct address in these values and lists, in order."""
    flat = [url for value in values for url in (value if isinstance(value, list) else [value])]
    return list(dict.fromkeys(url for url in flat if isinstance(url, str) and url))


def first_url(*values: Any) -> Optional[str]:
    return next(iter(addresses(*values)), None)


_LITERAL = re.compile(r'"(?:[^"\\]|\\.)*"|\bundefined\b|\bnew\s+(?:Set|Map)\(([^()]*)\)')


def assigned(page: str, name: str) -> Any:
    """The object a page assigns to a script variable. JavaScript's undefined becomes null."""
    found = re.search(re.escape(name) + r"\s*=\s*(?=\{)", page)
    if not found:
        return None
    end = page.find("</script>", found.end())
    source = _LITERAL.sub(lambda m: m[0] if m[0][0] == '"' else "null" if m[0] == "undefined" else m[1] or "[]",
                          page[found.end():end if end > 0 else None])
    try:
        return json.JSONDecoder().raw_decode(source)[0]
    except ValueError:
        return None


def embedded(page: str) -> List[Any]:
    """Every JSON object the page carries in a script element."""
    found = []
    for piece in page.split("<script")[1:]:
        head, _, rest = piece.partition(">")
        source, closed, _ = rest.partition("</script>")
        if closed and "application/json" in head:
            try:
                found.append(json.loads(source))
            except ValueError:
                continue
    return found


def search(value: Any, test: Callable[[Dict[str, Any]], bool]) -> Iterator[Dict[str, Any]]:
    """Dictionaries at any depth that pass the test, in document order."""
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            if test(current):
                yield current
            stack.extend(reversed(list(current.values())))
        elif isinstance(current, list):
            stack.extend(reversed(current))


def spoken(data: str) -> Optional[str]:
    """The words of a WebVTT or SRT file, one caption per line without repeats."""
    lines: List[str] = []
    for block in re.split(r"\n\s*\n", data.replace("\r", "")) if "-->" in data else []:
        words = prose(html.unescape(re.sub(r"<[^>]+>", "", block.partition("-->")[2].partition("\n")[2])))
        if words and (not lines or lines[-1] != words):
            lines.append(words)
    return "\n".join(lines) or None


def usable(page: Response, name: str) -> Response:
    """Turn a refusal into one of a few stable reasons."""
    if page.status == 200:
        return page
    if page.status in {404, 410}:
        raise SaveError("not_found", f"{name}上找不到这条内容，可能已删除或不公开。")
    if page.status in {401, 403}:
        raise SaveError("login_required", f"{name}这次要求登录才能看，没有取到内容。", http_status=page.status)
    if page.status in {412, 429, 999}:
        raise SaveError("rate_limited", f"{name}限制了访问频率，过一会儿再试。", http_status=page.status)
    if page.status >= 500:
        raise SaveError("server_error", f"{name}的服务器出错了（HTTP {page.status}），过一会儿再试。", http_status=page.status)
    raise SaveError("http_error", f"{name}返回了 HTTP {page.status}。", http_status=page.status)
