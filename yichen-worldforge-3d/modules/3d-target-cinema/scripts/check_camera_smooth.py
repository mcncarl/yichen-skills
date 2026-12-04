#!/usr/bin/env python3
"""Evaluate C2 camera trajectory smoothness from a sampled JSON track."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _bootstrap_core3d() -> None:
    env_root = os.environ.get("WORLDFORGE_ROOT")
    if env_root and (Path(env_root) / "_core3d" / "__init__.py").is_file():
        sys.path.insert(0, env_root)
        return
    for parent in Path(__file__).resolve().parents:
        if (parent / "_core3d" / "__init__.py").is_file():
            sys.path.insert(0, str(parent))
            return
    raise RuntimeError("Cannot locate _core3d package; set WORLDFORGE_ROOT.")


_bootstrap_core3d()
from _core3d.cli import main as core_main  # noqa: E402


if __name__ == "__main__":
    sys.exit(core_main(["smooth", *sys.argv[1:]]))
