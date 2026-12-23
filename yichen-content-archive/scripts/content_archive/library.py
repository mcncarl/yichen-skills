"""The folder that holds every saved work. Each work describes itself, so the lists can always be rebuilt."""

from __future__ import annotations

import os
import re
import shutil
import unicodedata
from contextlib import contextmanager
from datetime import datetime
from itertools import chain
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from .files import SaveError, digest, new_dir, plain, read_json, replace_json, replace_text, safe_name

SCHEMA = "content-archive/1"
LEFTOVER = re.compile(r"\.speech-\w{8}|(?:metadata\.json|content\.md|transcript(?:-\d+)?\.txt)\.tmp|(?:video(?:-\d+)*\.mp4|cover\.\w+)\.part")
FOLDER = "content-archive"
README = """# 内容归档

每条内容一个文件夹，在 `items/平台名/` 下面。`content.md` 是正文，`metadata.json` 是作者、时间、来源和缺了什么。

- `index.md`：给人看的目录。
- `index.json`：给 AI 和程序读的目录。
- `unavailable.json`：打不开的链接和原因，下次不再重复请求。
- `runs/`：每次运行的记录。

想写笔记，直接写在每条的 `content.md` 里。改过的文件不会被程序覆盖。上面四个文件会重写，不要往里写。

`items/` 下面可以自己建文件夹分类，把整条的文件夹拖进去就行，程序找得到。
"""


def default_root() -> Path:
    chosen = os.environ.get("YICHEN_ARCHIVE_HOME", "").strip()
    return Path(chosen).expanduser() if chosen else Path.home() / "Documents" / FOLDER


