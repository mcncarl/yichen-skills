# 收藏导出的交接文件

`handoff.json` 只记录已授权的导出结果。小红书、抖音、X 每个平台各写一份 UTF-8 文本，每行一条链接。交接文件只引用这些清单，不包含链接、账号信息或搜索参数。

```json
{
  "handoff_version": "yichen-content-handoff/v1",
  "producer_skill": "yichen-bookmarks-export",
  "operation": "bookmark_export",
  "scope": {
    "platforms": ["douyin"],
    "input_kind": "private_bookmarks",
    "discovery_performed": false
  },
  "authorization": {
    "private_read_authorized_this_turn": true,
    "download_authorized_this_turn": false,
    "authorization_not_transferable": true
  },
  "artifacts": [
    {
      "kind": "url_list",
      "path": "/absolute/output/douyin-bookmarks.txt",
      "count": 2
    }
  ],
  "counts": {
    "input": 3,
    "success": 2,
    "failed": 1,
    "skipped": 0,
    "unsupported": 0
  },
  "failures": [
    {
      "item_ref": "douyin:3",
      "stage": "validation",
      "reason": "invalid_link"
    }
  ],
  "next_step": {
    "action": "content_archive_available",
    "requires_explicit_user_request": true
  }
}
```

## 核对结果

- `platforms` 只填当次获准导出的平台，可用 `xiaohongshu`、`douyin` 和 `x`。
- 每份清单在 `artifacts` 里有一个绝对路径和有效链接数。`counts` 保留五个计数，没有失败时 `failures` 为空数组。失败项只记序号和原因。
- 请勿把链接或登录凭据写进摘要。小红书链接可能含分享参数，原始链接只保存在用户指定的清单里。

## 用户另行要求归档时

导出到此结束。`next_step` 仅说明用户可选择的下一步。导出许可只覆盖本次私人收藏读取，不会触发下载、上传或付费。

用户另行指定要归档的清单后，把清单路径交给 `yichen-content-archive`。归档配件读取的是 `.txt`，请勿把 `handoff.json` 当作链接文件。把 `ARCHIVE_DIR` 换成归档配件的安装目录，可先离线预览。

```bash
python3 "ARCHIVE_DIR/scripts/archive.py" save --from "/absolute/output/douyin-bookmarks.txt" --preview
```

归档只处理匿名可读的公开内容。收藏页可见的条目未必能匿名打开。遇到受限或失效的链接时，报告原因，不向归档配件提供登录信息。商业用途需确认书面授权覆盖所使用的配件。
