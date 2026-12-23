"""Which links are accepted, what they are reduced to, and what a refusal says. Nothing here makes a request."""
import unittest

from content_archive.files import SaveError
from content_archive.net import Session, allowed, recorded
from content_archive.readers import READERS, follow, identify, read_links

from .wire import moved, online, page

NOTE = "64b8f0a1000000001203e0ab"


class IdentifyTests(unittest.TestCase):
    def test_every_known_form_leads_to_one_work(self):
        cases = {
            "douyin:7611845735025364265": (
                "https://www.douyin.com/video/7611845735025364265?previous_page=web", "http://douyin.com/video/7611845735025364265/",
                "https://www.douyin.com/user/MS4wLjABAAAA?modal_id=7611845735025364265", "https://www.iesdouyin.com/share/video/7611845735025364265/?region=CN",
                "https://www.douyin.com/note/7611845735025364265", "https://www.douyin.com/article/7611845735025364265"),
            f"xiaohongshu:{NOTE}": (
                f"https://www.xiaohongshu.com/explore/{NOTE}?xsec_token=T%3D&xsec_source=pc_collect", f"https://www.xiaohongshu.com/discovery/item/{NOTE}?xsec_token=T",
                f"https://www.xiaohongshu.com/user/profile/{'a' * 24}/{NOTE.upper()}?xsec_token=T", f"https://www.rednote.com/explore/{NOTE}?xsec_token=T"),
            "x:1234567890": ("https://x.com/someone/status/1234567890?s=20", "https://twitter.com/i/web/status/1234567890", "https://mobile.x.com/a/status/1234567890/photo/1",
                             "https://x.com/someone/article/1234567890"),
            "wechat:AbCdEfGhIjKlMnOpQrSt": ("https://mp.weixin.qq.com/s/AbCdEfGhIjKlMnOpQrSt?scene=1#rd",),
            "wechat:MzA3MDM3NjE5NQ==_2650000001_1": ("https://mp.weixin.qq.com/s?__biz=MzA3MDM3NjE5NQ==&mid=2650000001&idx=1&sn=0123456789abcdef&key=K",),
            "weibo:5379290288884009": ("https://m.weibo.cn/detail/5379290288884009", "https://weibo.com/2656274875/5379290288884009",
                                       "https://share.api.weibo.cn/share/1.html?weibo_id=5379290288884009"),
            "bilibili:BV1GJ411x7h7": ("https://www.bilibili.com/video/BV1GJ411x7h7/?spm_id_from=333&vd_source=me", "https://m.bilibili.com/video/BV1GJ411x7h7?p=1"),
            "bilibili:BV1GJ411x7h7-p3": ("https://www.bilibili.com/video/BV1GJ411x7h7?p=3",),
            "bilibili:av170001": ("https://www.bilibili.com/video/av170001",),
            "kuaishou:3x9n9td8cgjbr2e": ("https://www.kuaishou.com/short-video/3x9n9td8cgjbr2e?authorId=1", "https://v.m.chenzhongtech.com/fw/photo/3x9n9td8cgjbr2e?cc=share",
                                         "https://www.kuaishou.com/f/abc?photoId=3x9n9td8cgjbr2e"),
            "tiktok:7711421287968673037": ("https://www.tiktok.com/@crumbl/video/7711421287968673037?lang=en", "https://www.tiktok.com/@a.b_c/photo/7711421287968673037"),
            "instagram:BQ0eAlwhDrw": ("https://www.instagram.com/p/BQ0eAlwhDrw/?igsh=me", "https://www.instagram.com/someone/reel/BQ0eAlwhDrw/", "https://instagram.com/reels/BQ0eAlwhDrw"),
            "threads:DhBo9uzkuuy": ("https://www.threads.com/@zuck/post/DhBo9uzkuuy?xmt=me", "https://www.threads.net/t/DhBo9uzkuuy"),
        }
        for key, links in cases.items():
            for link in links:
                with self.subTest(link=link):
                    work = identify(link)
                    self.assertEqual(work.key, key)
                    self.assertNotRegex(work.url, "=me|spm_id|scene|key=K|region|s=20")
        self.assertEqual({key.partition(":")[0] for key in cases}, set(READERS))

    def test_a_weibo_short_code_becomes_its_number(self):
        self.assertEqual(identify("https://weibo.com/1618051664/z0JH2lOMb").id, "3501756485200075")

    def test_a_note_keeps_only_what_opens_it(self):
        work = identify(f"https://www.xiaohongshu.com/explore/{NOTE}?xsec_token=T%3D&xsec_source=pc_collect&shareRedId=me&author_share=1")
        self.assertEqual(work.url, f"https://www.xiaohongshu.com/explore/{NOTE}?xsec_token=T%3D&xsec_source=pc_collect")

    def test_lists_accounts_and_strangers_are_refused_with_a_reason(self):
        cases = {
            "wrong_link_type": ("https://www.douyin.com/user/self", "https://www.xiaohongshu.com/user/profile/" + "a" * 24, "https://x.com/someone",
                                "https://x.com/i/article/2070017127701176534", "https://x.com/i/lists/1", "https://mp.weixin.qq.com/mp/profile_ext?action=home",
                                "https://weibo.com/u/2656274875", "https://weibo.com/2656274875/profile", "https://www.bilibili.com/read/cv123", "https://space.bilibili.com/1", "https://www.kuaishou.com/profile/3x",
                                "https://www.tiktok.com/@nba", "https://www.instagram.com/nasa/", "https://www.threads.com/@zuck", "https://v.douyin.com/"),
            "unsupported": ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://www.zhihu.com/question/1", "https://www.reddit.com/r/a/comments/b", "https://github.com/a/b",
                            "https://channels.weixin.qq.com/x", "https://example.com/video/7611845735025364265", "https://notdouyin.com/video/7611845735025364265",
                            "https://www.douyin.com.evil.example/video/7611845735025364265", "file:///etc/passwd", "", "not a link"),
            "invalid_url": ("https://me:secret@www.douyin.com/video/7611845735025364265", "https://www.douyin.com:8443/video/7611845735025364265", "https://[broken/video/1"),
        }
        for code, links in cases.items():
            for link in links:
                with self.subTest(link=link), self.assertRaises(SaveError) as caught:
                    identify(link)
                self.assertEqual(caught.exception.code, code, link)
                self.assertNotIn("secret", caught.exception.message)
        with self.assertRaises(SaveError) as caught:
            identify("https://youtu.be/dQw4w9WgXcQ")
        self.assertIn("YouTube", caught.exception.message)

    def test_a_link_file_may_hold_share_texts_and_comments(self):
        text = ("# collection: 抖音收藏\n# https://x.com/comment/status/1\n#待看 https://x.com/a/status/9\n7.64 复制打开抖音，看看【某作者的作品】 https://v.douyin.com/iABC-1/ 01/02 u@S.yt\n"
                "看这篇（https://mp.weixin.qq.com/s/AbCdEfGhIjKlMnOpQrSt）和https://x.com/a/status/2。\nhttps://x.com/a/status/2\n[note](https://x.com/a/status/3)\n")
        self.assertEqual(read_links("https://www.douyin.com/video/7611845735025364265复制打开"), (["https://www.douyin.com/video/7611845735025364265"], 0))
        self.assertEqual(read_links(text), (["https://x.com/a/status/9", "https://v.douyin.com/iABC-1/", "https://mp.weixin.qq.com/s/AbCdEfGhIjKlMnOpQrSt",
                                             "https://x.com/a/status/2", "https://x.com/a/status/3"], 1))