def local_day(moment: Optional[str]) -> Optional[str]:
    """The calendar day on this computer for a UTC time or a plain date."""
    try:
        if moment and len(moment) > 10:
            return datetime.fromisoformat(moment.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d")
        return datetime.strptime(moment or "", "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        return None


def _schema(path: Path) -> str:
    found = read_json(path)
    return str(found.get("schema")) if isinstance(found, dict) else ""


def _sound(facts: Any) -> Optional[Dict[str, Any]]:
    """Metadata in the form the program relies on. One file damaged by hand must not stop every command."""
    if not isinstance(facts, dict) or not isinstance(facts.get("id"), str) or str(facts.get("platform")) not in _platforms():
        return None
    texts = ("title", "author", "published_at", "saved_at", "updated_at", "source", "kind")
    lists = ("keys", "missing", "collections", "limits", "posts", "content_sha256", "paragraphs")
    if isinstance(facts.get("content_sha256"), str):
        facts = {**facts, "content_sha256": [facts["content_sha256"]]}
    sound = {**facts, **{name: facts[name] if isinstance(facts.get(name), str) else None for name in texts},
            **{name: [one for one in value if isinstance(one, str)] if isinstance(value, list) else [] for name in lists for value in [facts.get(name)]},
            **{name: [one for one in value if isinstance(one, dict) and isinstance(one.get("index"), int) and isinstance(one.get("source"), str)]
               if isinstance(value, list) else [] for name in ("images", "videos") for value in [facts.get(name)]},
            **{name: facts[name] if isinstance(facts.get(name), dict) else None for name in ("transcript", "transcript_gap")},
            **{name: facts[name] if isinstance(facts.get(name), int) else 0 for name in ("tries", "run")}}
    if silent(sound):  # an earlier version counted silence among the gaps
        sound["missing"] = [gap for gap in sound["missing"] if gap != "transcript:no_speech"]
    return sound


def silent(facts: Dict[str, Any]) -> bool:
    """Whether an engine has listened to every video and heard nobody speak. That is an answer, nothing is missing. An
    earlier version stopped at the first video without speech and did not write down how many it had heard."""
    gap = facts.get("transcript_gap") or {}
    heard = gap.get("videos") if isinstance(gap.get("videos"), int) else 1
    return not facts.get("transcript") and gap.get("reason") == "no_speech" and heard >= len(facts["videos"])


def _platforms() -> Any:
    from .readers import READERS
    return READERS


class Library:
    def __init__(self, root: Path, create: bool = False) -> None:
        self.root = Path(root).expanduser().absolute()
        ours = any(_schema(path).startswith("content-archive/") for path in chain(
            [self.root / "index.json"], (folder / "metadata.json" for folder in self._works())))
        # .DS_Store and similar leftovers do not make a folder somebody else's. Neither does our own first file, cut short.
        if self.root.exists() and not ours and (not self.root.is_dir() or any(
                not entry.name.startswith(".") and entry.name != "index.json.tmp" for entry in self.root.iterdir())):
            raise SaveError("not_an_archive", "这个文件夹里有别的东西，不是内容归档。请换一个空文件夹或新路径。")
        if not ours and not create:
            raise SaveError("no_archive", "这里还没有归档。先用 save 存一条内容。", library=str(self.root))
        if not ours:  # the list comes first. It marks the folder as an archive even if nothing else gets written
            self.root.mkdir(parents=True, exist_ok=True)
            replace_json(self.root / "index.json", {"schema": SCHEMA, "items": []})
            replace_text(self.root / "README.md", README)
        self.items: Dict[str, Dict[str, Any]] = {}  # folder below the root -> metadata
        self.keys: Dict[str, str] = {}  # every key of a work -> folder
        self.scan()

    def scan(self) -> None:
        """Read the state of the folder. The works themselves are the source, the lists only add what they cannot know."""
        self.items.clear()
        self.keys.clear()
        gone, index = read_json(self.root / "unavailable.json"), read_json(self.root / "index.json")
        self.unavailable: Dict[str, Dict[str, Any]] = {key: row for key, row in gone.items() if isinstance(row, dict)} if isinstance(gone, dict) else {}
        resting = index.get("resting") if isinstance(index, dict) else None
        # platform -> {"until": UTC time it may be asked again, "rounds": rests in a row without a success}
        self.resting: Dict[str, Dict[str, Any]] = {key: row for key, row in resting.items() if isinstance(row, dict)} if isinstance(resting, dict) else {}
        # The runs are counted. "retry" names the run in which the current pass of --retry began.
        numbers = [index.get("run") if isinstance(index, dict) else 0, *(row.get("run") for row in self.unavailable.values())]
        self.retry: Dict[str, Any] = index["retry"] if isinstance(index, dict) and isinstance(index.get("retry"), dict) else {}
        # Links that met a wall or a broken connection. That is no judgement about them, they only queue up behind the others.
        stumbled = index.get("stumbled") if isinstance(index, dict) else None
        self.stumbled: Dict[str, int] = {key: 1 for key in stumbled if isinstance(key, str)} if isinstance(stumbled, list) else {}
        self.leftovers = []
        for folder in sorted(self._works()):
            facts = _sound(read_json(folder / "metadata.json"))
            if facts:
                numbers.append(facts["run"])
                if str(facts.get("schema")).startswith("content-archive/item"):  # nothing is ours in the folder of another program
                    self.leftovers += [path for path in folder.iterdir() if LEFTOVER.fullmatch(path.name)]
                    self.leftovers += (folder / "images").glob("[0-9]*.part") if facts["images"] else []
                names, text = facts.get("content_sha256") or [], folder / "content.md"
                # Two names mean that a run ended between the metadata and the text. Then the text may still be the older one.
                if not text.exists() or (len(names) > 1 and digest(text) in names[1:]):
                    facts["lost_text"] = True
                self._add(folder.relative_to(self.root).as_posix(), facts)
        self.run = max(number for number in [0, *numbers] if isinstance(number, int)) + 1

    def _works(self) -> Iterator[Path]:
        """Every folder that holds a work, however the user arranged them below items/."""
        stack, seen = [self.root / "items"], set()
        while stack:
            folder = stack.pop()
            try:
                real = folder.resolve()
                entries = list(os.scandir(folder))
            except OSError:
                continue
            if real in seen:
                continue
            seen.add(real)
            if any(entry.name == "metadata.json" for entry in entries):
                yield folder
            else:
                stack += [Path(entry.path) for entry in entries if entry.is_dir()]

    def prepare(self) -> None:
        """Make room for a run. What a killed run left half done under names only this program gives is ours to remove."""
        for name in ("items", "runs"):
            (self.root / name).mkdir(exist_ok=True)
        for path in self.leftovers:
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink()
        self.leftovers.clear()

    def notice_lost(self, folder: str) -> None:
        """Look whether the stored files of a work are still there. Asked for with --retry only, since the user may have
        removed a large video on purpose."""
        facts = self.items[folder]
        for kind in ("images", "videos"):
            facts[kind] = [row if not row.get("path") or (self.root / folder / row["path"]).is_file() else {
                **{name: value for name, value in row.items() if name != "path"}, "missing": "interrupted"} for row in facts[kind]]

    def _add(self, folder: str, facts: Dict[str, Any]) -> None:
        self.items[folder] = facts
        for key in facts["keys"]:
            self.keys.setdefault(key, folder)

    def write(self, folder: str, facts: Dict[str, Any]) -> None:
        """Store the metadata of one work and know it from now on."""
        needed = {"keys", "images", "videos", "missing"}
        replace_json(self.root / folder / "metadata.json",
                     {name: value for name, value in facts.items() if name in needed or value not in (None, [], {}, "")})
        self._add(folder, facts)

    def find(self, *keys: str) -> Optional[str]:
        return next((self.keys[key] for key in keys if key in self.keys), None)

    def new_folder(self, platform: str, post: Any, name: Optional[str]) -> Path:
        day = local_day(post.published_at) or datetime.now().strftime("%Y-%m-%d")
        return new_dir(self.root / "items" / platform / f"{day}-{safe_name(name, post.author, 'post', size=90)}-{safe_name(post.id, chars=40)}")

    @contextmanager
    def locked(self) -> Iterator[None]:
        """Only one run may write at a time. The system drops the lock when the program ends, however it ends."""
        with (self.root / ".lock").open("a+") as handle:
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except (BlockingIOError, PermissionError):
                raise SaveError("busy", "另一个归档任务正在写这个文件夹，等它结束再来。") from None
            except OSError:
                pass  # some network drives know no locks
            yield

    def rows(self) -> List[Dict[str, Any]]:
        """One line per work, newest publication first."""
        listed = [{
            "title": facts.get("title"), "platform": facts["platform"], "author": facts.get("author"),
            "published_at": facts.get("published_at"), "saved_at": facts.get("saved_at"), "kind": facts.get("kind"),
            "source": facts.get("source"), "collections": facts.get("collections") or [], "images": sum(
                bool(row.get("path")) for row in facts.get("images") or []),
            "videos": sum(bool(row.get("path")) for row in facts.get("videos") or []),
            "transcript": bool(facts.get("transcript")), "no_speech": silent(facts),
            "missing": facts.get("missing") or [], "path": folder,
        } for folder, facts in self.items.items()]
        return sorted(listed, key=lambda row: (row["published_at"] or row["saved_at"] or "", row["path"]), reverse=True)

    def publish(self) -> None:
        """Rewrite both lists from what is stored."""
        listed = self.rows()
        replace_json(self.root / "index.json", {"schema": SCHEMA, "count": len(listed), "run": self.run, "retry": self.retry,
                                                "resting": self.resting, "stumbled": list(self.stumbled), "items": listed})
        replace_json(self.root / "unavailable.json", self.unavailable)
        gone = [row for key, row in self.unavailable.items() if key not in self.keys]
        replace_text(self.root / "index.md", _index(listed, gone))


def _cell(text: Any, chars: int = 60) -> str:
    value = re.sub(r"[|\[\]`\\\s]+", " ", plain(str(text or ""))).strip()
    return value if len(value) <= chars else value[:chars - 1].rstrip() + "…"


def _link(path: str) -> str:
    return re.sub(r"[ ()<>#%?\[\]]", lambda m: f"%{ord(m[0]):02X}", path)


def _index(listed: List[Dict[str, Any]], unavailable: List[Dict[str, Any]]) -> str:
    lines = ["# 内容归档", "", "这份目录每次运行都会重写，笔记请写在每条的 `content.md` 里。", "", f"共 {len(listed)} 条。" + (f"另有 {len(unavailable)} 条打不开，见文末。" if unavailable else "")]
    for platform, reader in _platforms().items():
        group = [row for row in listed if row["platform"] == platform]
        if not group:
            continue
        lines += ["", f"## {reader.NAME}（{len(group)}）", "", "| 日期 | 作者 | 内容 | 存了什么 |", "| --- | --- | --- | --- |"]
        for row in group:
            kept = [f"{row['images']} 图" if row["images"] else "", "视频" if row["videos"] else "",
                    "文字稿" if row["transcript"] else "没有人声" if row["no_speech"] else "", "有缺失" if row["missing"] else ""]
            lines.append(f"| {local_day(row['published_at']) or ''} | {_cell(row['author'], 20)} "
                         f"| [{_cell(row['title']) or '打开'}]({_link(row['path'])}/content.md) | {'、'.join(k for k in kept if k) or '文字'} |")
    if unavailable:
        lines += ["", "## 打不开的链接", "", "| 平台 | 链接 | 原因 |", "| --- | --- | --- |"]
        lines += [f"| {getattr(_platforms().get(row.get('platform')), 'NAME', '')} | {_cell(row.get('source'), 400)} | {_cell(row.get('message'))} |"
                  for row in unavailable]
    return "\n".join(lines) + "\n"


def _readable(folder: Path) -> str:
    """The words of a work as a reader sees them: no header, no Markdown signs. Earlier versions of the text and a
    transcript in its own file belong to it."""
    found = []
    for path in [folder / "content.md", *sorted(folder.glob("content-*.md")), *sorted(folder.glob("transcript*.txt"))]:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if text.startswith("---\n"):
            text = text.partition("\n---\n")[2]
        text = re.sub(r"\\([\\`*_\[\]<>~|])", r"\1", text.replace("**", "").replace("~~", "")).replace("&lt;", "<")
        if text.strip() and not any(text.strip() in earlier for earlier in found):
            found.append(text)
    return "\n".join(found)


def _fold(text: Any) -> str:
    return unicodedata.normalize("NFKC", str(text or "")).casefold()


def look(library: Library, words: List[str], platform: Optional[str] = None, collection: Optional[str] = None,
         since: Optional[str] = None, until: Optional[str] = None, limit: int = 20) -> Dict[str, Any]:
    """Works that contain every word in title, author, text or transcript. Without words, the newest works."""
    wanted, hits = [_fold(word) for word in words if word.strip()], []
    for row in library.rows():
        day = local_day(row["published_at"]) or ""
        if ((platform and row["platform"] != platform) or (collection and collection not in row["collections"])
                or (since and day < since) or (until and day > until)):
            continue
        if not wanted:
            hits.append((0, {**row}))
            continue
        body = _readable(library.root / row["path"])
        head, whole = _fold(f"{row['title']} {row['author']}"), _fold(body)
        if all(word in head or word in whole for word in wanted):
            score = sum(whole.count(word) + 10 * head.count(word) for word in wanted)
            hits.append((score, {**row, "snippets": _snippets(body, wanted)}))
    hits.sort(key=lambda hit: -hit[0])  # stable, so equal scores stay newest first
    return {"found": len(hits), "items": [row for _, row in hits[:limit]]}


def _snippets(text: str, words: List[str], around: int = 60) -> List[str]:
    """Up to three places where the words stand."""
    flat = re.sub(r"\s+", " ", re.sub(r"!?\[([^\]\n]{0,300})\]\([^)\n]{0,2000}\)", r"\1", text))
    folded, found, reach = flat.casefold(), [], -1
    for word in words:
        at = folded.find(word)
        if at >= 0 and at > reach and len(folded) == len(flat):
            reach = at + around
            found.append(("…" if at > around else "") + flat[max(0, at - around):at + len(word) + around].strip() + "…")
    return found[:3]
