#!/usr/bin/env python3
from __future__ import annotations

import html
import http.client
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock


sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]


def load_module():
    path = ROOT / "scripts" / "_article.py"
    spec = importlib.util.spec_from_file_location("wechat_reader", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


wechat = load_module()

BIZ = "MzA3MDM3NjE5NQ=="
MID = "2650000001"
IDX = "1"
SN = "0123456789abcdef0123456789abcdef"
CHKSM = "84f4c5d1b3834cc7ad5a"
SHORT_ID = "AbCdEfGhIjKlMnOpQrSt"
SHORT_CANONICAL = f"https://mp.weixin.qq.com/s/{SHORT_ID}"
LONG_CANONICAL = (
    f"https://mp.weixin.qq.com/s?__biz={BIZ}&mid={MID}&idx={IDX}&sn={SN}&chksm={CHKSM}"
)
SECRETS = (
    "SECRETKEY123",
    "SECRETUIN456",
    "SECRETTICKET789",
    "SECRETEXPORT000",
    "SECRETDEVICE111",
)
LONG_WITH_SECRETS = (
    f"https://mp.weixin.qq.com/s?__biz={BIZ}&mid={MID}&idx={IDX}&sn={SN}"
    f"&chksm={CHKSM}&key=SECRETKEY123&uin=SECRETUIN456&pass_ticket=SECRETTICKET789"
    "&exportkey=SECRETEXPORT000&devicetype=SECRETDEVICE111&scene=1#rd"
)
FILLER = "这是一段足够长的正文内容，用来通过最短正文门槛的检查，避免被当作摘要。"

DEFAULT_BODY = """
<section><p>第一段<strong>加粗</strong>文字，正文足够长，用于通过最短正文门槛的检查。</p></section>
<h2>小标题</h2>
<p>请看<a href="https://example.com/a_b?x=1">示例链接</a>。</p>
<p><img data-src="https://mmbiz.qpic.cn/mmbiz_png/abc/640?wx_fmt=png" src="data:image/gif;base64,AAAA" alt="图一"></p>
<ul><li>甲</li><li>乙<ol><li>子一</li></ol></li></ul>
<section class="code-snippet__fix"><ul class="code-snippet__line-index"><li></li><li></li></ul><pre class="code-snippet__js" data-lang="python"><code><span>print("hi")</span></code><code><span>x = 1</span></code></pre></section>
<script>var leaked = "SCRIPT_TEXT";</script>
<p style="display: none">HIDDEN_TEXT</p>
<p>结尾段落<br>第二行</p>
"""

VERIFY_HTML = (
    "<html><head><title>环境异常</title></head><body><div class='weui-msg'>"
    "<h2 class='weui-msg__title'>环境异常</h2>"
    "<p>当前环境异常，完成验证后即可继续访问。</p><a href='#'>去验证</a>"
    "</div></body></html>"
)
DELETED_HTML = (
    "<html><head><title>微信公众平台</title></head><body><div class='weui-msg'>"
    "<h2 class='weui-msg__title warn'>该内容已被发布者删除</h2></div></body></html>"
)
# Shapes of real pages seen on 2026-10-31: a migrated account's interstitial
# and the static notice the shut-down relay now returns for every request.
MIGRATED_TARGET = (
    "https://mp.weixin.qq.com/s?__biz=MzAwMDAwMDAwMQ==&mid=2247480001&idx=1"
    "&sn=fedcba9876543210fedcba9876543210"
)
MIGRATED_HTML = (
    "<html><head><title>账号已迁移</title></head><body><div class='weui-msg'>"
    "<h2 class='weui-msg__title'>该公众号已迁移</h2>"
    "<p>该公众号已迁移至新的账号，原账号已回收。若需访问原文章链接，请点击下方按钮。</p>"
    "<a href='' id='js_access_msg'>访问文章</a></div>"
    "<script>var transferTargetLink = 'http://mp.weixin.qq.com/s?__biz=MzAwMDAwMDAwMQ==&amp;"
    "mid=2247480001&amp;idx=1&amp;sn=fedcba9876543210fedcba9876543210#rd';</script>"
    "</body></html>"
)
def article_html(*, mid: str = MID, body: str = DEFAULT_BODY, title: str = "测试文章标题", with_meta: bool = True) -> str:
    meta = ""
    script = ""
    if with_meta:
        meta = (
            f'<meta property="og:title" content="{title}" />'
            f'<meta property="og:url" content="http://mp.weixin.qq.com/s?__biz={BIZ}'
            f'&amp;mid={mid}&amp;idx={IDX}&amp;sn={SN}&amp;chksm={CHKSM}#rd" />'
            '<meta property="og:article:author" content="张三" />'
        )
        script = '<script>var nickname = htmlDecode("测试公众号"); var ct = "1700000000";</script>'
    header = (
        f'<h1 class="rich_media_title" id="activity-name">  {title} </h1>'
        '<a id="js_name"> 测试公众号 </a><em id="publish_time"></em>'
        if with_meta
        else ""
    )
    return (
        f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>{title if with_meta else ""}</title>'
        f"{meta}{script}<style>.rich_media{{color:red}}</style></head>"
        f'<body><div id="js_article">{header}'
        f'<div class="rich_media_content js_underline_content" id="js_content" style="visibility: hidden;">{body}</div>'
        '<div id="js_pc_qr_code">微信扫一扫 关注该公众号</div></div></body></html>'
    )


class FakeResponse:
    def __init__(self, body, *, status: int = 200, content_type: str = "text/html; charset=utf-8") -> None:
        self.status = status
        self._body = body.encode("utf-8") if isinstance(body, str) else body
        self.headers = http.client.HTTPMessage()
        self.headers["Content-Type"] = content_type

    def getcode(self) -> int:
        return self.status

    def read(self, size: int = -1) -> bytes:
        return self._body if size < 0 else self._body[:size]

    def __enter__(self):
        return self

    def __exit__(self, *exc_info) -> bool:
        return False


PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
IMAGE_HOST = "mmbiz.qpic.cn"

class UrlNormalizationTests(unittest.TestCase):
    def test_short_form_drops_query_and_fragment(self) -> None:
        article = wechat.normalize_article_url(
            f"https://MP.weixin.qq.com/s/{SHORT_ID}?scene=1&key=SECRETKEY123#rd"
        )
        self.assertEqual(article.canonical_url, SHORT_CANONICAL)
        self.assertEqual(article.form, "short")
        self.assertEqual(article.dropped_param_count, 2)

    def test_long_form_keeps_only_locators_and_drops_sensitive_values(self) -> None:
        article = wechat.normalize_article_url(LONG_WITH_SECRETS)
        self.assertEqual(article.canonical_url, LONG_CANONICAL)
        self.assertEqual(article.identity, (BIZ, MID, IDX))
        self.assertEqual(article.dropped_param_count, 6)
        for secret in SECRETS:
            self.assertNotIn(secret, article.canonical_url)

    def test_html_escaped_separators_from_page_source_are_accepted(self) -> None:
        article = wechat.normalize_article_url(
            f"https://mp.weixin.qq.com/s?__biz={BIZ}&amp;mid={MID}&amp;idx={IDX}&amp;sn={SN}"
        )
        self.assertEqual(
            article.canonical_url,
            f"https://mp.weixin.qq.com/s?__biz={BIZ}&mid={MID}&idx={IDX}&sn={SN}",
        )

    def test_non_https_other_hosts_credentials_and_ports_are_invalid(self) -> None:
        rejected = (
            f"http://mp.weixin.qq.com/s/{SHORT_ID}",
            f"https://example.com/s/{SHORT_ID}",
            f"https://mp.weixin.qq.com.evil.example/s/{SHORT_ID}",
            f"https://user:pass@mp.weixin.qq.com/s/{SHORT_ID}",
            f"https://evil.example\\@mp.weixin.qq.com/s/{SHORT_ID}",
            f"https://mp.weixin.qq.com:8443/s/{SHORT_ID}",
            f"https://mp.weixin.qq.com/s/{SHORT_ID} extra",
            f"https://mp.weixin.qq.com/s?__biz={BIZ}&mid=abc&idx={IDX}&sn={SN}",
            f"https://mp.weixin.qq.com/s?__biz={BIZ}&mid={MID}&mid=2650000002&idx={IDX}&sn={SN}",
            "file:///etc/passwd",
            "",
        )
        for url in rejected:
            with self.subTest(url=url):
                with self.assertRaises(wechat.ArchiveError) as context:
                    wechat.normalize_article_url(url)
                self.assertEqual(context.exception.reason, "invalid_url")

    def test_container_and_account_pages_are_unsupported(self) -> None:
        rejected = (
            f"https://mp.weixin.qq.com/mp/profile_ext?action=home&__biz={BIZ}&scene=124#wechat_redirect",
            f"https://mp.weixin.qq.com/mp/profile_ext?action=getmsg&__biz={BIZ}&offset=10",
            f"https://mp.weixin.qq.com/mp/appmsgalbum?__biz={BIZ}&action=getalbum&album_id=123",
            f"https://mp.weixin.qq.com/mp/appmsgalbum?__biz={BIZ}&mid={MID}&idx={IDX}&sn={SN}&album_id=1",
            f"https://mp.weixin.qq.com/mp/homepage?__biz={BIZ}&hid=1",
            f"https://mp.weixin.qq.com/mp/getmasssendmsg?__biz={BIZ}",
            "https://mp.weixin.qq.com/cgi-bin/appmsg?action=list_ex&begin=0",
            f"https://mp.weixin.qq.com/mp/appmsg/show?__biz={BIZ}&appmsgid={MID}&itemidx=1",
            f"https://mp.weixin.qq.com/s?__biz={BIZ}",
            "https://mp.weixin.qq.com/s/short",
        )
        for url in rejected:
            with self.subTest(url=url):
                with self.assertRaises(wechat.ArchiveError) as context:
                    wechat.normalize_article_url(url)
                self.assertEqual(context.exception.reason, "unsupported_url")


class ExtractionTests(unittest.TestCase):
    def test_markdown_keeps_structure_and_drops_scripts_and_hidden_nodes(self) -> None:
        page = wechat.extract_page(article_html())
        markdown = page.markdown
        self.assertIn("第一段**加粗**文字", markdown)
        self.assertIn("## 小标题", markdown)
        self.assertIn("请看[示例链接](https://example.com/a_b?x=1)。", markdown)
        self.assertIn("![图一](https://mmbiz.qpic.cn/mmbiz_png/abc/640?wx_fmt=png)", markdown)
        self.assertIn("- 甲\n- 乙\n  1. 子一", markdown)
        self.assertIn('```python\nprint("hi")\nx = 1\n```', markdown)
        self.assertIn("结尾段落  \n第二行", markdown)
        for leaked in ("SCRIPT_TEXT", "HIDDEN_TEXT", "微信扫一扫", "data:image", "color:red"):
            self.assertNotIn(leaked, markdown)
        self.assertEqual(page.images, ["https://mmbiz.qpic.cn/mmbiz_png/abc/640?wx_fmt=png"])

    def test_metadata_comes_from_meta_tags_and_page_variables(self) -> None:
        page = wechat.extract_page(article_html())
        self.assertEqual(page.title, "测试文章标题")
        self.assertEqual(page.account_name, "测试公众号")
        self.assertEqual(page.author, "张三")
        self.assertEqual(page.published_at, "2023-11-14T22:13:20Z")
        self.assertEqual(page.page_canonical_url, LONG_CANONICAL)

    def test_missing_metadata_stays_null(self) -> None:
        page = wechat.extract_page(article_html(with_meta=False, body=f"<p>{FILLER}</p>"))
        self.assertIsNone(page.title)
        self.assertIsNone(page.account_name)
        self.assertIsNone(page.author)
        self.assertIsNone(page.published_at)
        self.assertIsNone(page.page_canonical_url)
        self.assertIsNone(wechat.page_failure(page, ""))

    def test_accidental_markdown_syntax_in_text_is_escaped(self) -> None:
        body = f"<p>1. 不是列表</p><p># 不是标题</p><p>*星号* 和 _下划线_</p><p>{FILLER}</p>"
        markdown = wechat.extract_page(article_html(body=body)).markdown
        self.assertIn("1\\. 不是列表", markdown)
        self.assertIn("\\# 不是标题", markdown)
        self.assertIn("\\*星号\\* 和 \\_下划线\\_", markdown)

    def test_blockquote_and_bold_spanning_blocks_stay_valid(self) -> None:
        body = (
            "<blockquote><p>引用一</p><p>引用<em>二</em></p></blockquote>"
            f"<strong><p>整段一</p><p>整段二</p></strong><p><strong> </strong>{FILLER}</p>"
        )
        markdown = wechat.extract_page(article_html(body=body)).markdown
        self.assertIn("> 引用一\n>\n> 引用*二*", markdown)
        self.assertIn("**整段一**\n\n**整段二**", markdown)
        self.assertNotIn("****", markdown)

    def test_table_becomes_gfm_table(self) -> None:
        body = (
            f"<p>{FILLER}</p><table><tr><th>名称</th><th>值</th></tr>"
            "<tr><td>a|b</td><td><p>1</p></td></tr></table>"
        )
        markdown = wechat.extract_page(article_html(body=body)).markdown
        self.assertIn("| 名称 | 值 |\n| --- | --- |\n| a\\|b | 1 |", markdown)

    def test_body_quoting_page_state_phrases_is_still_an_article(self) -> None:
        body = f"<p>当前环境异常，完成验证后即可继续访问。该内容已被发布者删除。请登录。{FILLER}</p>"
        page = wechat.extract_page(article_html(body=body))
        self.assertIsNone(wechat.page_failure(page, ""))

    def test_short_body_fails_but_image_only_article_passes(self) -> None:
        short = wechat.extract_page(article_html(body="<p>太短</p>"))
        self.assertEqual(wechat.page_failure(short, ""), "content_too_short")
        image_only = wechat.extract_page(
            article_html(body='<p><img data-src="https://mmbiz.qpic.cn/a/640"></p>')
        )
        self.assertIsNone(wechat.page_failure(image_only, ""))

    def test_verification_deleted_and_missing_pages_are_classified(self) -> None:
        cases = (
            (VERIFY_HTML, "blocked_or_verification"),
            (DELETED_HTML, "deleted_or_unavailable"),
            ("<html><body><p>参数错误</p></body></html>", "link_invalid_or_expired"),
            ("<html><body><p>请在微信客户端打开链接</p></body></html>", "login_required"),
            ("<html><body><script>location.replace('/mp/wappoc_appmsgcaptcha?x=1')</script></body></html>", "blocked_or_verification"),
            ("<html><body><p>别的页面</p></body></html>", "missing_content"),
        )
        for html_text, reason in cases:
            with self.subTest(reason=reason):
                page = wechat.extract_page(html_text)
                self.assertEqual(wechat.page_failure(page, html_text), reason)

    def test_migrated_account_page_is_its_own_reason_with_normalized_target(self) -> None:
        page = wechat.extract_page(MIGRATED_HTML)
        self.assertEqual(wechat.page_failure(page, MIGRATED_HTML), "account_migrated")
        self.assertEqual(wechat.migration_target(MIGRATED_HTML), MIGRATED_TARGET)
        # A target that is not an exact article link is never reported.
        bogus = MIGRATED_HTML.replace(
            "http://mp.weixin.qq.com/s?__biz", "https://evil.example/s?__biz"
        )
        self.assertIsNone(wechat.migration_target(bogus))
        self.assertIsNone(wechat.migration_target(DELETED_HTML))

IMAGE_A = "https://mmbiz.qpic.cn/mmbiz_png/aaa/640?wx_fmt=png&from=appmsg"
IMAGE_B = "https://mmbiz.qpic.cn/sz_mmbiz_jpg/bbb/640?wx_fmt=jpeg"
IMAGE_C = "https://mmbiz.qpic.cn/mmbiz_gif/ccc/640?wx_fmt=gif&token=SECRETIMG&tp=webp"
FOREIGN_IMAGE = "https://img.example.com/x.png"

def js_quote(text: str) -> str:
    """Escape like WeChat's server templates do inside a JS string literal."""
    return (
        text.replace("\\", "\\\\")
        .replace("&", "\\x26")
        .replace("<", "\\x3c")
        .replace(">", "\\x3e")
        .replace('"', "\\x22")
        .replace("'", "\\x27")
        .replace("\n", "\\x0a")
    )


IMAGE_POST_A = "https://mmbiz.qpic.cn/sz_mmbiz_png/postaaa/0?wx_fmt=png&from=appmsg"
IMAGE_POST_B = "https://mmbiz.qpic.cn/mmbiz_jpg/postbbb/0?wx_fmt=jpeg"
IMAGE_POST_WATERMARKED = "http://mmbiz.qpic.cn/sz_mmbiz_jpg/postwm/0?wx_fmt=jpeg"
IMAGE_POST_COVER = "https://mmbiz.qpic.cn/mmbiz_jpg/postcover/0?wx_fmt=jpeg"
IMAGE_POST_LINK = (
    f"https://mp.weixin.qq.com/s?__biz={BIZ}&mid=2650000002&idx=1&sn={SN}&scene=142#wechat_redirect"
)
# Description as the page holds it in content_noencode: plain lines plus the
# editor's inline <a> tags (an article link and a topic tag).
IMAGE_POST_TEXT = (
    '第一段说明文字，带 "引号" 与 *星号*。\n同一段的第二行。\n\n'
    f'详见：<a href="{IMAGE_POST_LINK.replace("&", "&amp;")}" class="normal_text_link" '
    'target="_blank" data-itemshowtype="0">上一篇</a>\n\n\n'
    '<a class="wx_topic_link" topic-id="t-1" style="color: var(--weui-LINK) !important;" '
    'data-topic="1">#话题</a>'
)
IMAGE_POST_MARKDOWN = (
    f"![图 1]({IMAGE_POST_A})\n\n![图 2]({IMAGE_POST_B})\n\n![图 3]({IMAGE_POST_WATERMARKED})\n\n"
    '第一段说明文字，带 "引号" 与 \\*星号\\*。  \n同一段的第二行。\n\n'
    f"详见：[上一篇]({IMAGE_POST_LINK})\n\n#话题\n"
)


def picture_item(cdn_url: str, *, watermark: str = IMAGE_POST_WATERMARKED, original: bool = False) -> str:
    # Trimmed from the live image posts of 2026-10-31: the entry's own cdn_url
    # is the full-size picture; watermark, share cover and the signed
    # original_info host must never be picked.
    original_info = (
        "original_info: { show_original: true, cdn_url: 'http://318.wxapp.tc.qq.com/318/20304/"
        "stodownload?m=abc\\x26amp;dis_k=SECRETORIG\\x26amp;dis_t=1793437425', file_size: '192686' * 1, },"
        if original
        else ""
    )
    return (
        f"{{ cdn_url: '{js_quote(cdn_url.replace('&', '&amp;'))}', width: '1086' * 1, height: '1448' * 1,"
        " theme_color: 'rgb(1,11,31)', is_qr_code: '0' * 1, poi_info: [ ], live_photo: { format_info: [ ], },"
        f" disable_theme_color: true, bottom_right_brightness: '0.052263573' * 1,"
        f" watermark_info: {{ cdn_url: '{js_quote(watermark)}', is_uploader: true, }},"
        f" share_cover: {{ file_id: '100000593' * 1, cdn_url: '{IMAGE_POST_COVER}',"
        " crop_info: '{\\x22x1\\x22:0.058410998}', },"
        f" {original_info} }},"
    )


DEFAULT_PICTURES = (
    picture_item(IMAGE_POST_A, original=True),
    picture_item(IMAGE_POST_B),
    # No usable own link: the watermarked copy is the fallback.
    picture_item(""),
)


def image_post_html(
    *,
    pictures=DEFAULT_PICTURES,
    text: str = IMAGE_POST_TEXT,
    show_type: str = "8",
    cgi: bool = True,
    content_field: bool = True,
    og_description=None,
    extra_cgi: str = "",
    body_text: str = "",
) -> str:
    """Sanitized shape of an image post ("图片消息") page: no #js_content."""
    og = js_quote(html.escape(text)) if og_description is None else og_description
    content = f"content_noencode: '{js_quote(text)}'," if content_field else ""
    cgi_script = (
        "<script>(function() { try { window.cgiDataNew = {"
        " base_resp: { ret: '0' * 1, errmsg: 'ok', wxtoken: '777' * 1, },"
        " title: '图文页标题',"
        f" desc: '{js_quote(html.escape(text))}',"
        f" {content}"
        " nick_name: '测试图文号', author: '', user_uin: '0',"
        f" item_show_type: '{show_type}' * 1,"
        " ori_create_time: '1700000000' * 1, ori_send_time: '1700000000' * 1,"
        f" picture_page_info_list: [ {''.join(pictures)} ],"
        " hashtags: { hashtag: [ 'AI', ], }, video_page_infos: [ ], special_biz: false,"
        f" {extra_cgi}"
        " }; } catch (e) { window.cgiError = e; } })();</script>"
        if cgi
        else ""
    )
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"><title>图文页标题</title>'
        '<meta property="og:title" content="图文页标题" />'
        f'<meta property="og:url" content="https://mp.weixin.qq.com/s?__biz={BIZ}'
        f'&amp;mid={MID}&amp;idx={IDX}&amp;sn={SN}&amp;chksm={CHKSM}#rd" />'
        f'<meta property="og:description" content="{og}" />'
        '<meta property="og:article:author" content="" />'
        "<script>window.ITEM_SHOW_TYPE_MAP = { APP_MSG_PAGE: '0', IMG_SHARE_PAGE: '8' };"
        f" window.item_show_type = '{show_type}' || ''; window.ct = '1700000000' || '';"
        " window.msg_title = window.title = '图文页标题' || ''; window.user_uin = ('0' || '') * 1;"
        f"</script>{cgi_script}</head><body>"
        '<div id="js_article" class="share_content_page"><div id="img_swiper_content" '
        'class="share_media_swiper_content"><div id="img_list" class="share_media"></div></div>'
        f'<div class="share_content_page_bd" id="js_base_container">{body_text}</div></div>'
        '<div class="weui-desktop-popover__desc">微信扫一扫<br>使用小程序</div></body></html>'
    )


