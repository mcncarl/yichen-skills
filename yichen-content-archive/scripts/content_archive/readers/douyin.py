"""Douyin videos and picture posts, read from the public share page."""

import re

from ..files import SaveError
from ..net import MOBILE
from ..posts import Post, addresses, assigned, clean, counts, dig, first_url, prose, rows, stamp, usable

NAME = "抖音"
HOSTS = ("douyin.com", "iesdouyin.com")
MEDIA = ("douyinpic.com", "byteimg.com", "douyinvod.com", "snssdk.com", "douyincdn.com", "zjcdn.com")
REFERER = "https://www.douyin.com/"
SHORT = ("v.douyin.com",)
GAP = 4.0  # faster reading ends in a browser check that lasts for a while


def match(parts, query):
    found = re.search(r"/(video|note|slides)/(\d{6,24})(?:/|$)", parts.path)
    number = found[2] if found else query.get("modal_id", "")
    if not re.fullmatch(r"\d{6,24}", number):
        return None
    return number, f"https://www.douyin.com/{'note' if found and found[1] != 'video' else 'video'}/{number}"


def read(work, session):
    page = usable(session.get(f"https://www.iesdouyin.com/share/video/{work.id}/", {"User-Agent": MOBILE}), NAME).text()
    if "waf-jschallenge" in page or "captcha" in page and "_ROUTER_DATA" not in page:
        raise SaveError("rate_limited", "抖音嫌访问太快，要求先做浏览器验证。这里不会绕过它，过一阵再接着存。")
    state = assigned(page, "window._ROUTER_DATA")
    for part in (dig(state, "loaderData") or {}).values():
        info = dig(part, "videoInfoRes")
        for item in rows(dig(info, "item_list")):
            if str(item.get("aweme_id")) == work.id:
                return _post(work, item)
        if any(str(row.get("aweme_id")) == work.id for row in rows(dig(info, "filter_list"))):
            raise SaveError("not_found", "这条抖音已删除、设为私密或不公开。")
    raise SaveError("unexpected_response", "抖音的分享页里没有这条作品，页面可能改版了，也可能这次没有放行。")


def _post(work, item):
    images = [found for row in rows(item.get("images")) for found in [addresses(row.get("url_list"))] if found]
    video, stats = item.get("video") or {}, item.get("statistics") or {}
    clips = addresses(dig(video, "play_addr", "url_list"))
    # Some older files are handed on to unknown servers. The site's own second line usually is not.
    clips = addresses(clips, [re.sub(r"([?&]line)=0\b", r"\1=1", url) for url in clips])
    if not images and not clips:
        raise SaveError("unexpected_response", "抖音没有给出这条作品的视频或图片。")
    return Post(
        id=work.id, url=work.url, kind="images" if images else "video", body=prose(item.get("desc")) or "",
        mirrors={found[0]: found[1:] for found in images or [clips]},
        author=clean(dig(item, "author", "nickname")), handle=clean(dig(item, "author", "unique_id")),
        published_at=stamp(item.get("create_time")), images=[found[0] for found in images],
        videos=[] if images else clips[:1], cover=None if images else first_url(dig(video, "cover", "url_list")),
        duration=None if images else int(video.get("duration") or 0) // 1000 or None,
        metrics=counts(likes=stats.get("digg_count"), comments=stats.get("comment_count"),
                       shares=stats.get("share_count"), bookmarks=stats.get("collect_count")),
        tags=[row["hashtag_name"] for row in rows(item.get("text_extra")) if clean(row.get("hashtag_name"))])
