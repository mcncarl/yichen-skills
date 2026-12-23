"""TikTok videos and photo posts, read from the public page. The file needs the anonymous cookies of that page."""

import json
import re

from ..files import SaveError
from ..net import TRANSIENT
from ..posts import Post, clean, counts, dig, first_url, prose, rows, spoken, stamp, usable

NAME = "TikTok"
HOSTS = ("tiktok.com",)
MEDIA = ("tiktok.com", "tiktokcdn.com", "tiktokcdn-us.com", "tiktokcdn-eu.com", "tiktokv.com", "tiktokv.us")
REFERER = "https://www.tiktok.com/"
SHORT = ("vm.tiktok.com", "vt.tiktok.com")


def match(parts, query):
    if re.fullmatch(r"/t/[\w-]+/?", parts.path):
        return "", f"https://www.tiktok.com{parts.path}"
    found = re.fullmatch(r"/(@[\w.-]*)/(video|photo)/(\d{8,24})/?", parts.path)
    return (found[3], f"https://www.tiktok.com/{found[1]}/{found[2]}/{found[3]}") if found else None


def read(work, session):
    # A photo post has no data under its own /photo/ address, but the same page under /video/ does.
    page = usable(session.get(work.url.replace("/photo/", "/video/"), {"Accept-Language": "en-US,en;q=0.9"}), NAME)
    source = re.search(r'<script[^>]+id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', page.text(), re.S)
    try:
        detail = dig(json.loads(source[1]) if source else None, "__DEFAULT_SCOPE__", "webapp.video-detail")
    except ValueError:
        detail = None
    item = dig(detail, "itemInfo", "itemStruct")
    if not isinstance(item, dict) or not item.get("id"):
        if dig(detail, "statusCode") in {10204, 10215, 10216, 10222, 10231}:  # removed, under review, private, blocked region
            raise SaveError("not_found", "这条 TikTok 已删除、设为私密或在当前地区不可看。")
        raise SaveError("unexpected_response", "TikTok 的页面里没有这条作品，可能这次没有放行。")
    if str(item["id"]) != work.id:
        raise SaveError("target_mismatch", "TikTok 返回了另一条作品，没有保存。")
    video, stats = item.get("video") or {}, item.get("statsV2") or item.get("stats") or {}
    images = [first_url(dig(row, "imageURL", "urlList")) for row in rows(dig(item, "imagePost", "images"))]
    address = next((url for url in (video.get("playAddr"), video.get("downloadAddr")) if isinstance(url, str) and url), None)
    handle = clean(dig(item, "author", "uniqueId"))
    return Post(
        id=work.id, url=f"https://www.tiktok.com/@{handle or ''}/{'photo' if images else 'video'}/{work.id}",
        kind="images" if images else "video", title=clean(dig(item, "imagePost", "title")), body=prose(item.get("desc")) or "",
        author=clean(dig(item, "author", "nickname")), handle=handle, published_at=stamp(item.get("createTime")),
        images=[url for url in images if url], videos=[address] if address and not images else [],
        cover=None if images else video.get("cover"), duration=None if images else video.get("duration") or None,
        captions=None if images else _captions(video, session), notes=[] if images or address else ["video:login_required"],
        metrics=counts(views=stats.get("playCount"), likes=stats.get("diggCount"), comments=stats.get("commentCount"),
                       shares=stats.get("shareCount"), bookmarks=stats.get("collectCount")))


def _captions(video, session):
    """The spoken language first. TikTok marks its own speech recognition as ASR."""
    tracks = sorted(rows(video.get("subtitleInfos")), key=lambda row: row.get("Source") != "ASR")
    for row in tracks[:2]:
        try:
            answer = session.get(str(row.get("Url") or ""), {"Referer": REFERER}, hosts=MEDIA)
        except SaveError as exc:
            if exc.code in TRANSIENT:  # worth another run. Without a word the captions would be lost for good
                raise
            continue
        words = spoken(answer.text()) if answer.status == 200 else None
        if words:
            return words
    return None
