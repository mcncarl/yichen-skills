#!/usr/bin/env python3
"""Retired entry point. Keep old automation from starting an obsolete service."""
import json


def main():
    print(json.dumps({
        "ok": False,
        "status": "retired",
        "service_started": False,
        "next_step": "Use download_urls.py for public links or --batch to compare bulk options.",
    }))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
