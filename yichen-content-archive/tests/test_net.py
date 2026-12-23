"""The one place that talks to servers: complete pages, certificates, size limits, pacing between works."""
import gzip
import io
import ssl
import unittest
import urllib.request
from unittest.mock import patch

from content_archive import net, save
from content_archive.files import SaveError
from content_archive.net import Session

from .test_save import any_douyin, works
from .wire import ArchiveCase, Answer, online, page


class PageTests(unittest.TestCase):
    def get(self, answer):
        online(self, {"a.example": answer})
        return Session(("a.example",)).get("https://a.example/")

    def fails(self, answer):
        with self.assertRaises(SaveError) as caught:
            self.get(answer)
        return caught.exception.code

    def test_half_a_page_is_no_page(self):
        body = b"<p>" + b"x" * 5000
        packed = gzip.compress(body)
        self.assertEqual(self.get(Answer(packed, Content_Encoding="gzip")).body, body)
        self.assertEqual(self.get(Answer(body, Content_Length=None)).body, body)
        self.assertEqual(self.fails(Answer(body, short=900)), "incomplete_download")
        self.assertEqual(self.fails(Answer(packed[:-9], Content_Encoding="gzip")), "incomplete_download")
        self.assertEqual(self.fails(Answer(b"no gzip", Content_Encoding="gzip")), "incomplete_download")

    def test_no_page_may_fill_the_memory(self):
        with patch.object(net, "MAX_PAGE", 1000):
            self.assertEqual(self.fails(page("x" * 1001)), "unexpected_response")
            self.assertEqual(self.fails(Answer(gzip.compress(b"x" * 10 ** 6), Content_Encoding="gzip")), "unexpected_response")
            self.assertEqual(self.get(page("x" * 1000)).text(), "x" * 1000)
            real, sizes = net.zlib.decompressobj, []

            class Watched:
                def __init__(self, *bits):
                    self.worker = real(*bits)
                    self.eof = False

                def decompress(self, body, *limit):
                    found = self.worker.decompress(body, *limit)
                    self.eof = self.worker.eof
                    sizes.append(len(found))
                    return found
            with patch.object(net.zlib, "decompressobj", Watched):
                self.fails(Answer(gzip.compress(b"x" * 10 ** 6), Content_Encoding="gzip"))
            self.assertLessEqual(sizes[0], 1001)  # stopped while unpacking, not afterwards

    def test_certificates_are_checked(self):
        context = net._certificates()
        self.assertEqual((context.verify_mode, context.check_hostname), (ssl.CERT_REQUIRED, True))
        handlers = []
        with patch.object(urllib.request, "build_opener", side_effect=lambda *found: handlers.extend(found) or unittest.mock.Mock()):
            Session(("a.example",)).open("https://a.example/", {}, None, 5)
        used = [handler._context for handler in handlers if isinstance(handler, urllib.request.HTTPSHandler)]
        self.assertEqual(used, [context])
        code = net.failure(urllib.error.URLError(ssl.SSLCertVerificationError("x"))).code
        self.assertEqual(code, "certificate_error")


class PaceTests(ArchiveCase):
    def test_works_of_one_platform_keep_their_distance(self):
        online(self, any_douyin(3))
        clock, naps = [500.0], []

        def nap(seconds):
            naps.append(seconds)
            clock[0] += seconds
        with patch.object(save.time, "monotonic", side_effect=lambda: clock[0]), patch.object(save.time, "sleep", side_effect=nap):
            self.save(*works(3))
        self.assertEqual([seconds for seconds in naps if seconds], [4.0, 4.0])  # Douyin asks for a check when it goes faster
        self.assertGreaterEqual(save.REST.total_seconds(), 20 * 60)
        for name, gap in {"douyin": 4, "xiaohongshu": 2, "wechat": 2}.items():
            self.assertGreaterEqual(save.READERS[name].GAP, gap)


if __name__ == "__main__":
    unittest.main()
