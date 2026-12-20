# yichen-skills

English · [中文](./README.zh.md)　|　[Website guides](https://yichen.ai/en/skills/) · [Installation](#installation) · [License](#license)

**14 standalone skills and one Codex plugin** for creators and developers using Claude Code, Codex and other compatible agents. Start with [search](./yichen-unified-search/README.md) for a topic, [archive](./yichen-content-archive/SKILL.md) for a link you already have, or [research](./yichen-web-research/README.md) to compare claims across sources.

> For personal learning, research and non-commercial personal use. Commercial use requires prior written permission. See the [license](./LICENSE).

## Choose a skill

**Need a CSV or report from public social posts and comments?** Start with [Yichen Research](https://github.com/mcncarl/yichen-research-skill), a separate MIT project for 16 platforms. Analyze a CSV locally first. For new public data, check [supported actions](https://socialbatchapi.com/docs/skill) and [pricing](https://socialbatchapi.com/s/skills-readme-en), then confirm the scope and spending limit before any paid request. Never upload private chat data.

For an open-ended question with conflicting sources, choose `yichen-web-research` below. Neither workflow requires the other.

### Search, archiving and transcription

| Task | Skill | Result |
| --- | --- | --- |
| Find sources by keyword | [`yichen-unified-search`](./yichen-unified-search/README.md) | Candidate links, source details and coverage gaps across the web, AI news and social platforms. |
| Save selected pages, articles or media | [`yichen-content-archive`](./yichen-content-archive/SKILL.md) | Text, downloaded media or a local archive of approved targets. Includes Douyin and Xiaohongshu support. |
| Export your bookmarks | [`yichen-bookmarks-export`](./yichen-bookmarks-export/README.md) | Links from Xiaohongshu, Douyin or X after explicit permission for this task. Downloads require a separate request. |
| Transcribe a local recording or video | [`yichen-asr`](./yichen-asr/SKILL.md) | Text, timestamps or subtitles depending on the engine. Supports local Whisper, Doubao and separately configured Step executors. |
| Compare evidence and write a report | [`yichen-web-research`](./yichen-web-research/README.md) | Combines the four tools above as needed, checks claims against original sources and flags disagreements or missing evidence. |

### WeChat, WeCom and QQ

| Task | Skill | Scope |
| --- | --- | --- |
| Find your chats, Favorites and Moments | [`yichen-wechat-local-vault`](./yichen-wechat-local-vault/README.md) | Covers data already synced to your computer. Supports macOS, [Windows](./yichen-wechat-local-vault/references/windows-live.md) and [offline snapshots](./yichen-wechat-local-vault/references/windows-snapshot.md). |
| Look up WeCom messages and attachments | [`yichen-wecom-local-vault`](./yichen-wecom-local-vault/SKILL.md) | Read-only queries against authorized local WeCom 5.x snapshots on macOS. |
| Manage WeCom documents, tasks and meetings | [`yichen-wecom-operations`](./yichen-wecom-operations/README.md) | Uses the official CLI with your organization's permissions. Checks targets before writes and never sends messages. |
| Prepare a second copy of WeChat on Mac | [`yichen-mac-wechat-dual-open`](./yichen-mac-wechat-dual-open/SKILL.md) | You open the copy yourself. The agent never launches or controls WeChat. |
| Search local QQ chats | [`yichen-qq-local-vault`](./yichen-qq-local-vault/README.md) | Read-only access to local macOS NTQQ data. |

### WeChat article research and archiving

**Read one public WeChat article and save Markdown with images.** Install [`yichen-wechat-reader`](https://github.com/mcncarl/yichen-wechat-reader) or use the [same skill in this collection](./yichen-wechat-reader/README.en.md). You only need one copy. Personal, non-commercial use is free. No login or API key is required. The reader accepts one link at a time and does not import lists or enumerate account history.

```bash
npx skills add mcncarl/yichen-wechat-reader --skill yichen-wechat-reader
```

Already have a history JSON file? [Count publication groups, articles and originals offline](./yichen-wechat-mp-batch-exporter/references/output-schema.md). For account archiving or API integration, compare the options below.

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
| ChatGPT Research & Code Collaboration | [`yichen-chatgpt`](./yichen-chatgpt/README.md) | Use ChatGPT Pro for web research, planning and review. Research needs no code tunnel. For code review, supply a [read-only runtime](./yichen-chatgpt/references/setup.md). Codex edits and tests locally. |

## Installation

With the Skills CLI, list the available skills first. The second command installs unified search as an example. Substitute a different skill name from the tables to install it instead.

```bash
npx skills add mcncarl/yichen-skills --list
npx skills add mcncarl/yichen-skills --skill yichen-unified-search
```

Open a fresh session and try “Use `$yichen-unified-search` to find public sources on AI coding tools from the last week. Include original links and dates. Skip downloads.” If the skill does not load, check the client's active skills folder and the `name` in `SKILL.md`. External services, accounts and paid quotas require separate setup.

- **Full research workflow.** Keep the research coordinator and its four companion skills side by side as described in the [setup guide](./yichen-web-research/README.md#安装与首次使用). Configure only the services your task needs.
- **X Articles drafts.** The folder is `yichen-x-article-draft-uploader` and the install name is `x-article-draft-uploader`. Follow the [pinned instructions](./yichen-x-article-draft-uploader/README.md#安装) for `x-article-draft-uploader-v1.0.1`.
- **Grok plugin.** [`yichen-grok-consult`](./plugins/yichen-grok-consult/README.md) lets Codex search public X posts or ask Grok for a second opinion. Set up the Grok CLI as described in the plugin guide, then install via the included marketplace.

```bash
codex plugin marketplace add mcncarl/yichen-skills --ref main
codex plugin add yichen-grok-consult@yichen-skills
```

## Data and permissions

Use only data you own or have permission to access. Check search results and AI summaries against their original sources. Keep chat databases, exports, private configuration and login details outside the repository. Redact account details, chat content, customer data, device paths and private links before filing an issue.

- Public search, access to private collections, external uploads and writes each require appropriate permission. Respect access controls, CAPTCHAs, rate limits, service terms, privacy policies and applicable laws.
- Search terms and selected public URLs go to the chosen service. Confirm that you may upload media before using cloud transcription. For sensitive recordings, consider [local Whisper](./yichen-asr/references/providers.md).
- Grok requests go to xAI. The repository excludes private runtimes, account settings and session data for the Codex and ChatGPT workflow.

<details>
<summary>What each search service receives</summary>

Search text is sent to the backend selected for that route. Do not place passwords, cookies, personal data, confidential business information, or private URLs in a search query.
When a selected service requires an API or OAuth credential, that credential is sent only to that service according to its protocol; the adapters do not include credential values in candidate output or persist them in this repository.

| Route | Data sent outside the local process | Recipient and boundary |
|---|---|---|
| AI HOT | AI discovery terms plus optional category/date filters | AI HOT public API; generated summaries are discovery hints, not verified evidence |
| AnySearch | General, batch, or vertical queries and parameters; a selected current candidate URL only when verification is explicitly requested | AnySearch; the short-lived candidate receipt and its signing secret stay local |
| GitHub | A repository-search query; a configured `gh` credential may be used for GitHub API access | GitHub only; the command forces `--visibility public`, treats the query as a positional argument, and never returns private repositories |
| Firecrawl | An explicitly supplied public site-map seed URL or selected signed AnySearch candidate URL, plus the Firecrawl API credential in the protocol `Authorization` header | Firecrawl only; no browser cookies, page actions, or custom page headers are sent. The adapter does not output or persist the credential. Scrape sets `storeInCache=false`; Map makes no cache-control claim, and neither route claims zero data retention |
| Zhihu | A keyword query or explicit hot-list request; the separately installed runtime may authenticate from its Keychain state | Zhihu through a separately installed Open Platform CLI-compatible runtime; this repository does not include or independently verify that runtime, its credential, or private-account commands |
| Weibo | A public keyword query | `m.weibo.cn` first with a temporary in-memory anonymous visitor session; only an access-gate failure permits one bounded OpenCLI fallback using the existing browser session. Cookie values do not enter adapter commands, results, or logs |
| YouTube | A keyword/channel identifier and public search filters; when configured, the API key is sent in the Data API request URL | YouTube Data API or the public YouTube interface through `yt-dlp`; the adapter does not output or persist the key, and no media download occurs |
| X Quick / Research | Each query generated for the requested bounded search; the Grok CLI uses its account OAuth credential with xAI | xAI through the official Grok CLI and native `x_search`; only explicit Grok quota exhaustion permits anonymous FxTwitter, while OpenCLI/xreach remain blocked unless explicitly authorized for the current task |
| Xiaohongshu / Douyin public search | The requested public search term | The selected platform through bounded read-only OpenCLI browser-session reuse; no authorization is inherited for private collections or write actions |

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

The WeChat dual-open method in `yichen-mac-wechat-dual-open` is based on:

- [@koffuxu](https://x.com/koffuxu) — original tutorial (2026-04): [Mac 微信双开最完美方案](https://x.com/koffuxu/status/2043110831584690427)
- [@MinLiBuilds](https://x.com/MinLiBuilds) — independent confirmation (2026-04)

The isolated Grok Build search design in `yichen-grok-consult` was informed by:

- [`sudoHG/codex-grok-search`](https://github.com/sudoHG/codex-grok-search) — MIT-licensed public reference; no source code is vendored here

The X bookmark route in `yichen-bookmarks-export` calls:

- [`afar1/fieldtheory-cli`](https://github.com/afar1/fieldtheory-cli) — MIT-licensed optional external runtime; no Field Theory source or binary is vendored here
- The required `graphql-only` marker refers to a user-maintained modified build, not an official upstream release name; that build is not distributed by this repository

`yichen-wecom-operations` calls the separately installed official WeCom CLI:

- [`WeComTeam/wecom-cli`](https://github.com/WecomTeam/wecom-cli) — MIT-licensed external runtime; no upstream source, binary, Bot credential, or tenant data is vendored here
- Local-image upload requires an optional user-provided helper exposing `doc +doc_upload_image`; that local extension is not distributed here or represented as an upstream feature

The YouTube search/filter implementation in `yichen-unified-search` is derived in part from:

- [`joeseesun/yt-search-download`](https://github.com/joeseesun/yt-search-download) by Joe Sun — MIT-licensed; the upstream copyright and full license text are preserved in `licenses/joeseesun-yt-search-download-LICENSE.txt`
- Only the public search/filter behavior is adapted. This repository's adapter emits normalized discovery candidates and does not include the upstream download, subtitle, or media-extraction workflow

The Zhihu route invokes a separately installed Zhihu Open Platform CLI-compatible runtime whose vendor provenance is not independently verified by this repository:

- No Zhihu CLI source or binary is distributed in this repository, and this repository does not grant rights to that external executable
- Users must identify the runtime's distributor and review its version-specific license and service terms before installing or using it

See [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md) for details.

This project is not affiliated with, endorsed by, or sponsored by AI HOT, AnySearch, Firecrawl, Zhihu, Weibo, YouTube, Google, X, xAI, OpenAI, WeChat, Tencent, Xiaohongshu, Douyin, or Field Theory.

</details>

## Support This Project

If these Skills are useful to you, you can voluntarily buy me a coffee through
the WeChat appreciation code below.

<p align="center">
  <img src="./assets/wechat-reward-code.jpg" width="280" alt="Yichen's WeChat appreciation code">
</p>

Appreciation is entirely voluntary. It does not create a paid-service,
technical-support, feature-delivery, or response-time commitment.
