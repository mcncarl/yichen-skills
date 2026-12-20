#!/usr/bin/env python3
"""Read or save exactly one public WeChat article. No login or paid backend."""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path


def _load():
    path = Path(__file__).resolve().with_name("_article.py")
    spec = importlib.util.spec_from_file_location("yichen_reader_article", path)
    if not spec or not spec.loader:
        raise ImportError("Missing the bundled scripts/_article.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


article = _load()


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's error often includes raw arguments, including pasted URLs.
        raise article.ArchiveError("invalid_arguments", "请提供一篇公开文章的 HTTPS 链接。用 --help 查看参数。")


def parse(argv):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("url", help="One public https://mp.weixin.qq.com/s/... URL")
    parser.add_argument("--output-dir", help="Save article.md in a new directory")
    parser.add_argument("--images", action="store_true", help="Also save WeChat-hosted images")
    parser.add_argument("--timeout", type=int, default=article.DEFAULT_TIMEOUT, help="Per-request seconds (5–60)")
    args = parser.parse_args(argv)
    if not article.MIN_TIMEOUT <= args.timeout <= article.MAX_TIMEOUT:
        parser.error("timeout")
    if args.images and not args.output_dir:
        parser.error("images")
    if args.output_dir is not None and not args.output_dir.strip():
        parser.error("output")
    return args


def run(args):
    target = article.normalize_article_url(args.url)
    directory = Path(args.output_dir).expanduser() if args.output_dir else None
    if directory and (directory.exists() or directory.is_symlink()):
        raise article.ArchiveError("output_exists", "请指定尚不存在的新目录，已有内容不会被覆盖。")
    _, page = article.fetch_direct(target, timeout=args.timeout)
    result = {"ok": True, "status": "success", "backend": article.DIRECT_BACKEND,
              "authentication": "none", "charged": False, "article": article.article_payload(target, page)}
    if not directory:
        return result

    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    mapping, records = {}, []
    if args.images:
        mapping, records = article.localize_images(directory, page, timeout=args.timeout)
    content = article.localized_markdown(page, mapping)
    doc = article.render_article_document(
        page, target, article.DIRECT_BACKEND, article.now_iso(),
        markdown=content, local_image_count=len(mapping),
    )
    article.write_text_exclusive(directory / "article.md", doc)
    result["article"].update(markdown=content, images_downloaded=bool(mapping))
    result.update(output=str(directory / "article.md"), images_saved=len(mapping),
                  images_status=article.image_status(records) if args.images else "not_requested",
                  failed_images=article.failed_images(records))
    if result["failed_images"]:
        result.update(status="partial", ok=False)
    return result


def main(argv=None):
    try:
        result = run(parse(argv))
    except article.ArchiveError as error:
        result = {"ok": False, "status": "failed", "reason": error.reason, "charged": False,
                  "message": article.REASON_MESSAGES.get(error.reason, str(error))}
        if isinstance(error, article.FetchError):
            result.update(error.details)
    except (OSError, RuntimeError, ValueError):
        result = {"ok": False, "status": "failed", "reason": "output_error", "charged": False,
                  "message": "无法完成保存，请检查路径与权限。已生成的文件将保留。"}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 2 if result["status"] == "partial" else 1


if __name__ == "__main__":
    raise SystemExit(main())
