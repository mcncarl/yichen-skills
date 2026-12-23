# 执行器安全与防覆盖

选择目标执行器后、首次调用前，只读取该脚本的同名小节。通用授权和输入限制仍以 SKILL.md 为准；这些小节保留各平台的非显然执行约束。

只使用本 Skill `scripts/` 下的安全执行器，不直接调用旧同名脚本：

## xiaohongshu_fetch.py

只接受小红书已知 HTTPS 链接，默认匿名抓取并优先解析 `window.__INITIAL_STATE__`，失败时回退网页 meta；输出目录存在时自动创建 `-run-N` 新目录。只有当前目标获当轮登录态授权后才可显式传 `--use-cookie`。

只放行笔记详情路径；xhslink 短链先匿名跟随跳转，再从最终 URL 取 note_id，跳转到验证页、404 或其他笔记即失败。`--use-cookie` 的 Cookie 只附在发往 `https://*.xiaohongshu.com` 的请求上，媒体 CDN 请求不带 Cookie；http 媒体链接升级为 https，其他协议拒绝。metadata 只保存规范笔记 URL 和去掉查询串的媒体/字幕地址，错误输出只保留主机名。媒体先写 `.part` 并核对大小再改名，任何媒体失败都以退出码 2 结束并列出失败项。

也接受搜索结果页给出的 `/search_result/<24位十六进制ID>` 链接（按原样带令牌请求，metadata 仍存规范的 `/explore/<ID>` 链接）；搜索页本身和非 24 位 ID 继续拒绝。

stdout 始终只输出一个 JSON（含 `reason` 分类，如 `blocked_or_token_expired`、`note_not_found`、`login_or_captcha_required`、`no_note_data`），进度写 stderr；取不到笔记数据时不创建目录。HTML 快照里的令牌值替换为 `REDACTED`；路径签名、会过期的 CDN 地址标 `media_urls_expire: true`。

## douyin_download.py

只接受抖音已知 HTTPS 链接，使用 Playwright 获取目标视频详情；`--metadata-only` 不下载视频。视频或相邻 metadata 已存在时自动创建 `-run-N` 新文件名。

只放行 `/video/<id>`、带 `modal_id` 的链接和 `v.douyin.com` 短链（跳转后再校验），`/note/` 图文与搜索、用户、推荐页一律拒绝；详情接口按主机名识别，返回的 `aweme_id` 必须等于请求 ID。视频先写 `.part` 并核对大小再改名，失败以退出码 1 结束。缺少 Chromium 时不自动安装，只给出错误和安装命令；需要安装时显式传 `--install-chromium`（`--install-timeout` 默认 600 秒）。

重名时从 `-run-2` 开始编号；metadata 记录 `download_status`、`video_path`、`size_bytes`、`sha256`，下载完成后经临时文件原子写入。

## known_media_download.py

只接受用户明确给出的单条公开 HTTPS URL，固定使用忽略全局配置、不读取浏览器 Cookie、`--no-playlist`、4 GiB 上限的 `yt-dlp` 单项下载。输出目录冲突时创建 `-run-N`，媒体和元数据均不覆盖；不得传搜索伪协议、主页、频道、播放列表或登录态参数。X、微博和公众号链接在联网前就以 `use_yichen_research` 停下，并给出安装命令。

每个主机都须解析到公网 IP，否则以 `non_public_host` 拒绝。

通用 yt-dlp 路线禁用 generic 抽取器（`--use-extractors default,-generic`），预检时选中的每个媒体、manifest 和分片 URL 都必须是 https 且解析到公网 IP；下载用 `--load-info-json` 只回放校验过的格式，不重新抓取页面。预检总时限 300 秒、下载 3 小时，超时结束整个进程组；单个输出文件超过 4 GiB 即中止。失败输出带 `output_dir`，未完成的文件留在原处并列出文件名。

本地 DNS 结果全部落在 fake-IP 段 198.18.0.0/15 时（代理的 fake-IP 模式），依次用阿里与 Cloudflare 的 DNS-over-HTTPS 复核 A/AAAA 记录（5 秒超时、64 KiB 上限、只收 JSON、不跟随跳转），全部为公网才放行并标 `dns_check: doh_verified_behind_fake_ip` 与逐主机 `dns_check_hosts`；DoH 失败或返回私网仍判 `non_public_host`。实际流量仍走现有代理。IPv4 转译地址（`::ffff:0:0/96`、`64:ff9b::/96` 等）与 6to4 按内嵌 IPv4 判断是否私网。

限制：yt-dlp 下载过程中自行跟随的重定向、HLS 分片和 DNS rebinding 无法逐个校验；个别抽取器（如 Mediasite）接受任意主机。

## youtube_known_url.py

只接受明确 YouTube 视频 URL 或含有效 `list=` ID 的播放列表容器。`info` 只读元数据；`download` 支持视频或 `--audio-only`；`subtitles` 始终生成 SRT 与保留时间戳的 TXT；`playlist --limit N` 只枚举该播放列表。所有写入使用新目录和 `--no-overwrites`，默认匿名；只有当前目标已获当轮授权后才可显式传 `--allow-browser-cookies`。

