# WeChat Reader · 公众号单篇阅读器

[English](README.en.md) · [逸尘 Skills 合集](https://github.com/mcncarl/yichen-skills) · [使用授权](LICENSE)

把一篇公众号文章的公开链接发给 Agent，就能提取正文、标题、作者、发布时间和原文链接。需要留档时，可以保存 Markdown 和正文配图。也支持只有文字说明和图片列表的图文消息。

**个人非商业使用免费。** 无需登录、API Key 或中转服务。只在你明确要求时保存文件。

## 安装

在支持 Agent Skills 的客户端中安装 `yichen-wechat-reader`。通过合集安装过同名 Skill 的用户可以直接使用，两个入口任选一个。

```bash
npx skills add mcncarl/yichen-wechat-reader --skill yichen-wechat-reader
```

新开会话，把示例中的链接换成实际文章链接。

> 用 $yichen-wechat-reader 读这篇公众号文章，提炼三个主要观点，逐条列出原文依据，保留链接。只读，不保存。

> 把这篇文章保存成 Markdown，配图也下载到本地。告诉我保存路径和哪些图片没有下载成功。

## 直接运行

需要 Python 3.9 或更高版本，仅使用标准库。在仓库根目录运行，`ARTICLE_URL` 为你有权读取的单篇公开文章链接。下面的命令任选一条。

```bash
python3 -IB scripts/read.py "$ARTICLE_URL"
python3 -IB scripts/read.py "$ARTICLE_URL" --output-dir ./my-article
python3 -IB scripts/read.py "$ARTICLE_URL" --output-dir ./my-article --images
```

| 选择 | 结果 |
| --- | --- |
| 只读 | 输出 JSON，正文在 `article.markdown`。不写文章文件，不下载配图 |
| 保存 | 在新目录生成 `article.md`，包含来源和文章信息。目录已存在时停止 |
| 保存并下载配图 | 在 `images/` 存放可下载的微信正文图片，并更新 Markdown 的相对路径 |

命令返回 0 表示成功，1 表示失败，2 表示正文已保存但配图不完整。部分图片无法下载时请检查 `failed_images`。视频保留占位，程序不下载视频。遇到登录限制、验证页、已删除文章或限流时停止。

## 需要按账号整理历史文章？

本工具一次接收一个公开链接。它没有账号搜索、链接清单导入、阅读量或评论采集功能。

| 使用场景 | 去哪里看 |
| --- | --- |
| 在自己的 Mac 上，按授权可访问范围整理账号历史、筛选文章、生成索引 | [了解公众号归档本地版和买断方式](https://yichen.ai/products/skills/wechat-archive/) |
| 在程序中按需获取文章、账号列表或评论 | [了解 SocialBatchAPI 适用范围](https://socialbatchapi.com/zh/wechat-mp-api) · [预估用量](https://socialbatchapi.com/zh/docs/quote) |

以上服务单独选择。阅读器不会自动切换到付费服务。

## 数据与许可

只处理你有权访问的公开文章。请勿粘贴登录凭证、带私人参数的分享链接或上传文章存档。程序只请求微信文章站点，选择下载时还会请求微信图片 CDN。使用 Markdown 阅读器时，外部图片链接可能由阅读器另行加载。

本仓库公开源码，个人学习、研究及非商业个人使用遵循 [LICENSE](LICENSE)。商业使用须事先取得书面授权。文章与配图权利归原权利人所有。见 [来源说明](THIRD_PARTY_NOTICES.md)。
