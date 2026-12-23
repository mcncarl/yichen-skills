"""X posts, threads and long-form Articles, read through FxTwitter's public interface.

X shows signed-out visitors very little, so this one platform is read through a third party that learns which post is
asked for. The returned post must be the requested one. An Article whose blocks could not all be rendered is reported
as incomplete instead of passing for the full text.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from ..files import SaveError, fence, plain
from ..posts import Post, clean, counts, dig, joined, prose, rows, stamp, usable

NAME = "X"
HOSTS = ("x.com", "twitter.com")
READER = ("api.fxtwitter.com",)
MEDIA = ("pbs.twimg.com", "video.twimg.com")
REFERER = ""
SHORT = ()
API = "https://api.fxtwitter.com/2/thread/"
_ID = re.compile(r"[1-9][0-9]{0,19}")
_PREFIX = {"header-one": "# ", "header-two": "## ", "header-three": "### ", "unordered-list-item": "- "}
_STYLES = {"Bold": "**", "BOLD": "**", "Italic": "*", "ITALIC": "*", "Strikethrough": "~~", "STRIKETHROUGH": "~~"}
_HARMLESS = {"TWEMOJI", "MENTION", "HASHTAG", "CASHTAG"}


def match(parts: Any, query: Dict[str, str]) -> Optional[Tuple[str, str]]:
    found = (re.fullmatch(r"/(?:i|i/web|[A-Za-z0-9_]{1,15})/status(?:es)?/([0-9]+)(?:/.*)?", parts.path.rstrip("/"))
             or re.fullmatch(r"/(?!i/)[A-Za-z0-9_]{1,15}/article/([0-9]+)(?:/.*)?", parts.path.rstrip("/")))
    return (found[1], f"https://x.com/i/status/{found[1]}") if found and _ID.fullmatch(found[1]) else None


def _text(value: Any) -> Optional[str]:
    return value.strip() or None if isinstance(value, str) else None


def read(work: Any, session: Any) -> Post:
    page = session.get(API + work.id, {"Accept": "application/json"}, hosts=READER)
    payload = page.json()
    status = dig(payload, "status")
    if page.status in {401, 404, 410} or dig(status, "type") == "tombstone":
        raise SaveError("not_found", "这条 X 帖子已删除、被保护或不公开。")
    if not isinstance(status, dict):
        usable(page, "读取 X 的公共接口")
        raise SaveError("unexpected_response", "读取 X 的公共接口这次没有给出帖子。")
    if str(status.get("id")) != work.id:
        raise SaveError("target_mismatch", "返回的是另一条帖子，没有保存。")
    return render(status, [row for row in rows(payload.get("thread")) if row.get("type") != "tombstone"])


def _boundaries(text: str) -> Dict[int, int]:
    """UTF-16 offsets, as X counts them, to Python indexes. An offset inside a surrogate pair is absent."""
    table, used = {0: 0}, 0
    for index, char in enumerate(text, 1):
        used += 2 if ord(char) > 0xFFFF else 1
        table[used] = index
    return table


def _range(value: Any, table: Dict[int, int]) -> Optional[Tuple[int, int]]:
    offset, length = (value.get("offset"), value.get("length")) if isinstance(value, dict) else (None, None)
    if type(offset) is not int or type(length) is not int or length <= 0:
        return None
    start, end = table.get(offset), table.get(offset + length)
    return (start, end) if start is not None and end is not None else None


def _inline(block: Dict[str, Any], entities: Dict[str, Any], problems: List[str]) -> str:
    """Apply links and simple styles. A style that would cut through another span is dropped, a bad link is reported."""
    text = block.get("text")
    if not isinstance(text, str):
        problems.append("text_missing")
        return ""
    table, spans = _boundaries(text), []
    for value in block.get("entityRanges") or []:
        entity = entities.get(str(value.get("key"))) if isinstance(value, dict) else None
        kind = entity.get("type") if isinstance(entity, dict) else None
        if kind in _HARMLESS:
            continue
        where, data = _range(value, table), (entity or {}).get("data")
        url = _text(data.get("url")) if isinstance(data, dict) else None
        url = url if url and re.match(r"https?://", url, re.I) else None
        if kind != "LINK" or not url or not where or any(s < where[1] and where[0] < e for s, e, _, _ in spans):
            problems.append("link_unreadable" if kind in (None, "LINK") else "inline_entity:" + str(kind)[:30])
            continue
        spans.append((where[0], where[1], "[", f"]({url.replace(' ', '%20').replace(')', '%29')})"))
    for value in block.get("inlineStyleRanges") or []:
        mark = _STYLES.get(value.get("style")) if isinstance(value, dict) else None
        where = _range(value, table) if mark else None
        if not where:
            continue
        start, end = where
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        crosses = any((s < start < e < end) or (start < s < end < e) or (s, e) == (start, end) and a == mark
                      for s, e, a, _ in spans)
        if start < end and not crosses:
            spans.append((start, end, mark, mark))
    out, open_spans, cursor = [], [], 0
    for position in sorted({p for s, e, _, _ in spans for p in (s, e)}):
        out.append(plain(text[cursor:position]))
        cursor = position
        while open_spans and open_spans[-1][1] == position:
            out.append(open_spans.pop()[3])
        for span in sorted((s for s in spans if s[0] == position), key=lambda s: -s[1]):
            out.append(span[2])
            open_spans.append(span)
    return "".join(out) + plain(text[cursor:])


def _media(article: Dict[str, Any]) -> Dict[str, Tuple[Optional[str], Optional[str]]]:
    """(picture, video) by every identifier a block may use. A video comes with a still picture of itself."""
    found: Dict[str, Tuple[Optional[str], Optional[str]]] = {}
    for entity in rows(article.get("media_entities")):
        info = entity.get("media_info") if isinstance(entity.get("media_info"), dict) else {}
        still = _text(info.get("original_img_url")) or _text(info.get("media_url_https")) or _text(dig(info, "preview_image", "original_img_url"))
        clip = max(((row["bit_rate"] if type(row.get("bit_rate")) is int else 0, row["url"]) for row in rows(info.get("variants"))
                    if row.get("content_type") == "video/mp4" and _text(row.get("url"))), default=(0, None))[1]
        if not still and not clip:
            continue
        for key in ("media_id", "media_key", "id"):
            identifier = _text(str(entity.get(key) or ""))
            if identifier:
                found[identifier] = (still, clip)
                tail = re.search(r"(\d{8,})$", identifier)
                if tail:
                    found[tail.group(1)] = (still, clip)
    return found


def _defused(markdown: str) -> str:
    """Markdown a stranger wrote. Outside code it loses HTML, and links that lead to anything but a web page."""
    lines, inside = [], None
    for line in markdown.splitlines():
        mark = re.match(r"\s{0,3}(`{3,}|~{3,})", line)
        if inside is None and not mark:
            line = re.sub(r"(\]\(|\]:)\s*(?!https?://)[a-zA-Z][\w+.-]*:[^)\s]*", r"\1", plain(line))
        elif mark and (inside is None or (mark[1][0] == inside[0] and len(mark[1]) >= len(inside))):
            inside = mark[1] if inside is None else None
        lines.append(line)
    return "\n".join(lines) + (f"\n{inside}" if inside else "")


def _atomic(block: Dict[str, Any], entities: Dict[str, Any], media: Dict[str, Tuple[Optional[str], Optional[str]]],
            problems: List[str], videos: List[str]) -> str:
    parts = []
    for value in block.get("entityRanges") or []:
        entity = entities.get(str(value.get("key"))) if isinstance(value, dict) else None
        kind, data = (entity.get("type"), entity.get("data") or {}) if isinstance(entity, dict) else (None, {})
        if kind == "MEDIA":
            caption = re.sub(r"[\[\]\s]+", " ", _text(data.get("caption")) or "").strip()
            for item in data.get("mediaItems") or [{}]:
                still, clip = media.get(str(item.get("mediaId")), (None, None)) if isinstance(item, dict) else (None, None)
                if clip:  # the file itself is linked at the end, under the same number
                    videos.append(clip)
                    caption = f"视频 {len(videos)}" + (f"：{caption}" if caption else "")
                    parts.append(f"![{caption}]({still})" if still else f"（{caption}）")
                elif still:
                    parts.append(f"![{caption}]({still})")
                else:
                    problems.append("media_missing")
        elif kind == "TWEET" and _ID.fullmatch(str(data.get("tweetId"))):
            parts.append(f"[嵌入的帖子](https://x.com/i/status/{data['tweetId']})")
        elif kind == "DIVIDER":
            parts.append("---")
        elif kind == "MARKDOWN" and _text(data.get("markdown")):
            parts.append(_defused(data["markdown"].strip()))
        else:
            problems.append("embed:" + str(kind)[:30])
    if not parts and not block.get("entityRanges"):
        problems.append("embed:None")
    return "\n\n".join(parts)


def article_markdown(article: Dict[str, Any], videos: List[str]) -> Tuple[str, List[str]]:
    """Body Markdown plus the reasons, if any, why it is not the complete Article. Its videos are added to the list."""
    problems: List[str] = []
    content = article.get("content")
    blocks = content.get("blocks") if isinstance(content, dict) else None
    if not isinstance(blocks, list) or not blocks:
        return "", ["body_missing"]
    raw = content.get("entityMap")
    pairs = raw.items() if isinstance(raw, dict) else [(e.get("key"), e.get("value")) for e in raw or [] if isinstance(e, dict)]
    entities = {str(key): value for key, value in pairs if isinstance(value, dict)}
    media, lines, number = _media(article), [], 0
    for block in blocks:
        if not isinstance(block, dict):
            problems.append("block_invalid")
            continue
        kind = block.get("type") or "unstyled"
        number = number + 1 if kind == "ordered-list-item" else 0
        if kind == "atomic":
            line = _atomic(block, entities, media, problems, videos)
        elif kind == "code-block":
            code = str(block.get("text") or "")
            line = f"{fence(code, 3)}\n{code}\n{fence(code, 3)}"
        else:
            text = _inline(block, entities, problems)
            if kind == "blockquote":
                line = "\n".join("> " + row for row in text.splitlines())
            elif kind == "ordered-list-item":
                line = f"{number}. {text}"
            else:
                line = _PREFIX.get(kind, "") + text if text.strip() else ""
                if kind != "unstyled" and kind not in _PREFIX:
                    problems.append("block:" + str(kind)[:30])
        if line.strip():
            lines.append(line)
    return "\n\n".join(lines), sorted(set(problems))


def _photos(status: Dict[str, Any]) -> List[str]:
    return [url for url in (_text(row.get("url")) for row in rows(dig(status, "media", "photos"))) if url]


def _videos(status: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """The best public MP4 of each attached video, and the covers. Playlists are ignored."""
    chosen, covers = [], []
    for video in rows(dig(status, "media", "videos")):
        formats = [(row["bitrate"] if type(row.get("bitrate")) is int else 0, row["url"]) for row in rows(video.get("formats"))
                   if row.get("container") == "mp4" and isinstance(row.get("url"), str)]
        url = max(formats, default=(0, video.get("url")))[1]
        if isinstance(url, str) and url:
            chosen.append(url)
            covers.extend([video["thumbnail_url"]] if _text(video.get("thumbnail_url")) else [])
    return chosen, covers


def _poll(value: Any) -> str:
    """The options of a poll. They are part of the post and appear nowhere in its text."""
    lines = []
    for row in rows(dig(value, "choices")):
        label, share = prose(row.get("label")), row.get("percentage")
        if label:
            lines.append(f"- {label}" + (f"（{share}%）" if type(share) in (int, float) else ""))
    if not lines:
        return ""
    total = value.get("total_votes")
    return "\n".join(["投票" + (f"（共 {total} 票）" if type(total) is int else "") + "：", "", *lines])


def _handle(status: Dict[str, Any]) -> Optional[str]:
    handle = _text(dig(status, "author", "screen_name"))
    return handle if handle and re.fullmatch(r"[A-Za-z0-9_]{1,15}", handle) else None


def _single(status: Dict[str, Any], problems: List[str], videos: List[str]) -> str:
    """Text, photos, poll and quoted post of one post. An Article replaces the text and adds its videos to the list."""
    article = status.get("article") if isinstance(status.get("article"), dict) else None
    if article:
        cover = _text(dig(article, "cover_media", "media_info", "original_img_url"))
        body, found = article_markdown(article, videos)
        problems.extend(found)
        parts = [f"![封面]({cover})" if cover else "", body]
    else:
        parts = [prose(status.get("text")) or "", *(f"![]({url})" for url in _photos(status))]
        if status.get("poll"):
            parts.append(_poll(status["poll"]))
            problems.extend([] if parts[-1] else ["poll_unreadable"])
    quote = status.get("quote")
    if isinstance(quote, dict) and quote.get("type") != "tombstone" and _ID.fullmatch(str(quote.get("id"))):
        name = _handle(quote)
        text = prose(quote.get("text")) or prose(dig(quote, "article", "title")) or ""
        lines = [f"引用 @{name}：" if name else "引用：", *text.splitlines(), *(f"![]({url})" for url in _photos(quote)),
                 f"https://x.com/{name or 'i'}/status/{quote['id']}"]
        parts.append("\n".join("> " + line for line in lines))
    return "\n\n".join(part for part in parts if part)


def render(status: Dict[str, Any], thread: List[Dict[str, Any]]) -> Post:
    """The requested post. Further posts of the author's own thread stay with it, in order."""
    number, handle, problems = str(status["id"]), _handle(status), []
    chain = [row for row in thread if _handle(row) == handle and _ID.fullmatch(str(row.get("id")))]
    if number not in {str(row["id"]) for row in chain} or len(chain) < 2:
        chain = [status]
    videos, covers, parts = [], [], []
    for row in chain:
        parts.append((f"https://x.com/{handle or 'i'}/status/{row['id']}", _single(row, problems, videos)))
        for one in (row, row.get("quote")):  # videos of a quoted post belong to the picture
            clips, stills = _videos(one) if isinstance(one, dict) else ([], [])
            videos.extend(clips)
            covers.extend(stills)
    body = joined(parts)
    images = list(dict.fromkeys(re.findall(r"!\[[^\]\n]{0,300}\]\((https://pbs\.twimg\.com/[^)\s]+)\)", body)))
    article = isinstance(status.get("article"), dict)
    return Post(
        id=number, url=f"https://x.com/{handle or 'i'}/status/{number}", body=body, images=images, videos=videos,
        kind="article" if article else "thread" if len(chain) > 1 else "video" if videos else "images" if images else "post",
        title=clean(dig(status, "article", "title")) if article else None, author=clean(dig(status, "author", "name")),
        handle=handle, published_at=stamp(status.get("created_timestamp")), cover=covers[0] if covers else None,
        notes=["article:" + problem for problem in sorted(set(problems))],
        posts=[str(row["id"]) for row in chain] if len(chain) > 1 else [],
        metrics=counts(views=status.get("views"), likes=status.get("likes"), comments=status.get("replies"),
                       shares=status.get("reposts"), bookmarks=status.get("bookmarks")))
