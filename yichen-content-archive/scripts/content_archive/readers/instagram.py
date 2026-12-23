"""Instagram posts and Reels."""

import re

from ..files import SaveError
from . import meta

NAME = "Instagram"
HOSTS = ("instagram.com",)
MEDIA = meta.MEDIA
REFERER = "https://www.instagram.com/"
SHORT = ()


def match(parts, query):
    if re.fullmatch(r"/share/(?:(?:p|reel|tv)/)?[\w-]+/?", parts.path):  # leads to the post under its real code
        return "", f"https://www.instagram.com{parts.path}"
    found = re.fullmatch(r"/(?:[\w.]+/)?(p|reel|reels|tv)/([\w-]{6,40})(?:/.*)?", parts.path)
    if not found:
        return None
    return found[2], f"https://www.instagram.com/{'reel' if found[1] == 'reels' else found[1]}/{found[2]}/"


def read(work, session):
    post = meta.post(work, meta.fetch(work, session, NAME)[0], work.url)
    if not (post.images or post.videos):  # there is no such post on Instagram
        raise SaveError("unexpected_response", "Instagram 这次只给了文字，没有给图片或视频，没有保存。")
    return post
