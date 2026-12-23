"""A small program stands in for yichen-asr. Nothing here goes online."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from content_archive import companions, tools
from content_archive.files import SaveError

from .test_readers import VTT
from .test_save import any_douyin, works
from .wire import ArchiveCase, box, clip, DOUYIN, douyin, DOUYIN_MEDIA, online, page, picture, X, x_answer, x_status

ASR = """import json, os, pathlib, sys
args = dict(zip(sys.argv[1::2], sys.argv[2::2])) if not any(a.startswith("--title=") for a in sys.argv) else dict(
    zip([a for a in sys.argv[1:] if not a.startswith("--title=")][::2], [a for a in sys.argv[1:] if not a.startswith("--title=")][1::2]))
here = pathlib.Path(__file__).resolve().parent
with open(here / "calls.jsonl", "a", encoding="utf-8") as log:
    log.write(json.dumps({"args": args, "argv": sys.argv[1:], "env": sorted(os.environ), "size": os.path.getsize(args["--input"])}) + "\\n")
plan = json.loads((here / "plan.json").read_text(encoding="utf-8")) if (here / "plan.json").exists() else {}
if plan.get("code"):
    print("noise {", json.dumps(plan["error"]), file=sys.stderr); sys.exit(plan["code"])
pathlib.Path(args["--output-dir"], "whisper_transcript_full.txt").write_text(plan.get("text", "说了一句话"), encoding="utf-8")
print("正在转写", json.dumps({"status": "DONE", "asr_model": "turbo"}))
"""


class SpeechCase(ArchiveCase):
    def install(self, **plan):
        self.home = self.root / "asr"
        (self.home / "scripts").mkdir(parents=True, exist_ok=True)
        (self.home / "scripts/transcribe.py").write_text(ASR, encoding="utf-8")
        (self.home / "scripts/plan.json").write_text(json.dumps(plan), encoding="utf-8")
        os.environ["YICHEN_ASR_HOME"] = str(self.home)

    def calls(self):
        log = self.home / "scripts/calls.jsonl"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


class SpeechTests(SpeechCase):
    def test_the_words_of_a_new_video_are_added(self):
        self.install()
        online(self, {"iesdouyin.com": douyin(desc="- 奇怪的标题"), **DOUYIN_MEDIA})
        with patch.dict(os.environ, {"MY_SECRET_KEY": "x", "STEPFUN_API_KEY": "x"}):
            row = self.save(DOUYIN, "--transcribe", "whisper")["items"][0]
        self.assertIn("正在转文字", self.progress.getvalue())
        text, facts = self.item(row)
        self.assertEqual((row["status"], facts["transcript"]["source"], facts["transcript"]["model"]), ("saved", "whisper", "turbo"))
        self.assertTrue(text.endswith("## 文字稿\n\n来源：本地 Whisper\n\n说了一句话\n"))
        self.assertEqual((self.library / row["path"] / "transcript.txt").read_text(encoding="utf-8"), "说了一句话\n")
        call = self.calls()[0]
        self.assertEqual(call["args"]["--asr-engine"], "whisper")
        self.assertIn("--language=zh", call["argv"])  # a Chinese platform
        self.assertIn("--title=奇怪的标题", call["argv"])  # one argument, whatever the title begins with
        self.assertFalse({"MY_SECRET_KEY", "STEPFUN_API_KEY"} & set(call["env"]))
        with patch.dict(os.environ, {"MY_SECRET_KEY": "x", "STEPFUN_API_KEY": "x", "YICHEN_STEP_ASR_SCRIPT": "x"}):
            passed = set(companions._environment("stepfun"))
        self.assertEqual({"MY_SECRET_KEY", "STEPFUN_API_KEY", "YICHEN_STEP_ASR_SCRIPT"} & passed, {"STEPFUN_API_KEY", "YICHEN_STEP_ASR_SCRIPT"})

    def test_a_stored_video_is_transcribed_without_asking_the_platform(self):
        wire = online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        row = self.save(DOUYIN)["items"][0]
        self.install()
        wire.seen.clear()
        out = self.save(DOUYIN, "--transcribe", "whisper")
        self.assertEqual((out["counts"], wire.seen), ({"links": 1, "saved": 1}, []))
        self.assertEqual(self.item(row)[0].count("## 文字稿"), 1)
        self.assertEqual(self.save(DOUYIN, "--transcribe", "whisper")["counts"], {"links": 1, "existing": 1})
        self.assertEqual(len(self.calls()), 1)

    def test_words_can_be_had_without_keeping_the_video(self):
        self.install()
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        row = self.save(DOUYIN, "--media", "images", "--transcribe", "whisper")["items"][0]
        self.assertGreater(self.calls()[0]["size"], 1000)
        self.assertEqual([name for name in self.files(row) if "video" in name or ".speech" in name], [])
        self.assertIn("说了一句话", self.item(row)[0])

    def test_captions_of_the_platform_come_first(self):
        self.install()
        state = {"noteId": "64b8f0a1000000001203e0ab", "desc": "笔记", "video": {
            "media": {"stream": {"h264": [{"masterUrl": "https://sns-video-bd.xhscdn.com/v.mp4"}]}},
            "mediaV2": json.dumps({"video": {"subtitles": {"source": [{"url": "https://sns-subtitle.xhscdn.com/zh.srt", "language": "zh"}]}}})}}
        online(self, {"/discovery/item/": page("<script>window.__INITIAL_STATE__=" + json.dumps({"noteData": {"data": {"noteData": state}}}) + "</script>"),
                      "zh.srt": page(VTT), "sns-video": clip()})
        row = self.save("https://www.xiaohongshu.com/explore/64b8f0a1000000001203e0ab?xsec_token=T", "--transcribe", "stepfun")["items"][0]
        self.assertIn("来源：平台字幕\n\n第一句\n第二句 & 完", self.item(row)[0])
        self.assertEqual((self.calls(), "paid_engine_used" in row), ([], False))

    def test_a_missing_companion_keeps_the_video_and_says_what_to_install(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        out = self.save(DOUYIN, "--transcribe", "whisper")
        row = out["items"][0]
        self.assertEqual((row["status"], row["missing"], row["install"]), ("incomplete", ["transcript:companion_missing"], companions.ASR_INSTALL))
        self.assertIn("video.mp4", self.files(row))
        self.assertNotIn("not_saved", self.item(row)[0])
        self.assertIn("yichen-asr", " ".join(out["next"]))
        self.install()  # installed later, the same command goes on
        self.assertEqual(self.save(DOUYIN, "--transcribe", "whisper")["counts"], {"links": 1, "saved": 1})

    def test_a_missing_engine_is_asked_once_per_run_and_never_ends_in_a_circle(self):
        self.install(code=2, error={"category": "missing_dependency", "install_commands": ["uv tool install mlx-whisper"]})
        online(self, any_douyin(9))
        for _ in range(5):  # more often than any gap is tried
            out = self.save(*works(9), "--transcribe", "whisper")
            self.assertEqual(("again" in out, "接着转" in " ".join(out["next"])), (False, True))
        self.assertEqual(len(self.calls()), 5)
        out = self.save(*works(9), "--transcribe", "whisper", "--limit", "1")
        self.assertEqual((out["counts"], "again" in out), ({"links": 9, "incomplete": 1, "existing": 8}, False))
        self.install()
        self.assertEqual(self.save(*works(9), "--transcribe", "whisper")["counts"], {"links": 9, "saved": 9})

    def test_a_refusal_before_the_start_costs_nothing_and_a_paid_failure_is_named(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        self.install(code=2, error={"category": "missing_dependency", "install_commands": ["uv tool install mlx-whisper"]})
        row = self.save(DOUYIN, "--transcribe", "stepfun")["items"][0]
        self.assertEqual((row["missing"], row["install"], "paid_engine_used" in row), (["transcript:missing_dependency"], ["uv tool install mlx-whisper"], False))
        self.install(code=1, error={"category": "Not A Category!"})
        out = self.save(DOUYIN, "--transcribe", "stepfun")
        self.assertEqual((out["items"][0]["missing"], out["items"][0]["paid_engine_used"]), (["transcript:transcription_failed"], True))
        self.assertIn("StepFun", " ".join(out["next"]))
        calls = len(self.calls())
        self.save(DOUYIN, "--transcribe", "stepfun")  # a paid engine is not tried again by itself
        self.assertEqual(len(self.calls()), calls)

    def test_a_silent_video_is_not_tried_again_and_again(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        self.install(code=1, error={"category": "whisper_empty_transcript"})
        row = self.save(DOUYIN, "--transcribe", "whisper")["items"][0]
        self.assertEqual((row["status"], row["speech"], "missing" in row), ("saved", "none", False))  # an answer, nothing is lacking
        self.assertIn("| 视频、没有人声 |", (self.library / "index.md").read_text(encoding="utf-8"))
        self.assertEqual(self.save(DOUYIN, "--transcribe", "whisper")["counts"], {"links": 1, "existing": 1})
        self.save(DOUYIN, "--transcribe", "whisper", "--retry")
        self.assertEqual(len(self.calls()), 1)
        self.save(DOUYIN, "--transcribe", "stepfun", "--retry")  # another engine may hear more
        self.assertEqual(len(self.calls()), 2)

    def test_the_users_own_text_is_left_alone_and_the_words_stand_beside_it(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        row = self.save(DOUYIN)["items"][0]
        path = self.library / row["path"] / "content.md"
        path.write_text("我自己整理的", encoding="utf-8")
        self.install()
        row = self.save(DOUYIN, "--transcribe", "whisper")["items"][0]
        self.assertTrue(row["content_kept"])
        self.assertEqual(path.read_text(encoding="utf-8"), "我自己整理的")
        self.assertIn("transcript.txt", self.files(row))

    def test_what_a_machine_writes_when_nobody_speaks_is_no_transcript(self):
        """All of this was seen in one real list of 146 videos, most of them with music."""
        for heard in ("字幕志愿者 李宗盛", "中文字幕志愿者 李宗盛\n" * 11, "作词 李宗盛\n抖音", "得音", "Ding", "《小鸟》\n" * 814, "请不吝点赞 订阅 转发 打赏支持明镜与点点栏目", "我看你了\n" * 16,
                      "字幕by索兰娅", "作词 李宗盛 作曲 李宗盛", "谢谢观看", "感谢大家的观看"):
            with self.subTest(heard=heard[:12]):
                self.assertEqual(companions._heard(heard), "")
        for heard in ("生日快乐", "谢谢大家", "字幕组是怎么工作的，今天聊聊", "作词 这件事我想了很久才敢开口讲", "OK let's go"):
            with self.subTest(heard=heard):
                self.assertEqual(companions._heard(heard), heard)
        # An empty line of the subtitles leaves the time code of the next one in the text.
        self.assertEqual(companions._heard("大家好\n12 00:04:03,880 --> 00:04:06,120 今天讲定价\n再见"), "大家好\n今天讲定价\n再见")
        self.assertEqual(companions._heard("《小鸟》\n" * 73 + "75 00:02:01,000 --> 00:02:02,000 《小鸟》\n" + "《小鸟》\n" * 9), "")
        song = "靠近一点\n" + "哇\n" * 8 + "比个耶\n比个耶\n真开心啊"
        self.assertEqual(companions._heard(song), "靠近一点\n哇（重复 8 次）\n比个耶\n比个耶\n真开心啊")
        self.assertEqual(companions._heard("大家好\n\n今天讲字幕志愿者的故事"), "大家好\n\n今天讲字幕志愿者的故事")
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        self.install(text="字幕志愿者 李宗盛")
        self.assertEqual(self.save(DOUYIN, "--transcribe", "whisper")["items"][0]["speech"], "none")
        self.install(text="字幕志愿者 李宗盛")
        text, _ = self.item(self.save(DOUYIN, "--transcribe", "stepfun", "--retry")["items"][0])
        self.assertIn("字幕志愿者", text)  # nobody touches what was paid for

    def test_a_video_without_sound_keeps_nobody_from_the_others(self):
        mute = box(b"ftyp", b"mp42" * 4) + box(b"free", b"") + box(b"moov", box(b"trak", box(b"hdlr", b"\0" * 8 + b"vide" + b"\0" * 12))) + box(b"mdat", b"soun" * 50)
        loud = box(b"ftyp", b"mp42" * 4) + box(b"mdat", b"x" * 99) + box(b"moov", box(b"hdlr", b"vide") + box(b"hdlr", b"soun"))
        media = {"videos": [{"url": f"https://video.twimg.com/{n}.mp4", "formats": []} for n in (1, 2, 3, 4)]}
        online(self, {"fxtwitter": x_answer(x_status(media=media)), "/1.mp4": clip(mute), "/2.mp4": clip(loud), "/3.mp4": clip(loud), "/4.mp4": clip(loud)})
        self.install()
        real, calls = companions.transcribe, []

        def second_is_music(*argv):
            calls.append(argv)
            if len(calls) == 2:
                raise SaveError("no_speech", "x", started=True)
            return real(*argv)
        with patch.object(companions, "transcribe", side_effect=second_is_music):
            row = self.save(X, "--transcribe", "stepfun")["items"][0]
        text, facts = self.item(row)
        self.assertEqual((len(calls), row["status"], "missing" in row, text.count("说了一句话")), (3, "saved", False, 2))
        self.assertEqual(self.save(X, "--transcribe", "stepfun")["counts"], {"links": 1, "existing": 1})
        # All of them silent: nothing is sent to a paid service, and nothing is lacking.
        online(self, {"fxtwitter": x_answer(x_status("77", media={"videos": media["videos"][:1]})), "/1.mp4": clip(mute)})
        before = len(self.calls())
        row = self.save("https://x.com/someone/status/77", "--transcribe", "stepfun")["items"][0]
        self.assertEqual((row["status"], row["speech"], "paid_engine_used" in row, len(self.calls())), ("saved", "none", False, before))

    def test_a_paid_engine_is_never_asked_again_by_itself(self):
        media = {"videos": [{"url": f"https://video.twimg.com/{n}.mp4", "formats": []} for n in (1, 2)]}
        for keep in ("images", "all"):
            with self.subTest(media=keep):
                self.library = self.root / ("paid-" + keep)
                online(self, {"fxtwitter": x_answer(x_status(media=media)), "/1.mp4": clip(), "/2.mp4": ConnectionResetError(54, "reset")})
                self.install(code=1, error={"category": "empty_transcript"})  # the first video was listened to, and paid for
                row = self.save(X, "--media", keep, "--transcribe", "stepfun")["items"][0]
                self.assertIn("transcript:paid_run_interrupted", row["missing"])
                calls = len(self.calls())
                for _ in range(3):
                    self.save(X, "--media", keep, "--transcribe", "stepfun")
                self.assertEqual(len(self.calls()), calls)

    def test_a_thread_that_grew_is_listened_to_again(self):
        media = {"videos": [{"url": f"https://video.twimg.com/{n}.mp4", "formats": []} for n in (1, 2)]}
        first, second = x_status(media={"videos": media["videos"][:1]}), x_status("1234567891", media={"videos": media["videos"][1:]})
        online(self, {"fxtwitter": x_answer(first), "video.twimg.com": clip()})
        self.install(text="得音")
        self.assertEqual(self.save(X, "--transcribe", "whisper")["items"][0]["speech"], "none")
        online(self, {"fxtwitter": x_answer(first, second, wanted=second["id"]), "video.twimg.com": clip()})
        later = "https://x.com/someone/status/1234567891"
        row = self.save(later)["items"][0]
        self.assertEqual((row["missing"], len(self.item(row)[1]["videos"])), (["transcript:partial"], 2))  # nobody has listened to the new one
        self.assertIn("| 视频、有缺失 |", (self.library / "index.md").read_text(encoding="utf-8"))
        self.install(text="现在有人说话了")
        calls = len(self.calls())
        self.save(later, "--transcribe", "stepfun")  # the first video would have to be paid for again
        self.assertEqual(len(self.calls()), calls)
        row = self.save(later, "--transcribe", "whisper")["items"][0]
        self.assertIn("现在有人说话了", self.item(row)[0])
        self.assertNotIn("speech", row)

    def test_silence_noted_by_an_earlier_version_counts_for_one_video(self):
        """It wrote "no speech" for a post when the first of its videos had none, and did not say how many it had heard."""
        self.install(text="第二个视频里说的话")
        for count, missing in ((1, []), (2, ["transcript:no_speech"])):
            with self.subTest(videos=count):
                self.library = self.root / f"old-{count}"
                media = {"videos": [{"url": f"https://video.twimg.com/{n}.mp4", "formats": []} for n in range(count)]}
                online(self, {"fxtwitter": x_answer(x_status(media=media)), "video.twimg.com": clip()})
                row = self.save(X)["items"][0]
                path = self.library / row["path"] / "metadata.json"
                facts = json.loads(path.read_text(encoding="utf-8"))
                path.write_text(json.dumps({**facts, "missing": ["transcript:no_speech"], "transcript_gap": {"reason": "no_speech", "engine": "whisper"}}), encoding="utf-8")
                self.run_cli("save", X)
                self.assertIn("| 视频、没有人声 |" if count == 1 else "| 视频、有缺失 |", (self.library / "index.md").read_text(encoding="utf-8"))
                out = self.save(X, "--transcribe", "whisper")
                self.assertEqual("第二个视频里说的话" in (self.library / row["path"] / "content.md").read_text(encoding="utf-8"), count == 2, out)

    def test_a_paid_engine_does_not_hear_the_first_video_again_for_the_sake_of_the_second(self):
        media = {"videos": [{"url": f"https://video.twimg.com/{n}.mp4", "formats": []} for n in (1, 2)]}
        online(self, {"fxtwitter": x_answer(x_status(media=media)), "/1.mp4": clip(), "/2.mp4": lambda: clip(Content_Length=str(700 * 1024 ** 2))})
        self.install(code=1, error={"category": "empty_transcript"})
        words = (X, "--media", "images", "--transcribe", "stepfun")
        self.save(*words)
        calls = len(self.calls())
        self.save(*words, "--max-video", "900")
        self.assertEqual(len(self.calls()), calls)

    def test_a_foreign_video_is_not_forced_into_chinese(self):
        self.install()
        video = {"videos": [{"url": "https://video.twimg.com/a.mp4", "formats": []}]}
        online(self, {"fxtwitter": x_answer(x_status(media=video)), "video.twimg.com": clip()})
        self.save(X, "--transcribe", "whisper")
        self.assertIn("--language=", self.calls()[0]["argv"])

    def test_words_alone_need_only_the_lightest_version(self):
        self.install()
        formats = [{"container": "mp4", "url": f"https://video.twimg.com/{size}/a.mp4", "bitrate": rate} for size, rate in (("1280x720", 2176000), ("480x270", 256000))]
        wire = online(self, {"fxtwitter": x_answer(x_status(media={"videos": [{"url": formats[0]["url"], "formats": formats}]})), "video.twimg.com": clip()})
        row = self.save(X, "--media", "images", "--transcribe", "whisper")["items"][0]
        self.assertIn("说了一句话", self.item(row)[0])
        self.assertEqual([url for url in wire.urls if "video.twimg.com" in url], [formats[1]["url"]])
        self.save(X)
        self.assertEqual(wire.urls[-1], formats[0]["url"])  # the picture asked for later is the good one

    def test_part_of_the_words_is_not_all_of_them(self):
        media = {"videos": [{"url": f"https://video.twimg.com/{n}.mp4", "formats": []} for n in (1, 2)]}
        online(self, {"fxtwitter": x_answer(x_status(media=media)), "video.twimg.com": clip()})
        self.install()
        real, calls = companions.transcribe, []

        def second_fails(*argv):
            calls.append(argv)
            if len(calls) == 2:
                raise SaveError("transcription_failed", "x", started=True)
            return real(*argv)
        with patch.object(companions, "transcribe", side_effect=second_fails):
            row = self.save(X, "--transcribe", "whisper")["items"][0]
        self.assertEqual((row["status"], row["missing"]), ("incomplete", ["transcript:partial"]))
        self.assertIn("说了一句话", self.item(row)[0])
        self.assertEqual(self.save(X, "--transcribe", "whisper")["counts"], {"links": 1, "existing": 1})
        row = self.save(X, "--transcribe", "whisper", "--retry")["items"][0]
        self.assertEqual((row["status"], self.item(row)[0].count("说了一句话"), self.item(row)[0].count("## 文字稿")), ("saved", 2, 1))

    def test_a_worse_second_attempt_never_replaces_more_words(self):
        media = {"videos": [{"url": f"https://video.twimg.com/{n}.mp4", "formats": []} for n in (1, 2, 3)]}
        online(self, {"fxtwitter": x_answer(x_status(media=media)), "video.twimg.com": clip()})
        self.install()
        real, left = companions.transcribe, []

        def breaks_off(*argv):
            if not left:
                raise SaveError("transcription_failed", "x", started=True)
            left.pop()
            return real(*argv)
        with patch.object(companions, "transcribe", side_effect=breaks_off):
            left += [1, 1]
            row = self.save(X, "--transcribe", "whisper")["items"][0]
            left += [1]
            self.save(X, "--transcribe", "whisper", "--retry")
        text, facts = self.item(row)
        self.assertEqual((text.count("说了一句话"), facts["missing"]), (2, ["transcript:partial"]))

    def test_a_video_too_large_for_its_words_waits_for_a_higher_limit(self):
        self.install()
        wire = online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA, "douyinvod.com": lambda: clip(Content_Length=str(700 * 1024 ** 2))})
        words = (DOUYIN, "--media", "images", "--transcribe", "whisper")
        self.assertEqual(self.save(*words)["items"][0]["missing"], ["transcript:video_too_large"])
        self.assertEqual(self.save(*words)["counts"], {"links": 1, "existing": 1})
        wire.answers["douyinvod.com"] = [clip]
        self.assertEqual(self.save(*words, "--max-video", "900")["counts"], {"links": 1, "saved": 1})

    def test_a_missing_picture_never_pays_for_the_words_again(self):
        self.install()
        media = {"photos": [{"url": "https://pbs.twimg.com/a.jpg"}], "videos": [{"url": "https://video.twimg.com/a.mp4", "formats": []}]}
        online(self, {"fxtwitter": x_answer(x_status(media=media)), "video.twimg.com": clip(), "pbs.twimg.com": ConnectionResetError()})
        for engine in ("stepfun", "whisper"):
            for _ in range(5):
                self.save(X, "--transcribe", engine)
        self.assertEqual(len(self.calls()), 1)
        # Nor does a pass of --retry, when the words are already there.
        self.save(X, "--transcribe", "stepfun", "--retry")
        self.assertEqual(len(self.calls()), 1)

    def test_a_complete_transcript_is_not_lost_when_videos_are_added_later(self):
        self.install()
        media = {"videos": [{"url": f"https://video.twimg.com/{n}.mp4", "formats": []} for n in (1, 2)]}
        wire = online(self, {"fxtwitter": x_answer(x_status(media=media)), "/2.mp4": clip(), "video.twimg.com": clip()})
        row = self.save(X, "--media", "images", "--transcribe", "whisper")["items"][0]
        self.assertEqual(self.item(row)[0].count("说了一句话"), 2)
        wire.answers["/2.mp4"] = [ConnectionResetError()]
        self.save(X, "--transcribe", "whisper")
        self.save(X, "--transcribe", "whisper", "--retry")
        self.assertEqual((self.item(row)[0].count("说了一句话"), len(self.calls())), (2, 2))

    def test_a_thread_that_grew_has_words_missing(self):
        self.install()
        media = {"videos": [{"url": "https://video.twimg.com/1.mp4", "formats": []}]}
        first, second = x_status("1000000001", media=media), x_status("1000000002", media={"videos": [{"url": "https://video.twimg.com/2.mp4", "formats": []}]})
        wire = online(self, {"fxtwitter": x_answer(first, wanted="1000000001"), "twimg.com": clip()})
        link = "https://x.com/someone/status/{}".format
        self.save(link(1000000001), "--transcribe", "whisper")
        wire.answers["fxtwitter"] = [x_answer(first, second, wanted="1000000002")]
        out = self.save(link(1000000002), "--transcribe", "whisper")
        self.assertIn("transcript:partial", out["items"][0]["missing"])

    def test_a_paid_engine_at_its_time_limit_counts_as_cut_off(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        self.install()
        with patch.object(companions, "run_tool", side_effect=SaveError("timeout", "x")) as engine:
            for _ in range(3):
                self.save(DOUYIN, "--transcribe", "stepfun")
            self.save(DOUYIN, "--transcribe", "stepfun", "--minutes", "60")
        self.assertEqual(engine.call_count, 1)

    def test_a_paid_run_that_was_cut_off_is_never_repeated_by_itself(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        self.install()
        with patch.object(companions, "run_tool", side_effect=KeyboardInterrupt) as engine:
            self.save(DOUYIN, "--transcribe", "stepfun", code=130)
            for _ in range(3):
                self.assertEqual(self.save(DOUYIN, "--transcribe", "stepfun")["counts"], {"links": 1, "existing": 1})
        self.assertEqual(engine.call_count, 1)
        self.assertEqual(self.save(DOUYIN, "--transcribe", "stepfun", "--retry")["counts"], {"links": 1, "saved": 1})

    def test_the_users_own_transcript_stays(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        row = self.save(DOUYIN)["items"][0]
        mine = self.library / row["path"] / "transcript.txt"
        mine.write_text("我自己听写的", encoding="utf-8")
        self.install()
        self.save(DOUYIN, "--transcribe", "whisper")
        self.assertEqual(mine.read_text(encoding="utf-8"), "我自己听写的")
        self.assertIn("说了一句话", (mine.with_name("transcript-2.txt")).read_text(encoding="utf-8"))

    def test_the_words_survive_when_only_their_file_is_deleted(self):
        self.install()
        wire = online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        row = self.save(DOUYIN, "--media", "images", "--transcribe", "whisper")["items"][0]
        (self.library / row["path"] / "transcript.txt").unlink()
        self.save(DOUYIN)
        self.assertIn("video.mp4", self.files(row))
        self.assertIn("说了一句话", self.item(row)[0])
        self.assertTrue(wire.seen)

    def test_an_engine_that_is_not_set_up_is_explained(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        self.install(code=2, error={"category": "missing_dependency"})  # the public yichen-asr brings no StepFun runner
        out = self.save(DOUYIN, "--transcribe", "stepfun")
        self.assertIn("还没有配好", " ".join(out["next"]))

    def test_a_picture_post_needs_no_speech(self):
        self.install()
        online(self, {"fxtwitter": x_answer(x_status()), "pbs.twimg.com": picture()})
        self.assertEqual(self.save(X, "--transcribe", "whisper")["counts"], {"links": 1, "saved": 1})
        self.assertEqual(self.calls(), [])


class ToolTests(unittest.TestCase):
    def test_output_and_time_limit(self):
        self.assertEqual(tools.run_tool([sys.executable, "-X", "utf8", "-I", "-c", "import sys; print('字'); print('e', file=sys.stderr); sys.exit(3)"], 30), (3, "字\n", "e\n"))
        start = time.monotonic()
        with self.assertRaises(SaveError) as caught:
            tools.run_tool([sys.executable, "-I", "-c", "import time; time.sleep(60)"], 0.3)
        self.assertEqual(caught.exception.code, "timeout")
        self.assertLess(time.monotonic() - start, 10)
        with self.assertRaises(SaveError) as caught:
            tools.run_tool(["/no/such/program"], 5)
        self.assertEqual(caught.exception.code, "tool_unavailable")

    @unittest.skipIf(os.name == "nt", "process groups")
    def test_a_signal_during_the_start_still_ends_the_new_program(self):
        real, started = subprocess.Popen, []

        def slow_start(*argv, **options):
            started.append(real(*argv, **options))
            os.kill(os.getpid(), number)  # arrives before the caller holds the process
            time.sleep(0.01)
            return started[-1]
        for number, expected in ((signal.SIGINT, KeyboardInterrupt), (signal.SIGTERM, SystemExit), (signal.SIGHUP, SystemExit)):
            before = signal.signal(number, signal.default_int_handler if number == signal.SIGINT else signal.SIG_DFL)
            self.addCleanup(signal.signal, number, before)
            with self.subTest(signal=number.name), patch.object(tools.subprocess, "Popen", side_effect=slow_start), self.assertRaises(expected):
                tools.run_tool([sys.executable, "-I", "-c", "import time; time.sleep(20)"], 30)
            self.assertIsNotNone(started[-1].returncode)
        self.assertIsNone(tools._held)

    @unittest.skipIf(os.name == "nt", "process groups")
    def test_a_tool_ends_with_the_run_that_started_it(self):
        child = "import os,sys,time\nopen(sys.argv[1],'w').write(str(os.getpid()))\ntime.sleep(20)\n"
        # A runner started in the background may pass ignored signals on. Start from the defaults.
        parent = ("import signal, sys\nsignal.signal(signal.SIGINT, signal.default_int_handler)\n"
                  "for number in (signal.SIGTERM, signal.SIGHUP): signal.signal(number, signal.SIG_DFL)\n"
                  f"sys.path.insert(0, {str(Path(tools.__file__).resolve().parents[1])!r})\nfrom content_archive import tools\n"
                  f"tools.run_tool([sys.executable,'-I','-c',{child!r},sys.argv[1]], 60)\n")
        with tempfile.TemporaryDirectory() as folder:
            runs = []
            for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):  # Ctrl-C, a harness time limit, a closed window
                note = Path(folder) / number.name
                runs.append((number, note, subprocess.Popen([sys.executable, "-B", "-c", parent, str(note)], stderr=subprocess.DEVNULL, start_new_session=True)))
            for number, note, process in runs:
                deadline = time.monotonic() + 15
                while not (note.exists() and note.read_text()) and time.monotonic() < deadline:
                    time.sleep(0.05)
                os.killpg(process.pid, number)
            for number, note, process in runs:
                with self.subTest(signal=number.name):
                    self.assertNotEqual(process.wait(10), 0)
                    with self.assertRaises(ProcessLookupError):
                        os.kill(int(note.read_text()), 0)


if __name__ == "__main__":
    unittest.main()
