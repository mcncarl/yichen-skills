"""Pictures and videos: allowed hosts, complete files, broken transfers. No request leaves this process."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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
        self.fails({"snssdk.com": moved(VIDEO)}, "unexpected_redirect")
        # Pages are never read anywhere else, whoever says so.
        with self.assertRaises(SaveError) as caught:
            self.session({"iesdouyin.com": moved("https://partner.example/share")}).get("https://www.iesdouyin.com/share/video/1/")
        self.assertEqual(caught.exception.code, "host_not_allowed")

    def test_the_platforms_servers_may_hand_a_file_on_to_another_network(self):
        """Seen on real videos of Douyin and Bilibili: their own server sends the reader to a host of another company."""
        path = self.fetch({"snssdk.com": moved("https://v5.douyinvod.com/v.mp4"), "v5.douyinvod.com": moved("http://v5.partner.example/v.mp4"), "v5.partner.example": clip()})
        self.assertEqual((path.read_bytes(), self.wire.urls[2]), (MP4, "https://v5.partner.example/v.mp4"))
        for place in ("http://127.0.0.1/v.mp4", "https://10.0.0.8/v.mp4", "https://[::1]/v.mp4", "https://2130706433/v.mp4", "https://localhost/v.mp4", "https://nas/v.mp4",
                      "https://nas.local/v.mp4", "https://wiki.corp/v.mp4", "https://v5.partner.example:8443/v.mp4", "https://me:pw@v5.partner.example/v.mp4", "file:///etc/passwd"):
            with self.subTest(place=place):
                self.fails({"snssdk.com": moved(place)}, "host_not_allowed")
        with self.assertRaises(SaveError) as caught:  # nobody but the platform's own server may send the reader there
            media.save_video(self.session({}), douyin, ["https://v5.partner.example/v.mp4"], self.folder / "video.mp4", 1)
        self.assertEqual(caught.exception.code, "host_not_allowed")
        self.fails({"snssdk.com": moved("https://v5.partner.example/v.mp4"), "partner.example": Answer(b"MZ" + b"0" * 5000, kind="video/mp4")}, "unexpected_type")

    def test_a_broken_transfer_starts_over(self):
        self.assertEqual(self.fetch({"snssdk.com": [clip(broken=Dropped()), clip(short=9), clip()]}).read_bytes(), MP4)
        self.assertEqual(len(self.wire.seen), 3)
        self.fails({"snssdk.com": clip(short=9)}, "incomplete_download")
        self.fails({"snssdk.com": ConnectionResetError(54, "reset")}, "network_error")
        self.fails({"snssdk.com": TimeoutError()}, "timeout")
        self.assertEqual(len(self.wire.seen), 2)  # a slow host gets one second chance, not two

    def test_a_mirror_is_asked_only_after_the_first_address_failed(self):
        answers = {"line=0": page("", status=403), "line=1": moved("https://v95.douyinvod.com/v.mp4"), "v95.douyinvod.com": clip()}
        urls = ["https://aweme.snssdk.com/play?line=0", "https://aweme.snssdk.com/play?line=1"]
        self.assertEqual(media.save_video(self.session(answers), douyin, urls, self.folder / "video.mp4", 1).read_bytes(), MP4)
        media.save_video(self.session({"line=0": clip()}), douyin, urls, self.folder / "video.mp4", 1)
        self.assertEqual(len(self.wire.seen), 1)
        answers = {"line=0": [ConnectionResetError(), clip()], "line=1": page("", status=403)}
        media.save_video(self.session(answers), douyin, urls, self.folder / "video.mp4", 1)  # the mirror was no help, the first address recovers
        self.assertEqual([url[-1] for url in self.wire.urls], ["0", "1", "0"])
        with self.assertRaises(SaveError) as caught:  # another copy of a large file is just as large
            media.save_video(self.session({"line=0": clip(Content_Length=str(700 * 1024 ** 2))}), douyin, urls, self.folder / "other.mp4", 1)
        self.assertEqual(caught.exception.code, "video_too_large")

    def test_only_a_complete_mp4_of_acceptable_size_is_kept(self):
        self.fails({"snssdk.com": page("<html>login</html>")}, "unexpected_type")
        self.fails({"snssdk.com": Answer(b"", kind="video/mp4")}, "incomplete_download")
        self.fails({"snssdk.com": page("", status=403)}, "login_required")
        large = MP4 + b"0" * (1024 * 1024)
        self.assertEqual(self.fails({"snssdk.com": Answer(b"", kind="video/mp4", Content_Length=str(700 * 1024 ** 2))}, "video_too_large", megabytes=500).details, {"megabytes": 700})
        self.fails({"snssdk.com": Answer(large, kind="video/mp4", Content_Length=None)}, "video_too_large")  # no size was announced
        self.assertEqual(self.fetch({"snssdk.com": Answer(MP4, kind="application/octet-stream", Content_Length=None)}).read_bytes(), MP4)

    def test_a_file_that_was_cut_off_without_a_word_is_not_kept(self):
        """No size was announced and the connection simply ended. Only the file itself can tell."""
        for cut in (100, len(MP4) - 20, 30, len(MP4) - 4104):  # the last one ends exactly before the pictures
            with self.subTest(bytes=cut):
                self.fails({"snssdk.com": Answer(MP4[:cut], kind="video/mp4", Content_Length=None)}, "incomplete_download")
        self.assertEqual(self.fetch({"snssdk.com": Answer(MP4, kind="video/mp4", Content_Length=None)}).read_bytes(), MP4)

    def test_no_new_attempt_begins_after_the_time_is_up(self):
        clock = [1000.0]

        def slow(*_):
            clock[0] += 45
            raise TimeoutError()
        urls = [f"https://aweme.snssdk.com/{n}.mp4" for n in range(3)]
        session, asked = self.session({}), []
        with patch.object(media.time, "monotonic", side_effect=lambda: clock[0]), patch.object(session, "open", side_effect=lambda *a: asked.append(a[0]) or slow()):
            with self.assertRaises(SaveError):
                media.save_video(session, douyin, urls, self.folder / "video.mp4", 1, deadline=1000.0)
            self.assertLessEqual(clock[0], 1000 + 60 + 45)
            clock[0], asked[:] = 1000.0, []
            rows = [{"index": n, "name": f"images/{n:03d}"} for n in range(1, 36)]
            done = media.save_images(session, douyin, [[f"https://p3.douyinpic.com/{n}.webp"] for n in range(1, 36)], self.folder, rows, deadline=1000.0)
        self.assertEqual({row["missing"] for row in done} - {"timeout"}, {"out_of_time"})
        self.assertLess(len(asked), 12)

    def test_a_lighter_version_after_a_failure_is_for_the_second_run(self):
        answers = {"720p": ConnectionResetError(54, "reset"), "540p": clip()}
        urls, lighter = ["https://aweme.snssdk.com/720p.mp4"], ["https://aweme.snssdk.com/540p.mp4"]
        with self.assertRaises(SaveError) as caught:  # it may be there tomorrow
            media.save_video(self.session(answers), douyin, urls, self.folder / "video.mp4", 1, smaller=lighter)
        self.assertEqual(caught.exception.code, "network_error")
        self.assertEqual(media.save_video(self.session(answers), douyin, urls, self.folder / "video.mp4", 1, smaller=lighter, settle=True).read_bytes(), MP4)

    def test_a_lighter_version_is_better_than_none(self):
        huge = Answer(b"", kind="video/mp4", Content_Length=str(700 * 1024 ** 2))
        size = lambda name: f"https://aweme.snssdk.com/{name}.mp4"
        def fetch(answers, **options):
            return media.save_video(self.session(answers), douyin, [size("1080p")], self.folder / "video.mp4", 1, smaller=[size("720p"), size("360p")], **options)
        self.assertEqual(fetch({"1080p": huge, "720p": clip()}).read_bytes(), MP4)
        self.assertEqual(len(self.wire.seen), 2)
        self.assertEqual(fetch({"1080p": [ConnectionResetError(), clip()]}).read_bytes(), MP4)  # a hiccup is no reason for a worse picture
        self.assertEqual(len(self.wire.seen), 2)
        with self.assertRaises(SaveError) as caught:
            fetch({"1080p": huge, "720p": huge, "360p": Answer(b"", kind="video/mp4", Content_Length=str(90 * 1024 ** 2))})
        self.assertEqual((caught.exception.code, caught.exception.details), ("video_too_large", {"megabytes": 90}))  # the limit that would do

    def test_a_full_disk_is_not_a_network_problem(self):
        with self.assertRaises(SaveError) as caught:
            media.save_video(self.session({"snssdk.com": clip()}), douyin, [VIDEO], self.folder / "missing" / "video.mp4", 1)
        self.assertEqual((caught.exception.code, len(self.wire.seen)), ("write_failed", 1))


class PictureTests(MediaCase):
    def one(self, answer, url="https://p3.douyinpic.com/1.webp"):
        return media.fetch_image(self.session({"douyinpic.com": answer}), douyin, url)

    def test_types_come_from_the_bytes(self):
        """What a server calls an image may be a page of it, all the more since files come from other networks as well."""
        self.assertEqual(self.one(picture()), (".png", PNG))
        self.assertEqual(self.one(Answer(PNG, kind="image/jpeg"))[0], ".png")
        for body in (b"<html><body>blocked</body></html>", b"{\"code\": 403}", b"plain", b"RIFF0000AVI ", b"\0\0\0\x18ftypmp42"):
            with self.subTest(body=body[:8]), self.assertRaises(SaveError) as caught:
                self.one(Answer(body, kind="image/jpeg"))
            self.assertEqual(caught.exception.code, "unexpected_type")
        for body, name in ((b"\0\0\0\x1cftypavif", ".avif"), (b"\0\0\0\x1cftypheic", ".heic"), (b"\0\0\0\x1cftypmif1", ".heic"), (b"GIF89a..", ".gif"), (b"\xff\xd8\xff\xe0", ".jpg")):
            self.assertEqual(self.one(Answer(body, kind="image/webp"))[0], name)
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
