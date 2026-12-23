"""Run the separately installed yichen-asr transcription Skill only when requested."""

from __future__ import annotations

import json
import os
import re
import sys
from itertools import groupby
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from .files import SaveError, new_dir
from .tools import run_tool

ENGINES = ("whisper", "stepfun")
ASR_INSTALL = "npx skills add mcncarl/yichen-skills --skill yichen-asr"
TRANSCRIBE_SECONDS = 2 * 60 * 60
_PASSED = ("HOME", "USER", "USERPROFILE", "PATH", "PATHEXT", "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "WINDIR",
           "COMSPEC", "APPDATA", "LOCALAPPDATA", "XDG_CACHE_HOME", "HF_HOME", "HF_ENDPOINT", "HTTPS_PROXY", "HTTP_PROXY",
           "NO_PROXY", "https_proxy", "http_proxy", "no_proxy")


def find_asr() -> Optional[Path]:
    """The transcription script of an installed yichen-asr. An explicit YICHEN_ASR_HOME never falls back."""
    chosen = os.environ.get("YICHEN_ASR_HOME", "").strip()
    roots = [Path(chosen).expanduser()] if chosen else [
        Path(__file__).resolve().parents[3] / "yichen-asr",
        *(Path.home() / folder / "skills/yichen-asr" for folder in (".agents", ".claude", ".codex")),
    ]
    return next((root / "scripts/transcribe.py" for root in roots if (root / "scripts/transcribe.py").is_file()), None)


def _environment(engine: str) -> Dict[str, str]:
    """Unrelated credentials stay out. The paid engine additionally receives its own settings."""
    return {name: value for name, value in os.environ.items() if name in _PASSED or (
        engine == "stepfun" and (name in {"STEP_API_KEY", "STEPFUN_API_KEY"} or name.startswith("YICHEN_STEP_ASR_")))}


def _report(text: str) -> Dict[str, Any]:
    """The last JSON object a yichen-asr command printed."""
    decoder, found, at = json.JSONDecoder(), {}, text.find("{")
    while at >= 0:
        try:
            value, end = decoder.raw_decode(text, at)
        except ValueError:
            at = text.find("{", at + 1)
            continue
        found, at = value if isinstance(value, dict) else found, text.find("{", end)
    return found


# Whisper has learnt from subtitle files. When nobody speaks, it writes what often stands at their ends.
_CREDITS = re.compile(r"(?:中文)?字幕(?:(?:志愿者|组|提供|制作)[ ：:]+|\s*by\s*)\S{1,12}|(?:(?:作词|作曲|编曲)[ ：:]+\S{1,8}\s*)+"
                      r"|(?:谢谢|感谢)(?:大家)?(?:的)?(?:观看|收看)|.*(?:明镜与点点|Amara\.org).*", re.I)


def _heard(text: str) -> str:
    """A transcript of the local engine without its inventions, or nothing when no words are left: the credits of subtitle
    files, a syllable or two, and one line over and over, which is kept once with its number."""
    lines, said, again = [], [], False
    # An older yichen-asr leaves the time code of a line in the text when the line before it was empty.
    for line, same in groupby(re.sub(r"^\d+ [\d:,.]{8,12} --> [\d:,.]{8,12} ?", "", row.strip()) for row in text.splitlines()):
        times = len(list(same))
        lines += [f"{line}（重复 {times} 次）"] if line and times > 2 else [line] * times
        if line and not _CREDITS.fullmatch(line):
            said.append(re.sub(r"\W", "", line))
            again = again or times > 2
    words = "".join(dict.fromkeys(said))
    few = 2 if re.search(r"[\u4e00-\u9fff]", words) and not again else 4  # 生日快乐 is a sentence, 抖音 the jingle of the site
    return "\n".join(lines).strip() if len(words) > few else ""


def transcribe(source: Path, folder: Path, engine: str, title: str, language: str, seconds: float) -> Tuple[str, Dict[str, Any]]:
    """(text, record). An error detail named started means the engine ran, so a paid one may have charged the user.

    An empty language lets Whisper find out by itself. The local engine ends with the time of the run. A paid one is not
    cut off halfway.
    """
    script = find_asr()
    if script is None:
        raise SaveError("companion_missing", "转文字要用 yichen-asr，还没有安装。", install=ASR_INSTALL)
    target = new_dir(folder / "transcript")
    command = [sys.executable, "-X", "utf8", "-I", "-B", str(script), "--input", str(source), "--output-dir", str(target),
               "--asr-engine", engine, "--title=" + title, *(["--language=" + language] if engine == "whisper" else [])]
    try:
        code, out, err = run_tool(command, max(60.0, seconds) if engine == "whisper" else TRANSCRIBE_SECONDS, env=_environment(engine))
    except SaveError as exc:
        if exc.code == "timeout":
            raise SaveError("out_of_time", "这次的时间不够转完，已停下。", started=True) from None
        exc.details["started"] = exc.code != "tool_unavailable"
        raise
    if code:
        report = _report(err)
        reason = report.get("category") if re.fullmatch(r"[a-z_]{3,40}", str(report.get("category"))) else "transcription_failed"
        reason = "no_speech" if reason.endswith("empty_transcript") else reason
        install = [line for line in report.get("install_commands") or [] if isinstance(line, str)][:3]
        # Exit code 2 means yichen-asr refused before it sent anything.
        raise SaveError(reason, "yichen-asr 没有完成这次转写。", started=code != 2, **({"install": install} if install else {}))
    texts = sorted(path for path in target.glob("*transcript_full.txt") if path.is_file())
    text = texts[0].read_text(encoding="utf-8", errors="replace").strip() if texts else ""
    text = _heard(text) if engine == "whisper" else text
    if not text:
        raise SaveError("no_speech", "没有识别出人声。", started=True)
    report = _report(out)
    return text, {"source": engine, "model": report.get("asr_model") if isinstance(report.get("asr_model"), str) else None}
