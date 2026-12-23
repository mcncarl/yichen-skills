# 资料库说明

## 文件夹长什么样

```text
content-archive/
├── index.md              给人看的目录，先打开它
├── index.json            给 AI 和程序读的目录
├── unavailable.json      打不开的链接和原因
├── runs/                 每次运行的完整记录
└── items/
    └── douyin/
        └── 2026-02-28-标题-7611845735025364265/
            ├── content.md        正文。图片、视频、文字稿都从这里点得到
            ├── metadata.json     作者、时间、来源、互动数、缺了什么
            ├── transcript.txt    文字稿
            ├── cover.jpg
            ├── images/001.jpg
            └── video.mp4
```

- 每条内容自己说明自己。删掉一个文件夹，下次运行时目录会自动更新。想分类就在 `items/` 下面自己建文件夹，把整条拖进去，照样找得到，也不会重复存。
- 可以整个放进 Obsidian、同步盘或外接硬盘，里面全是相对路径。
- 笔记直接写在 `content.md` 里。改过的文件不会再被程序改写，后来补到的图片、视频和文字稿会放在旁边。`index.md` 每次都会重写，不要往里写。
- 以后补图片或视频时，如果作者已经改过文字，你当初存的那一版会留在旁边，文件名像 `content-2026-02-28.md`，搜索也找得到。作者后来删掉的图还留在正文末尾。
- 小红书的来源链接带着访问参数，没有它打不开。把资料库发给别人前留意这一点。

## 结果里的状态

| `status` | 意思 | 怎么办 |
| --- | --- | --- |
| `saved` | 要的都存好了 | |
| `existing` | 以前存过，跳过 | |
| `incomplete` | 文字已存，还缺东西，见 `missing` | 再跑一次会自动补，试三次没进展就不再试，除非加 `--retry` |
| `remaining` | 这次没轮到，或平台正在歇着（`resting`） | 按 `again` 做：`now` 现在再跑，`later` 等 `next` 里写的时间 |
| `unavailable` | 已删除、不公开或失效 | 记下来了，不再请求。想再试加 `--retry` |
| `failed` | 这次没取到 | 看 `message`。以后每次运行会再试，满三次就算打不开 |
| `unsupported` | 不是单条内容，或平台不支持 | 换链接 |
| `repeated` | 清单里重复了 | |

清单里先处理从来没试过的，再处理上次没存全的，最后才是失败过的，所以一条卡住不会耽误后面的。

## 原因

`missing` 里每一项是“类别:数量:原因”，例如 `images:2:timeout`。没存成的那条，原因写在 `reason` 里。

| 原因 | 意思 |
| --- | --- |
| `not_found`、`deleted_or_unavailable`、`link_invalid_or_expired` | 平台明确说已删除、不公开或链接失效 |
| `videos:1:not_found` | 作品还在，但平台不把这个视频文件给没登录的人。文字和封面照存 |
| `not_available` | 平台没有给出内容，也没说为什么。多半是删了或不公开，也可能是暂时不放行 |
| `account_migrated` | 公众号换了主体，新链接在 `migrated_to` 里 |
| `network_error`、`timeout`、`incomplete_download`、`certificate_error` | 网络问题，再跑一次。总是出现就检查网络、代理和系统时间 |
| `rate_limited`、`blocked_or_verification` | 平台嫌太快或要验证，自动歇半小时 |
| `resting` | 平台刚拒绝过或连不上，正在歇着，时间见 `next` |
| `login_required` | 平台要求登录，存不了 |
| `server_error` | 对方服务器出错，稍后再跑 |
| `http_error` | 平台没有接受这个请求 |
| `unexpected_response` | 页面和预期不一样。偶尔一条不要紧，同一平台连着出现就是改版了，先更新这个 Skill |
| `video_too_large` | 超过上限，确定要就加 `--max-video 1000`（单位 MB） |
| `out_of_time` | 这次的时间不够。放到后台跑，加 `--minutes 60` |
| `interrupted` | 处理到一半被中断，再跑一次 |
| `paid_run_interrupted` | StepFun 转写被中断，可能已经计费。不会自己重来，确定要再转就加 `--retry` |
| `transcript:partial` | 有几段视频，只转出了一部分。加 `--retry` 重转 |
| `share_link_needed` | 小红书链接缺少访问参数，重新复制 |
| `companion_missing`、`missing_dependency`、`missing_credential` | 转文字的工具没装好或没配好，按 `install` 里的命令安装，没有命令就看 yichen-asr 的说明 |
| `transcription_failed`、`tool_unavailable` | 转写程序出错或没启动起来 |
| `no_speech` | 没有识别出人声。不算缺失，结果里写成 `"speech": "none"`，目录里写“没有人声” |
| `write_failed`、`disk_low` | 磁盘写不进或快满了 |
| `host_not_allowed`、`unexpected_redirect` | 被转到了陌生的服务器，为安全没有下载 |
| `unexpected_type`、`image_too_large`、`image_limit` | 返回的不是图片或 MP4，单张图超过 30 MB，或超过 300 张 |
| `target_mismatch`、`parse_failed` | 返回了别的内容，或页面读不懂，没有保存 |
| `missing_content`、`content_too_short` | 公众号页面里没有正文，或只有几个字 |
| `members_only` | B 站大会员或充电内容 |
| `wrong_link_type`、`unsupported`、`unsupported_url`、`invalid_url` | 链接不是单条内容，或者这个平台、这种内容不登录读不到，例如抖音的“文章” |

开始前就停下时，原因在 `error` 里：`busy` 是另一个任务正在写同一个资料库，`not_an_archive` 是那个文件夹里有别的东西，`no_archive` 是还没有资料库，`no_links` 和 `no_link_file` 是没给链接或文件读不到，`invalid_option` 是选项写错了。

`limits` 是这个工具存不了的部分：

- `video:embedded` 是文章里嵌的视频，`audio_not_saved` 是文章里的音频，`svg_text_skipped` 是画在图形里的字。
- `video:members_only` 是大会员或充电才能看的视频，`video:login_required` 是要登录的视频。
- `part:2/10` 表示这是 10 集里的第 2 集，`thread:longer` 表示串文后面还有。
- `text:only_the_beginning` 表示微博全文没取到，只有开头。
- `article:` 开头表示 X 长文里有认不出的部分。

## 选项

| 选项 | 作用 |
| --- | --- |
| `--library 路径` | 资料库位置。也可以设环境变量 `YICHEN_ARCHIVE_HOME` |
| `--from 文件` | 从 UTF-8 文本文件读链接，每行一条。`-` 表示标准输入 |
| `--collection 名字` | 给这一批加标签。未指定时会读取清单中可选的 `# collection: 名字` |
| `--media all`、`images`、`none` | 存什么。以后想补视频，用 `all` 再跑一次 |
| `--transcribe whisper`、`stepfun` | 把视频里的话转成文字 |
| `--max-video MB` | 单个视频的大小上限，默认 500 |
| `--limit N`、`--minutes N` | 一次最多处理几条、几分钟，默认 30 条、8 分钟 |
| `--retry` | 打不开的、缺了没补上的，每条再给一次机会，正在歇着的平台也马上再问一次。清单长要跑几次时，每次都带上它。你自己删掉的视频也会重新下载 |
| `--preview` | 不联网，只看会做什么 |

退出码：0 是跑完了，具体看 `counts`。1 是一条都没存成。2 是没跑完或没开始，看 `error`，已经存好的都在。
