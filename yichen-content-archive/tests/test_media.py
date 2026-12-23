"""Pictures and videos: allowed hosts, complete files, broken transfers. No request leaves this process."""
import tempfile
import unittest
from pathlib import Path

from content_archive import media
from content_archive.files import SaveError
from content_archive.net import Session
from content_archive.readers import douyin, x

from .wire import MP4, PNG, Answer, Dropped, clip, moved, online, page, picture

VIDEO = "https://aweme.snssdk.com/play?token=SECRET"


class MediaCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def session(self, answers):
        self.wire = online(self, answers)
        return Session(douyin.HOSTS)


class VideoTests(MediaCase):
    def fetch(self, answers, megabytes=1):
        return media.save_video(self.session(answers), douyin, [VIDEO], self.folder / "video.mp4", megabytes)

    def fails(self, answers, code, **options):
        with self.assertRaises(SaveError) as caught:
            self.fetch(answers, **options)
        self.assertEqual(caught.exception.code, code)
        self.assertNotIn("SECRET", caught.exception.message)
        self.assertEqual(list(self.folder.glob("*.part")), [])  # half a file never stays behind
        return caught.exception

    def test_redirects_stay_on_the_platforms_media_hosts(self):
        path = self.fetch({"snssdk.com": moved("http://v3-web.douyinvod.com/v.mp4"), "douyinvod.com": clip()})
        self.assertEqual(path.read_bytes(), MP4)
        self.assertEqual(self.wire.urls[1], "https://v3-web.douyinvod.com/v.mp4")
        self.assertEqual(self.wire.seen[1][1]["Referer"], "https://www.douyin.com/")
        for place in ("https://evil.example/v.mp4", "http://127.0.0.1/v.mp4", "file:///etc/passwd"):
            with self.subTest(place=place):
                self.fails({"snssdk.com": moved(place)}, "host_not_allowed")
        self.fails({"snssdk.com": moved(VIDEO)}, "unexpected_redirect")

    def test_a_broken_transfer_starts_over(self):
        self.assertEqual(self.fetch({"snssdk.com": [clip(broken=Dropped()), clip(short=9), clip()]}).read_bytes(), MP4)
        self.assertEqual(len(self.wire.seen), 3)
        self.fails({"snssdk.com": clip(short=9)}, "incomplete_download")
        self.fails({"snssdk.com": ConnectionResetError(54, "reset")}, "network_error")
        self.fails({"snssdk.com": TimeoutError()}, "timeout")
        self.assertEqual(len(self.wire.seen), 2)  # a slow host gets one second chance, not two

    def test_a_mirror_is_asked_only_after_the_first_address_failed(self):
        answers = {"line=0": moved("https://random.elsewhere.example/v.mp4"), "line=1": moved("https://v95.douyinvod.com/v.mp4"), "v95.douyinvod.com": clip()}
        urls = ["https://aweme.snssdk.com/play?line=0", "https://aweme.snssdk.com/play?line=1"]
        self.assertEqual(media.save_video(self.session(answers), douyin, urls, self.folder / "video.mp4", 1).read_bytes(), MP4)
        self.assertFalse(any("elsewhere" in url for url in self.wire.urls))
        media.save_video(self.session({"line=0": clip()}), douyin, urls, self.folder / "video.mp4", 1)
        self.assertEqual(len(self.wire.seen), 1)
        answers = {"line=0": [ConnectionResetError(), clip()], "line=1": moved("https://random.elsewhere.example/v.mp4")}
        media.save_video(self.session(answers), douyin, urls, self.folder / "video.mp4", 1)  # the mirror was no help, the first address recovers
        self.assertEqual([url[-1] for url in self.wire.urls], ["0", "1", "0"])
        with self.assertRaises(SaveError) as caught:  # another copy of a large file is just as large
            media.save_video(self.session({"line=0": clip(Content_Length=str(700 * 1024 ** 2))}), douyin, urls, self.folder / "other.mp4", 1)
        self.assertEqual(caught.exception.code, "video_too_large")

    def test_only_a_complete_mp4_of_acceptable_size_is_kept(self):
        self.fails({"snssdk.com": page("<html>login</html>")}, "unexpected_type")
        self.fails({"snssdk.com": Answer(b"", kind="video/mp4")}, "incomplete_download")
        self.fails({"snssdk.com": page("", status=403)}, "login_required")
        large = b"0" * (1024 * 1024 + 1)
        self.assertEqual(self.fails({"snssdk.com": Answer(b"", kind="video/mp4", Content_Length=str(700 * 1024 ** 2))}, "video_too_large", megabytes=500).details, {"megabytes": 700})
        self.fails({"snssdk.com": Answer(large, kind="video/mp4", Content_Length=None)}, "video_too_large")  # no size was announced
        self.assertEqual(self.fetch({"snssdk.com": Answer(MP4, kind="application/octet-stream", Content_Length=None)}).read_bytes(), MP4)

    def test_a_full_disk_is_not_a_network_problem(self):
        with self.assertRaises(SaveError) as caught:
            media.save_video(self.session({"snssdk.com": clip()}), douyin, [VIDEO], self.folder / "missing" / "video.mp4", 1)
        self.assertEqual((caught.exception.code, len(self.wire.seen)), ("write_failed", 1))


