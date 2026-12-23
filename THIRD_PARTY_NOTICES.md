# THIRD_PARTY_NOTICES

Last updated: 2026-12-23

This repository references and adapts ideas/workflows from external projects.

The [Content Archive notices](./yichen-content-archive/THIRD_PARTY_NOTICES.md) include the original MIT license for portions shared with Yichen Research. The [collection license](./LICENSE) governs use of the companion as a whole.

## 1) wshuyi/x-article-publisher-skill

- Upstream: https://github.com/wshuyi/x-article-publisher-skill
- Referenced docs: https://github.com/wshuyi/x-article-publisher-skill/blob/main/README_CN.md
- License: MIT (copyright notice: wshuyi)
- Local copy of license: `licenses/wshuyi-x-article-publisher-skill-LICENSE.txt`
- Usage in this repo:
  - Workflow and X Articles editor automation references
  - Adapted Markdown parsing and rich-text conversion ideas now used by `yichen-x-article-draft-uploader`

## 2) JimLiu/baoyu-skills

- Upstream: https://github.com/JimLiu/baoyu-skills
- License declaration source: https://github.com/JimLiu/baoyu-skills/blob/main/README.md#license
- Repository state checked on 2026-02-11:
  - README contains `## License` and `MIT` statement
  - No top-level LICENSE file found in repository root at check time
- Local notice: `licenses/JimLiu-baoyu-skills-license-note.txt`
- Usage in this repo:
  - Referenced workflow/experience for Claude skills packaging and usage patterns

## 3) zhuyansen/wx-favorites-report

- Upstream: https://github.com/zhuyansen/wx-favorites-report
- Author: zhuyansen
- License: MIT
- Usage in this repo (`yichen-wechat-local-vault`):
  - Frida hook method for intercepting `CCKeyDerivationPBKDF` (Apple CommonCrypto PBKDF2) to extract SQLCipher encryption keys at runtime
  - SQLCipher 4 page-level decryption logic (AES-256-CBC, page_size=4096, reserve=80)
  - The approach of codesign-bypass to remove Hardened Runtime for frida injection
- What was adapted:
  - The frida JS hook script structure was adapted from the original project's key extraction methodology
  - The database decryption function was implemented based on the documented decryption parameters
  - The overall workflow (codesign → frida spawn → hook → capture keys → match to DB files) follows the same approach

## 4) wechat-article/wechat-article-exporter

