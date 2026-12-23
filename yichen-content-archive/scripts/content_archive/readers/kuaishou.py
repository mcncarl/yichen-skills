"""Kuaishou videos and picture sets, read from the public H5 endpoint."""

import json
import re

from ..files import SaveError
from ..net import MOBILE
from ..posts import Post, addresses, clean, counts, dig, first_url, prose, rows, stamp, usable

NAME = "快手"
HOSTS = ("kuaishou.com", "chenzhongtech.com", "gifshow.com")
MEDIA = ("yximgs.com", "kwimgs.com", "kwaicdn.com")
REFERER = "https://www.kuaishou.com/"
SHORT = ("v.kuaishou.com",)
ENDPOINT = "https://v.m.chenzhongtech.com/rest/wd/ugH5App/photo/simple/info"


def match(parts, query):
    if re.fullmatch(r"/f/[\w-]+/?", parts.path) and not query.get("photoId"):
        return "", f"https://www.kuaishou.com{parts.path}"
    found = re.search(r"/(?:short-video|fw/(?:photo|long-video)|photo/[\w-]+)/([\w-]{8,32})(?:/|$)", parts.path)
    number = found[1] if found else query.get("photoId", "")
    return (number, f"https://www.kuaishou.com/short-video/{number}") if re.fullmatch(r"[\w-]{8,32}", number) else None


def read(work, session):
    page = usable(session.get(ENDPOINT, {
        "User-Agent": MOBILE, "Content-Type": "application/json", "Origin": "https://v.m.chenzhongtech.com",
        "Referer": f"https://v.m.chenzhongtech.com/fw/photo/{work.id}",
    }, data=json.dumps({"photoId": work.id, "isLongVideo": False}).encode()), NAME)
    payload = page.json()
    photo = dig(payload, "photo")
    atlas = [path for path in dig(payload, "atlas", "list") or [] if isinstance(path, str) and path]
    clips = addresses([row.get("url") for row in rows(dig(photo, "mainMvUrls"))])
    if dig(payload, "result") == 205:
        raise SaveError("not_found", "这条快手作品已删除或不存在。")
    if dig(payload, "result") != 1 or not isinstance(photo, dict) or not (atlas or clips):
        told = clean(dig(payload, "error_msg"))
        raise SaveError("not_available", "快手这次没有给出这条作品" + (f"：{told[:40]}" if told else "，可能不公开，也可能是暂时没有放行。"))
    named = re.search(r"(?:^|&)photoId=([\w-]+)", str(photo.get("share_info") or ""))
    if named and named[1] != work.id:
        raise SaveError("target_mismatch", "快手返回了另一条作品，没有保存。")
    host = next((name for name in dig(payload, "atlas", "cdn") or [] if isinstance(name, str)), "tx2.a.kwimgs.com")
    return Post(
        id=work.id, url=work.url, kind="images" if atlas else "video", body=prose(photo.get("caption")) or "",
        author=clean(photo.get("userName")), published_at=stamp(photo.get("timestamp")),
        images=[path if path.startswith("http") else f"https://{host}/{path.lstrip('/')}" for path in atlas],
        videos=[] if atlas else clips[:1], mirrors={} if atlas else {clips[0]: clips[1:]},
        cover=None if atlas else first_url([row.get("url") for row in rows(photo.get("coverUrls"))]),
        duration=None if atlas else int(photo.get("duration") or 0) // 1000 or None,
        metrics=counts(views=photo.get("viewCount"), likes=photo.get("likeCount"),
                       comments=photo.get("commentCount"), shares=photo.get("forwardCount")))
