"""Threads posts. A thread of several posts by one author stays together."""

import re

from ..posts import dig, joined, rows, search
from . import meta

NAME = "Threads"
HOSTS = ("threads.com", "threads.net")
MEDIA = meta.MEDIA
REFERER = "https://www.threads.com/"
SHORT = ()


def match(parts, query):
    found = re.fullmatch(r"/(?:(@[\w.]+)/post|t)/([\w-]{6,40})(?:/.*)?", parts.path)
    if not found:
        return None
    return found[2], f"https://www.threads.com/{found[1]}/post/{found[2]}" if found[1] else f"https://www.threads.com/t/{found[2]}"


def read(work, session):
    row, data = meta.fetch(work, session, NAME)
    name = dig(row, "user", "username")
    url = f"https://www.threads.com/@{name}/post/{work.id}" if name else work.url
    # The page delivers the neighbours of a post separately, under the same id.
    lists = {part: [dig(piece, "text_post_app_info", part, "posts") for piece in search(data, lambda d: bool(row.get("id")) and d.get("id") == row["id"])]
             for part in ("containing_thread", "self_thread")}
    before, after = ([edge.get("node") for found in group for edge in rows(dig(found, "edges"))] for group in lists.values())
    chain = {piece["code"]: piece for piece in rows([*before, row, *after])
             if name and dig(piece, "user", "username") == name and re.fullmatch(r"[\w-]{6,40}", str(piece.get("code")))}
    if len(chain) < 2:
        return meta.post(work, row, url)
    parts, images, videos, covers = [], [], [], []
    for code, piece in chain.items():
        stills, clips, extra = meta.media(piece)
        parts.append((f"https://www.threads.com/@{name}/post/{code}", "\n\n".join(
            part for part in (meta.text(piece), *(f"![]({still})" for still in stills)) if part)))
        images, videos, covers = images + stills, videos + clips, covers + extra
    return meta.post(work, row, url, kind="thread", body=joined(parts), images=images, videos=videos,
                     cover=covers[0] if covers else None, posts=list(chain),
                     notes=["thread:longer"] if any(dig(found, "page_info", "has_next_page") for group in lists.values() for found in group) else [])
