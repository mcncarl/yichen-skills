"""Names, text and files. Nothing the user wrote is ever replaced or deleted."""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Iterable, List, Optional, Tuple

# Zero-width spaces, BOM and bidi overrides. ZWJ/ZWNJ stay so emoji survive.
INVISIBLE_CHARS = dict.fromkeys(
    map(ord, "\u200b\ufeff\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"), None)


class SaveError(RuntimeError):
    """A stable code for the report and a sentence for the user. Neither carries a full link or an upstream body."""

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


def new_dir(base: Path) -> Path:
    """Create a directory that did not exist. A taken name moves on to -2, -3 and so on."""
    for counter in range(1, 1000):
        candidate = base if counter == 1 else base.with_name(f"{base.name}-{counter}")
        try:
            candidate.mkdir(mode=0o700, parents=True)
        except FileExistsError:
            continue
        except OSError as exc:
            raise SaveError("write_failed", "目录建不出来，请检查磁盘和权限。") from exc
        return candidate
    raise SaveError("write_failed", "同名目录太多，换一个存放位置。")


def with_name(folder: Path, name: str) -> List[Path]:
    """Finished files below the folder that carry this name, whatever their type."""
    return [path for path in (folder / name).parent.glob((folder / name).name + ".*") if path.suffix not in {".part", ".tmp"}]


def free_name(folder: Path, name: str) -> str:
    """This name, or the next one like it that no file occupies."""
    for counter in range(1, 1000):
        found = name if counter == 1 else f"{name}-{counter}"
        if not with_name(folder, found):
            return found
    raise SaveError("write_failed", "同名文件太多，写不下去了。")


def replace_text(path: Path, text: str) -> Path:
    """Write a file this program owns in one step, so a crash leaves either the old or the new version."""
    partial = path.with_name(path.name + ".tmp")
    with partial.open("w", encoding="utf-8", errors="replace", newline="\n") as handle:
        handle.write(text)
    os.replace(partial, path)
    return path


def replace_json(path: Path, payload: Any) -> Path:
    return replace_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def read_json(path: Path) -> Any:
    """The parsed file, or None when it is missing or damaged."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def text_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def safe_name(*texts: Any, chars: int = 40, size: int = 110) -> str:
    """A readable part of a file name from the first text that yields one. Every candidate may come from outside."""
    for text in texts:
        value = unicodedata.normalize("NFC", str(text or "")).translate(INVISIBLE_CHARS)
        value = "".join(" " if unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"} else ch for ch in value)
        value = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|#^\[\]$`%(){}]', " ", value)).strip(" ._-")[:chars]
        value = value.encode("utf-8")[:size].decode("utf-8", errors="ignore").strip(" ._-")
        if value:
            return value.replace(" ", "_")
    return "item"


def plain(text: Optional[str]) -> str:
    """Text written by someone else. A tag stays readable but never becomes live HTML in a Markdown viewer."""
    return re.sub(r"<(?=[A-Za-z/!?])", "&lt;", text or "")  # a backslash could be undone by one in the text


def fence(code: str, shortest: int) -> str:
    """Backticks that the quoted text cannot close early."""
    return "`" * max(shortest, max((len(run) for run in re.findall(r"`+", code)), default=0) + 1)


def document(fields: Iterable[Tuple[str, Any]], title: Optional[str], body: str) -> str:
    """One Markdown file. JSON-quoted values keep a hostile title from adding front matter keys, and since some viewers
    show the front matter as text, tags are defused there as well."""
    lines = ["---"]
    lines.extend(f"{key}: {plain(json.dumps(value, ensure_ascii=False))}" for key, value in fields if value not in (None, "", []))
    lines.append("---")
    if title:
        lines.extend(["", "# " + plain(re.sub(r"\s+", " ", title).strip())])
    return "\n".join(lines) + "\n\n" + body.strip() + "\n"
