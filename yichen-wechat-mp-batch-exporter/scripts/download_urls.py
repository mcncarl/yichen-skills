#!/usr/bin/env python3
"""Save supplied public WeChat links for free or explain two opt-in batch routes."""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import re
import sys
from pathlib import Path


def load_reader():
    # Resolve only the sibling packaged with this Skill, including under python -I.
    path = Path(__file__).resolve().with_name("_public_articles.py")
    spec = importlib.util.spec_from_file_location("yichen_mp_public_reader", path)
    if spec is None or spec.loader is None:
        raise ImportError("Missing public article reader")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


reader = load_reader()
OPTIONS = {
    "buyout": {
        "id": "buyout",
        "label": "买断本地 Skill",
        "description": "已有授权可用本地版。新用户可咨询买断，确认设备、历史范围和更新权益。",
        "url": "https://yichen.ai/products/skills/wechat-archive/",
    },
    "api": {
        "id": "api",
        "label": "SocialBatchAPI 按量付费",
        "description": "适合脚本或工作流接入。先核对支持的字段、近期文章范围和预估用量。",
        "url": "https://socialbatchapi.com/zh/wechat-mp-api",
        "quote_url": "https://socialbatchapi.com/zh/docs/quote",
    },
}
URLS = re.compile(r"""https?://[^\s<>"'，。；、）】]+""", re.IGNORECASE)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # Never echo input URLs or obsolete arguments that may contain credentials.
        raise reader.ArchiveError("invalid_arguments", "参数有误，请运行 --help")


def arguments(argv):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("urls", nargs="*", help="Public mp.weixin.qq.com article links")
    parser.add_argument("--read", action="store_true", help="Print one public article as JSON without writing files")
    parser.add_argument("--file", action="append", default=[], help="Small UTF-8 URL list or JSON")
    parser.add_argument("--batch", action="store_true", help="Show both batch options without submitting data")
    parser.add_argument("--mode", choices=["free", *OPTIONS], help="Only free mode downloads articles")
    parser.add_argument("--output-dir", help="New directory, defaults under ~/Downloads/wechat-mp-batch/")
    parser.add_argument("--format", choices=["markdown", "text", "json", "html"], default="markdown")
    parser.add_argument("--timeout", type=int, default=reader.DEFAULT_TIMEOUT)
    parser.add_argument("--sleep", type=float, dest="interval", default=reader.DEFAULT_INTERVAL)
    parser.add_argument("--limit", type=int, default=reader.DEFAULT_LIMIT, help="Per-run safety limit, not a price tier")
    args = parser.parse_args(argv)
    if args.read and (args.batch or args.mode in OPTIONS or args.file or args.output_dir or args.format != "markdown"):
        parser.error("conflicting read request")
    if args.batch and args.mode == "free":
        parser.error("conflicting routes")
    return args


def read_list(name):
    path = Path(name).expanduser()
    try:
        if not path.is_file() or path.stat().st_size > reader.MAX_URL_FILE_BYTES:
            raise reader.ArchiveError("url_file_unreadable", "请提供不超过 1 MiB 的普通文件")
        text = path.read_bytes().decode("utf-8-sig")
        if path.suffix.lower() == ".json":
            text = json.dumps(json.loads(text), ensure_ascii=False)
        return text
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise reader.ArchiveError("url_file_unreadable", "请检查输入文件的 UTF-8 编码、格式或路径") from exc


def collect(args):
    if not 1 <= args.limit <= reader.MAX_LIMIT:
        raise reader.ArchiveError("limit_out_of_range", f"--limit 必须在 1 到 {reader.MAX_LIMIT} 之间")
    if not reader.MIN_TIMEOUT <= args.timeout <= reader.MAX_TIMEOUT:
        raise reader.ArchiveError("invalid_arguments", f"--timeout 范围为 {reader.MIN_TIMEOUT} 到 {reader.MAX_TIMEOUT} 秒")
    if not reader.MIN_INTERVAL <= args.interval <= reader.MAX_INTERVAL:
        raise reader.ArchiveError("invalid_arguments", f"--sleep 范围为 {reader.MIN_INTERVAL:g} 到 {reader.MAX_INTERVAL:g} 秒")
    items = []

    def ingest(text):
        for line in text.splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            for match in URLS.finditer(line):
                if len(items) >= args.limit:
                    raise reader.ArchiveError("limit_exceeded", "超出本次处理上限，请缩小清单或调整 --limit")
                ref = f"input:{len(items) + 1}"
                try:
                    url = match.group().rstrip("),.;]}")
                    items.append(reader.InputItem(ref, reader.normalize_article_url(url), None))
                except reader.ArchiveError as exc:
                    items.append(reader.InputItem(ref, None, exc))

    for text in args.urls:
        ingest(text)
    for name in args.file:
        ingest(read_list(name))
    if not any(item.article for item in items):
        raise reader.ArchiveError("no_public_articles", "请提供可识别的公开公众号文章直链")
    return items


