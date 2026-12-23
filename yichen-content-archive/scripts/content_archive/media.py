"""Store pictures and MP4 files. Each platform may only be served by its own media hosts."""

from __future__ import annotations

import http.client
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .files import SaveError
from .net import TRANSIENT, Session, failure
from .posts import usable

MAX_IMAGE = 30 * 1024 * 1024
MAX_IMAGES = 300
WORKERS = 4
PAUSES = (1.0, 3.0)
MIRRORS = 3  # addresses tried for one file
# SVG is left out on purpose. A local SVG can carry script.
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/jpg": ".jpg", "image/pjpeg": ".jpg", "image/png": ".png", "image/gif": ".gif",
               "image/webp": ".webp", "image/bmp": ".bmp", "image/avif": ".avif", "image/heic": ".heic", "image/heif": ".heic"}
MAGIC = ((b"\xff\xd8\xff", ".jpg"), (b"\x89PNG\r\n\x1a\n", ".png"), (b"GIF87a", ".gif"), (b"GIF89a", ".gif"), (b"BM", ".bmp"))
UNNAMED = {"", "application/octet-stream", "binary/octet-stream"}


def _size(answer: Any) -> Optional[int]:
    raw = (answer.headers.get("Content-Length") or "").strip()
    return int(raw) if raw.isdigit() and (answer.headers.get("Content-Encoding") or "identity").lower() == "identity" else None


def _type(answer: Any) -> str:
    return (answer.headers.get("Content-Type") or "").partition(";")[0].strip().lower()


def _open(session: Session, reader: Any, url: str, accept: str) -> Any:
    headers = {"Accept": accept, **({"Referer": reader.REFERER} if reader.REFERER else {})}
    answer = session.start(url, reader.MEDIA, headers, timeout=45.0)
    if answer.status != 200:
        answer.close()
        usable(answer, reader.NAME)
    return answer


def fetch_image(session: Session, reader: Any, url: str) -> Tuple[str, bytes]:
    """(extension, bytes) of one complete picture."""
    with _open(session, reader, url, "image/avif,image/webp,image/*;q=0.8") as answer:
        expected = _size(answer)
        try:
            body = answer.read(MAX_IMAGE + 1) if (expected or 0) <= MAX_IMAGE else b""
        except (OSError, http.client.HTTPException) as exc:
            raise failure(exc) from None
        kind = _type(answer)
    if (expected or len(body)) > MAX_IMAGE:
        raise SaveError("image_too_large", "图片超过 30 MB。")
    if not body or (expected is not None and len(body) != expected):
        raise SaveError("incomplete_download", "图片没有传完整。")
    extension = IMAGE_TYPES.get(kind)
    if kind in UNNAMED:
        extension = next((name for magic, name in MAGIC if body.startswith(magic)), None)
        extension = ".webp" if body[:4] == b"RIFF" and body[8:12] == b"WEBP" else extension
    if extension is None:
        raise SaveError("unexpected_type", "返回的不是可以保存的图片。")
    return extension, body


def _any(urls: List[str], fetch: Callable[[str], Any]) -> Any:
    """What the first working address gives. Mirrors are asked in turn, dropped connections once more after a pause."""
    waiting = urls[:MIRRORS]
    for number, pause in enumerate((*PAUSES, None)):
        failed, again = None, []
        for url in waiting:
            try:
                return fetch(url)
            except SaveError as exc:
                if exc.code in {"video_too_large", "image_too_large", "out_of_time"}:
                    raise
                failed = failed or exc  # the first address tells best what is wrong
                if exc.code in TRANSIENT and not (number and exc.code == "timeout"):  # a slow host gets one second chance
                    again.append(url)
        if failed and (pause is None or not again):
            raise failed
        time.sleep(pause or 0)
        waiting = again


