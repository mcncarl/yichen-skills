# yichen-skills

[English](./README.md) · 中文　|　[官网指南](https://yichen.ai/products/skills/) · [安装](#安装) · [使用授权](#使用授权)

逸尘为 Claude Code、Codex 等智能体整理的 **14 个独立 Skill 和 1 个 Codex 插件**。按任务选一个入口就能开始。只有关键词时用[统一搜索](./yichen-unified-search/README.zh.md)，已有文章或视频链接时用[内容归档](./yichen-content-archive/SKILL.md)，需要交叉核验多个来源时用[综合调研](./yichen-web-research/README.md)。

> 仅限个人学习、研究及非商业个人使用。商用须事先取得书面授权，详见 [LICENSE](./LICENSE)。

## 按任务选择

**想把多个平台的公开帖子和评论整理成表格或报告？** 用独立的 [Yichen Research](https://github.com/mcncarl/yichen-research-skill)，覆盖 16 个平台。已有 CSV 可先在本地分析。需要新数据时，先核对 [SocialBatchAPI 支持的动作](https://socialbatchapi.com/zh/docs/skill)和[计费方式](https://socialbatchapi.com/s/skills-readme)，确认范围与预算上限后再发起付费请求。不要上传私人聊天记录。

想核对不同来源的说法、形成有出处的结论，用下面的 `yichen-web-research`。两者可以独立使用。

### 搜索、归档与转写

| 想做什么 | Skill | 交付内容 |
| --- | --- | --- |
| 从关键词找资料 | [`yichen-unified-search`](./yichen-unified-search/README.zh.md) | 网页、AI 动态和各平台的候选链接、来源及覆盖缺口。 |
| 保存指定网页、文章或音视频 | [`yichen-content-archive`](./yichen-content-archive/SKILL.md) | 对已确认的目标读取正文、保存媒体或整理本地归档。抖音和小红书抓取器已内置。 |
| 导出自己的收藏 | [`yichen-bookmarks-export`](./yichen-bookmarks-export/README.md) | 经本次明确授权，导出小红书、抖音收藏或 X 书签链接。下载内容需另行指定。 |
| 转写本地录音或视频 | [`yichen-asr`](./yichen-asr/SKILL.md) | 按所选引擎生成文字、时间戳或字幕。支持本地 Whisper、豆包和另配的 Step 执行器。 |
| 比较多方说法并形成报告 | [`yichen-web-research`](./yichen-web-research/README.md) | 按需组合以上四项，逐条核对主张与原文，标出冲突和未核实部分。 |

### 微信、企业微信与 QQ

| 想做什么 | Skill | 适用范围 |
| --- | --- | --- |
| 查自己的聊天、收藏和朋友圈 | [`yichen-wechat-local-vault`](./yichen-wechat-local-vault/README.md) | 只处理已同步到电脑的本地数据。支持 macOS 和 [Windows](./yichen-wechat-local-vault/references/windows-live.md)，也可读取[离线快照](./yichen-wechat-local-vault/references/windows-snapshot.md)。 |
| 查企微历史消息和附件 | [`yichen-wecom-local-vault`](./yichen-wecom-local-vault/SKILL.md) | 在 macOS 上只读查询获授权的企业微信 5.x 本地快照。 |
| 管理企微文档、待办和会议 | [`yichen-wecom-operations`](./yichen-wecom-operations/README.md) | 使用企业已授权的官方 CLI。写入前核对目标和权限，不发送消息。 |
| 在 Mac 上准备第二个微信副本 | [`yichen-mac-wechat-dual-open`](./yichen-mac-wechat-dual-open/SKILL.md) | 用户自行打开副本。Agent 不启动或操控微信。 |
| 检索本地 QQ 聊天记录 | [`yichen-qq-local-vault`](./yichen-qq-local-vault/README.md) | 只读处理 macOS 新版 QQ（NTQQ）的本地数据。 |

### 公众号文章调研与归档

**读一篇公众号文章，保存 Markdown 和配图。** 把单篇公开链接交给 [`yichen-wechat-reader` 独立仓库](https://github.com/mcncarl/yichen-wechat-reader)里的阅读器，或使用[合集内的同名 Skill](./yichen-wechat-reader/README.md)。两处任选一个安装即可。个人非商业使用免费，无需登录或 API Key。阅读器不接受链接清单，也不采集整号历史。

```bash
npx skills add mcncarl/yichen-wechat-reader --skill yichen-wechat-reader
```

手上已有历史 JSON 时，仍可[离线统计发布批次、文章和原创数](./yichen-wechat-mp-batch-exporter/README.md#处理已导出的历史清单)。需要按账号整理或接入程序时，可按下面的使用场景选择。

| 批量使用方式 | 适合谁 | 下一步 |
| --- | --- | --- |
| 咨询买断本地 Skill | 希望在自己的 Mac 上按账号、日期归档历史文章的人 | [了解本地版与买断方式](https://yichen.ai/products/skills/wechat-archive/) |
| SocialBatchAPI 按量付费 | 想把文章读取、近期文章列表、评论或搜索接入程序的人 | [查看接口范围](https://socialbatchapi.com/zh/wechat-mp-api) · [预估用量](https://socialbatchapi.com/zh/docs/quote) |

两种方式可独立选择。已有 TradeWinds 本地版权益继续有效。免费工具不会使用 API 额度。

### 创作与智能体协作

| 想做什么 | Skill | 使用前留意 |
| --- | --- | --- |
| 把 Markdown 长文存为 X Articles 草稿 | [`x-article-draft-uploader`](./yichen-x-article-draft-uploader/README.md) | 支持封面、正文图和表格。只保存草稿，不发布。请按子目录说明安装固定版本。 |
| 搭建多个智能体共用的本地记忆库 | [`yichen-agent-memory`](./yichen-agent-memory/SKILL.md) | 通过 [Mote](https://github.com/mcncarl/Mote) 管理 Markdown 原文与检索索引。 |
| ChatGPT 网页调研与代码协作 | [`yichen-chatgpt`](./yichen-chatgpt/README.md) | 用 ChatGPT Pro 做联网调研、设计方案或审查代码。纯调研无需代码通道。审查需自行配置[只读运行环境](./yichen-chatgpt/references/setup.md)，由 Codex 修改和测试代码。 |

## 安装

使用 Skills CLI 时，第一条命令列出入口，第二条以统一搜索为例。安装其他普通 Skill 时，把名称换成表中对应项。

```bash
npx skills add mcncarl/yichen-skills --list
npx skills add mcncarl/yichen-skills --skill yichen-unified-search
```

安装后新开会话试一句「用 `$yichen-unified-search` 找近一周关于 AI 编程工具的公开资料，保留原文链接和日期，先不下载」。若未触发，检查当前客户端的 Skill 目录及 `SKILL.md` 中的 `name`。外部服务、账号和付费额度需自行配置。

- **完整调研流程**按[安装说明](./yichen-web-research/README.md#安装与首次使用)把调研入口和四个子 Skill 放在同一层。只配置任务需要的后端。
- **X 文章草稿**的目录名为 `yichen-x-article-draft-uploader`，安装名为 `x-article-draft-uploader`。请使用[固定版本安装说明](./yichen-x-article-draft-uploader/README.md#安装)中的 `x-article-draft-uploader-v1.0.1`。
- **Grok 插件** [`yichen-grok-consult`](./plugins/yichen-grok-consult/README.zh.md) 供 Codex 调用 Grok 搜索公开 X 帖子或征求第二意见。按插件说明配置 Grok CLI，再通过仓库自带的插件市场安装。

```bash
codex plugin marketplace add mcncarl/yichen-skills --ref main
codex plugin add yichen-grok-consult@yichen-skills
```

## 数据与权限

只处理本人或已获授权的数据。搜索结果和 AI 摘要需要回到原文核验。提交 Issue 时请先去除账号凭证、聊天内容、客户资料、设备路径和私人链接。聊天数据库、导出文件、私有配置和登录信息留在仓库外。

- 公共检索、个人收藏、外部上传和写入各自需要相应权限。不要绕过验证码、访问控制或平台限额。使用者需自行遵守对应服务的条款、隐私政策和当地法规。
- 搜索词与选定的公开链接会传给对应服务。使用云端转写前确认音视频可以上传，处理敏感录音可选择[本地 Whisper](./yichen-asr/references/providers.md)。
- Grok 请求会发给 xAI。Codex 与 ChatGPT 协作所需的私有运行环境、账号配置和会话数据不随仓库分发。

<details>
<summary>展开查看各个搜索服务接收的数据</summary>

搜索文本会发送给当前路由选中的后端。不要在搜索词中放入密码、Cookie、个人数据、商业机密或私有 URL。
当当前服务要求 API 或 OAuth 凭据时，凭据只会按该服务协议发送给该服务；适配器不会把凭据值放入候选输出，也不会将其持久化到本仓库。

| 路线 | 离开本机进程的数据 | 接收方与边界 |
|---|---|---|
| AI HOT | AI 动态发现词以及可选分类/日期条件 | AI HOT 公开 API；AI 生成摘要只是发现线索，不是已核验证据 |
| AnySearch | 普通、批量或垂直查询及参数；只在显式核验时发送已选当前候选 URL | AnySearch；短期候选回执及其签名材料只留在本机 |
| GitHub | 仓库搜索词；已配置时，`gh` 可使用其 GitHub API 凭据 | 仅 GitHub；命令强制 `--visibility public`，查询只作为位置参数，不返回私有仓库 |
| Firecrawl | 显式提供的公开站点 Map 种子 URL 或已选且已签名 AnySearch 候选 URL，以及协议 `Authorization` header 中的 Firecrawl API 凭据 | 仅 Firecrawl；不发送浏览器 Cookie、页面 actions 或自定义页面 header。适配器不输出、不持久化凭据。Scrape 设置 `storeInCache=false`；Map 不作缓存控制声明，两条路线都不承诺零数据保留 |
| 知乎 | 关键词查询或显式热榜请求；另行安装的运行时可从 Keychain 状态认证 | 通过另行安装的知乎 Open Platform CLI 兼容运行时发给知乎；本仓库不包含、也不独立核验该运行时、其凭据或私人账号命令 |
| 微博 | 公开关键词查询 | 先发给 `m.weibo.cn` 并使用仅驻留内存的临时匿名访客会话；只有访问门失败才允许一次有界 OpenCLI 回退并复用现有浏览器会话。Cookie 值不进入适配器命令、结果或日志 |
| YouTube | 关键词/频道标识以及公开搜索条件；配置 API Key 时，Key 会位于 Data API 请求 URL 中 | YouTube Data API 或 `yt-dlp` 访问的 YouTube 公开界面；适配器不输出、不持久化 Key，不下载媒体 |
| X Quick / Research | 为当前有界搜索生成的每个查询；Grok CLI 使用其账号 OAuth 凭据与 xAI 通信 | 通过官方 Grok CLI 的原生 `x_search` 发给 xAI；只有 Grok 明确额度耗尽时才允许匿名 FxTwitter，OpenCLI/xreach 默认禁用，只能在当前任务明确授权后开启 |
| 小红书/抖音公开搜索 | 请求的公开搜索词 | 通过有界只读 OpenCLI 复用浏览器会话发给对应平台；该授权不延伸到私人收藏或写操作 |

</details>

## 使用授权

[查看各项目授权与服务范围](https://yichen.ai/license/)。下列条款适用于本仓库的代码，包括对接 Mote 的 Skill。[Mote](https://github.com/mcncarl/Mote) 和 [Yichen Research](https://github.com/mcncarl/yichen-research-skill) 各自采用 MIT 许可。API 用量另计。

本仓库仅限个人学习和非商业个人工作流使用。凡涉及客户交付、付费产品或服务、公司内部部署、市场打包、课程打包及其他商业用途，均须事先取得作者明确的书面授权。

如需申请商业授权，请添加微信 `yichen10801`（验证信息备注 `商业授权`）或发邮件至 [gengdajin1101@gmail.com](mailto:gengdajin1101@gmail.com)（邮件主题注明 `商业授权`）。仅发送好友申请、邮件或咨询不代表已经获得授权；收到作者明确的书面授权后，方可商用。

加入逸尘的付费社群 **[TradeWinds](https://yichen.ai/products/tradewinds/)**，即可解锁本仓库所有 Skills 的商用授权，并与更多 05 后伙伴及已经拿到结果的大佬一起交流。社群价格请咨询逸尘（微信：`yichen10801` / 邮箱：[gengdajin1101@gmail.com](mailto:gengdajin1101@gmail.com)）；具体授权范围以书面授权为准，第三方组件仍遵循其原有许可证。

未经书面授权，请勿把本仓库或衍生内容重新包装、镜像或公开分发为技能合集、课程、市场商品或企业工具包。个人学习副本应保留 [LICENSE](./LICENSE)、[第三方声明](./THIRD_PARTY_NOTICES.md) 和[上游许可文件](./licenses/)。子目录附带的许可与第三方条款继续适用。

## 关于作者

作者：**逸尘**，06 年出生的连续创业者、法学生、渝客松发起人，持续做 AI 产品、内容和企业服务。

- 个人网站：[yichen.ai](https://yichen.ai/) · [关于我](https://yichen.ai/about/)
- 社交媒体：[X](https://x.com/gengdaJ) · [YouTube](https://www.youtube.com/@yichenai) · [抖音](https://v.douyin.com/diF63UgPZtI) · [小红书](https://xhslink.com/m/3eiF47bau17)
- 邮箱：[gengdajin1101@gmail.com](mailto:gengdajin1101@gmail.com)
- 微信：`yichen10801`；备用微信：`yichen365ai`（添加时请在验证信息中备注：`GitHub`）

个人介绍、产品与服务、联系方式以 [yichen.ai](https://yichen.ai/) 为准。

[源码与安装版维护](./docs/skill-maintenance.md)介绍如何只读比较两个版本，并保留私有配置。反馈问题时，请在 [Issues](https://github.com/mcncarl/yichen-skills/issues) 附上对应 Skill、系统版本、预期结果和已脱敏的复现步骤。

<details>
<summary>致谢与第三方来源</summary>

本仓库的 X Articles 草稿上传流程和 Markdown 解析思路，参考了以下项目：

- `wshuyi/x-article-publisher-skill`
  - 仓库：<https://github.com/wshuyi/x-article-publisher-skill>
  - 文档：<https://github.com/wshuyi/x-article-publisher-skill/blob/main/README_CN.md>
  - 许可：MIT

`yichen-wechat-local-vault` 的微信数据库解密方法参考了以下项目：

- `zhuyansen/wx-favorites-report`
  - 仓库：<https://github.com/zhuyansen/wx-favorites-report>
  - 作者：zhuyansen
  - 许可：MIT
  - 具体参考：frida hook `CCKeyDerivationPBKDF` 密钥提取方法和 SQLCipher 4 分页解密逻辑

`yichen-mac-wechat-dual-open` 的微信双开方法参考了：

- [@koffuxu](https://x.com/koffuxu) — 原始教程 (2026-04)：[Mac 微信双开最完美方案](https://x.com/koffuxu/status/2043110831584690427)
- [@MinLiBuilds](https://x.com/MinLiBuilds) — 独立验证 (2026-04)

`yichen-grok-consult` 的隔离 Grok Build 搜索设计参考了：

- [`sudoHG/codex-grok-search`](https://github.com/sudoHG/codex-grok-search) — MIT 许可的公开参考；本仓库未复制其源码

`yichen-bookmarks-export` 的 X 书签路线调用：

- [`afar1/fieldtheory-cli`](https://github.com/afar1/fieldtheory-cli) — MIT 许可的可选外部运行时；本仓库未打包 Field Theory 源码或二进制
- 所要求的 `graphql-only` 标识指用户自行维护的修改版，不是上游官方发布名称；该修改版未在本仓库分发

`yichen-wecom-operations` 调用用户另行安装的企业微信官方 CLI：

- [`WeComTeam/wecom-cli`](https://github.com/WecomTeam/wecom-cli) — MIT 许可的外部运行时；本仓库不打包上游源码、二进制、Bot 凭证或租户数据
- 本地图片上传需要用户另行提供、暴露 `doc +doc_upload_image` 的可选 helper；该本地扩展未在本仓库分发，也不表述为上游官方能力

`yichen-unified-search` 的 YouTube 搜索/筛选实现部分派生自：

- Joe Sun 的 [`joeseesun/yt-search-download`](https://github.com/joeseesun/yt-search-download) — MIT 许可；上游 copyright 和完整许可文本保留在 `licenses/joeseesun-yt-search-download-LICENSE.txt`
- 本仓库只改编公开搜索/筛选行为；本地适配器输出标准发现候选，不包含上游的下载、字幕或媒体提取工作流

知乎路线调用另行安装的知乎 Open Platform CLI 兼容运行时；本仓库不独立核验其厂商来源：

- 本仓库不分发知乎 CLI 源码或二进制，也不为该外部可执行文件授权
- 用户安装或使用前，必须识别该运行时的分发方，并查阅当前版本的许可和服务条款

详细说明见 [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md)。

本项目与 AI HOT、AnySearch、Firecrawl、知乎、微博、YouTube、Google、X、xAI、OpenAI、微信、腾讯、小红书、抖音或 Field Theory 上游无隶属、背书或合作关系。

</details>

## 支持这个项目

如果这些 Skills 对你有帮助，可以通过下面的微信赞赏码自愿请我喝杯咖啡。

<p align="center">
  <img src="./assets/wechat-reward-code.jpg" width="280" alt="逸尘的微信赞赏码">
</p>

赞赏完全自愿，不构成付费服务、技术支持、功能交付或响应时效承诺。
