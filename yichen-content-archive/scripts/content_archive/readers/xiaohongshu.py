"""Xiaohongshu notes, read from the mobile share page. The link must carry its xsec_token."""

import json
import re
import urllib.parse

from ..files import SaveError
from ..net import MOBILE, TRANSIENT
from ..posts import Post, addresses, assigned, clean, counts, dig, first_url, prose, rows, search, spoken, stamp, usable

NAME = "小红书"
HOSTS = ("xiaohongshu.com", "rednote.com", "xhslink.com", "xhslink.cn")
MEDIA = ("xhscdn.com", "rednotecdn.com")  # the second one serves readers abroad
REFERER = "https://www.xiaohongshu.com/"
SHORT = ("xhslink.com", "xhslink.cn")
GAP = 2.0


def match(parts, query):
    found = re.fullmatch(r"/(?:(?:zh|en|zh-cn)/)?(?:explore|discovery/item|user/profile/[0-9a-f]{24})/([0-9a-f]{24})/?",
                         parts.path, re.I)
    if not found:
        return None
    kept = {name: query[name] for name in ("xsec_token", "xsec_source") if query.get(name)}
    note = found[1].lower()
    return note, f"https://www.xiaohongshu.com/explore/{note}" + ("?" + urllib.parse.urlencode(kept) if kept else "")


def check(work):
    """Known before any request: without its token no note opens."""
    if work.id and "xsec_token=" not in work.url:
        raise SaveError("share_link_needed", "这条小红书链接缺少访问参数，打不开。请在小红书里点“分享→复制链接”，或重新导出收藏夹。")


def read(work, session):
    check(work)
    query = urllib.parse.urlsplit(work.url).query
    page = usable(session.get(f"https://www.xiaohongshu.com/discovery/item/{work.id}?{query}",
                              {"User-Agent": MOBILE, "Accept-Language": "zh-CN,zh;q=0.9"}), NAME)
    if re.search(r"/(?:website-)?login|/captcha|error_code=3000(?:1[1-5])\b", page.url):
        raise SaveError("rate_limited", "小红书要求先登录或验证。这里不会绕过它，过一阵再接着存。")
    state = assigned(page.text(), "window.__INITIAL_STATE__")
    note = dig(state, "note", "noteDetailMap", work.id, "note") or dig(state, "noteData", "data", "noteData")
    if not isinstance(note, dict) or str(note.get("noteId") or note.get("id") or work.id).lower() != work.id:
        raise SaveError("not_available", "小红书没有给出这条笔记，可能已删除、不公开，或分享链接过期了。")
    return _post(work, note, session)


def _post(work, note, session):
    stream = dig(note, "video", "media", "stream") or {}
    clips = [url for codec in ("h264", "h265", "av1") for one in rows(stream.get(codec)) for url in addresses(one.get("masterUrl"), one.get("backupUrls"))]
    images = [first_url(row.get("urlDefault"), row.get("url"), [one.get("url") for one in rows(row.get("infoList"))])
              for row in rows(note.get("imageList"))]
    images = [url for url in images if url]
    title, body = clean(note.get("title")), prose(note.get("desc")) or ""
    if not (title or body or images or clips) or (note.get("type") == "video" and not clips):
        raise SaveError("unexpected_response", "小红书给出的笔记缺了内容，没有保存。")
    seconds = dig(note, "video", "capa", "duration")
    interact = note.get("interactInfo") or {}
    user = note.get("user") or {}
    return Post(
        id=work.id, url=work.url, kind="video" if clips else "images", title=title, body=_topics(body), mirrors={clips[0]: clips[1:]} if clips else {},
        author=clean(user.get("nickname") or user.get("nickName")), published_at=stamp(note.get("time")),
        images=[] if clips else images, videos=clips[:1], cover=images[0] if clips and images else None,
        duration=seconds if isinstance(seconds, int) and seconds > 0 else None, captions=_captions(note, session),
        metrics=counts(likes=interact.get("likedCount"), comments=interact.get("commentCount"),
                       bookmarks=interact.get("collectedCount"), shares=interact.get("shareCount")),
        tags=[row["name"] for row in rows(note.get("tagList")) if clean(row.get("name"))])


def _topics(text):
    return re.sub(r"\[话题\]#", "", text)  # the app writes #name[话题]#


def _captions(note, session):
    """The spoken language first, then Chinese. Newer pages keep the track list in a JSON string named mediaV2."""
    video = note.get("video") or {}
    packed = dig(video, "mediaV2") or dig(video, "consumer", "mediaV2")
    if isinstance(packed, str):
        try:
            packed = json.loads(packed)
        except ValueError:
            packed = None
    tracks = dig(packed, "video", "subtitles")
    found = sorted((label != "source", not str(row.get("language") or label).lower().startswith("zh"), row["url"])
                   for label, group in (tracks.items() if isinstance(tracks, dict) else ()) for row in rows(group)
                   if isinstance(row.get("url"), str))
    urls = [row[2] for row in found] or [row[name] for row in search(video, lambda d: any(
        isinstance(d.get(n), str) for n in ("srtUrl", "subtitleUrl"))) for name in ("srtUrl", "subtitleUrl") if row.get(name)]
    for url in urls[:1]:
        try:
            answer = session.get(url, hosts=MEDIA)
        except SaveError as exc:
            if exc.code in TRANSIENT:
                raise
            return None
        return spoken(answer.text()) if answer.status == 200 else None
    return None
