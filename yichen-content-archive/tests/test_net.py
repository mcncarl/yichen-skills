"""The one place that talks to servers: complete pages, certificates, size limits, pacing between works."""
import gzip
import http.client
import socket
import ssl
import threading
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
        with patch.object(net.urllib.request, "getproxies", return_value={}):
            line = Session(("a.example",))._connect("a.example", 5)
        self.assertIsInstance(line, http.client.HTTPSConnection)
        self.assertEqual((line._context, line.host, line.port), (context, "a.example", 443))
        code = net.failure(urllib.error.URLError(ssl.SSLCertVerificationError("x"))).code
        self.assertEqual(code, "certificate_error")


class LineTests(unittest.TestCase):
    """Connections are used again. A small server on this computer stands in for all hosts and counts the callers."""

    def setUp(self):
        self.seen = seen = []  # (number of the connection, path, headers)
        self.lines = lines = []
        self.kinds = kinds = []
        asleep = threading.Event()
        self.addCleanup(asleep.set)

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self):
                super().setup()
                lines.append(self)
                self.number = len(lines)

            def do_GET(self):
                seen.append((self.number, self.path, dict(self.headers)))
                kinds.append(self.headers.get_all("Content-Type"))
                body = b"x" * int(self.path.rpartition("=")[2] or 5) if "size=" in self.path else b"hello"
                self.send_response(302 if self.path in {"/moved", "/empty-promise"} else 200)
                self.send_header("Content-Length", str(len(body)))
                if self.path in {"/moved", "/empty-promise"}:
                    self.send_header("Location", "https://b.example/there")
                if self.path == "/visitor":
                    self.send_header("Set-Cookie", "SUB=me; path=/")
                self.end_headers()
                try:
                    self.wfile.write({"/stalls": body[:2], "/empty-promise": b""}.get(self.path, body))
                    if self.path in {"/stalls", "/empty-promise"}:
                        asleep.wait(6)
                    if self.path == "/farewell":  # what servers write on a connection that nobody has used for a while
                        asleep.wait(0.1)
                        self.wfile.write(b"HTTP/1.1 408 Request Timeout\r\nContent-Length: 0\r\n\r\n")
                except OSError:
                    pass
                self.close_connection = self.path == "/hangs-up"  # without a word about it

            do_POST = do_GET

            def log_message(self, *_):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *_: None  # a reader that leaves early is part of the tests
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        opened = patch.object(Session, "_connect", lambda _, host, timeout: http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=timeout))
        opened.start()
        self.addCleanup(opened.stop)
        self.session = Session(("a.example", "b.example"))
        self.addCleanup(self.session.close)

    def numbers(self):
        return [number for number, _, _ in self.seen]

    def test_requests_to_one_host_share_a_connection(self):
        for path in ("1", "2", "moved", "3"):
            self.assertEqual(self.session.get("https://a.example/" + path).body, b"hello")
        self.assertEqual([(number, path) for number, path, _ in self.seen], [(1, "/1"), (1, "/2"), (1, "/moved"), (2, "/there"), (1, "/3")])
        self.assertEqual(self.seen[0][2]["Host"][:9], "127.0.0.1")
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda n: self.session.get(f"https://a.example/{n}"), range(40)))
        self.assertLessEqual(len(self.lines), 5)

    def test_a_connection_the_server_gave_up_is_replaced(self):
        self.session.get("https://a.example/hangs-up")
        self.assertEqual(self.session.get("https://a.example/again").body, b"hello")
        self.assertEqual(self.numbers(), [1, 2])
        with patch.object(net.time, "monotonic", return_value=net.time.monotonic() + net.IDLE + 1):
            self.session.get("https://a.example/later")
        self.assertEqual(self.numbers(), [1, 2, 3])  # one that waited for long is not trusted
        self.server.shutdown()
        self.server.server_close()
        for line in self.lines:
            try:
                line.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # this one is gone already
        with self.assertRaises(SaveError) as caught:
            self.session.get("https://a.example/gone")
        self.assertEqual(caught.exception.code, "network_error")

    def test_a_farewell_is_not_taken_for_the_next_answer(self):
        self.session.get("https://a.example/farewell")
        net.time.sleep(0.2)
        answer = self.session.get("https://a.example/next")
        self.assertEqual((answer.status, answer.body, self.numbers()), (200, b"hello", [1, 2]))

    def test_connections_nobody_uses_any_more_are_closed(self):
        self.session.get("https://a.example/1")
        line = self.session._idle["a.example"][0][1]
        with patch.object(net.time, "monotonic", return_value=net.time.monotonic() + net.IDLE + 1):
            self.session.get("https://b.example/1")
        self.assertEqual((line.sock, self.session._idle["a.example"]), (None, []))

    def test_an_answer_that_was_not_read_to_its_end_blocks_nobody(self):
        answer = self.session.start("https://a.example/?size=5000000", ("a.example",), {})
        self.assertEqual(answer.read(10), b"x" * 10)
        answer.close()
        self.assertEqual(self.session.get("https://a.example/next").body, b"hello")
        self.assertEqual(self.numbers(), [1, 2])

    def test_a_server_that_stalls_is_waited_for_once(self):
        began = net.time.monotonic()
        with self.assertRaises(SaveError) as caught:
            self.session.get("https://a.example/stalls", timeout=1.0)
        self.assertEqual(caught.exception.code, "timeout")
        self.assertLess(net.time.monotonic() - began, 1.8)
        began = net.time.monotonic()
        self.assertEqual(self.session.get("https://a.example/empty-promise", timeout=20).body, b"hello")
        self.assertLess(net.time.monotonic() - began, 4)  # the body of a redirect is worth no waiting
        self.seen.clear()
        self.lines.clear()
        self.session.close()
        self.assertEqual(self.session.get("https://a.example/next").body, b"hello")
        self.assertEqual(self.numbers(), [1])

    def test_cookies_stay_with_their_host_and_forms_get_a_connection_of_their_own(self):
        self.session.get("https://a.example/visitor")
        self.session.get("https://a.example/page")
        self.session.get("https://b.example/page")
        self.assertEqual([headers.get("Cookie") for _, _, headers in self.seen], [None, "SUB=me", None])
        self.session.get("https://a.example/form", data=b"a=1")
        self.assertEqual(self.seen[-1][2]["Content-Length"], "3")
        self.assertEqual(self.numbers(), [1, 1, 2, 3])
        self.session.get("https://a.example/json", {"Content-Type": "application/json"}, data=b"{}")
        self.assertEqual(self.kinds[-2:], [["application/x-www-form-urlencoded"], ["application/json"]])  # never both at once


