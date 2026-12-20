# 公众号调研流程

## 免费使用

先区分用户想读、想存，还是已有数据要统计。

1. 只读单篇时运行 `python3 scripts/download_urls.py --read "$ARTICLE_URL"`，按返回的 `article.markdown` 和 `canonical_url` 给出依据。比较几篇时逐篇读取，保持低频，不并发请求，遇到验证页停止。
2. 需要保存时使用 `python3 scripts/download_urls.py "$ARTICLE_URL" --output-dir "$NEW_DIR"`。也可以传多个链接，或用 `--file links.txt` 指定少量已知直链。文本按 UTF-8 读取，空行与 `#` 注释忽略。支持以链接为内容的 JSON 列表。仅处理符合规则的 `https://mp.weixin.qq.com/s/...` 或包含完整定位参数的长链接。
3. 核对正文、图片状态、重复项和失败记录。针对原文给出处，不将无法读取的页面当作已收录文章。
4. 已有历史 JSON 时，使用 `python3 scripts/analyze_history.py --history-json history.json --output-dir "$NEW_DIR"`。旧分片目录可用 `--chunk-dir` 代替 `--history-json`。指定新的目录，避免覆盖先前的同名统计文件。

文件上限 1 MiB。单次处理默认最多 50 条输入，`--limit` 可设为 1 至 100。`--sleep` 可设为 1 至 30 秒，`--timeout` 可设为 5 至 60 秒。这些是本地读取器的资源限制，与收费无关。超限、出现验证页或获取失败时绝不切换收费服务。

## 批量需求

用户还未选择时只展示 `--batch` 给出的两个入口。给出明确选择后，显示对应入口和下一步。不要因为用户询价就传送账号、文章清单或调用收费端点。

- `--mode buyout` 适合希望自行在 Mac 上归档的用户。保留现有 TradeWinds 权益，新用户咨询本地版买断以及支持的导出范围。确认用户本来就有使用权限时，按授权版本的说明操作。
- `--mode api` 适合程序化请求。先对照[微信接口](https://socialbatchapi.com/zh/wechat-mp-api)、[近期文章范围](https://socialbatchapi.com/zh/docs/wechat-mp/profiles)和[费用预估](https://socialbatchapi.com/zh/docs/quote)，再由用户决定是否用另行配置的客户端调用。若范围不覆盖用户目标，说明缺口。不得承诺固定历史深度、每篇完整正文或无限额度。

## 旧版兼容

旧版依赖的[在线站点已关闭](https://github.com/wechat-article/wechat-article-exporter#readme)。保留 `download_urls.py`、`--file`、`--format`、`index.csv`、`errors.json` 和离线历史统计入口。旧的 `--api-base` 和网络诊断参数已停用。`start_wxdown_service.py` 只返回 `retired`，不会启动服务。已有脚本应按 `index.csv` 的相对路径查找文件。

维护者请在 `yichen-content-archive/scripts/wechat_known_url.py` 维护共用的读取器，再同步到本目录的 `scripts/_public_articles.py`。两份内容由离线测试逐字节核对，以便单独安装仍可使用。公开入口始终关闭旧中转。
