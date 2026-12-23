"""Run a local program with a time limit, and end it together with this one."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional, Tuple

from .files import SaveError

_held: Optional[List[int]] = None  # signals that arrive while a program is being started


def _leave(number: int, _frame: Any = None) -> None:
    if _held is not None:  # between fork and return nobody could stop the new program yet
        _held.append(number)
        return
    raise KeyboardInterrupt if number == signal.SIGINT else SystemExit(128 + number)


@contextmanager
def stop_signals() -> Iterator[None]:
    """Raise when this process is told to end, so files are closed and the tool it started ends with it."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    names = [getattr(signal, name) for name in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, name)]
    # nohup, background jobs and callers with a handler of their own keep what they chose.
    usual = {signal.SIG_DFL, signal.default_int_handler, _leave}
    before = {number: signal.signal(number, _leave) for number in names if signal.getsignal(number) in usual}
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def _stop(process: Any) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (OSError, AttributeError):  # no process groups on Windows
        process.kill()
    process.communicate()


def run_tool(argv: List[str], timeout: float, env: Optional[Dict[str, str]] = None) -> Tuple[int, str, str]:
    """(exit code, output, errors). Tests replace this function."""
    global _held
    with stop_signals():
        process, _held = None, []
        try:
            process = subprocess.Popen(argv, env=env, text=True, encoding="utf-8", errors="replace", start_new_session=True,
                                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except (OSError, ValueError) as exc:
            raise SaveError("tool_unavailable", "本机程序没有启动起来。") from exc
        finally:
            waiting, _held = _held, None
            if waiting and process is None:
                _leave(waiting[0])
        deadline = time.monotonic() + timeout
        try:
            if waiting:
                _leave(waiting[0])
            while True:
                try:
                    out, err = process.communicate(timeout=max(0.1, min(2.0, deadline - time.monotonic())))
                    return process.returncode, out or "", err or ""
                except subprocess.TimeoutExpired:
                    if time.monotonic() >= deadline:
                        raise SaveError("timeout", "本机程序超过时限，已停下。") from None
        except BaseException:  # the tool has its own process group and would keep running
            _stop(process)
            raise
