"""Stand-ins for the network and for whole platforms. Every post in here is invented."""

import http.client
import io
import json
import tempfile
import unittest
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from email.message import Message
from pathlib import Path
from unittest.mock import patch

from content_archive import cli, net, save

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def box(name, *content):
    body = b"".join(content)
    return (len(body) + 8).to_bytes(4, "big") + name + body


MP4 = box(b"ftyp", b"mp42" + b"\0" * 12) + box(b"moov", box(b"hdlr", b"vide"), box(b"hdlr", b"soun")) + box(b"mdat", b"1" * 4096)


class Answer:
    """What urllib would hand back. short leaves out that many bytes, broken raises after the first piece."""

    def __init__(self, body=b"", status=200, kind="text/html; charset=utf-8", short=0, broken=None, **headers):
        self.status, self.closed, self.url = status, False, None
        self._body, self._broken = io.BytesIO(body[:len(body) - short]), broken
        self.headers = Message()
        for name, value in {"Content-Type": kind, "Content-Length": str(len(body)), **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
            if value is not None:
                self.headers[name] = value

    def read(self, size=-1):
        data = self._body.read(min(size, 1000) if self._broken and size > 0 else size)
        if self._broken and self._body.tell() > 1000:
            raise self._broken
        return data

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def picture(body=PNG):
    return Answer(body, kind="image/png")


def clip(body=MP4, **changes):
    return Answer(body, kind="video/mp4", **changes)


def data(value, **changes):
    return Answer(json.dumps(value, ensure_ascii=False).encode(), kind="application/json", **changes)


def page(text, **changes):
    return Answer(text.encode(), **changes)


def moved(place, status=302):
    return Answer(b"", status=status, Location=place)


class Wire:
    """Answer by address fragment. A list is used up in order, its last entry repeats. Anything unlisted fails."""

    def __init__(self, answers):
        self.answers, self.seen = {key: list(value) if isinstance(value, list) else [value] for key, value in answers.items()}, []

    def __call__(self, url, headers, data, timeout):
        self.seen.append((url, headers, data))
        for part, queue in self.answers.items():
            if part in url:
                found = queue.pop(0) if len(queue) > 1 else queue[0]
                found = found() if callable(found) else found
                if isinstance(found, BaseException):
                    raise found
                found = Answer(**found) if isinstance(found, dict) else found
                found._body.seek(0)
                found.url = url
                return found
        raise AssertionError("unexpected request " + url)

    @property
    def urls(self):
        return [url for url, _, _ in self.seen]


def online(test, answers):
    """Give the test this network until it ends. Pauses cost no time."""
    wire = Wire(answers)
    for target in (patch.object(net.Session, "open", wire), patch.object(net.time, "sleep")):
        target.start()
        test.addCleanup(target.stop)
    return wire


class ArchiveCase(unittest.TestCase):
    """Runs commands against a library in a temporary folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.library = self.root / "kept"  # "library" would meet the ~/Library that macOS creates
        environment = patch.dict("os.environ", {"YICHEN_ASR_HOME": str(self.root / "no-asr"), "HOME": str(self.root)})
        environment.start()
        self.addCleanup(environment.stop)

    def run_cli(self, *argv, code=0):
        out, self.progress = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(self.progress):
            result = cli.main([*argv, "--library", str(self.library)])
        if code is not None:
            self.assertEqual(result, code, out.getvalue())
        return json.loads(out.getvalue())

    def run_cli_any(self, *argv):
        """The report, whatever the exit code."""
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            cli.main([*argv, "--library", str(self.library)])
        return json.loads(out.getvalue())

    def save(self, *argv, code=0):
        return self.run_cli("save", *argv, code=code)

    @contextmanager
    def minutes_later(self, minutes):
        """Let the clock that rests are measured with run ahead."""
        real = save.now

        def shifted(later=save.timedelta()):
            return real(later + save.timedelta(minutes=minutes))
        with patch.object(save, "now", shifted), patch.object(cli, "now", shifted):
            yield

    def item(self, row):
        """(text, metadata) of a reported row."""
        folder = self.library / row["path"]
        return (folder / "content.md").read_text(encoding="utf-8"), json.loads((folder / "metadata.json").read_text(encoding="utf-8"))

    def files(self, row):
        folder = self.library / row["path"]
        return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())


# One invented work per platform, in the shape its page really has.

def douyin(number="7000000000000000001", **changes):
    item = {"aweme_id": number, "desc": "一条测试视频 #测试", "create_time": 1766000000, "author": {"nickname": "某作者"},
            "statistics": {"digg_count": 5, "comment_count": 0}, "text_extra": [{"hashtag_name": "测试"}],
            "video": {"duration": 12000, "play_addr": {"url_list": ["https://aweme.snssdk.com/aweme/v1/playwm/?video_id=v1&token=SECRET"]},
                      "cover": {"url_list": ["https://p3-sign.douyinpic.com/cover.jpeg?x-signature=SECRET"]}}, **changes}
    return router({"item_list": [item]})


def router(info):
    return page("<script>window._ROUTER_DATA = " + json.dumps({"loaderData": {"video_(id)/page": {"videoInfoRes": info}, "other": None}}) + "</script>")


DOUYIN = "https://www.douyin.com/video/7000000000000000001"
DOUYIN_MEDIA = {"aweme.snssdk.com": lambda: moved("https://v3-web.douyinvod.com/file.mp4?sign=SECRET"), "douyinvod.com": clip, "douyinpic.com": picture}


def x_status(number="1234567890", **changes):
    return {"id": number, "text": "第一行\n第二行", "author": {"screen_name": "someone", "name": "某人"}, "created_timestamp": 1766000000,
            "likes": 3, "views": None, "media": {"photos": [{"url": "https://pbs.twimg.com/media/a.jpg?name=orig"}], "videos": []}, **changes}


def x_answer(*statuses, wanted=None):
    status = next((row for row in statuses if row["id"] == wanted), statuses[0])
    return data({"code": 200, "status": status, "thread": list(statuses)})


X = "https://x.com/someone/status/1234567890"


class Dropped(http.client.IncompleteRead):
    def __init__(self):
        super().__init__(b"")
