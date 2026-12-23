"""Three commands: save, search, status. Each prints one JSON object, progress goes to stderr."""

from __future__ import annotations

import argparse
import errno
import json
import re
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import __version__, companions
from .files import SaveError, replace_json
from .library import Library, default_root, look
from .net import TRANSIENT, recorded
from .readers import READERS, identify, read_links, ready
from .save import ROUNDS, Run, Wish, needed, now, settled
from .tools import stop_signals

MAX_FILE = 8 * 1024 * 1024
SHOWN = 60  # rows in the printed report. The full list is in the run record


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="archive.py", description="Keep a personal, searchable copy of public posts.")
    top.add_argument("--version", action="version", version=__version__)
    sub = top.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--library", metavar="DIR", help=f"Archive folder. Default: $YICHEN_ARCHIVE_HOME or {default_root()}")

    cmd = sub.add_parser("save", parents=[common], help="Save links that are not stored yet and fill earlier gaps")
    cmd.add_argument("links", nargs="*", help="Links of single posts, articles or videos")
    cmd.add_argument("--from", dest="source", metavar="FILE", help="A text file with public links, or - for standard input")
    cmd.add_argument("--collection", metavar="NAME", help="Remember where the links came from, such as 抖音收藏")
    cmd.add_argument("--media", choices=("all", "images", "none"), default="all", help="all (default) stores video files as well")
    cmd.add_argument("--transcribe", choices=companions.ENGINES, help="Turn speech into text through an installed yichen-asr. "
                     "local Whisper incurs no API charges, StepFun is billed to your own key")
    cmd.add_argument("--max-video", type=int, default=500, metavar="MB", help="Leave out larger video files (default 500)")
    cmd.add_argument("--limit", type=int, default=30, metavar="N", help="Work on at most N links in this run (default 30)")
    cmd.add_argument("--minutes", type=float, default=8, help="Start nothing new after this time (default 8)")
    cmd.add_argument("--retry", action="store_true", help="Also ask again for links and files recorded as unavailable")
    cmd.add_argument("--preview", action="store_true", help="Offline. Show what a run would do and who would be asked")

    cmd = sub.add_parser("search", parents=[common], help="Find stored works. Every word must occur. Without words, list the newest")
    cmd.add_argument("words", nargs="*")
    cmd.add_argument("--platform", choices=tuple(READERS))
    cmd.add_argument("--collection", metavar="NAME")
    cmd.add_argument("--since", metavar="YYYY-MM-DD", help="Published on this day or later")
    cmd.add_argument("--until", metavar="YYYY-MM-DD", help="Published on this day or earlier")
    cmd.add_argument("--limit", type=int, default=20)

    sub.add_parser("status", parents=[common], help="Offline. What is stored, what is missing, which companions are installed")
    return top


def _input(args: argparse.Namespace) -> Tuple[List[str], Optional[str], int]:
    """(links in order, name of the collection, links that stand in comment lines and are left out)."""
    links, name, commented = list(args.links), args.collection, 0
    for link in links:
        if not re.match(r"https?://", link, re.I):
            raise SaveError("invalid_url", "链接要以 http:// 或 https:// 开头。")
    if args.source:
        path = Path(args.source).expanduser()
        try:
            raw = sys.stdin.buffer.read(MAX_FILE + 1) if args.source == "-" else path.open("rb").read(MAX_FILE + 1)
            text = raw.decode("utf-8-sig")
        except OSError:
            raise SaveError("no_link_file", "链接文件读不到，请检查路径。") from None
        except UnicodeDecodeError:
            raise SaveError("no_link_file", "链接文件要是 UTF-8 文本。") from None
        if len(raw) > MAX_FILE:
            raise SaveError("no_link_file", "链接文件太大，请分成几份。")
        found, commented = read_links(text)
        if not found:
            raise SaveError("no_links", "文件里没有找到链接。")
        links += found
        header = re.search(r"^#\s*collection:\s*(\S.{0,40}?)\s*$", text, re.M)
        name = name or (header[1] if header else None)
    if not links:
        raise SaveError("no_links", "给一个链接，或者用 --from 指定链接文件。")
    return links, name, commented


def _library(args: argparse.Namespace, create: bool = False) -> Library:
    return Library(Path(args.library) if args.library else default_root(), create=create)