本机装有 node 时固定传 `--js-runtimes node:<路径>`（`--ignore-config` 会丢掉全局配置里的运行时）；下载失败的 JSON 也带 `output_dir`。播放列表只接受 `PL`/`OLAK` 前缀，系统生成列表拒绝。

## xiaoyuzhou_stepfun.py

默认 episode 目录已存在时自动创建 `-run-N` 新目录；`--resume` 只复用 `source.json`、文件大小和 SHA-256 全部一致的产物，绝不重写 `source.json`。用户显式指定的单集输出目录已存在时默认拒绝。

入口只接受 `https://(www.)xiaoyuzhoufm.com/episode/<id>`，批量文件逐行同样校验并按 episode ID 去重；页面跳转必须停留在小宇宙 HTTPS 主机；音频只接受 `https://media.xyzcdn.net`。下载先写 `.part`，核对 Content-Length 一致后才改名并写 `source.json`，截断时不记录哈希。默认下载后用 StepFun 转写，`--download-only` 只下载；批量 StepFun 须 `--max-transcribe N`。StepFun 与 Whisper 的实现都在 `$yichen-asr`（`scripts/asr_engine.py`），本脚本按绝对路径加载；yichen-asr 不可用时转写以 `missing_dependency` 拒绝，`--download-only` 不受影响。StepFun 进度写 stderr，成功时另返回 `transcript_txt`、`transcript_md`、`asr_summary`、`asr_failed_chunks`、`asr_partial_chunks`，执行器失败记 `stepfun_failed`。`--asr-engine whisper` 依次查找 `mlx_whisper`、`whisper` 命令行（找不到以 `missing_dependency` 退出 2 并给出安装命令），产物写在 `asr/whisper_transcript_full.txt`、`asr/whisper_transcript_by_time.srt`、`asr/whisper_summary.json`，以是否产出 srt 判断成功，超时为时长×3+600 秒（取不到时长用 6 小时）。标题等参数以 `--title=<值>` 形式传递。

## xiaoyuzhou_opencli.py

默认排他创建输出目录与清单文件。Agent 禁止自动使用兼容 `--overwrite`；只有用户当轮明确点名覆盖同一绝对目录，并同时提供独立的 `--confirm-overwrite-exact-dir <绝对路径>` 高摩擦确认后，包装器才接受。

播客或节目 ID 不得以 `-` 开头。覆盖确认同时接受用户原样传入的绝对路径及其解析后的真实路径（macOS `/tmp` 即 `/private/tmp`）。

## firecrawl_site.py

每次 Map 或 Crawl 都排他创建新 run；Map 请求失败、返回为空/全被过滤或预检 artifact 超限时，也保留不含响应体或 Key 的安全审计，但不得签发 `preflight_ready`。Map 审计分别记录 returned、accepted、filtered、rejected、`cap_reached`，并固定 `completeness: unknown`，不得把过滤数量误报为截断。preflight 由 Firecrawl Key 派生密钥做 HMAC-SHA256，绑定范围参数、两小时有效期、Map 清单和文件 SHA-256；Crawl run 复制 preflight、site map 与 URL 清单，并在 summary/handoff 记录来源 preflight 哈希和复制件哈希。Crawl 返回仍需通过公开 HTTPS、同源、路径前缀和签名清单四项过滤；transport/job failure、未返回页面和正文拒绝原因必须在 manifest、summary、failures 与 handoff 中使用同一安全分类。不得把普通 `--site-url` 调用升级成 Crawl。

签名 preflight 只允许启动一次 Crawl：用 O_EXCL 在源 Map run 写 `preflight.consumed.json`，重复执行报 `preflight_already_used` 且不调用 `start_crawl`。Crawl 文档的 sourceURL 和最终 `url` 都要通过范围规范化，`statusCode` 非 2xx 拒绝；缺字段时按 sourceURL 归档并在 metadata 标 `final_url_reported` / `status_code_reported=false`，summary 的 `document_checks` 计数。includePaths 同时匹配解码与百分号编码形式。翻页中途失败保留已得页面并标 `partial`；超时或轮询失败时尝试 `DELETE /v2/crawl/{id}` 取消远端任务，结果记 `crawl_cancel`（该端点未经真实服务验证）。

Map 结果里的 sitemap.xml、robots.txt 及非页面扩展名（.xml/.txt/.pdf/图片/.css/.js 等）记为 `non_page_resource` 并计入 filtered，不进签名清单。Map 不按 `max-depth` 过滤，而 Crawl 用链接跳数 `maxDiscoveryDepth`，两者语义不同，summary 的 `depth_semantics_note` 说明这一点；签名清单内但 Crawl 未返回的 URL 记 `not_returned_by_crawl` 失败。

不得通过换用旧脚本、直接调用底层 OpenCLI 或自行写文件绕过这些闸门。
