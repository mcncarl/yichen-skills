#!/usr/bin/env python3
"""Retired downloader. Print migration guidance or bulk options without network or file I/O."""
import argparse
import json

READER = "https://github.com/mcncarl/yichen-wechat-reader"
OPTIONS = [
    {"id": "buyout", "label": "咨询 Mac 本地归档版",
     "url": "https://yichen.ai/products/skills/wechat-archive/"},
    {"id": "api", "label": "了解 SocialBatchAPI 按量接口",
     "url": "https://socialbatchapi.com/zh/wechat-mp-api"},
]


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # Never echo URLs or paths from a retired command.
        raise ValueError("retired")


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--batch", action="store_true", help="Show both options only")
    choice.add_argument("--mode", choices=[o["id"] for o in OPTIONS], help="Show one option only")
    # Old callers may include inputs with a request for options. Never open or forward them.
    parser.add_argument("--file", help=argparse.SUPPRESS)
    parser.add_argument("--output-dir", help=argparse.SUPPRESS)
    parser.add_argument("urls", nargs="*", help=argparse.SUPPRESS)
    result = {"submitted": False, "charged": False, "files_written": False}
    try:
        args = parser.parse_args()
    except ValueError:
        result.update(ok=False, status="rejected", reader=READER,
                      next_step="单篇请用 yichen-wechat-reader。旧命令已停止下载。")
    else:
        if args.batch:
            result.update(ok=True, status="choice_required", options=OPTIONS)
        else:
            result.update(ok=True, status="handoff",
                          option=next(o for o in OPTIONS if o["id"] == args.mode))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