class ShortLinkTests(unittest.TestCase):
    def follow(self, link, answers):
        work = identify(link)
        self.wire = online(self, answers)
        return follow(work, Session(READERS[work.platform].HOSTS))

    def test_steps_are_followed_until_a_work_is_named(self):
        cases = (("https://www.instagram.com/share/reel/BAJ1abcDEF/", {"/share/": moved("https://www.instagram.com/reel/Chunk8-jurw/?igsh=me")}, "instagram:Chunk8-jurw"),
                 ("https://www.kuaishou.com/f/X-8abcDEF", {"/f/": moved("https://www.kuaishou.com/short-video/3x9n9td8cgjbr2e?x=1")}, "kuaishou:3x9n9td8cgjbr2e"),
                 ("https://v.douyin.com/iABC-1/复制此链接", {"v.douyin.com/iABC-1/": moved("https://www.douyin.com/note/7611845735025364265")}, "douyin:7611845735025364265"),
                 ("https://v.douyin.com/iABC-1/", {"v.douyin.com": moved("https://www.iesdouyin.com/share/video/7611845735025364265/?u_code=me")}, "douyin:7611845735025364265"),
                 ("https://xhslink.com/m/AbC", {"xhslink.com": moved(f"https://www.xiaohongshu.com/discovery/item/{NOTE}?xsec_token=T&shareRedId=me")}, f"xiaohongshu:{NOTE}"),
                 ("https://b23.tv/AbC", {"b23.tv": moved("https://www.bilibili.com/video/BV1GJ411x7h7?p=2&share=me")}, "bilibili:BV1GJ411x7h7-p2"),
                 ("https://vm.tiktok.com/ZM1/", {"vm.tiktok.com": moved("https://www.tiktok.com/t/ZT2/"), "/t/ZT2": moved("https://www.tiktok.com/@a/video/7711421287968673037?_t=me")},
                  "tiktok:7711421287968673037"))
        for link, answers, key in cases:
            with self.subTest(link=link):
                self.assertEqual(self.follow(link, answers).key, key)

    def test_a_dead_or_foreign_target_stops(self):
        for answer, code in ((page("gone"), "not_available"), (page("", status=404), "not_found"), (page("", status=429), "rate_limited"), (page("", status=502), "server_error"),
                             (page('<script src="https://x/waf-jschallenge/a.js"></script>'), "rate_limited"), (moved("https://evil.example/video/7611845735025364265"), "unsupported"),
                             (moved("https://x.com/a/status/1"), "unexpected_redirect"), (moved("https://v.douyin.com/again/"), "unexpected_redirect"),
                             (moved("https://www.douyin.com/"), "wrong_link_type")):
            with self.subTest(code=code), self.assertRaises(SaveError) as caught:
                self.follow("https://v.douyin.com/iABC-1/", {"v.douyin.com": answer})
            self.assertEqual(caught.exception.code, code)