def _preview(args: argparse.Namespace, links: List[str], wish: Wish) -> Dict[str, Any]:
    try:
        library: Optional[Library] = _library(args)
    except SaveError as exc:
        if exc.code != "no_archive":
            raise
        library = None
    tally: Counter = Counter()
    refused, asked, seen = [], {}, set()
    for number, link in enumerate(links, 1):
        try:
            work = identify(link)
            folder = library.find(work.key) if library else None
            if not folder:
                ready(work)
        except SaveError as exc:
            tally["unsupported"] += 1
            refused.append({"input": number, "source": recorded(link), "reason": exc.code, "message": exc.message})
            continue
        if work.key in seen:
            tally["repeated"] += 1
            continue
        seen.add(work.key)
        gone = bool(library) and settled(library.unavailable.get(work.key, {}), recorded(work.url)) and not wish.again
        task = needed(library.items[folder], wish) if library and folder else "read"
        if folder and (task is None or (task == "read" and gone)):
            tally["existing"] += 1
        elif task == "speech":
            tally["speech_only"] += 1
        elif gone:
            tally["unavailable"] += 1
        else:
            tally["to_do"] += 1
            reader = READERS[work.platform]
            group = asked.setdefault(work.platform, {"name": reader.NAME, "links": 0, "asks": sorted(
                {*getattr(reader, "READER", reader.HOSTS), *(reader.MEDIA if wish.media != "none" else ())})})
            group["links"] += 1
    out: Dict[str, Any] = {"command": "save", "mode": "offline_preview", "library": str(library.root if library else
                           Path(args.library or default_root()).expanduser().absolute()),
                           "counts": {"links": len(links), **tally}, "platforms": asked}
    if wish.engine:
        out["speech"] = "yichen-asr，本机转写无 API 费用" if wish.engine == "whisper" else "yichen-asr，声音会发给 StepFun，按你自己的账号计费"
    if refused:
        out["unsupported"] = refused[:SHOWN]
    return out


