"""WeChat Official Account articles and image posts, read from the public article page."""

import re

from .. import article
from ..files import SaveError
from ..posts import Post, clean

NAME = "公众号"
HOSTS = ("mp.weixin.qq.com",)
MEDIA = ("mmbiz.qpic.cn", "res.wx.qq.com")
REFERER = "https://mp.weixin.qq.com/"
SHORT = ()
GAP = 2.0  # faster reading ends in a verification page


def match(parts, query):
    try:
        known = article.normalize_article_url(parts.geturl())
    except SaveError:
        return None
    return "_".join(known.identity), known.canonical_url


def read(work, session):
    known, page = article.read(work.url, session)
    other = None
    if page.page_canonical_url:
        try:
            other = "_".join(article.normalize_article_url(page.page_canonical_url).identity)
        except SaveError:
            pass
    notes = list(page.problems) + (["video:embedded"] if page.videos else [])
    return Post(
        id=work.id, url=known.canonical_url, kind="article" if page.content_type == "article" else "images",
        title=clean(page.title), author=clean(page.account_name or page.author),
        handle=clean(page.author) if page.author != page.account_name else None, published_at=_utc(page.published_at),
        body=page.markdown, images=page.images, localize=lambda stored: article.localized(page, stored),
        aliases=[other] if other and other != work.id else [], notes=notes)


def _utc(value):
    """The parser gives an ISO time or, for some old pages, only a day."""
    return value if value and re.match(r"\d{4}-\d{2}-\d{2}", value) else None
