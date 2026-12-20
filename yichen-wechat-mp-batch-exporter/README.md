# 公众号文章调研与归档

**少量免费，批量自己选。** 有几篇想读的公众号文章，把公开链接给 Agent 就能开始。需要批量处理时，可一次买断本地 Skill，或使用 SocialBatchAPI 按量付费。

| 我的需求 | 从这里开始 | 能拿到什么 |
| --- | --- | --- |
| 想对比或保存几篇文章 | [免费版用法](#免费版用法) | 已知公开直链的正文、来源和可下载配图。也可离线分析已有历史 JSON。 |
| 想在 Mac 上整理一个账号的历史 | [咨询买断本地 Skill](https://yichen.ai/products/skills/wechat-archive/) | 在自己的设备运行，按账号、日期等范围整理。购买前确认支持的版本、授权和更新范围。 |
| 想接入脚本或工作流 | [查看 SocialBatchAPI](https://socialbatchapi.com/zh/wechat-mp-api) · [预估用量](https://socialbatchapi.com/zh/docs/quote) | 按需请求公开文章、账号近期文章、评论或搜索结果。字段和覆盖范围以对应接口为准。 |

两种批量方案独立选择。已有 TradeWinds 本地版权益可继续使用。买断不含 API 额度，使用 API 无需先买本地版。[近期文章接口](https://socialbatchapi.com/zh/docs/wechat-mp/profiles)的返回范围有限，不能据此承诺完整历史。

## 免费版用法

在本目录运行，需要 Python 3.9 或更新版本。无需额外安装其他 Skill、登录或配置 API 密钥。

```bash
python3 scripts/doctor.py
python3 scripts/download_urls.py --read "$ARTICLE_URL"
python3 scripts/download_urls.py "$ARTICLE_URL" "$SECOND_URL" --output-dir ./wechat-mp-batch/sample
python3 scripts/download_urls.py --file ./links.txt --output-dir ./wechat-mp-batch/list
python3 scripts/analyze_history.py --history-json ./history.json --output-dir ./wechat-mp-batch/counts
```

`--read` 只将单篇正文打印为 JSON。保存时默认生成 Markdown、元数据、可获取的图片、`index.csv` 和失败清单。输入文件用 UTF-8，每行一条公开文章链接。历史统计请指定新的输出目录。详见[输出说明](references/output-schema.md)。

> 用 $yichen-wechat-mp-batch-exporter 对比这几篇文章的观点，逐条给我原文链接。只读，不用保存。

> 我想按月整理一个公众号的文章。先比较买断本地 Skill 和 API 按量付费，等我选好再继续。

运行 `python3 scripts/download_urls.py --batch` 可离线比较方案。`--mode buyout` 和 `--mode api` 只显示对应入口。所有选项都不会自动下单、扣费或转发清单。免费读取失败时如实报告原因。

## 老用户迁移

原有目录名、历史 JSON 分析和链接输入方式继续保留。[旧下载站已停服](https://github.com/wechat-article/wechat-article-exporter#readme)，新版直接读取公开文章，取消旧中转地址。`--api-base` 已停用。原有自动化请从 `index.csv` 的 `path` 字段定位新文件。详情见[迁移和使用说明](references/exporter-workflow.md)。

## English

Read or save a few public WeChat article URLs for free. Use `--read` for a single article without writing files. Existing history JSON can be analyzed offline. For bulk work, choose a [one-time local Skill purchase enquiry](https://yichen.ai/en/products/skills/wechat-archive/) or [pay-as-you-go SocialBatchAPI access](https://socialbatchapi.com/wechat-mp-api). Each is independent. The recent-posts endpoint does not guarantee a complete account history. This public package never purchases a license, sends a list to the API or spends credits. See [limits and permissions](references/manual-gates.md).