- Upstream: https://github.com/wechat-article/wechat-article-exporter
- License: MIT
- Earlier versions of `yichen-wechat-mp-batch-exporter` referenced the hosted exporter for history sync and downloads. Its [hosted service closed](https://github.com/wechat-article/wechat-article-exporter#readme). The collection now distributes a [pinned copy](./scripts/reader.lock.json) of [yichen-wechat-reader](https://github.com/mcncarl/yichen-wechat-reader) for one public link at a time. See its [source and attribution](./yichen-wechat-reader/THIRD_PARTY_NOTICES.md). No upstream source is bundled.

## 5) wechat-article/wxdown-service

- Upstream: https://github.com/wechat-article/wxdown-service
- Documentation: https://docs.mptext.top/advanced/wxdown-service
- License: MIT, according to the upstream documentation footer.
- Earlier versions referenced this service for interaction metrics. The compatibility entry `start_wxdown_service.py` only reports retirement. No upstream source is bundled.

## 6) sudoHG/codex-grok-search

- Upstream: https://github.com/sudoHG/codex-grok-search
- License: MIT
- Usage in this repo (`yichen-grok-consult`):
  - Referenced the public architecture of invoking the official Grok Build CLI from Codex in an isolated non-Git workspace.
  - Reinforced the boundary that Grok should receive search tools without access to the user's current repository, browser cookies, local shell, or unrelated credentials.
- What was copied:
  - No upstream source code is vendored in this repository.
  - The MCP server, transcript verification, URL extraction, Snowflake timestamp decoder, and Codex plugin packaging are independently implemented here.

## 7) xAI Grok Build CLI

- Official documentation: https://docs.x.ai/build/overview
- Usage in this repo (`yichen-grok-consult`): external runtime dependency for native `x_search`, `web_search`, and `web_fetch`.
- What is included:
  - No Grok Build binary, xAI credential, authentication file, or xAI source code is included.
  - Users install and authenticate the CLI separately under xAI's current terms and documentation.

## 8) afar1/fieldtheory-cli

- Upstream: https://github.com/afar1/fieldtheory-cli
- License: MIT
- Local license copy: `licenses/afar1-fieldtheory-cli-LICENSE.txt`
- Usage in this repo (`yichen-bookmarks-export`):
  - Optional external runtime for syncing X bookmarks and reading the user's local Field Theory index through `ft list --json`.
  - The Skill requires a compatible build whose version contains `graphql-only` before it will export X links.
- What was copied:
  - No Field Theory source code, binary, private Query ID, Cookie, credential, or bookmark data is vendored in this repository.
  - `export_x_links.py` is an independently implemented URL-only adapter that invokes the separately installed `ft` command.
- Modification status:
  - `graphql-only` identifies a user-maintained compatibility and safety overlay, not an official upstream Field Theory release name.
  - The modified runtime is not distributed in this repository.
  - Any redistribution of a modified Field Theory build must preserve the upstream MIT copyright and license notice and must not be represented as an official upstream release.

## 9) utelle/SQLite3MultipleCiphers

- Upstream: https://github.com/utelle/SQLite3MultipleCiphers
- Pinned commit: `7a7f16a5270e0157db43c8c3cfcf6088e11f72b1`
- Source: `src/cipher_wxaes128.c`, `GenerateKeyAES128Cipher`
- File copyright: (c) 2006-2024 Ulrich Telle
- License: MIT; complete notice in `licenses/utelle-SQLite3MultipleCiphers-LICENSE.txt`
- Usage in `yichen-wecom-local-vault/scripts/scan_dbkey_manager_frida_macos.py`:
  - Python port of the wxSQLite3 AES128 PDF-style password-to-master derivation.
  - The build-specific process scanner uses the derived master only after local
    database first-page validation. No captured password, key, account data or
    vendor application binary is distributed.
- The third-party-derived KDF retains the upstream MIT notice; surrounding
  project licensing is unchanged.

## 10) Offline SQLCipher 4 & Protobuf Reader (`yichen-qq-local-vault`)

- Dependency type: optional user-installed Python runtime package `pycryptodome` (BSD-2-Clause / Public Domain) for AES-256-CBC decryption.
- What is included:
  - `yichen-qq-local-vault` is independently implemented from scratch using Python's standard library (`sqlite3`, `hashlib`, `hmac`, `struct`) and runtime imports from `pycryptodome`.
  - No third-party source code, precompiled binaries, login-ticket extractors, database keys, or sample user databases are vendored in this repository.

## Notes

- This repository maintains its own license (`LICENSE`) for original contributions. It is personal-learning and non-commercial only.
- The upstream projects listed above retain their original licenses and copyrights.
- Upstream licenses and notices should be preserved when redistributing derived works.
- `yichen-wechat-local-vault` adapts Mac technical approaches from `wx-favorites-report` and includes selected MIT-licensed Windows source adaptations from `TANGandXUE/wcdb-key-tool` and `freanocank/wechat-decrypt`. Pinned commits, reviewed source hashes, retained license texts, and the exact adaptation scope are recorded in [Windows acquisition provenance](./yichen-wechat-local-vault/references/windows-live/PROVENANCE.md). Existing snapshot provenance remains in [Windows snapshot provenance](./yichen-wechat-local-vault/references/windows-snapshot/PROVENANCE.md).
- The retired `yichen-wechat-mp-batch-exporter` referenced `wechat-article-exporter` and `wxdown-service` and did not include their source code, credentials, cached browser data, or downloaded article archives.
- `yichen-x-article-draft-uploader` references workflow and Markdown parsing ideas from `wshuyi/x-article-publisher-skill`; it stores no real credentials in source control and writes exported X cookies only to a private local file with restricted permissions.
- The broader skill packaging conventions reference public Claude skill community practices, including JimLiu/baoyu-skills.
- `yichen-grok-consult` references the public isolation pattern from `sudoHG/codex-grok-search`, but includes an independently implemented MCP server and deterministic verification layer.
- `yichen-bookmarks-export` calls Field Theory as an optional external runtime; Field Theory remains under its upstream MIT License, while this repository's independently implemented adapter remains under this repository's license.
- `yichen-unified-search` left this repository in December 2026, together with its notices for `KKKKhazix/khazix-skills` and `joeseesun/yt-search-download`. Commits that still contain it keep their own copies of those notices and licenses.
- Do not remove this file when forking for personal study. It is the attribution record for borrowed ideas, workflows, and license notices.
