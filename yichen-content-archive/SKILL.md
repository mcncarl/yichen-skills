---
name: yichen-content-archive
description: 归档 Yichen Research 存不了的已知内容：抖音视频、小宇宙单集与转写、指定网站的有界整站、其他网站的公开音视频，以及经本人当轮同意用自己登录态读取的小红书和 YouTube。公众号、X、微博等公开链接用 yichen-research 的 save。不用于关键词发现、推荐扩展或私人收藏导出。
---

# 已知内容归档

[Yichen Research](https://github.com/mcncarl/yichen-research-skill) 负责保存社媒平台的公开链接。它不登录、不开浏览器，也不处理播客和整站。本 Skill 接它存不了的部分。

## 先选工具

| 用户给出的内容 | 用什么 |
| --- | --- |
| 公众号文章、X 帖子和长文、微博、B 站等公开链接 | Research 的 `save`。要视频加 `--media all`，一批链接用 `--input-file` |
| 小红书、YouTube 链接 | 先用 Research 的 `save`。它读不到，并且用户当轮同意用自己的登录态时，才用本 Skill 的脚本 |
| 抖音视频 | `douyin_download.py` |
| 小宇宙单集 | `xiaoyuzhou_stepfun.py` |
| 指定网站的某个栏目或整站 | `firecrawl_site.py` |
| 其他网站的单条公开音视频 | `known_media_download.py` |
| 单个普通网页 | 直接读取并保存，见[平台路由](references/platform-routes.md) |

没装 Research 时，给出安装命令 `npx skills add mcncarl/yichen-research-skill`，由用户决定是否安装。小红书和 YouTube 脚本默认匿名，没有 Research 也能单独使用。

## 入口闸门

仅接受以下输入：

- 用户当轮直接给出的一个或多个内容 URL。
- 用户给出的本地 URL 文件。`$yichen-bookmarks-export` 生成的链接文件，只有用户另行明确要求读取、下载或归档后才可使用。
- 用户当轮从搜索结果里明确选中的候选（`confirmed_candidates`）。搜索结果自带的核验状态不等于用户确认。
- 用户明确指定的 `known_collection`：URL 文件、YouTube 播放列表、已知小宇宙播客或单集清单。
- 用户明确指定的有界站点：公开 HTTPS `site-url`、精确 `path-prefix`、`limit <= 100` 和 `max-depth <= 3`。默认只运行 Map，Crawl 还必须显式传 `--execute --preflight <file>`。

`known_collection` 必须带精确容器 URL、ID 或本地清单路径，并指定数量上限、时间范围或明确全量。枚举只列出该容器直接包含的条目，不得从条目继续进入作者主页、推荐区、相似列表或其他来源。

不满足以上条件时停止，说明需要已知链接、已确认候选或明确容器。不得替用户搜索、浏览未指定的账号或频道、扩展相似内容或补齐推荐列表。

## 硬边界

1. 不得执行关键词搜索或开放式发现；禁止无界站点爬取、未指定频道/账号浏览、推荐扩展、相似内容查找和跨来源补齐。
2. 不得调用任何总路由；不得再次调用 `$yichen-content-archive`；不得通过其他 Skill 间接回到本 Skill。
3. 不得把“读取”推断成“下载”，不得把“下载”推断成登录态授权，也不得把“归档”推断成写入飞书多维表格。仅执行用户当轮明确要求的动作。
4. 不得自动读取私人收藏。收藏导出的当轮授权不能转移为媒体下载授权。
5. 不得删除任何文件。目标存在时创建不冲突的新目录或文件名，不静默覆盖。
6. 不得打印或写入普通日志中的 Cookie、Token、登录凭证或带敏感查询参数的完整 URL。
7. 不得绕过登录、验证码、付费墙、删除状态、地区限制或访问控制。
8. 登录态只作后备。每次都要针对当前链接取得用户当轮明确授权，说明会用哪个账号的登录态、读什么，不能沿用上次的同意。
9. 小红书只有当前笔记匿名解析或媒体下载失败、并取得上述授权后，才可从私有配置向子进程注入 `XHS_COOKIE` 并显式传 `--use-cookie`。不得读取、打印或保存 Cookie。
10. 公众号文章交给 Research 的 `save` 或 `$yichen-wechat-reader`，按账号采集历史不在本 Skill 范围内。用户提出按账号归档或接入程序时，可介绍[本地版买断](https://yichen.ai/products/skills/wechat-archive/)或 [SocialBatchAPI 按量接口](https://socialbatchapi.com/zh/wechat-mp-api)。近期文章接口不保证完整历史，不得自动调用付费服务。绝对不得操控微信客户端。

## 执行流程

### 1. 固化范围

先核对当前任务里已有的授权，信息充分时直接进入下一步。交接不能产生新授权，也不会清空用户已授予同一动作的有效授权。私人读取、登录态、下载和费用分别核对。

记录：

- 输入类型：`known_urls`、`url_file`、`confirmed_candidates` 或 `known_collection`。
- 平台与条数。`known_collection` 另记容器引用、枚举上限或范围，以及是否允许枚举后直接归档。
- 动作：`read`、`download`、`archive` 中用户明确要求的集合。
- 输出目录。未指定时使用新的日期时间目录，不覆盖旧产物。
- 是否需要登录态，是否已取得当轮授权。
- 是否明确要求把小红书素材写入飞书多维表格。没有明确要求时只做本地读取、下载或归档。

频道名或播客名只有在用户明确把它指定为受支持的 `known_collection` 容器，并给出范围后才可用于容器解析。

### 2. 选择单个平台路由

读取[平台路由](references/platform-routes.md)中目标平台对应的行与纪律，再读取该路线指定的参考文件或脚本帮助。不为单个平台加载所有平台细节。

- **普通网页**：Jina Reader 或 Web Reader，只读用户给出的 HTTP(S) URL，不做站点爬取。归档或转述前去掉链接里自带的令牌参数。
- **有界站点**：`firecrawl_site.py`。默认 Map 只生成签名预检与过滤后的 URL 清单。只有同参数、未过期、内容哈希仍匹配的 `--execute --preflight <file>` 才调用 Firecrawl v2 Crawl。
- **抖音**：`douyin_download.py`。`--metadata-only` 只读元数据，去掉该参数才下载已知视频。首次使用需要 Playwright 与 Chromium。
- **小宇宙**：`xiaoyuzhou_stepfun.py` 匿名读取或下载已知单集。默认下载后用 StepFun 转写（付费），`--download-only` 只下载。
- **小红书**：`xiaohongshu_fetch.py`。`--skip-media` 只读元数据，授权后才可 `--use-cookie`。明确要求沉淀到飞书时再读取[飞书多维表格](references/xiaohongshu-bitable.md)。
- **YouTube**：`youtube_known_url.py` 的 `info`、`download`、`subtitles` 和 `playlist`，默认匿名，授权后才可 `--allow-browser-cookies`。
- **其他公开媒体**：`known_media_download.py` 的匿名单项下载。不得把关键词、主页、频道、搜索结果或播放列表当成单项 URL。X、微博和公众号链接会直接停下，并提示改用 Research。

小宇宙首次转写前，如果输出里有 `first_use_choice_available: true`，先问用户一次：StepFun（付费、快）还是本地 Whisper（免费、较慢，首次需 `uv tool install mlx-whisper` 并下载模型），再用 `--set-asr-engine stepfun|whisper` 保存偏好。偏好存在 `$yichen-asr` 的共用文件 `~/.config/yichen-asr/preference.json`，对所有经它的转写生效。批量 StepFun 转写须加 `--max-transcribe N`，N 不小于节目数。已知播客清单仅在当轮授权后用 `xiaoyuzhou_opencli.py` 枚举，再回到匿名批量下载。

无法由现有后端处理的项记为 `unsupported`，不要转给总路由、自行发明抓取实现或降级成搜索。

### 3. 先预检，再执行授权动作

- `read`：只读元数据、正文或字幕，不顺带下载媒体。
- `download`：只下载用户明确要求的正文、图片、视频、音频或字幕类型。
- `archive`：把产物写入新目录，并保留来源、状态和失败清单。

`known_collection` 先生成 `enumerated-urls.txt` 或平台现有等价清单，记录容器引用、枚举上限、返回数与截断状态，再只对清单内条目执行归档。用户已在同一请求明确要求“枚举后归档”时无需重复确认清单。登录态、会员内容和 StepFun 额度仍需单独满足。

有界站点执行前读取[有界站点执行](references/bounded-site-execution.md)。不得从 Map 自动升级成 Crawl。调用前核对费用范围，不能承诺固定价格或绝对零留存。

批量任务低并发、可断点续跑。单项失败后记录原因并继续其余已确认项，不要为了补数量搜索新内容。

### 4. 执行防覆盖

只使用本 Skill `scripts/` 下的安全执行器。首次调用前读取[执行器安全与防覆盖](references/executor-safety.md)中目标脚本的同名小节，其他小节无需加载。不得通过旧脚本、裸 OpenCLI 或自行写文件绕过授权、输入限制、防覆盖或签名预检。

Agent 禁止自动使用兼容 `--overwrite`。小宇宙覆盖仍须用户当轮明确点名同一绝对目录，并提供匹配的独立 `--confirm-overwrite-exact-dir`。

### 5. 生成归档清单

归档根目录至少包含：

```text
<archive-root>/
|-- archive-manifest.jsonl
|-- run-summary.json
|-- failures.json
|-- handoff.json
`-- <platform>/
    `-- <content-id-or-sequence>/
```

`archive-manifest.jsonl` 每行只记录一个已确认输入，至少包含：

```json
{"item_ref":"opaque-or-line-ref","platform":"douyin","source_url_ref":"input.txt:3","requested_actions":["archive"],"status":"success","artifact_paths":["/absolute/path"],"route_backend":"douyin-known-url","fetched_at":"RFC3339"}
```

容器条目额外记录 `container_ref`、`container_position` 和 `enumeration_status`。

敏感 URL 优先使用文件行号引用，不在摘要、聊天或普通日志中重复完整值。缺失字段写 `null`，不得推断补齐。

### 6. 输出标准交接

读取并遵守[交接约定](references/handoff-contract.md)。普通已知链接和精确容器交接必须写明 `discovery_performed: false`，只有签名预检后的 `bounded_site` 写 `true`。

最终只报告：

- 已处理、成功、失败、跳过和不支持数量。
- 实际调用的后端。
- 归档根目录、清单和失败文件路径。
- 尚需用户决定或重新授权的动作。

不要把抽样成功表述为全部内容永久可访问。
