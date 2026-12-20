# WeChat Reader

[中文](README.md) · [Yichen Skills](https://github.com/mcncarl/yichen-skills) · [License](LICENSE)

Read one public WeChat Official Account article from its URL. Get the body, title, author, date and source when available. Save Markdown and optional article images, including image posts. No login, API key or relay is required.

## Install

```bash
npx skills add mcncarl/yichen-wechat-reader --skill yichen-wechat-reader
```

If you already installed the same skill from the collection, keep just one installation. Open a new session and supply a public link.

> Use $yichen-wechat-reader to summarize this article with evidence and a link to the original. Do not save files.

## Run directly

Use Python 3.9+ from this repository. Set `ARTICLE_URL` to one public HTTPS article URL on `mp.weixin.qq.com`. Choose one command.

```bash
python3 -IB scripts/read.py "$ARTICLE_URL"
python3 -IB scripts/read.py "$ARTICLE_URL" --output-dir ./my-article
python3 -IB scripts/read.py "$ARTICLE_URL" --output-dir ./my-article --images
```

The first command prints JSON with `article.markdown` without saving files. The second writes `article.md` in a new directory. The third also downloads eligible images into `images/` and updates the Markdown links. Existing directories are refused. Exit codes are 0 for success, 1 for failure and 2 for saved Markdown with missing images. Inspect `failed_images` for details.

This reader handles one supplied public article. It stops on access controls or verification. It never accesses private messages or calls paid services. External images may be loaded by your Markdown viewer. Keep credentials and archives private.

For authorized account history on your Mac, see [local WeChat archiving](https://yichen.ai/en/products/skills/wechat-archive/). For programmatic access, review [metered API coverage](https://socialbatchapi.com/wechat-mp-api) and [estimate costs](https://socialbatchapi.com/docs/quote).

Source available for personal learning, research and non-commercial personal use under [LICENSE](LICENSE). Commercial use requires prior written permission. Content remains subject to its owners' rights. See [notices](THIRD_PARTY_NOTICES.md).