class PictureTests(MediaCase):
    def one(self, answer, url="https://p3.douyinpic.com/1.webp"):
        return media.fetch_image(self.session({"douyinpic.com": answer}), douyin, url)

    def test_types_come_from_the_server_and_otherwise_from_the_bytes(self):
        self.assertEqual(self.one(picture()), (".png", PNG))
        self.assertEqual(self.one(Answer(b"RIFF0000WEBP", kind="binary/octet-stream"))[0], ".webp")
        self.assertEqual(self.one(Answer(PNG, kind=None))[0], ".png")
        for answer, code in ((page("<html>"), "unexpected_type"), (Answer(b"<svg/>", kind="image/svg+xml"), "unexpected_type"), (Answer(b"plain", kind=None), "unexpected_type"),
                             (Answer(PNG, kind="image/png", short=5), "incomplete_download"), (Answer(b"", kind="image/png"), "incomplete_download"),
                             (Answer(b"", kind="image/png", Content_Length=str(40 * 1024 ** 2)), "image_too_large")):
            with self.subTest(code=code), self.assertRaises(SaveError) as caught:
                self.one(answer)
            self.assertEqual(caught.exception.code, code)

    def test_one_bad_picture_costs_only_itself(self):
        urls = [f"https://p3.douyinpic.com/{n}.webp?sign=SECRET" for n in range(1, 5)] + ["https://evil.example/5.png"]
        rows = [{"index": n, "source": "s", "missing": "interrupted", "name": f"images/{n:03d}"} for n in range(1, 6)]
        rows[3] = {"index": 4, "source": "s", "path": "images/004.jpg"}
        session = self.session({"/1.webp": picture(), "/2.webp": page("", status=404), "/3.webp": [ConnectionResetError(), picture()]})
        done = media.save_images(session, douyin, [[url] for url in urls], self.folder, rows)
        self.assertEqual([row.get("path") or row["missing"] for row in done], ["images/001.png", "not_found", "images/003.png", "images/004.jpg", "host_not_allowed"])
        self.assertEqual(sorted(path.name for path in (self.folder / "images").iterdir()), ["001.png", "003.png"])
        self.assertFalse(any("/4.webp" in url or "evil" in url for url in self.wire.urls))

    def test_a_missing_cover_is_no_complaint_and_an_existing_one_is_kept(self):
        self.assertIsNone(media.save_cover(self.session({"douyinpic.com": page("", status=404)}), douyin, "https://p3.douyinpic.com/c.jpg", self.folder))
        self.assertEqual(media.save_cover(self.session({"douyinpic.com": picture()}), douyin, "https://p3.douyinpic.com/c.jpg", self.folder), "cover.png")
        self.assertEqual(media.save_cover(self.session({}), douyin, "https://p3.douyinpic.com/other.jpg", self.folder), "cover.png")

    def test_no_referer_goes_to_x(self):
        wire = online(self, {"pbs.twimg.com": picture()})
        media.fetch_image(Session(x.HOSTS), x, "https://pbs.twimg.com/a.jpg")
        self.assertNotIn("Referer", wire.seen[0][1])


if __name__ == "__main__":
    unittest.main()