def save(args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    if args.limit < 1 or args.max_video < 1 or not args.minutes > 0:
        raise SaveError("invalid_option", "--limit、--max-video 和 --minutes 都要大于 0。")
    links, name, commented = _input(args)
    wish = Wish(args.media, args.transcribe, args.max_video, args.minutes, args.retry, name)
    if args.preview:
        return 0, _preview(args, links, wish)
    library = _library(args, create=True)
    run = Run(library, wish, args.limit)
    with library.locked(), stop_signals():
        library.scan()  # another run may have finished in between
        library.prepare()
        started, again, advice = datetime.now(), None, []
        try:
            run.go(links)
            again, advice = _advice(run)
            if again is None:  # nothing is left of a pass of --retry
                library.retry = {}
        finally:
            counts = dict(Counter(row.get("status", "interrupted") for row in run.rows))
            library.publish()
            library.prepare()  # the user may have cleared these folders away meanwhile
            record = library.root / "runs" / f"{started:%Y%m%d-%H%M%S-%f}.json"
            replace_json(record, {"schema": "content-archive/run/1", "version": __version__, "finished_at": now(), "media": wish.media,
                                  "collection": name, "counts": {"links": len(links), **counts}, "items": run.rows})
    changed = [row for row in run.rows if row["status"] not in {"existing", "repeated"} and (row["status"] != "remaining" or row.get("reason"))]
    good = counts.get("saved", 0) + counts.get("incomplete", 0) + counts.get("existing", 0)
    out: Dict[str, Any] = {"command": "save", "library": str(library.root), "open_first": str(library.root / "index.md"),
                           "counts": {"links": len(links), **counts}, "items": changed[:SHOWN],
                           "record": str(record.relative_to(library.root))}
    if len(changed) > SHOWN:
        out["more_items_in_record"] = len(changed) - SHOWN
    lacking = sum(row["status"] == "existing" and bool(row.get("missing")) for row in run.rows)
    if lacking:
        out["existing_but_incomplete"] = lacking
    if commented:
        out["links_in_comments"] = commented
    if name:
        out["collection"] = name
    out["again"], out["next"] = again, advice
    return (0 if good or counts.get("remaining") else 1), {key: value for key, value in out.items() if value}


def _advice(run: Run) -> Tuple[Optional[str], List[str]]:
    """("now", "later" or None for running the same command again, sentences for the user). Nothing happens by itself."""
    found, again, changed = [], None, False
    waiting = sum(row["status"] == "remaining" and not row.get("reason") for row in run.rows)
    if run.stopped == "disk_low":
        found.append("磁盘剩余不到 1 GB，先停下了。腾出空间，或用 --library 换一个位置。")
    elif waiting:
        again = "now"
        found.append(f"还有 {waiting} 条没轮到，现在用同样的命令再跑一次，会接着存。")
    gaps = run.fillable()
    if gaps and run.stopped != "disk_low":
        again = "now"
        found.append(f"有 {gaps} 条的图片、视频或文字还没下全，现在用同样的命令再跑一次就会补。")
    for platform, count in sorted(run.unsettled().items()):
        name, rest = READERS[platform].NAME, run.library.resting.get(platform)
        if rest and rest.get("changed"):
            changed = True
            found.append(f"{name}的页面可能改版了，还有 {count} 条没存成。先更新这个 Skill，再用同样的命令接着存。不更新就反复重跑没有用。")
        elif not rest:
            again = "now"
            found.append(f"{name}有 {count} 条因为网络或对方服务器没存成，现在再跑一次。")
        elif rest.get("rounds", 0) >= ROUNDS:
            found.append(f"{name}连着几轮都不放行或连不上，还有 {count} 条先放下了，半天以后再跑。急着要就加 --retry。")
        else:
            again = again or "later"
            moment = datetime.fromisoformat(rest["until"].replace("Z", "+00:00")).astimezone()
            found.append(f"{name}这会儿不放行或连不上，还有 {count} 条。{moment:%H:%M} 以后再用同样的命令接着存，在那之前不会去打扰它。")
            if platform == "xiaohongshu" and rest.get("reason") == "not_available":
                found.append("小红书连着几条都打不开，也可能是清单放久了、访问参数过期。重新导出一次收藏夹再存，比干等更快。")
    unclear = sum(row["status"] == "failed" and row.get("reason") not in TRANSIENT | {"share_link_needed", "write_failed"} for row in run.rows)
    if unclear and not changed:
        found.append(f"有 {unclear} 条这次没取到，多半是删了或不公开。以后每次运行会再试，满三次就不再试。")
    if any(row.get("reason") == "share_link_needed" for row in run.rows):
        found.append("有小红书链接缺少访问参数，要从小红书重新复制或重新导出收藏夹。")
    lacks = [str(gap) for row in run.rows if row["status"] != "existing" for gap in row.get("missing") or []]
    if any(gap.endswith("video_too_large") for gap in lacks):
        found.append("有视频超过大小上限，确定要存就加大 --max-video 再跑。")
    if any(gap.endswith("out_of_time") for gap in lacks):
        found.append("有视频在限定时间里没处理完。放到后台跑，并加上 --minutes 60。")
    if any(row["status"] == "existing" and not run.down and row.get("missing") for row in run.rows):
        found.append("有以前存的还缺图片、视频或文字稿，已经试过几次。想再试就加 --retry。")
    if any(row.get("earlier_text") for row in run.rows):
        found.append("有作者改过文字。你当初存的那一版留在同一个文件夹里，搜索时也会找到，文件名见 items 里的 earlier_text。")
    if run.down and run.down.details.get("install"):
        found.append("转文字要先装好 yichen-asr 或它的依赖，安装命令见 items 里的 install。装好以后用同样的命令，会接着转。")
    elif run.down:
        found.append("转文字的引擎还没有配好，先看 yichen-asr 的说明。使用 --transcribe whisper 在本机转写无 API 费用。")
    if any(row.get("paid_engine_used") for row in run.rows):
        found.append("这次用了 StepFun，费用记在你自己的账号上，这里看不到金额。")
    return again, found


def status(args: argparse.Namespace) -> Dict[str, Any]:
    script = companions.find_asr()
    tools = {"yichen-asr": "installed" if script else companions.ASR_INSTALL}
    try:
        library = _library(args)
    except SaveError as exc:
        if exc.code != "no_archive":
            raise
        return {"command": "status", "library": exc.details["library"], "exists": False, "companions": tools}
    rows = library.rows()
    size = sum(path.stat().st_size for path in (library.root / "items").rglob("*") if path.is_file())
    return {"command": "status", "library": str(library.root), "exists": True, "works": len(rows), "megabytes": size // 1024 ** 2,
            "free_megabytes": shutil.disk_usage(library.root).free // 1024 ** 2,
            "platforms": dict(Counter(row["platform"] for row in rows)),
            "collections": dict(Counter(name for row in rows for name in row["collections"])),
            "with_video": sum(row["videos"] > 0 for row in rows), "with_transcript": sum(row["transcript"] for row in rows),
            "incomplete": [{"path": row["path"], "missing": row["missing"]} for row in rows if row["missing"]][:SHOWN],
            "unavailable": len(library.unavailable), "resting": {name: rest["until"] for name, rest in library.resting.items() if rest.get("until", "") > now()},
            "companions": tools}


def search(args: argparse.Namespace) -> Dict[str, Any]:
    for day in (args.since, args.until):
        if day and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            raise SaveError("invalid_option", "日期要写成 2026-01-31 这样。")
    library = _library(args)
    found = look(library, args.words, args.platform, args.collection, args.since, args.until, max(1, args.limit))
    return {"command": "search", "library": str(library.root), "words": args.words, **found}


def _trouble(exc: OSError) -> str:
    if exc.errno == errno.ENOSPC:
        return "磁盘满了，腾出空间再跑一次。"
    if exc.errno in {errno.EACCES, errno.EPERM, errno.EROFS}:
        return "这个位置写不进去。可能是没有权限、磁盘只读，或者资料库里的文件正被别的程序打开。"
    return f"文件读写失败（{exc.strerror or type(exc).__name__}）。"


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to other encodings
    args = parser().parse_args(argv)
    try:
        code, out = save(args) if args.command == "save" else (0, status(args) if args.command == "status" else search(args))
    except SaveError as exc:
        code, out = 2, {"command": args.command, "error": exc.code, "message": exc.message, **exc.details}
    except OSError as exc:
        code, out = 2, {"command": args.command, "error": "write_failed", "message": _trouble(exc) + "已经存好的都在。"}
    except KeyboardInterrupt:
        code, out = 130, {"command": args.command, "error": "interrupted", "message": "已停下。存好的都在，再跑一次会接着来。"}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return code
