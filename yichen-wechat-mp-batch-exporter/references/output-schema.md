# Output schema

`--read` returns the normalized URL, article content, source metadata, status and `files_written: false` as JSON. It creates no local article archive. A blocked or failed request never becomes a paid request.

`--batch` returns `choice_required` and two options. `--mode buyout` or `--mode api` returns `handoff` and the selected option. Both carry `submitted: false` and `charged: false`. Neither status indicates a completed export.

## Saving a few supplied links

`scripts/download_urls.py` creates a fresh directory under `~/Downloads/wechat-mp-batch/` or at `--output-dir`. An occupied path gets a new numbered sibling. It writes the following files.

```text
<output-dir>/
  index.csv
  errors.json
  archive-manifest.jsonl
  run-summary.json
  failures.json
  handoff.json
  wechat/
    001-title/
      001-title.md
      metadata.json
      images/       (if available)
```

`index.csv` uses `seq,title,source_url,format,path,status,error,downloaded_at`. Resolve the selected format's `path` relative to the run directory. `--format json` adds a record with metadata and Markdown, `text` adds a text rendering, and `html` also saves the original HTML. Treat HTML as untrusted. The shared reader records its own base artifacts in the manifest and marks its producer as `yichen-content-archive`.

`errors.json` lists failed or unsupported articles with `seq`, normalized `source_url` when available, and `error`. Check `run-summary.json` for skipped duplicates, stopped requests and image failures. The command exits with 0 for success or a displayed choice, 1 for incomplete runs and 2 for rejected input.

## History Count Analysis

Run `scripts/analyze_history.py` on an existing local history export. It writes:

```text
history.summary.json
history.summary.md
history.dedup.json
history.dedup.csv
urls.all.txt
history.original.json
history.original.csv
urls.original.txt
```

Use these count fields:

```text
raw_records
expanded_url_items
unique_urls
publish_groups
headline_items
original_articles
not_deleted_items
deleted_items
duplicate_records_removed
first_publish_time
last_publish_time
itemidx_counts
copyright_type_counts
copyright_stat_counts
```

Definitions:

- `expanded_url_items`: unique article URLs after expanding multi-article messages.
- `publish_groups`: unique `msgid` values; roughly one WeChat publish/message group.
- `headline_items`: rows where `itemidx=1`.
- `original_articles`: rows with `copyright_type=1`, `copyright_stat=1`, and `is_deleted=false`.

When the user compares with WeChat frontend counts such as “原创文章”, compare against `original_articles`, not `expanded_url_items`.
