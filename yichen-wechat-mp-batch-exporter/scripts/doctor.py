#!/usr/bin/env python3
"""Check the standalone public package offline, without opening account data."""
import json
from pathlib import Path
import sys


def main():
    scripts = Path(__file__).resolve().parent
    missing = [name for name in ("download_urls.py", "_public_articles.py", "analyze_history.py")
               if not (scripts / name).is_file()]
    supported = sys.version_info >= (3, 9)
    result = {
        "ok": supported and not missing,
        "python_3_9_or_newer": supported,
        "missing_scripts": missing,
        "network_checked": False,
        "paid_services_checked": False,
        "free": ["read_public_url", "save_public_urls", "analyze_local_history"],
        "batch_options": ["buyout", "api"],
    }
    if len(sys.argv) > 1:
        result.update(ok=False, reason="offline_check_only", usage="python3 scripts/doctor.py")
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
