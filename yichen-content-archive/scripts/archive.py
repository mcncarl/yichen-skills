#!/usr/bin/env python3
"""Save public posts from ten platforms into one local library, then search it."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from content_archive.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