class ProxyTests(unittest.TestCase):
    def test_the_proxy_of_the_system_is_used_unless_a_host_is_excepted(self):
        with patch.dict("os.environ", {"https_proxy": "http://me:pa%40ss@127.0.0.1:7890", "no_proxy": "b.example"}):
            line = Session(())._connect("a.example", 5)
            self.assertEqual((line.host, line.port, line._tunnel_host, line._tunnel_port), ("127.0.0.1", 7890, "a.example", 443))
            self.assertEqual(line._tunnel_headers["Proxy-Authorization"], "Basic bWU6cGFAc3M=")
            self.assertEqual(Session(())._connect("b.example", 5).host, "b.example")
        with patch.dict("os.environ", {"https_proxy": "http://127.0.0.1:7890 ", "no_proxy": ""}):  # what "set A=b && c" leaves on Windows
            self.assertEqual(Session(())._connect("a.example", 5).port, 7890)
        for broken in ("http://127.0.0.1:port", "http://me:pa#ss@127.0.0.1:7890", "http://"):
            with self.subTest(proxy=broken), patch.dict("os.environ", {"https_proxy": broken, "no_proxy": ""}), self.assertRaises(SaveError) as caught:
                Session(("a.example",)).get("https://a.example/")
            self.assertEqual(caught.exception.code, "network_error")  # it says nothing against the link
            self.assertIn("代理", caught.exception.message)
        with patch.dict("os.environ", {"https_proxy": "127.0.0.1:7890", "no_proxy": ""}):  # often written without a scheme
            line = Session(())._connect("a.example", 5)
            self.assertEqual((line.host, line.port, line._tunnel_host), ("127.0.0.1", 7890, "a.example"))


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