class AddressTests(unittest.TestCase):
    def test_only_the_named_hosts_are_ever_requested_and_always_over_https(self):
        hosts = ("douyinvod.com", "p.example")
        self.assertEqual(allowed("http://v3.douyinvod.com/a b.mp4?x=1".replace(" ", "%20"), hosts), "https://v3.douyinvod.com/a%20b.mp4?x=1")
        self.assertEqual(allowed("//p.example/图.jpg", hosts), "https://p.example/%E5%9B%BE.jpg")
        for url in ("https://evil.example/a", "https://p.example.evil.example/a", "https://xp.example/a", "https://p.example:22/a", "https://a@p.example/a", "ftp://p.example/a",
                    "https://p.example/a b", "https://evil.example\\@p.example/", "javascript:alert(1)", "", None, 5):
            with self.subTest(url=url):
                self.assertIsNone(allowed(url, hosts))

    def test_signatures_and_sharers_never_reach_the_disk(self):
        self.assertEqual(recorded("https://u:p@v3.douyinvod.com/a.mp4?sign=S&expires=1#x"), "https://v3.douyinvod.com/a.mp4")
        self.assertEqual(recorded("https://pbs.twimg.com/media/a?format=jpg&name=orig&token=S"), "https://pbs.twimg.com/media/a?format=jpg&name=orig")
        self.assertEqual(recorded("https://mp.weixin.qq.com/s?__biz=A&mid=1&idx=1&sn=ab&chksm=cd&key=S&uin=S"), "https://mp.weixin.qq.com/s?__biz=A&mid=1&idx=1&sn=ab&chksm=cd")
        self.assertEqual((recorded(None), recorded("https://[x")), ("", ""))


if __name__ == "__main__":
    unittest.main()
