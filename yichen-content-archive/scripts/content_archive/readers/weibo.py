"""Weibo posts, read as the anonymous visitor every first-time browser becomes."""

import html
import json
import re
import urllib.parse

from ..files import SaveError
from ..posts import Post, clean, counts, dig, first_url, prose, rows, stamp, usable

NAME = "微博"
HOSTS = ("weibo.com", "weibo.cn")
MEDIA = ("sinaimg.cn", "weibocdn.com")
REFERER = "https://weibo.com/"
SHORT = ()
HEADERS = {"Accept": "application/json", "Referer": REFERER}
DIGITS = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def number(code):
    """The numeric id behind the short code of a post link, such as OaBcDeFgH."""
    chunks = []
    for end in range(len(code), 0, -4):
        value = 0
        for char in code[max(0, end - 4):end]:
            value = value * 62 + DIGITS.index(char)
        chunks.append(str(value).zfill(7) if end > 4 else str(value))
    return "".join(reversed(chunks))


def match(parts, query):
    found = re.fullmatch(r"/(?:(?:2/)?detail|status|\d{5,12})/([0-9A-Za-z]{7,24})/?", parts.path)
    code = found[1] if found else query.get("layerid") or query.get("weibo_id") or ""
    if not re.fullmatch(r"\d{12,24}|(?=.*[0-9A-Z])[0-9A-Za-z]{8,10}", code):  # /12345/profile is an account
        return None
    post = code if re.fullmatch(r"\d{12,24}", code) else number(code)
    return post, f"https://m.weibo.cn/detail/{post}"


def _visit(session):
    """Sina makes every new browser an anonymous visitor. Its cookies stay in the memory of this session."""
    form = urllib.parse.urlencode({"cb": "visitor_gray_callback", "fp": json.dumps({
        "os": "2", "browser": "Chrome131,0,0,0", "fonts": "undefined", "screenInfo": "1440*900*24", "plugins": ""})})
    origin = {"Referer": "https://passport.weibo.com/"}
    made = session.get("https://visitor.passport.weibo.cn/visitor/genvisitor2",
                       {**origin, "Content-Type": "application/x-www-form-urlencoded"}, data=form.encode())
    ticket = re.search(r'"tid"\s*:\s*"([^"]+)"', made.text())
    if ticket:
        session.get("https://passport.weibo.com/visitor/visitor?a=incarnate&w=2&c=095&gc=&cb=cross_domain&from=weibo"
                    "&_rand=0.123456&t=" + urllib.parse.quote(ticket[1]), origin)
    session.memory["visitor"] = True


def read(work, session):
    if "visitor" not in session.memory:
        _visit(session)
    page = session.get(f"https://weibo.com/ajax/statuses/show?id={work.id}", HEADERS)
    row = page.json()
    if not isinstance(row, dict) or row.get("ok") in {0, -100} or not (row.get("idstr") or row.get("id")):
        told = clean(dig(row, "message") or dig(row, "msg")) or ""
        if re.search("不存在|删除|不可见|没有权限|无权|暂无查看", told):
            raise SaveError("not_found", "这条微博已删除或不公开。")
        usable(page, NAME)
        if dig(row, "ok") == 0:
            raise SaveError("not_available", "微博这次没有给出这条内容" + (f"：{told[:40]}" if told else "。"))
        raise SaveError("login_required", "微博这次要求登录才能看，没有取到内容。")
    if work.id not in {str(row.get("idstr")), str(row.get("id")), str(row.get("mid"))}:
        raise SaveError("target_mismatch", "微博返回了另一条内容，没有保存。")
    text, images, videos, covers, notes = _content(row, session)
    origin = row.get("retweeted_status")
    if isinstance(origin, dict):
        quoted, more, clips, extra, cut = _content(origin, session)
        notes += cut
        name = prose(dig(origin, "user", "screen_name"))
        link = f"https://m.weibo.cn/detail/{origin.get('idstr') or origin.get('id')}" if origin.get("user") else ""
        lines = [f"转发 @{name}：" if name else "转发的原微博：", *(quoted or "（没有取到原文）").splitlines(), link]
        text = "\n\n".join(part for part in (text, "\n".join("> " + line for line in lines if line)) if part)
        images, videos, covers = images + more, videos + clips, covers + extra
    if not (text or images or videos):
        raise SaveError("unexpected_response", "微博给出的内容是空的。")
    user = row.get("user") or {}
    return Post(
        id=work.id, url=work.url, kind="video" if videos else "images" if images else "post", body=text or "",
        author=clean(user.get("screen_name")), published_at=stamp(row.get("created_at")), images=images, videos=videos,
        cover=covers[0] if covers else None, notes=notes,
        metrics=counts(likes=row.get("attitudes_count"), comments=row.get("comments_count"), shares=row.get("reposts_count")))


def _content(row, session):
    text = row.get("text_raw") or html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", "\n", str(row.get("text") or ""))))
    notes = []
    if row.get("isLongText") and re.fullmatch(r"\w+", str(row.get("mblogid"))):
        page = session.get(f"https://weibo.com/ajax/statuses/longtext?id={row['mblogid']}", HEADERS)
        whole = dig(page.json(), "data", "longTextContent") if page.status == 200 else None
        notes = [] if whole else ["text:only_the_beginning"]  # kept as a gap, so a later run asks again
        text = whole or text
    infos = row.get("pic_infos") if isinstance(row.get("pic_infos"), dict) else {}
    order = [name for name in row.get("pic_ids") or [] if name in infos] or list(infos)
    images = [_picture(infos[name]) for name in order]
    videos, covers = [], []
    pieces = [{"type": "video", "data": row.get("page_info")}] + rows(dig(row, "mix_media_info", "items"))
    for piece in pieces:
        data = piece.get("data")
        if piece.get("type") == "pic":
            images.append(_picture(data))
        info = dig(data, "media_info") or {}
        video = first_url(*(info.get(name) for name in ("mp4_720p_mp4", "mp4_hd_url", "stream_url_hd", "mp4_sd_url", "stream_url")))
        if video and video not in videos:
            videos.append(video)
            covers.extend(url for url in [dig(data, "page_pic") or info.get("big_pic_info")] if isinstance(url, str))
    return prose(text), [url for url in dict.fromkeys(images) if url], videos, covers, notes


def _picture(info):
    return first_url(*(dig(info, size, "url") for size in ("largest", "original", "mw2000", "large", "bmiddle")))
