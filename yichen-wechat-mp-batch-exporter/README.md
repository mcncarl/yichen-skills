# 公众号阅读器已迁移

**[前往独立仓库 yichen-wechat-reader](https://github.com/mcncarl/yichen-wechat-reader)** · [在合集内查看同一版本](../yichen-wechat-reader/README.md)

用 `$yichen-wechat-reader` 读取一篇公开文章或图文消息，按需保存为 Markdown 并下载配图。个人非商业使用免费。独立仓库和合集任选一个安装即可。旧目录保留给原有链接和离线工具，不再注册为 Skill。

## 处理已导出的历史清单

在当前目录下运行以下命令，把 `history.json` 换成本地已有的 JSON 数组文件，输出请选择新的目录。它只整理本地数据，分别统计发布批次、文章和原创数。详见[统计口径和输出文件](references/output-schema.md)。

```bash
python3 -IB scripts/analyze_history.py --history-json ./history.json --output-dir ./analysis
```

## 按账号整理或接入程序

- 在自己的 Mac 上按授权范围整理历史文章，可[咨询本地版买断](https://yichen.ai/products/skills/wechat-archive/)。
- 在程序里查询文章、近期列表或评论，可[查看 SocialBatchAPI 接口范围](https://socialbatchapi.com/zh/wechat-mp-api)并[预估用量](https://socialbatchapi.com/zh/docs/quote)。近期列表不保证涵盖全部历史。

旧脚本 `download_urls.py` 已停止下载。`--batch` 只显示以上两种选择，`--mode buyout` 和 `--mode api` 只显示相应说明。它不会打开清单、提交任务或消费积分。[迁移说明](references/exporter-workflow.md) · [使用边界](references/manual-gates.md)
