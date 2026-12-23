"""Bilibili videos. The page's own HTML5 player receives one complete MP4 of up to 720p without signing in."""

import re

from ..files import SaveError
from ..posts import Post, addresses, clean, counts, dig, prose, rows, stamp, usable

NAME = "B 站"
HOSTS = ("bilibili.com", "b23.tv")
MEDIA = ("hdslb.com", "bilivideo.com", "bilivideo.cn", "akamaized.net")
REFERER = "https://www.bilibili.com/"
SHORT = ("b23.tv",)
API = "https://api.bilibili.com/x/"


def match(parts, query):
    found = re.search(r"/(?:video/)?(BV[0-9A-Za-z]{10}|av\d{1,18})(?:/|$)", parts.path, re.I)
    if not found:
        return None
    part = int(query["p"]) if re.fullmatch(r"0*[1-9]\d{0,3}", query.get("p", "")) else 1
    video = "BV" + found[1][2:] if found[1][:2].lower() == "bv" else found[1].lower()
    return video + (f"-p{part}" if part > 1 else ""), f"https://www.bilibili.com/video/{video}/" + (f"?p={part}" if part > 1 else "")


def _ask(session, path):
    page = session.get(API + path, {"Referer": REFERER, "Accept": "application/json"})
    answer = usable(page, NAME).json()
    code = dig(answer, "code")
    if code == 0 and isinstance(answer.get("data"), dict):
        return answer["data"]
    if code in {-404, 62002, 62004, 62012}:
        raise SaveError("not_found", "这条 B 站视频已删除、下架或不公开。")
    if code in {-412, -352, -509, -799}:
        raise SaveError("rate_limited", "B 站限制了访问频率，过半小时再试。")
    if code in {-10403, 87007, 87008}:
        raise SaveError("members_only", "这条 B 站视频要大会员或充电才能看。")
    if code in {-101, -403}:
        raise SaveError("login_required", "B 站这次要求登录才能看，没有取到内容。")
    raise SaveError("unexpected_response", "B 站没有给出这条视频的信息。")


def read(work, session):
    video, _, wanted = work.id.partition("-p")
    part = int(wanted or 1)
    view = _ask(session, "web-interface/view?" + (f"bvid={video}" if video.startswith("BV") else f"aid={video[2:]}"))
    code = str(view.get("bvid") or "")
    if not re.fullmatch(r"BV[0-9A-Za-z]{10}", code) or video not in {code, f"av{view.get('aid')}"}:
        raise SaveError("target_mismatch", "B 站返回了另一条视频，没有保存。")
    pages = [row for row in rows(view.get("pages")) if row.get("cid")]
    page = next((row for row in pages if row.get("page") == part), {} if part > 1 else (pages or [{}])[0])
    cid = page.get("cid") or (view.get("cid") if part == 1 else None)
    if not cid:
        raise SaveError("not_found", f"这条 B 站视频没有第 {part} 集。")
    title, notes, files = clean(view.get("title")), [], []
    try:
        if view.get("is_upower_exclusive"):  # visitors only get a preview, which would pass for the whole video
            raise SaveError("members_only", "这条 B 站视频要充电才能看。")
        play = _ask(session, f"player/playurl?bvid={code}&cid={cid}&platform=html5&high_quality=1&qn=64")
        files = [found for row in rows(play.get("durl")) for found in [addresses(row.get("url"), row.get("backup_url"))] if found]
        if not files:
            raise SaveError("unexpected_response", "B 站这次没有给出视频地址，没有保存。")
    except SaveError as exc:
        if exc.code != "members_only":
            raise
        notes.append("video:members_only")
    if len(pages) > 1:
        notes.append(f"part:{part}/{len(pages)}")
        title = " ".join(piece for piece in (title, f"P{part}", clean(page.get("part"))) if piece)
    stat = view.get("stat") or {}
    suffix = f"-p{part}" if part > 1 else ""
    return Post(
        id=code + suffix, url=f"https://www.bilibili.com/video/{code}/" + (f"?p={part}" if part > 1 else ""),
        kind="video", title=title, body=prose(view.get("desc")) or "", author=clean(dig(view, "owner", "name")),
        published_at=stamp(view.get("pubdate")), videos=[found[0] for found in files], notes=notes,
        cover=None if str(view.get("pic")).endswith("/transparent.png") else view.get("pic"),  # the first videos have an empty picture
        mirrors={found[0]: found[1:] for found in files},
        duration=int(page.get("duration") or view.get("duration") or 0) or None,
        aliases=[f"av{view['aid']}{suffix}"] if view.get("aid") else [],
        metrics=counts(views=stat.get("view"), likes=stat.get("like"), comments=stat.get("reply"),
                       shares=stat.get("share"), bookmarks=stat.get("favorite"), coins=stat.get("coin")))
