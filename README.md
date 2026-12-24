# yichen-skills

English · [中文](./README.zh.md)　|　[Website guides](https://yichen.ai/en/skills/) · [Installation](#installation) · [License](#license)

**9 standalone skills and one Codex plugin** for creators and developers using Claude Code, Codex and other compatible agents. For research, start with [Yichen Research](https://github.com/mcncarl/yichen-research-skill). This collection includes four optional companions and tools for WeChat, WeCom, QQ, WeChat articles and writing.

> For personal learning, research and non-commercial personal use. Commercial use requires prior written permission. See the [license](./LICENSE).

## Choose a skill

### Research

[Yichen Research](https://github.com/mcncarl/yichen-research-skill) is a separate open-source project under the MIT license. Give it a topic, a brand, a company or an account. It finds real posts and comments on 16 platforms, including TikTok, Reddit, Xiaohongshu and Douyin, looks up market data such as competitor prices, financial reports and industry reports, and writes a research report with links to the original posts. Use it to look for business opportunities, research an investment, get the background on a product, see how people feel about a brand or find topics to write about.

It also looks up accounts and trends, and reads the text of public posts on WeChat, X and Weibo.

```bash
npx skills add mcncarl/yichen-research-skill
```

When public sources fall short, check [supported actions](https://socialbatchapi.com/docs/skill) and [pricing](https://socialbatchapi.com/s/skills-readme-en), then confirm the scope and spending limit before any paid request. Never upload private chat data.

### Companions for Research

Install any of the four companions separately as needed. Research works without them. The [collection license](./LICENSE) allows free personal, non-commercial use of these companions. Commercial use, including internal business operations and client work, requires prior written permission.

| Task | Install | Result |
| --- | --- | --- |
| Save public links in a local library | [`yichen-content-archive`](./yichen-content-archive/SKILL.md) | Saves publicly accessible text, images or videos from 10 platforms without logging in. Skips duplicates, fills gaps and searches saved content locally. |
| Export your bookmarks | [`yichen-bookmarks-export`](./yichen-bookmarks-export/README.en.md) | Turns your own Douyin favorites, Xiaohongshu favorites or X bookmarks into a list of links, in the browser you are signed in to. You name the platform each time. Read-only, no downloads. Content Archive can save what the list points to. |
| Transcribe a recording or video | [`yichen-asr`](./yichen-asr/SKILL.md) | Text, timestamps or subtitles depending on the engine. Supports local Whisper, Doubao and separately configured Step executors. Content Archive can invoke Whisper or StepFun on request. |
| Search X with your own Grok account | [`yichen-grok-consult`](./plugins/yichen-grok-consult/README.md) plugin | Off by default. It searches only when you ask for Grok by name, and can also give a second opinion. Research disables Grok X search in `--commercial` mode. |

**To keep your favorites together with their content, one install is enough.** The [standalone Content Archive](https://github.com/mcncarl/yichen-content-archive) exports your favorites, saves what they point to and searches it, so you can skip the first two companions above. It has the same name as the one in this collection and replaces it. A library you already have keeps working.

```bash
npx skills add mcncarl/yichen-content-archive
```

### WeChat, WeCom and QQ

| Task | Skill | Scope |
| --- | --- | --- |
| Find your chats, Favorites and Moments | [`yichen-wechat-local-vault`](./yichen-wechat-local-vault/README.md) | Covers data already synced to your computer. Supports macOS, [Windows](./yichen-wechat-local-vault/references/windows-live.md) and [offline snapshots](./yichen-wechat-local-vault/references/windows-snapshot.md). |
| Look up WeCom messages and attachments | [`yichen-wecom-local-vault`](./yichen-wecom-local-vault/SKILL.md) | Read-only queries against authorized local WeCom 5.x snapshots on macOS. |
| Search local QQ chats | [`yichen-qq-local-vault`](./yichen-qq-local-vault/README.md) | Read-only access to local macOS NTQQ data. |

### WeChat article research and archiving

**Read one public WeChat article and save Markdown with images.** Install [`yichen-wechat-reader`](https://github.com/mcncarl/yichen-wechat-reader) or use the [same skill in this collection](./yichen-wechat-reader/README.en.md). You only need one copy. Personal, non-commercial use is free. No login or API key is required. For a list of links, use `archive.py save --from links.txt` in [Content Archive](./yichen-content-archive/SKILL.md). Neither one enumerates account history.

```bash
npx skills add mcncarl/yichen-wechat-reader --skill yichen-wechat-reader
```

For account archiving or API integration, compare the options below.

| Bulk option | Best for | Next step |
| --- | --- | --- |
| Ask about a one-time local license | Archiving an account's history by date on your own Mac | [Ask about the local edition](https://yichen.ai/en/products/skills/wechat-archive/) |
| Pay-as-you-go SocialBatchAPI | Connecting article lookups, recent posts, comments or search to an app | [Check API coverage](https://socialbatchapi.com/wechat-mp-api) · [Estimate usage](https://socialbatchapi.com/docs/quote) |

Each option is independent. Existing TradeWinds access continues. The free reader never spends API credits.

### Publishing and agent collaboration

| Task | Skill | Before you start |
| --- | --- | --- |
| Save Markdown as an X Articles draft | [`x-article-draft-uploader`](./yichen-x-article-draft-uploader/README.md) | Supports covers, inline images and tables. Saves drafts only. Follow the pinned installation instructions. |
| Share local memory across agents | [`yichen-agent-memory`](./yichen-agent-memory/SKILL.md) | Uses [Mote](https://github.com/mcncarl/Mote) to manage Markdown records and search indexes. |

## Installation

The first command lists every skill. The second installs the WeChat article reader as an example. Substitute another skill name from the tables to install it instead.

```bash
npx skills add mcncarl/yichen-skills --list
npx skills add mcncarl/yichen-skills --skill yichen-wechat-reader
```

Open a fresh session, paste a public WeChat article link and say “Use `$yichen-wechat-reader` to save this article as Markdown with its images.” If the skill does not load, check the client's active skills folder and the `name` in `SKILL.md`. External services, accounts and paid quotas require separate setup.

- **X Articles drafts.** The folder is `yichen-x-article-draft-uploader` and the install name is `x-article-draft-uploader`. Follow the [pinned instructions](./yichen-x-article-draft-uploader/README.md#安装) for `x-article-draft-uploader-v1.0.1`.
- **Grok plugin.** [`yichen-grok-consult`](./plugins/yichen-grok-consult/README.md) lets Codex ask Grok for a second opinion, or search public X posts when you request Grok by name. Set up the Grok CLI as described in the plugin guide, then install via the included marketplace.

```bash
codex plugin marketplace add mcncarl/yichen-skills --ref main
codex plugin add yichen-grok-consult@yichen-skills
```

<details>
<summary>Where earlier entries went</summary>

The collection was consolidated in December 2026. Installed copies keep working but receive no updates. The old code stays available at commit [`31d1ae1`](https://github.com/mcncarl/yichen-skills/tree/31d1ae11ce5435a132784884ff7d3cb978f72160).

| Earlier entry | Use now |
| --- | --- |
| `yichen-unified-search` | [Yichen Research](https://github.com/mcncarl/yichen-research-skill) for social platforms. Your agent's own search for ordinary web pages. The upstream [`aihot`](https://github.com/KKKKhazix/khazix-skills) skill for AI HOT |
| Saving originals from WeChat, X, Weibo and Bilibili | [`yichen-content-archive`](./yichen-content-archive/SKILL.md) accepts a public link or a text file of links |
| `yichen-wechat-mp-batch-exporter` | [`yichen-wechat-reader`](https://github.com/mcncarl/yichen-wechat-reader) for one article, or the [local edition](https://yichen.ai/en/products/skills/wechat-archive/) for account archives |
| `yichen-web-research` | Yichen Research |
| `yichen-chatgpt`, `yichen-mac-wechat-dual-open`, `yichen-wecom-operations` | No longer maintained |

</details>

## Data and permissions

Use only data you own or have permission to access. Check search results and AI summaries against their original sources. Keep chat databases, exports, private configuration and login details outside the repository. Redact account details, chat content, customer data, device paths and private links before filing an issue.

- Public search, access to private collections, external uploads and writes each require appropriate permission. Respect access controls, CAPTCHAs, rate limits, service terms, privacy policies and applicable laws.
- Search terms and selected public URLs go to the chosen service. Confirm that you may upload media before using cloud transcription. For sensitive recordings, consider [local Whisper](./yichen-asr/references/providers.md).
- The plugin sends a search query to xAI, using your Grok quota, only when you ask for Grok by name for that search. Ordinary X searches never enable it.

<details>
<summary>What each feature sends, and to whom</summary>

Do not place passwords, cookies, personal data, confidential business information or private URLs in a query or link. Research documents its own data flows in its repository.

| Feature | Data that leaves your computer | Recipient and boundary |
|---|---|---|
| Content Archive | Selected public links and requests for related media | The platform, its media servers, and the download networks the platform itself hands pictures and videos on to. FxTwitter sees which X posts are read. Archiving uses no login. |
| Bookmark export | The requests that the favorites page you named makes itself while it is scrolled | Douyin, Xiaohongshu or X. The script only notes the links on the page. It sends nothing itself and reads no login details. The list stays on your computer. |
| Cloud transcription | The audio file, title and hotwords | The provider you choose. The Volcengine (Doubao) route first uploads the file to your own storage bucket with public read access, so do not use it for sensitive recordings. Local Whisper uploads nothing |
| Grok search on X | The public query for this request | xAI. Used on its own, the plugin falls back to anonymous FxTwitter only after an explicit quota error. OpenCLI and xreach need separate approval for the current task |

</details>

## License

[Compare licenses and paid services](https://yichen.ai/en/license/). The terms below govern the code in this repository, including the Mote integration. [Mote](https://github.com/mcncarl/Mote) and [Yichen Research](https://github.com/mcncarl/yichen-research-skill) have their own MIT licenses. API usage is billed separately.

This repository is available only for personal learning and non-commercial personal use. Commercial use—including client delivery, paid products or services, internal company deployment, marketplace packaging, and course bundling—requires the author's prior explicit written authorization.

To request commercial authorization, contact me by email at [gengdajin1101@gmail.com](mailto:gengdajin1101@gmail.com) (subject: `Commercial Authorization`) or on WeChat at `yichen10801` (include `Commercial Authorization` in the verification message). Sending an email or contact request does not itself grant permission; commercial use is allowed only after you receive explicit written authorization.

Join **[TradeWinds](https://yichen.ai/en/products/tradewinds/)**, Yichen’s paid community, to unlock commercial authorization for all Skills in this repository and connect with more peers born in 2005 or later and experienced practitioners with proven results. Contact Yichen by email ([gengdajin1101@gmail.com](mailto:gengdajin1101@gmail.com)) or WeChat (`yichen10801`) for membership pricing. The specific scope is subject to written authorization; third-party components remain governed by their original licenses.

Public redistribution, mirroring or repackaging as a skill collection, course, marketplace item or company toolkit requires written permission. Retain the [license](./LICENSE), [third-party notices](./THIRD_PARTY_NOTICES.md) and [upstream licenses](./licenses/) in personal study copies. Component licenses and third-party terms still apply.

## Maintainer

Created and maintained by **逸尘 (Yichen)**, a serial entrepreneur born in 2006, law student, and founder of Yu Hackathon (渝客松), working on AI products, content, and services for businesses.

- Personal website: [yichen.ai](https://yichen.ai/) · [About me](https://yichen.ai/en/about/)
- Social media: [X](https://x.com/gengdaJ) · [YouTube](https://www.youtube.com/@yichenai) · [Douyin](https://v.douyin.com/diF63UgPZtI) · [Xiaohongshu](https://xhslink.com/m/3eiF47bau17)
- Email: [gengdajin1101@gmail.com](mailto:gengdajin1101@gmail.com)
- WeChat: `yichen10801`; backup: `yichen365ai` (please include `GitHub` in the verification message)

See [yichen.ai](https://yichen.ai/) for current personal information, products, services, and contact details.

The [maintenance guide](./docs/skill-maintenance.md) explains how to compare published and installed versions without overwriting private settings. To [report a problem](https://github.com/mcncarl/yichen-skills/issues), include the skill name, operating system version, expected behavior and sanitized steps to reproduce it.

<details>
<summary>Acknowledgments and third-party sources</summary>

Parts of the X Articles draft workflow and Markdown parsing approach are adapted with references to:

- `wshuyi/x-article-publisher-skill`
  - Repo: <https://github.com/wshuyi/x-article-publisher-skill>
  - Docs: <https://github.com/wshuyi/x-article-publisher-skill/blob/main/README_CN.md>
  - License: MIT

The WeChat database decryption approach in `yichen-wechat-local-vault` is adapted from:

- `zhuyansen/wx-favorites-report`
  - Repo: <https://github.com/zhuyansen/wx-favorites-report>
  - Author: zhuyansen
  - License: MIT
  - Specifically: the frida hook method for `CCKeyDerivationPBKDF` key extraction and SQLCipher 4 page-level decryption logic

The isolated Grok Build search design in `yichen-grok-consult` was informed by:

- [`sudoHG/codex-grok-search`](https://github.com/sudoHG/codex-grok-search) — MIT-licensed public reference; no source code is vendored here

See [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md) for details.

This project has no affiliation with or endorsement from the platforms and upstream projects mentioned above.

</details>

## Support This Project

If these Skills are useful to you, you can voluntarily buy me a coffee through
the WeChat appreciation code below.

<p align="center">
  <img src="./assets/wechat-reward-code.jpg" width="280" alt="Yichen's WeChat appreciation code">
</p>

Appreciation is entirely voluntary. It does not create a paid-service,
technical-support, feature-delivery, or response-time commitment.
