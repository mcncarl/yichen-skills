# Yichen Content Archive

[简体中文](README.md) · [Platform limits](references/platforms.md) · [Library and options](references/library.md)

Save selected public posts, images, videos and captions to a searchable local library. Supported platforms include Douyin, Xiaohongshu, X, WeChat Official Accounts, Weibo, Bilibili, Kuaishou, TikTok, Instagram and Threads. Repeating a run skips saved items and fills gaps.

**Free for personal, non-commercial use.** Obtain prior written permission for company operations, internal business workflows, client work or other commercial use. See the [license](LICENSE) and [notices](THIRD_PARTY_NOTICES.md). Software authorization does not grant rights to saved content.

## Use public links

Copy this directory into your agent's skills folder. For command-line use, start in this directory with Python 3.9 or newer. Put one URL per line in a UTF-8 text file. Preview runs offline.

```bash
python3 scripts/archive.py save --from links.txt --preview
python3 scripts/archive.py save --from links.txt --collection research
python3 scripts/archive.py save "URL" --media images
python3 scripts/archive.py search pricing --platform x
python3 scripts/archive.py status
```

Videos are included by default. Use `--media none` for text only. Open `index.md` in `~/Documents/content-archive` or choose another library with `--library`.

## Other tools and privacy

[Yichen Research](https://github.com/mcncarl/yichen-research-skill) handles discovery and analysis. [yichen-bookmarks-export](https://github.com/mcncarl/yichen-skills/tree/main/yichen-bookmarks-export) exports bookmark links with permission. Download content only if the user has also requested it.

The optional [yichen-asr](https://github.com/mcncarl/yichen-skills/tree/main/yichen-asr) Skill transcribes speech. Local Whisper incurs no API charges. Using StepFun sends audio to a paid service and requires explicit approval.

Videos from X and Bilibili are stored at up to 720p. Words inside pictures cannot be searched.

This companion does not read browser sessions and stops at verification pages. Platforms hand some pictures and videos on to the download networks of other companies. Only a hand-over by the platform itself is followed, without any identity. FxTwitter receives the identifiers of requested X posts. Review source links and private notes before sharing a library.
