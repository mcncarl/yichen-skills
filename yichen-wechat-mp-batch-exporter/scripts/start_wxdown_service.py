#!/usr/bin/env python3
"""Retired entry point. Keep old automation from starting an obsolete service."""
import json


def main():
    print(json.dumps({
        "ok": False,
        "status": "retired",
        "service_started": False,
        "next_step": "Read one public link with yichen-wechat-reader. Use download_urls.py --batch for options only.",
    }))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
