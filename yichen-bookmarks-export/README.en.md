# Yichen Bookmarks Export

[中文](README.md) · [Instructions (Chinese)](SKILL.md)

**Turn your own Douyin favorites, Xiaohongshu favorites or X bookmarks into a list of links.** The list is a plain text file with one link per line, kept on your own computer. It holds links only. Nothing is downloaded.

**Free for personal, non-commercial use.** Any business use, including internal operations, use by employees or agents, and client work, requires prior written permission. See the [license](LICENSE) and [notices](THIRD_PARTY_NOTICES.md).

## Install

```bash
npx skills add mcncarl/yichen-skills --skill yichen-bookmarks-export
```

You need no API key and no other software. Start a new conversation, sign in to the platform in your browser, and say:

> Export my Douyin favorites.

> Turn my X bookmarks into a list of links.

## How it works

The Skill opens the favorites page in the browser you are signed in to and runs a short [script](scripts/favorites.js). The script scrolls down, notes the link of every post and saves a file at the end. An agent with a browser tool can do this for you. Without one, you paste the script once yourself, which takes about two minutes. The steps are in the [instructions](SKILL.md).

| Platform | What is exported | Measured |
| --- | --- | --- |
| Douyin | Videos, picture posts and articles in your favorites | 166 links in about half a minute |
| Xiaohongshu | Notes in your favorites | 34 links in a minute |
| X | Bookmarks, or a single bookmark folder | 385 links in about seven minutes |

Run on real accounts on 24 December 2026 and compared link by link with the page's own records and earlier lists. Platforms change their pages. If an export stops working, please [open an issue](https://github.com/mcncarl/yichen-skills/issues) without attaching your links.

## Questions

**Can it affect my account?** The script scrolls the page the way you would. It does not like or remove anything. When a platform asks for a verification, it stops and leaves that to you.

**How do I know the list is complete?** The note at the bottom right and the second line of the file say so. Only a run that reached the end counts as done. If you leave the page, lose the connection or the computer is too slow, the note says the list is incomplete. Reload the page and run it again.

**Why are there fewer links than the page says?** Xiaohongshu also counts notes that were deleted or made private. In our run the page said 49, and 34 could be opened.

**What is left out?** Music, collections and short dramas on Douyin, and boards and files on Xiaohongshu.

**Can I save the content too?** Hand the list to [Content Archive](https://github.com/mcncarl/yichen-skills/tree/main/yichen-content-archive), which keeps text, pictures and videos in a local library. Xiaohongshu links expire after a while, so save them soon.

## Privacy

- The script sends no data, reads no login details and changes nothing in your favorites.
- The list stays on your computer. An agent that does the work for you may read it. Paste the script yourself if you would rather avoid that.
- Every export needs you to name the platform. Earlier permission does not count.

## If you used an earlier version

Versions before 24 December 2026 worked with one particular browser tool only and needed Field Theory for X bookmarks. One script now covers all three platforms and needs neither. `handoff.json` is gone as well. The first two lines of the list give its source, time, number of links and whether it is complete.

## Offline tests

```bash
python3 -IB -m unittest discover -s tests
npm install --no-save playwright && npx playwright install chromium-headless-shell
node --test tests/favorites.test.mjs
```
