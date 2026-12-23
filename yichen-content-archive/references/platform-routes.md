# 已知链接与精确容器路由

本表只限制可用分支，不替代目标脚本的安全规则。调用前运行脚本 `--help`，并读取[执行器安全](executor-safety.md)中的同名小节。

公众号、X、微博、B 站、TikTok 等社媒平台的公开链接由 [Yichen Research](https://github.com/mcncarl/yichen-research-skill) 的 `save` 保存，播放列表和合集由它的 `collection` 读取，不在本表处理。

## 本 Skill 负责

| 来源 | 已知单项 `read` | 已知单项 `download/archive` | `known_collection` 精确枚举 | 明确禁止 |
|---|---|---|---|---|
| 普通网页 | Jina Reader `https://r.jina.ai/<URL>`；需图片或格式控制时用 Web Reader | 把同一已知 URL 的 Markdown、文本、HTML 或用户明确指定的原始 HTTP 响应写入新文件 | URL 文件逐行处理；不从网页继续提取站内链接 | 无界站点爬取、搜索结果页扩展、相似链接 |
| 公开 HTTPS 有界站点 | 不用于单页读取 | `firecrawl_site.py` 默认 Map；只有同参数、未过期、HMAC 与清单哈希均通过的 `--execute --preflight` 才用 Firecrawl v2 Crawl 归档 | 精确 `site-url` + `path-prefix` + `limit <= 100` + `max-depth <= 3`；Map 与 Crawl 返回都过滤同源和 path，Crawl 仅归档签名清单 URL | HTTP/私网、子域/外域、无界 crawl、登录、目标 headers/actions、TLS 绕过、monitor、自动执行 Crawl |
| 抖音 | `douyin_download.py <URL> --metadata-only` | 同一脚本去掉 `--metadata-only` 下载已知视频 | 只接受已经给出的 URL 文件，不枚举账号或收藏 | 搜索、推荐页采样、账号发现 |
| 小宇宙 | 已知 episode URL 用 `xiaoyuzhou_stepfun.py --inspect-only <URL>`，匿名优先 | 同一脚本默认下载后用 StepFun 转写；`--download-only` 只下载；`--asr-engine whisper` 用本地 Whisper；批量 StepFun 转写须 `--max-transcribe N` 且 N 不小于节目数 | 已知 episode URL 文件直接用 `--batch-file` 匿名处理；已知 podcast ID/URL 需当轮账号令牌授权后用 `xiaoyuzhou_opencli.py episodes` 生成清单，再回到匿名 `--batch-file` | 从单集找相似播客、未授权账号令牌、自动调用付费 ASR |
| 其他公开单项媒体 | 不提供通用读取 | `known_media_download.py <PUBLIC_HTTPS_URL>`；固定匿名、忽略全局配置、不读取浏览器 Cookie、`--no-playlist`、单项下载和新目录防覆盖 | 不支持容器枚举 | HTTP/私网、搜索伪协议、主页、频道、播放列表、登录态、跨来源扩展 |

按关键词找小宇宙单集用 Research 的 `find xiaoyuzhou`，拿到链接并经用户选定后再回到这里。

## 登录后备

先用 Research 的 `save`。它如实报告读不到，并且用户针对当前链接当轮同意使用自己的登录态，才走这里。没有安装 Research 时，小红书和 YouTube 脚本可以按默认的匿名方式使用。

| 平台 | 匿名用法 | 授权后 | 明确禁止 |
|---|---|---|---|
| 小红书 | `xiaohongshu_fetch.py <URL> <dir>`；`--skip-media` 只读元数据 | 同一脚本加 `--use-cookie`，Cookie 由私有配置注入子进程 | 搜索笔记、枚举用户主页或收藏、从收藏页扩展 |
| YouTube | `youtube_known_url.py info`、`download`（可加 `--audio-only`）、`subtitles`、`playlist <PLAYLIST_URL> --limit N` | 同一脚本加 `--allow-browser-cookies` | `search`、`channel`、相关推荐和从条目跨到其他播放列表 |
| X | 只用 Research | 用户已装 OpenCLI 时，帖子用 `opencli twitter thread "<STATUS_URL>" --limit 1 -f json`，长文用 `opencli twitter article "<STATUS_URL>" -f md`；仍失败再用 `xreach --cookie-source chrome --json tweet "<STATUS_URL>"` | 读取 Feed、评论线程、书签、通知或私信 |

## 路由纪律

- 短链接的单次规范化或跟随重定向属于已知链接解析，不得借机抓取推荐列表。
- `known_collection` 必须先写固定清单，并记录容器引用、用户指定上限、实际条数和是否截断。清单条目不能继续扩展子来源。
- URL 文件属于用户已提供的精确清单，不运行链接发现器或站内爬虫。清单里同时有社媒链接和其他链接时，社媒链接交给 Research 的 `save --input-file`，其余留在这里。
- YouTube 播放列表只接受 `PL`/`OLAK` 用户播放列表，RD、UU、UL、PU、LL、WL、FL、LM 等系统列表拒绝。
- Firecrawl 有界站点是 URL 文件规则之外的显式例外：Map 只生成两小时签名预检，Crawl 必须再次显式执行并保持四个范围参数完全一致。`path-prefix` 不得为空，只有显式 `/` 才允许整站；多层路径编码严格解码到稳定后再检查 dot segment 与编码 separator。公开主机用 `idna` 3.x UTS46 non-transitional + STD3 规范化，再经过特殊用途 DNS 和 WHATWG legacy IPv4 闸门；依赖缺失时保守拒绝非 ASCII，percent-encoded 主机在规范化前直接拒绝。Firecrawl Bearer 请求禁止重定向。固定 v2、`storeInCache=false`、`proxy=basic`、`skipTlsVerification=false`；这不等于绝对零留存，也不得伪称 `zeroDataRetention` 已启用。Map 为空、全部过滤或预检 artifact 超限时只写失败审计，不签发可执行 preflight；Map 统计分别记录 returned/accepted/filtered/rejected、`cap_reached` 和 `completeness: unknown`。每个 run 记录 `map_requests=1`、`crawl_page_cap=limit` 与 `pricing_must_be_rechecked=true`，实际计费仍须按当时官方价格和账单复核。
- Firecrawl 有界站点的签名 preflight 只能启动一次 Crawl：执行时在源 Map run 写入 `preflight.consumed.json`，重复执行报 `preflight_already_used` 且不调用 Crawl，需要重新 Map。Crawl 文档的 sourceURL 与最终 `url` 都必须在范围内、`statusCode` 必须是 2xx；上游缺少这些字段时按 sourceURL 归档并标 `final_url_reported` / `status_code_reported=false`。翻页中途失败保留已拿到的页面并标 `partial`，超时或轮询失败时尝试取消远端任务并记在 `crawl_cancel`；`..;` 等矩阵参数段按 dot segment 拒绝。
- 小宇宙 episode 页面、音频和已给出的 episode URL 清单匿名优先。只有已知 podcast 结构化列表、平台已有转写或匿名失败时，才按目标取得当轮账号令牌授权；批量 StepFun 前先确认节目数量和额度。转写由 `$yichen-asr` 负责，引擎按 `--asr-engine` > `~/.config/yichen-asr/preference.json`（键 `asr_engine`；新文件没有选择时兼容读取旧的 `~/.config/yichen-content-archive/asr-preference.json`）> 默认 StepFun 选择；偏好文件损坏时拒绝运行，不会退回付费引擎；首次转写前按 SKILL.md 问用户并用 `--set-asr-engine` 保存。StepFun 执行器默认输出到 `~/Downloads/xiaoyuzhou-stepfun/run-<时间>/`，OpenCLI 包装器默认输出到 `~/Downloads/xiaoyuzhou-opencli/<命令>-<ID>-<时间>/`；`--resume` 必须同时给出 `--output-dir`。OpenCLI 枚举另写 `enumeration.json`，记录上限、返回数与截断状态，`truncated: null` 表示返回数达到上限、可能还有更多。
- 小宇宙 StepFun 默认固定目录冲突时写入新的 `-run-N` 目录；只有显式 `--resume` 且 metadata、大小和 SHA-256 一致时复用。OpenCLI 的 `--overwrite` 是兼容性破坏模式，Agent 禁止自动使用；缺少与 `--output-dir` 完全一致的 `--confirm-overwrite-exact-dir` 时必须失败。
- 平台要求登录态、Cookie、代理、证书或其他人工门时，以更严格的规则为准。
- 容器类型不受现有后端支持时只生成失败项：`stage=enumeration`、`reason=unsupported_container`；不得降级成搜索。
- 没有专用路由的平台若输入是用户明确给出的单条公开 HTTPS 媒体 URL，且动作是视频或音频下载，固定进入 `known_media_download.py`；其他动作仍生成失败项：`stage=route`、`reason=unsupported_platform`。