class JsLiteralTests(unittest.TestCase):
    def test_reads_the_template_literal_subset(self) -> None:
        text = (
            "{ a: '1' * 1, b: '0.5' * 1, 'q k': \"x\\x26amp;y\", list: [ 'u', 2, ], "
            "flag: true, none: null, nested: { deep: [ { k: 'v', }, ], }, emoji: '\\ud83d\\ude80', }"
        )
        value, end = wechat.read_js_literal(text, 0)
        self.assertEqual(end, len(text))
        self.assertEqual(
            value,
            {
                "a": 1,
                "b": 0.5,
                "q k": "x&amp;y",
                "list": ["u", 2],
                "flag": True,
                "none": None,
                "nested": {"deep": [{"k": "v"}]},
                "emoji": "🚀",
            },
        )

    def test_anything_else_is_rejected_not_evaluated(self) -> None:
        for text in ("{ a: f(1) }", "{ a: 'x' + 'y' }", "{ a: 'open", "[1, 2", "{ a 1 }", "[" * 40 + "]" * 40):
            with self.subTest(text=text[:20]):
                with self.assertRaises(ValueError):
                    wechat.read_js_literal(text, 0)


class ImagePostTests(unittest.TestCase):
    def test_text_and_ordered_pictures_come_from_page_data(self) -> None:
        page = wechat.extract_page(image_post_html())
        self.assertEqual(page.content_type, "image_post")
        self.assertFalse(page.content_found)
        self.assertIsNone(wechat.page_failure(page, ""))
        self.assertEqual(page.markdown, IMAGE_POST_MARKDOWN)
        self.assertEqual(page.images, [IMAGE_POST_A, IMAGE_POST_B, IMAGE_POST_WATERMARKED])
        self.assertGreater(page.text_chars, 0)
        self.assertEqual(page.title, "图文页标题")
        self.assertEqual(page.account_name, "测试图文号")
        self.assertIsNone(page.author)
        self.assertEqual(page.published_at, "2023-11-14T22:13:20Z")
        self.assertEqual(page.page_canonical_url, LONG_CANONICAL)
        for unwanted in ("postcover", "318.wxapp.tc.qq.com", "SECRETORIG", "微信扫一扫", "&amp;"):
            self.assertNotIn(unwanted, page.markdown)

    def test_text_falls_back_to_desc_then_og_description(self) -> None:
        from_desc = wechat.extract_page(image_post_html(content_field=False))
        self.assertEqual(from_desc.markdown, IMAGE_POST_MARKDOWN)
        # No page data at all: the page variable still marks an image post and
        # og:description (JS escapes kept verbatim) still has the text.
        from_meta = wechat.extract_page(image_post_html(cgi=False))
        self.assertEqual(from_meta.content_type, "image_post")
        self.assertEqual(from_meta.images, [])
        self.assertTrue(from_meta.markdown.startswith('第一段说明文字，带 "引号"'))
        self.assertIn(f"[上一篇]({IMAGE_POST_LINK})", from_meta.markdown)
        self.assertEqual(from_meta.published_at, "2023-11-14T22:13:20Z")
        self.assertIsNone(wechat.page_failure(from_meta, ""))

    def test_one_unexpected_token_does_not_lose_the_post(self) -> None:
        page = wechat.extract_page(image_post_html(extra_cgi="report: getReport(),"))
        self.assertEqual(page.content_type, "image_post")
        self.assertEqual(page.images, [IMAGE_POST_A, IMAGE_POST_B, IMAGE_POST_WATERMARKED])
        self.assertEqual(page.markdown, IMAGE_POST_MARKDOWN)
        self.assertEqual(page.account_name, "测试图文号")

    def test_picture_only_post_succeeds(self) -> None:
        page = wechat.extract_page(image_post_html(text="", og_description=""))
        self.assertIsNone(wechat.page_failure(page, ""))
        self.assertEqual(page.text_chars, 0)
        self.assertEqual(page.markdown.count("![图 "), 3)

    def test_empty_post_and_other_share_types_stay_failures(self) -> None:
        empty = image_post_html(pictures=(), text="", og_description="")
        self.assertEqual(wechat.page_failure(wechat.extract_page(empty), empty), "missing_content")
        deleted = image_post_html(
            pictures=(), text="", og_description="", body_text="该内容已被发布者删除"
        )
        self.assertEqual(
            wechat.page_failure(wechat.extract_page(deleted), deleted), "deleted_or_unavailable"
        )
        # A video share page (item_show_type 5) is not read as an image post.
        video = image_post_html(show_type="5")
        page = wechat.extract_page(video)
        self.assertEqual(page.content_type, "article")
        self.assertEqual(wechat.page_failure(page, video), "missing_content")

    def test_regular_articles_never_use_the_image_post_path(self) -> None:
        with mock.patch.object(wechat, "extract_image_post", side_effect=AssertionError("not an image post")):
            page = wechat.extract_page(article_html())
        self.assertEqual(page.content_type, "article")
        self.assertIn("## 小标题", page.markdown)