def save_images(session: Session, reader: Any, urls: List[List[str]], folder: Path, records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Fetch the pictures that are not stored yet and return the updated records, in reading order.

    Every picture comes as a list of addresses for the same file. Its record already holds the name it will get.
    """

    def fetch(row: Dict[str, Any], mirrors: List[str]) -> str:
        if row["index"] > MAX_IMAGES:
            raise SaveError("image_limit", f"只保存前 {MAX_IMAGES} 张图。")
        extension, body = _any(mirrors, lambda url: fetch_image(session, reader, url))
        path = folder / (row["name"] + extension)
        path.parent.mkdir(exist_ok=True)
        return _finish(path, body).relative_to(folder).as_posix()

    pool, done = ThreadPoolExecutor(max_workers=WORKERS), []
    try:
        jobs = [None if row.get("path") else pool.submit(fetch, row, url) for row, url in zip(records, urls)]
        for row, job in zip(records, jobs):
            row = {name: value for name, value in row.items() if name != "missing"}
            done.append(row)
            try:
                row["path"] = row.get("path") or job.result()
                row.pop("name", None)
            except SaveError as exc:
                row["missing"] = exc.code
            except OSError:
                row["missing"] = "write_failed"
    except BaseException:  # interrupted. The text must reach the disk before a running download ends
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    pool.shutdown()
    return done


def _finish(path: Path, body: bytes) -> Path:
    partial = path.with_name(path.name + ".part")
    partial.write_bytes(body)
    os.replace(partial, path)
    return path


def save_cover(session: Session, reader: Any, url: Optional[str], folder: Path) -> Optional[str]:
    """The cover is a convenience. Its absence is not worth a complaint."""
    kept = next((path.name for path in sorted(folder.glob("cover.*")) if path.suffix != ".part"), None)
    if kept or not url:
        return kept
    try:
        extension, body = _any([url], lambda one: fetch_image(session, reader, one))
        return _finish(folder / f"cover{extension}", body).name
    except (SaveError, OSError):
        return None


def save_video(session: Session, reader: Any, urls: List[str], path: Path, megabytes: int, deadline: float = float("inf")) -> Path:
    """Stream one MP4 into place. A broken transfer starts over, and half a file never stays behind.

    It stops a minute after the deadline of the run, before the caller of this program loses patience and kills it.
    """
    partial, most = path.with_name(path.name + ".part"), megabytes * 1024 ** 2

    def stream(url: str) -> None:
        with _open(session, reader, url, "video/mp4,video/*;q=0.9,*/*;q=0.5") as answer, partial.open("wb") as handle:
            if _type(answer) not in UNNAMED | {"video/mp4", "video/quicktime"}:
                raise SaveError("unexpected_type", "返回的不是 MP4 视频。")
            expected, written, told = _size(answer), 0, time.monotonic()
            while True:
                if time.monotonic() > deadline + 60:
                    raise SaveError("out_of_time", "这次的时间不够下完这个视频，已停下。")
                if time.monotonic() - told > 15:  # a long silence looks like a hang
                    told = time.monotonic()
                    print(f"    视频 {written // 1024 ** 2} MB" + (f" / {expected // 1024 ** 2} MB" if expected else ""), file=sys.stderr, flush=True)
                if max(expected or 0, written) > most:
                    size = max(expected or 0, written) // 1024 ** 2
                    raise SaveError("video_too_large", f"视频有 {size} MB 或更大，超过了 {megabytes} MB 的上限。", megabytes=size)
                try:
                    chunk = answer.read(1024 * 1024)
                except (OSError, http.client.HTTPException) as exc:
                    raise failure(exc) from None
                if not chunk:
                    break
                written += handle.write(chunk)
        if not written or (expected is not None and written != expected):
            raise SaveError("incomplete_download", "视频没有传完整。")

    try:
        _any(urls, stream)
        os.replace(partial, path)
        return path
    except OSError as exc:
        raise SaveError("write_failed", "视频写不进磁盘，请检查空间和权限。") from exc
    finally:
        try:
            partial.unlink()
        except OSError:
            pass
