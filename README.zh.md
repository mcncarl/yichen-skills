# yichen-skills

[English](./README.md) · 中文　|　[官网指南](https://yichen.ai/products/skills/) · [安装](#安装) · [使用授权](#使用授权)

逸尘为 Claude Code、Codex 等智能体整理的 **9 个独立 Skill 和 1 个 Codex 插件**。做调研，先装 [Yichen Research](https://github.com/mcncarl/yichen-research-skill)。这里提供四个可选配件，以及微信、企微、QQ、公众号和写作工具。

> 仅限个人学习、研究及非商业个人使用。商用须事先取得书面授权，详见 [LICENSE](./LICENSE)。

## 按任务选择

### 做调研

[Yichen Research](https://github.com/mcncarl/yichen-research-skill) 是一个独立的开源项目，采用 MIT 许可。你给它一个话题、品牌、公司或者账号，它会去小红书、抖音、公众号、TikTok、Reddit 等 16 个平台找真实的帖子和评论，再查竞品价格、公司财报、行业报告这些市场数据，写成一份带原文链接的调研报告。找商业机会、做投资研究、了解一个产品的背景、看品牌舆情、找选题，都能用它。

它还能查账号和热榜，读取公众号、X 和微博等公开内容的正文。

```bash
npx skills add mcncarl/yichen-research-skill
```

公开来源拿不到时，可核对 [SocialBatchAPI 支持的动作](https://socialbatchapi.com/zh/docs/skill)和[计费方式](https://socialbatchapi.com/s/skills-readme)，确认范围与预算上限后再发起付费请求。不要上传私人聊天记录。

### 配合 Research 使用

以下四个配件按需单独安装。Research 无需安装配件即可调研。配件适用[本仓库许可](./LICENSE)，个人非商业使用免费，公司内部经营、客户交付等商用须事先取得书面授权。

| 想做什么 | 安装 | 交付内容 |
| --- | --- | --- |
| 把公开链接存到本地资料库 | [`yichen-content-archive`](./yichen-content-archive/SKILL.md) | 按链接保存 10 个平台可公开读取的正文、图片或视频，自动去重、补缺，支持本地检索。无需登录。 |
| 导出自己的收藏 | [`yichen-bookmarks-export`](./yichen-bookmarks-export/README.md) | 在你自己登录的浏览器里，把抖音收藏、小红书收藏或 X 书签整理成链接清单。每次都要你点名平台，只读，不下载。要保存内容时，把清单交给内容归档配件。 |
| 转写录音或视频 | [`yichen-asr`](./yichen-asr/SKILL.md) | 按所选引擎生成文字、时间戳或字幕。支持本地 Whisper、豆包和另配的 Step 执行器。内容归档可按需调用 Whisper 或 StepFun。 |
| 用自己的 Grok 账号搜 X | [`yichen-grok-consult`](./plugins/yichen-grok-consult/README.zh.md) 插件 | 默认关闭，点名用 Grok 时才搜索。也可以让 Grok 给第二意见。Research 的 `--commercial` 模式禁用 Grok 搜 X。 |

**想把收藏连内容一起存下来，装一个就够。** [内容归档独立版](https://github.com/mcncarl/yichen-content-archive)把导出收藏、保存内容和搜索放在了一起，不用再装上表的前两个。它和合集里的内容归档同名，装上会直接替换，以前存的资料库接着用。

```bash
npx skills add mcncarl/yichen-content-archive
```

### 微信、企业微信与 QQ

| 想做什么 | Skill | 适用范围 |
| --- | --- | --- |
| 查自己的聊天、收藏和朋友圈 | [`yichen-wechat-local-vault`](./yichen-wechat-local-vault/README.md) | 只处理已同步到电脑的本地数据。支持 macOS 和 [Windows](./yichen-wechat-local-vault/references/windows-live.md)，也可读取[离线快照](./yichen-wechat-local-vault/references/windows-snapshot.md)。 |
| 查企微历史消息和附件 | [`yichen-wecom-local-vault`](./yichen-wecom-local-vault/SKILL.md) | 在 macOS 上只读查询获授权的企业微信 5.x 本地快照。 |
| 检索本地 QQ 聊天记录 | [`yichen-qq-local-vault`](./yichen-qq-local-vault/README.md) | 只读处理 macOS 新版 QQ（NTQQ）的本地数据。 |

### 公众号文章调研与归档

**读一篇公众号文章，保存 Markdown 和配图。** 把单篇公开链接交给 [`yichen-wechat-reader` 独立仓库](https://github.com/mcncarl/yichen-wechat-reader)里的阅读器，或使用[合集内的同名 Skill](./yichen-wechat-reader/README.md)。两处任选一个安装即可。个人非商业使用免费，无需登录或 API Key。已有一批链接时，可交给[内容归档](./yichen-content-archive/SKILL.md)的 `archive.py save --from links.txt`。两者都不采集整号历史。

```bash
npx skills add mcncarl/yichen-wechat-reader --skill yichen-wechat-reader
```

需要按账号整理或接入程序时，可按下面的使用场景选择。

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

## 安装

第一条命令列出全部入口，第二条以公众号单篇阅读器为例。安装其他 Skill 时，把名称换成表中对应项。

```bash
npx skills add mcncarl/yichen-skills --list
npx skills add mcncarl/yichen-skills --skill yichen-wechat-reader
```

安装后新开会话，给一条公开的公众号文章链接，说「用 `$yichen-wechat-reader` 把这篇存成 Markdown 和配图」。若未触发，检查当前客户端的 Skill 目录及 `SKILL.md` 中的 `name`。外部服务、账号和付费额度需自行配置。

- **X 文章草稿**的目录名为 `yichen-x-article-draft-uploader`，安装名为 `x-article-draft-uploader`。请使用[固定版本安装说明](./yichen-x-article-draft-uploader/README.md#安装)中的 `x-article-draft-uploader-v1.0.1`。
- **Grok 插件** [`yichen-grok-consult`](./plugins/yichen-grok-consult/README.zh.md) 供 Codex 征求 Grok 的第二意见，或在你点名时用它搜索公开 X 帖子。按插件说明配置 Grok CLI，再通过仓库自带的插件市场安装。

```bash
codex plugin marketplace add mcncarl/yichen-skills --ref main
codex plugin add yichen-grok-consult@yichen-skills
```

<details>
<summary>以前装过的入口去哪了</summary>

2026 年 12 月做了一次合并。已安装的旧版可以继续使用，但不再更新。旧代码保留在提交 [`31d1ae1`](https://github.com/mcncarl/yichen-skills/tree/31d1ae11ce5435a132784884ff7d3cb978f72160)。

| 旧入口 | 现在用什么 |
| --- | --- |
| `yichen-unified-search` | 社媒搜索用 [Yichen Research](https://github.com/mcncarl/yichen-research-skill)。普通网页用智能体自带的搜索。AI HOT 用它自己的 [`aihot`](https://github.com/KKKKhazix/khazix-skills) |
| 公众号、X、微博和 B 站等原文的本地保存 | [`yichen-content-archive`](./yichen-content-archive/SKILL.md) 读取单条公开链接或链接清单 |
| `yichen-wechat-mp-batch-exporter` | [`yichen-wechat-reader`](https://github.com/mcncarl/yichen-wechat-reader) 读单篇，[本地版](https://yichen.ai/products/skills/wechat-archive/)按账号归档 |
| `yichen-web-research` | Yichen Research |
| `yichen-chatgpt`、`yichen-mac-wechat-dual-open`、`yichen-wecom-operations` | 已停止维护 |

</details>

## 数据与权限

只处理本人或已获授权的数据。搜索结果和 AI 摘要需要回到原文核验。提交 Issue 时请先去除账号凭证、聊天内容、客户资料、设备路径和私人链接。聊天数据库、导出文件、私有配置和登录信息留在仓库外。

- 公共检索、个人收藏、外部上传和写入各自需要相应权限。不要绕过验证码、访问控制或平台限额。使用者需自行遵守对应服务的条款、隐私政策和当地法规。
- 搜索词与选定的公开链接会传给对应服务。使用云端转写前确认音视频可以上传，处理敏感录音可选择[本地 Whisper](./yichen-asr/references/providers.md)。
- 只有你本次点名用 Grok 搜 X，插件才会把检索词发给 xAI，并使用你的 Grok 额度。普通 X 搜索不会启用它。

<details>
<summary>展开查看各项功能会把什么发给谁</summary>

不要在检索词或链接里放密码、Cookie、个人数据、商业机密或私有地址。Research 的数据说明见它自己的仓库。

| 功能 | 离开本机的数据 | 接收方与边界 |
|---|---|---|
| 内容归档 | 选定的公开链接及对应媒体请求 | 对应平台及其媒体服务器，以及平台自己把图片、视频转交过去的下载网络。X 帖子经过 FxTwitter，它能看到所读取的帖子。归档不使用你的登录态 |
| 收藏导出 | 你点名的那个收藏页，往下滚动时它自己发出的加载请求 | 抖音、小红书或 X。脚本只记下页面上的链接，自己不发送数据，也不读取登录信息。清单存在你的电脑上 |
| 云端转写 | 音频文件和标题、热词 | 你选定的 StepFun 或火山引擎。火山引擎（豆包）会先把文件传到你自己的云存储并设为公开可读，敏感录音不要用。本地 Whisper 不上传 |
| Grok 搜 X | 本次公开检索词 | xAI。单独使用插件且额度明确耗尽时，会改用匿名 FxTwitter。OpenCLI 和 xreach 须针对当前任务另行授权 |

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

`yichen-grok-consult` 的隔离 Grok Build 搜索设计参考了：

- [`sudoHG/codex-grok-search`](https://github.com/sudoHG/codex-grok-search) — MIT 许可的公开参考；本仓库未复制其源码

详细说明见 [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md)。

本项目与以上平台及上游项目无隶属、背书或合作关系。

</details>

## 支持这个项目

如果这些 Skills 对你有帮助，可以通过下面的微信赞赏码自愿请我喝杯咖啡。

<p align="center">
  <img src="./assets/wechat-reward-code.jpg" width="280" alt="逸尘的微信赞赏码">
</p>

赞赏完全自愿，不构成付费服务、技术支持、功能交付或响应时效承诺。