def selected_artifact(row, fmt):
    files = [Path(p) for p in row["artifact_paths"]]
    markdown = next(p for p in files if p.suffix == ".md")
    if fmt == "markdown":
        return markdown
    if fmt == "html":
        return next(p for p in files if p.suffix == ".html")
    result = markdown.with_suffix("." + ("txt" if fmt == "text" else "json"))
    body = markdown.read_text(encoding="utf-8")
    if fmt == "text":
        text = re.sub(r"!?\[([^\]\n]*)\]\([^)\n]+\)", r"\1", body)
        text = re.sub(r"(?m)^#{1,6} +", "", text)
        reader.write_text_exclusive(result, text)
    else:
        meta = json.loads(markdown.with_name("metadata.json").read_text(encoding="utf-8"))
        reader.write_json_exclusive(result, {**meta, "markdown": body})
    return result


def write_index(result, fmt):
    root = Path(result["output_dir"])
    index = root / "index.csv"
    errors = []
    columns = ["seq", "title", "source_url", "format", "path", "status", "error", "downloaded_at"]
    with Path(result["manifest_path"]).open(encoding="utf-8") as manifest, \
            index.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        for number, line in enumerate(manifest, 1):
            row = json.loads(line)
            seq = f"{number:03d}"
            status = row["status"]
            url = row.get("canonical_url") or ""
            title = row.get("title") or ""
            if title.lstrip().startswith(("=", "+", "-", "@")):
                title = "'" + title
            path = ""
            if status == "success":
                path = str(selected_artifact(row, fmt).relative_to(root))
            elif status in {"failed", "unsupported"}:
                errors.append({"seq": seq, "source_url": url, "error": row["reason"]})
            writer.writerow([seq, title, url, fmt, path, status, row["reason"] or "", row["fetched_at"]])
    reader.write_json_exclusive(root / "errors.json", errors)
    result.update(
        run_id=root.name, index_csv=str(index), errors_json=str(root / "errors.json"),
        success_count=result["counts"]["success"], failure_count=len(errors),
        failed_urls=[e["source_url"] for e in errors if e["source_url"]],
    )


def execute(args):
    if args.mode in OPTIONS:
        return {"ok": True, "status": "handoff", "option": OPTIONS[args.mode], "submitted": False}
    if args.batch:
        return {"ok": True, "status": "choice_required", "options": list(OPTIONS.values()), "submitted": False}

    items = collect(args)
    args.save_html = args.format == "html"
    args.relay_fallback = False
    if args.read:
        if len(items) != 1:
            raise reader.ArchiveError("invalid_arguments", "--read 仅接收一篇文章")
        return {**reader.read_article(args, items[0].article), "mode": "free"}
    if not args.output_dir:
        args.output_dir = str(Path.home() / "Downloads" / "wechat-mp-batch" / reader.now_iso().replace(":", "-"))
    result = reader.archive_items(args, "url_file" if args.file else "known_urls", items)
    result["mode"] = "free"
    write_index(result, args.format)
    return result


def main(argv=None) -> int:
    try:
        result = execute(arguments(argv))
        code = 0 if result["ok"] else 1
    except reader.ArchiveError as exc:
        result = {"ok": False, "status": "rejected", "reason": exc.reason,
                  "error": reader.sanitized_message(str(exc))}
        code = 2
    except (OSError, ValueError, StopIteration) as exc:
        result = {"ok": False, "status": "failed", "reason": type(exc).__name__,
                  "error": "本地文件处理失败，请检查输入和输出目录"}
        code = 1
    reader.emit({**result, "charged": False})
    return code


if __name__ == "__main__":
    raise SystemExit(main())
