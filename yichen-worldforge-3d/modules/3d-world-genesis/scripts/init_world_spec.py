#!/usr/bin/env python3
"""Scaffold and validate a Gate 0 world_spec.json + SpatialIR directory."""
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
    sys.exit(core_main(["init-spec", *sys.argv[1:]]))
