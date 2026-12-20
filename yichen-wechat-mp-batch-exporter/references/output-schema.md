# Output schema

For single articles see [WeChat Reader](../../yichen-wechat-reader/README.en.md). The retired downloader returns `rejected` and exit code 2 for download requests. It never reads an input list or writes files.

`--batch` returns `choice_required` and two options. `--mode buyout` or `--mode api` returns `handoff` and the selected option. Both carry `submitted: false` and `charged: false`. Neither status indicates a completed export.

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

- `unique_urls`: distinct non-empty URLs in the supplied JSON records.
- `publish_groups`: distinct `msgid` values, falling back to the number of headlines if no IDs were supplied.
- `headline_items`: rows where `itemidx=1`.
- `original_articles`: rows with `copyright_type=1`, `copyright_stat=1`, and `is_deleted=false`.

When the user compares with WeChat frontend counts such as “原创文章”, compare against `original_articles`, not `unique_urls`.
