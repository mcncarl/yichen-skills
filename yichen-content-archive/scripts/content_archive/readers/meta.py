"""Instagram and Threads posts, read from the data their public pages carry."""

import re

from ..files import SaveError
from ..posts import Post, clean, counts, dig, embedded, prose, rows, search, stamp, usable

HEADERS = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9",
           "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Site": "none"}
MEDIA = ("cdninstagram.com", "fbcdn.net")


def fetch(work, session, name):
    """(the fullest description of exactly the requested post, everything the page carries)."""
    page = usable(session.get(work.url, HEADERS), name)
    if re.search(r"/(?:accounts/)?login", page.url):
        raise SaveError("login_required", f"{name} 这次要求登录才能看，没有取到内容。")
    keys = ("caption", "carousel_media", "image_versions2", "video_versions", "taken_at", "user", "like_count", "text_post_app_info")
    data = embedded(page.text())
    found = list(search(data, lambda d: d.get("code") == work.id and any(k in d for k in keys)))
    if not found:
        raise SaveError("not_available", f"{name} 没有给出这条内容，可能已删除、不公开，也可能是暂时没有放行。")
    return max(found, key=lambda row: sum(row.get(key) is not None for key in keys)), data


def media(row):
    """Pictures, videos and covers of one post in their own order."""
    images, videos, covers = [], [], []
    for piece in rows(row.get("carousel_media")) or [row]:
        clip = next((one["url"] for one in rows(piece.get("video_versions")) if isinstance(one.get("url"), str)), None)
        still = next((one["url"] for one in rows(dig(piece, "image_versions2", "candidates")) if isinstance(one.get("url"), str)),
                     piece.get("display_uri"))
        if clip:
            videos.append(clip)
            covers.extend([still] if still else [])
        elif still:
            images.append(still)
    return images, videos, covers


def text(row):
    caption = row.get("caption")
    return prose(caption.get("text") if isinstance(caption, dict) else caption)


def post(work, row, url, **changes):
    images, videos, covers = media(row)
    if not (text(row) or images or videos):
        raise SaveError("not_available", "页面只给出了作者，没有给出内容。")
    fields = dict(
        id=work.id, url=url, kind="video" if videos else "images" if images else "post", body=text(row) or "",
        author=clean(dig(row, "user", "full_name")) or clean(dig(row, "user", "username")),
        handle=clean(dig(row, "user", "username")), published_at=stamp(row.get("taken_at")), images=images, videos=videos,
        cover=covers[0] if covers else None, duration=int(row.get("video_duration") or 0) or None,
        metrics=counts(likes=row.get("like_count"), comments=row.get("comment_count"),
                       views=row.get("play_count") or row.get("view_count")))
    fields.update(changes)
    return Post(**fields)
