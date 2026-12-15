#!/usr/bin/env python3
"""Offline unit, SQLCipher4 interoperability, security boundary & hygiene tests for yichen-qq-local-vault."""

from __future__ import annotations

import ast
import io
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import qq_common  # noqa: E402
import qq_crypto  # noqa: E402
import qq_proto  # noqa: E402
import vault_cli  # noqa: E402


SQLCIPHER_BIN = shutil.which("sqlcipher") or "/opt/homebrew/bin/sqlcipher"
TEST_KEY = "TestKey_16Bytes!"


def _encode_varint(value: int) -> bytes:
    out = bytearray()
    n = value
    while n >= 0x80:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


def _pb_varint(fid: int, value: int) -> bytes:
    return _encode_varint((fid << 3) | 0) + _encode_varint(value)


def _pb_bytes(fid: int, payload: bytes) -> bytes:
    return _encode_varint((fid << 3) | 2) + _encode_varint(len(payload)) + payload


def build_40800_blob(*segments: bytes) -> bytes:
    return b"".join(_pb_bytes(40800, seg) for seg in segments)


def build_ntqq_header(hmac_label: bytes = b"HMAC_SHA1") -> bytes:
    head = bytearray(qq_crypto.CUSTOM_HEADER_SIZE)
    prefix = b"SQLite header 3\x00\x04\x00\x10\x00" + (b"\x00" * 12) + b"QQ_NT DB\x00\x00\x00\x00" + hmac_label
    head[: len(prefix)] = prefix
    return bytes(head)


def _encrypt_slot(
    plain_page: bytes,
    page_no: int,
    page_key: bytes,
    mac_key: bytes,
    *,
    salt: bytes,
    hmac_algo: str,
    hmac_len: int,
    reserve: int,
) -> bytes:
    from Crypto.Cipher import AES

    assert len(plain_page) == qq_crypto.PAGE_SIZE
    iv = os.urandom(16)
    iv_start = qq_crypto.PAGE_SIZE - reserve
    if page_no == 1:
        body = plain_page[qq_crypto.SALT_LEN : iv_start]
    else:
        body = plain_page[:iv_start]
    ct = AES.new(page_key, AES.MODE_CBC, iv).encrypt(body)
    mac = qq_crypto.page_hmac(mac_key, ct, iv, page_no, hmac_algo=hmac_algo)
    pad = b"\x00" * (reserve - 16 - hmac_len)
    if page_no == 1:
        return salt + ct + iv + mac + pad
    return ct + iv + mac + pad


def _init_sqlite_db_with_reserve(db_path: Path, reserve: int) -> None:
    """Write a pristine 1-page SQLite 3 database header declaring `reserve` bytes per page."""
    raw = bytearray(qq_crypto.PAGE_SIZE)
    usable = qq_crypto.PAGE_SIZE - reserve
    raw[0:16] = qq_crypto.SQLITE_MAGIC
    struct.pack_into(">HBBBB", raw, 16, qq_crypto.PAGE_SIZE, 1, 1, reserve, 64)
    raw[22] = 32
    raw[23] = 32
    struct.pack_into(">II", raw, 24, 1, 1)
    struct.pack_into(">I", raw, 44, 4)
    struct.pack_into(">I", raw, 56, 1)
    struct.pack_into(">II", raw, 92, 1, 3043000)
    raw[100] = 0x0D
    struct.pack_into(">H", raw, 105, usable)
    db_path.write_bytes(bytes(raw))


def create_pure_python_ntqq_db(
    dest_db: Path,
    passphrase: str,
    init_sql: str,
    *,
    wal_sql: str | None = None,
    hmac_pragma: str = "HMAC_SHA1",
) -> None:
    """Build a valid SQLCipher4 + 1024B NTQQ DB (plus encrypted WAL) without external binaries."""
    header = build_ntqq_header(hmac_pragma.encode("ascii"))
    info = qq_crypto.parse_ntqq_header(header, file_size=qq_crypto.CUSTOM_HEADER_SIZE + qq_crypto.PAGE_SIZE)
    hmac_algo = info["hmac_algo"]
    hmac_len = info["hmac_len"]
    reserve = info["reserve"]

    with tempfile.TemporaryDirectory() as tmp:
        plain_db = Path(tmp) / "plain.db"
        _init_sqlite_db_with_reserve(plain_db, reserve)
        conn = sqlite3.connect(str(plain_db))
        try:
            conn.executescript(init_sql)
            conn.commit()
        finally:
            conn.close()

        base_bytes = bytearray(plain_db.read_bytes())
        assert base_bytes[20] == reserve
        if wal_sql:
            base_bytes[18] = 2
            base_bytes[19] = 2

        salt = os.urandom(qq_crypto.SALT_LEN)
        page_key, mac_key = qq_crypto.derive_keys(passphrase, salt)

        encrypted_main = bytearray(header)
        total_pages = len(base_bytes) // qq_crypto.PAGE_SIZE
        for pno in range(1, total_pages + 1):
            chunk = bytes(base_bytes[(pno - 1) * qq_crypto.PAGE_SIZE : pno * qq_crypto.PAGE_SIZE])
            encrypted_main.extend(
                _encrypt_slot(
                    chunk,
                    pno,
                    page_key,
                    mac_key,
                    salt=salt,
                    hmac_algo=hmac_algo,
                    hmac_len=hmac_len,
                    reserve=reserve,
                )
            )
        dest_db.write_bytes(bytes(encrypted_main))

        if wal_sql:
            plain_after = Path(tmp) / "plain_after.db"
            shutil.copy2(plain_db, plain_after)
            conn2 = sqlite3.connect(str(plain_after))
            try:
                conn2.executescript(wal_sql)
                conn2.commit()
            finally:
                conn2.close()
            after_bytes = bytearray(plain_after.read_bytes())
            assert after_bytes[20] == reserve
            after_bytes[18] = 2
            after_bytes[19] = 2
            after_pages = len(after_bytes) // qq_crypto.PAGE_SIZE

            changed_frames: list[tuple[int, bytes]] = []
            for pno in range(1, after_pages + 1):
                new_page = bytes(after_bytes[(pno - 1) * qq_crypto.PAGE_SIZE : pno * qq_crypto.PAGE_SIZE])
                old_page = (
                    bytes(base_bytes[(pno - 1) * qq_crypto.PAGE_SIZE : pno * qq_crypto.PAGE_SIZE])
                    if pno <= total_pages
                    else None
                )
                if old_page != new_page:
                    enc_page = _encrypt_slot(
                        new_page,
                        pno,
                        page_key,
                        mac_key,
                        salt=salt,
                        hmac_algo=hmac_algo,
                        hmac_len=hmac_len,
                        reserve=reserve,
                    )
                    changed_frames.append((pno, enc_page))

            if changed_frames:
                wal_salt = os.urandom(8)
                wal_head_prefix = struct.pack(">IIII", 0x377F0682, 3007000, qq_crypto.PAGE_SIZE, 0) + wal_salt
                s0, s1 = qq_crypto._wal_checksum(wal_head_prefix, "<", 0, 0)
                wal_buf = bytearray(wal_head_prefix + struct.pack(">II", s0, s1))
                for idx, (pno, enc_page) in enumerate(changed_frames):
                    commit_pages = after_pages if idx == len(changed_frames) - 1 else 0
                    fh_prefix = struct.pack(">II", pno, commit_pages)
                    s0, s1 = qq_crypto._wal_checksum(fh_prefix, "<", s0, s1)
                    s0, s1 = qq_crypto._wal_checksum(enc_page, "<", s0, s1)
                    wal_buf.extend(fh_prefix + wal_salt + struct.pack(">II", s0, s1) + enc_page)
                Path(str(dest_db) + "-wal").write_bytes(bytes(wal_buf))


def create_sqlcipher_cli_ntqq_db(
    dest_db: Path,
    passphrase: str,
    init_sql: str,
    *,
    wal_sql: str | None = None,
    hmac_pragma: str = "HMAC_SHA1",
) -> None:
    """Create a real SQLCipher4 DB via official sqlcipher CLI when installed."""
    if not Path(SQLCIPHER_BIN).is_file():
        raise unittest.SkipTest("sqlcipher binary not available")

    with tempfile.TemporaryDirectory() as tmp:
        raw_db = Path(tmp) / "raw.db"
        with subprocess.Popen(
            [SQLCIPHER_BIN, str(raw_db)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as proc:
            assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
            setup = "\n".join(
                [
                    f"PRAGMA key = '{passphrase}';",
                    "PRAGMA cipher_page_size = 4096;",
                    "PRAGMA kdf_iter = 4000;",
                    f"PRAGMA cipher_hmac_algorithm = {hmac_pragma};",
                    "PRAGMA cipher_kdf_algorithm = PBKDF2_HMAC_SHA512;",
                    "PRAGMA journal_mode = WAL;",
                    "PRAGMA wal_autocheckpoint = 0;",
                    init_sql,
                    "PRAGMA wal_checkpoint(TRUNCATE);",
                    "SELECT 'PHASE1_DONE';",
                ]
            )
            proc.stdin.write(setup + "\n")
            proc.stdin.flush()

            for line in proc.stdout:
                if "PHASE1_DONE" in line:
                    break

            if wal_sql:
                proc.stdin.write(wal_sql + "\nSELECT 'PHASE2_DONE';\n")
                proc.stdin.flush()
                for line in proc.stdout:
                    if "PHASE2_DONE" in line:
                        break

            header = build_ntqq_header(hmac_pragma.encode("ascii"))
            dest_db.write_bytes(header + raw_db.read_bytes())
            raw_wal = Path(str(raw_db) + "-wal")
            if wal_sql and raw_wal.is_file():
                Path(str(dest_db) + "-wal").write_bytes(raw_wal.read_bytes())

            proc.stdin.write(".quit\n")
            proc.stdin.flush()
            proc.stdin.close()
            stderr = proc.stderr.read()
            rc = proc.wait(timeout=10)
            if rc != 0:
                raise RuntimeError(f"sqlcipher exited {rc}: {stderr}")


class ProtoTests(unittest.TestCase):
    def test_decode_text_reply_image_file_and_sanitize_url(self) -> None:
        seg_reply = (
            _pb_varint(45002, 1)
            + _pb_varint(47401, 999)
            + _pb_bytes(47413, "昨天会议纪要".encode("utf-8"))
            + _pb_bytes(45101, "收到，马上同步".encode("utf-8"))
        )
        seg_img = (
            _pb_varint(45002, 2)
            + _pb_bytes(45402, b"demo.jpg")
            + _pb_varint(45411, 1280)
            + _pb_varint(45412, 720)
            + _pb_bytes(45802, b"https://example.com/img?rkey=SECRET123&x=1")
            + _pb_bytes(45812, b"Pic/demo.jpg")
        )
        seg_file = (
            _pb_varint(45002, 8)
            + _pb_bytes(45402, "需求文档.pdf".encode("utf-8"))
            + _pb_varint(45405, 2048)
        )
        seg_unsafe_forward = _pb_bytes(
            47901, b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><title>&xxe;</title>'
        )
        blob = build_40800_blob(seg_reply, seg_img, seg_file, seg_unsafe_forward)
        parsed = qq_proto.parse_40800(blob)
        self.assertEqual(parsed["status"], "typed")
        self.assertIn("[引用: 昨天会议纪要] 收到，马上同步", parsed["text"])
        self.assertIn("[图片: demo.jpg]", parsed["text"])
        self.assertIn("[文件: 需求文档.pdf (2.0KB)]", parsed["text"])
        self.assertIn("[合并转发]", parsed["text"])
        self.assertNotIn("etc/passwd", parsed["text"])
        self.assertEqual(len(parsed["media"]), 2)
        self.assertEqual(
            qq_proto.sanitize_url("https://example.com/a?rkey=TOPSECRET&v=1"),
            "https://example.com/a?rkey=[REDACTED]&v=1",
        )


class CryptoAndCLITests(unittest.TestCase):
    def _run_cli(self, argv: list[str], *, stdin_text: str | None = None) -> tuple[int, str]:
        buf = io.StringIO()
        old_stdin = sys.stdin
        try:
            if stdin_text is not None:
                sys.stdin = io.StringIO(stdin_text)
            with redirect_stdout(buf):
                try:
                    rc = vault_cli.main(argv)
                except SystemExit as exc:
                    rc = exc.code if isinstance(exc.code, int) else 1
                    if isinstance(exc.code, str):
                        buf.write(exc.code)
        finally:
            sys.stdin = old_stdin
        return rc, buf.getvalue()

    def test_hmac_sha1_sha256_sha512_roundtrip_pure_python(self) -> None:
        for algo, label in (("sha1", "HMAC_SHA1"), ("sha256", "HMAC_SHA256"), ("sha512", "HMAC_SHA512")):
            with self.subTest(hmac=label), tempfile.TemporaryDirectory() as tmp:
                db = Path(tmp) / f"{algo}.db"
                out = Path(tmp) / "plain.db"
                create_pure_python_ntqq_db(
                    db,
                    TEST_KEY,
                    f"CREATE TABLE t(id INTEGER PRIMARY KEY, val TEXT); INSERT INTO t VALUES(1, 'ok_{algo}');",
                    hmac_pragma=label,
                )
                self.assertTrue(qq_crypto.verify_key(TEST_KEY, db))
                self.assertFalse(qq_crypto.verify_key("WrongKey16Bytes!", db))
                detail = qq_crypto.decrypt_database(db, out, TEST_KEY)
                self.assertEqual(detail["status"], "decrypted")
                self.assertEqual(detail["hmac_algo"], algo)
                with sqlite3.connect(out) as conn:
                    self.assertEqual(conn.execute("SELECT val FROM t").fetchone()[0], f"ok_{algo}")

    def test_official_sqlcipher_cli_interoperability(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "sha256_cli.db"
            out = Path(tmp) / "plain_cli.db"
            create_sqlcipher_cli_ntqq_db(
                db,
                TEST_KEY,
                "CREATE TABLE t(id INTEGER PRIMARY KEY, val TEXT); INSERT INTO t VALUES(1, 'cli_base');",
                wal_sql="INSERT INTO t VALUES(2, 'cli_wal');",
                hmac_pragma="HMAC_SHA256",
            )
            self.assertTrue(qq_crypto.verify_key(TEST_KEY, db))
            detail = qq_crypto.decrypt_database(db, out, TEST_KEY)
            self.assertEqual(detail["status"], "decrypted")
            self.assertGreater(detail["wal_frames_applied"], 0)
            with sqlite3.connect(out) as conn:
                vals = [r[0] for r in conn.execute("SELECT val FROM t ORDER BY id")]
                self.assertEqual(vals, ["cli_base", "cli_wal"])

    def test_full_cli_pipeline_wal_media_boundary_and_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside_secret = root / "outside_secret.jpg"
            outside_secret.write_bytes(b"secret")

            nt_qq = root / "Documents" / "Tencent Files" / "999888777" / "nt_qq"
            nt_db = nt_qq / "nt_db"
            nt_data_pic = nt_qq / "nt_data" / "Pic"
            nt_db.mkdir(parents=True)
            nt_data_pic.mkdir(parents=True)
            (nt_data_pic / "demo.jpg").write_bytes(b"\xff\xd8\xff\xd9")
            (nt_data_pic / "escape_link.jpg").symlink_to(outside_secret)

            vault_dir = root / "vault"
            cfg_file = root / "config.json"

            now_ts = int(time.time())
            msg1_blob = build_40800_blob(_pb_varint(45002, 1) + _pb_bytes(45101, "第一条群聊消息".encode("utf-8"))).hex()
            msg2_blob = build_40800_blob(
                _pb_varint(45002, 2) + _pb_bytes(45402, b"demo.jpg") + _pb_bytes(45812, b"Pic/demo.jpg"),
                _pb_varint(45002, 2) + _pb_bytes(45402, b"outside.jpg") + _pb_bytes(45812, str(outside_secret).encode("utf-8")),
                _pb_varint(45002, 2) + _pb_bytes(45402, b"traverse.jpg") + _pb_bytes(45812, b"../../../outside_secret.jpg"),
                _pb_varint(45002, 2) + _pb_bytes(45402, b"escape_link.jpg") + _pb_bytes(45812, b"Pic/escape_link.jpg"),
            ).hex()
            msg3_wal_blob = build_40800_blob(
                _pb_varint(45002, 1)
                + _pb_bytes(47413, "第一条群聊消息".encode("utf-8"))
                + _pb_bytes(45101, "WAL实时新消息".encode("utf-8"))
            ).hex()
            c2c_blob = build_40800_blob(_pb_varint(45002, 1) + _pb_bytes(45101, "私聊测试问候".encode("utf-8"))).hex()

            init_msg_sql = f"""
            CREATE TABLE group_msg_table (
                "40001" INTEGER PRIMARY KEY,
                "40003" INTEGER,
                "40010" INTEGER,
                "40013" INTEGER,
                "40020" TEXT,
                "40021" TEXT,
                "40027" INTEGER,
                "40030" INTEGER,
                "40033" INTEGER,
                "40050" INTEGER,
                "40090" TEXT,
                "40093" TEXT,
                "40850" INTEGER,
                "40800" BLOB
            );
            CREATE TABLE c2c_msg_table (
                "40001" INTEGER PRIMARY KEY,
                "40003" INTEGER,
                "40010" INTEGER,
                "40013" INTEGER,
                "40020" TEXT,
                "40021" TEXT,
                "40027" INTEGER,
                "40030" INTEGER,
                "40033" INTEGER,
                "40050" INTEGER,
                "40093" TEXT,
                "40800" BLOB
            );
            INSERT INTO group_msg_table VALUES
                (101, 1, 2, 0, 'u_alice', '100001', 501, 100001, 123456, {now_ts - 3600}, '群名片爱丽丝', '爱丽丝', 0, X'{msg1_blob}'),
                (102, 2, 2, 0, 'u_bob',   '100002', 502, 100002, 234567, {now_ts - 1800}, '', '鲍勃', 0, X'{msg2_blob}');
            INSERT INTO c2c_msg_table VALUES
                (201, 1, 1, 0, 'u_alice', 'u_alice', 901, 123456, 123456, {now_ts - 900}, '', X'{c2c_blob}');
            """
            wal_msg_sql = f"""
            INSERT INTO group_msg_table VALUES
                (103, 3, 2, 1, 'u_me', '100001', 501, 100001, 345678, {now_ts - 60}, '我自己', '我', 1, X'{msg3_wal_blob}');
            """
            create_pure_python_ntqq_db(nt_db / "nt_msg.db", TEST_KEY, init_msg_sql, wal_sql=wal_msg_sql)

            pb_group_name = _pb_bytes(1, "极客研究二群".encode("utf-8")).hex()
            group_info_sql = f"""
            CREATE TABLE group_list (groupCode INTEGER PRIMARY KEY, groupName TEXT, detail BLOB);
            INSERT INTO group_list VALUES (100001, 'AI工具实战群', NULL);
            INSERT INTO group_list VALUES (100002, '', X'{pb_group_name}');
            """
            create_pure_python_ntqq_db(nt_db / "group_info.db", TEST_KEY, group_info_sql)

            profile_sql = """
            CREATE TABLE profile_info_v6 ("40001" TEXT, "40002" TEXT, "40006" TEXT, "40007" TEXT);
            INSERT INTO profile_info_v6 VALUES ('123456', 'u_alice', '爱丽丝原名', '备注爱丽丝');
            """
            create_pure_python_ntqq_db(nt_db / "profile_info.db", TEST_KEY, profile_sql)
            (nt_db / "recent_contact.db").write_bytes(build_ntqq_header(b"HMAC_SHA1"))

            old_env = {
                "QQ_LOCAL_VAULT_DIR": os.environ.get("QQ_LOCAL_VAULT_DIR"),
                "QQ_LOCAL_VAULT_CONFIG": os.environ.get("QQ_LOCAL_VAULT_CONFIG"),
            }
            os.environ["QQ_LOCAL_VAULT_DIR"] = str(vault_dir)
            os.environ["QQ_LOCAL_VAULT_CONFIG"] = str(cfg_file)
            try:
                rc, out = self._run_cli(["--data-dir", str(nt_db), "status"])
                self.assertEqual(rc, 0)
                st = json.loads(out)
                self.assertFalse(st["has_key"])
                self.assertTrue(st["needs_refresh"])
                self.assertEqual(st["formats"].get("ntqq-sqlcipher4"), 3)
                self.assertEqual(st["formats"].get("ntqq-empty-header"), 1)
                self.assertGreaterEqual(st["wal_count"], 1)
                self.assertNotIn("data_dir", st)

                rc, _ = self._run_cli(["--data-dir", str(nt_db), "import-key", "--key-stdin"], stdin_text="WrongKey_16Byte!\n")
                self.assertNotEqual(rc, 0)

                rc, out = self._run_cli(["--data-dir", str(nt_db), "import-key", "--key-stdin"], stdin_text=TEST_KEY + "\n")
                self.assertEqual(rc, 0)
                self.assertNotIn(TEST_KEY, out)
                imp = json.loads(out)
                self.assertEqual(imp["validated_count"], 3)
                saved_key_file = vault_dir / "private" / imp["key_file"]
                self.assertEqual(saved_key_file.stat().st_mode & 0o777, 0o600)
                self.assertEqual(saved_key_file.parent.stat().st_mode & 0o777, 0o700)

                rc, out = self._run_cli(["--data-dir", str(nt_db), "verify-key"])
                self.assertEqual(rc, 0)
                self.assertTrue(json.loads(out)["valid"])

                rc, out = self._run_cli(["--data-dir", str(nt_db), "decrypt", "--mode", "full", "--all-dbs"])
                self.assertEqual(rc, 0)
                dec = json.loads(out)
                self.assertEqual(dec["decrypted_count"], 3)
                self.assertEqual(dec["skipped_empty_count"], 1)
                self.assertGreater(dec["databases"]["nt_msg.db"]["wal_frames_applied"], 0)

                snap = qq_common.latest_snapshot(vault_dir)
                assert snap is not None
                self.assertEqual(snap.stat().st_mode & 0o777, 0o700)
                self.assertEqual((snap / "nt_msg.db").stat().st_mode & 0o777, 0o600)
                plain_head = (snap / "nt_msg.db").read_bytes()[:24]
                self.assertEqual(plain_head[:16], qq_crypto.SQLITE_MAGIC)
                self.assertEqual(plain_head[18:20], b"\x01\x01")

                rc, out = self._run_cli(["--data-dir", str(nt_db), "decrypt", "--mode", "incremental"])
                self.assertEqual(rc, 0)
                inc = json.loads(out)
                self.assertEqual(inc["reused_count"], 3)
                self.assertEqual(inc["decrypted_count"], 0)

                rc, out = self._run_cli(["groups"])
                self.assertEqual(rc, 0)
                grp_data = json.loads(out)
                by_key = {g["session_key"]: g for g in grp_data["groups"]}
                self.assertEqual(by_key[501]["group_name"], "AI工具实战群")
                self.assertEqual(by_key[502]["group_name"], "极客研究二群")
                self.assertIn("群号已隐藏", by_key[501]["group_id"])

                rc, out = self._run_cli(["groups", "--include-identifiers"])
                self.assertEqual(rc, 0)
                by_key_raw = {g["session_key"]: g for g in json.loads(out)["groups"]}
                self.assertEqual(by_key_raw[501]["group_id"], "100001")

                rc, out = self._run_cli(["history", "--group", "AI工具实战群"])
                self.assertEqual(rc, 0)
                hist = json.loads(out)
                self.assertEqual(hist["count"], 2)
                self.assertEqual(hist["messages"][0]["sender_name"], "群名片爱丽丝")
                self.assertIn("WAL实时新消息", hist["messages"][1]["text"])
                self.assertEqual(hist["messages"][1]["reply_preview"], "第一条群聊消息")

                # Media cache check: legitimate file resolves, out-of-root / traversal / symlink escapes are blocked.
                rc, out = self._run_cli(["history", "--group", "502", "--media"])
                self.assertEqual(rc, 0)
                media_items = json.loads(out)["messages"][0]["media"]
                self.assertEqual(len(media_items), 4)
                self.assertTrue(media_items[0]["cached_exists"])
                self.assertFalse(media_items[1]["cached_exists"])
                self.assertFalse(media_items[2]["cached_exists"])
                self.assertFalse(media_items[3]["cached_exists"])

                rc, out = self._run_cli(["sessions"])
                self.assertEqual(rc, 0)
                sess_titles = {s["title"] for s in json.loads(out)["sessions"]}
                self.assertIn("备注爱丽丝", sess_titles)

                rc, out = self._run_cli(["contacts", "--query", "爱丽丝"])
                self.assertEqual(rc, 0)
                self.assertEqual(json.loads(out)["count"], 1)

                rc, out = self._run_cli(["search", "WAL实时新消息", "--all"])
                self.assertEqual(rc, 0)
                self.assertEqual(json.loads(out)["count"], 1)

                digest_md = root / "exports" / "digest.md"
                rc, out = self._run_cli(["digest-source", "--since", "7d", "--output", str(digest_md)])
                self.assertEqual(rc, 0)
                self.assertIn("WAL实时新消息", digest_md.read_text(encoding="utf-8"))
                self.assertEqual(digest_md.stat().st_mode & 0o777, 0o600)
                rc, _ = self._run_cli(["digest-source", "--since", "7d", "--output", str(digest_md)])
                self.assertNotEqual(rc, 0)

                exp_md = root / "exports" / "export.md"
                rc, out = self._run_cli(["export", "--all-groups", "--export-format", "markdown", "--output", str(exp_md)])
                self.assertEqual(rc, 0)
                self.assertIn("极客研究二群", exp_md.read_text(encoding="utf-8"))
                self.assertEqual(exp_md.stat().st_mode & 0o777, 0o600)
                rc, _ = self._run_cli(["export", "--all-groups", "--output", str(exp_md)])
                self.assertNotEqual(rc, 0)

                future_mtime = time.time() + 120
                os.utime(nt_db / "nt_msg.db", (future_mtime, future_mtime))
                stderr_capture = io.StringIO()
                old_stderr = sys.stderr
                try:
                    sys.stderr = stderr_capture
                    rc_f, out_f = self._run_cli(["--data-dir", str(nt_db), "groups", "--fresh"])
                finally:
                    sys.stderr = old_stderr
                self.assertEqual(rc_f, 0, out_f)
                fresh_groups = json.loads(out_f)
                self.assertEqual(len(fresh_groups["groups"]), 2)
                rc_st2, out_st2 = self._run_cli(["--data-dir", str(nt_db), "status"])
                self.assertEqual(rc_st2, 0)
                self.assertFalse(json.loads(out_st2)["needs_refresh"])
            finally:
                for k, v in old_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v


class PublicHygieneTests(unittest.TestCase):
    def test_public_package_contains_no_private_paths_subprocesses_or_binaries(self) -> None:
        skill_mds = list(SKILL_ROOT.rglob("SKILL.md"))
        self.assertEqual(skill_mds, [SKILL_ROOT / "SKILL.md"])

        forbidden_tokens = (
            "/" + "Users/",
            "/" + "home/",
            "qqdb" + "key",
            "fetch" + "-key",
            "Volumes/" + "素材盘",
        )
        forbidden_runtime_imports = {"subprocess", "urllib", "http", "socket", "requests", "frida"}

        for path in SKILL_ROOT.rglob("*"):
            if "__pycache__" in path.parts:
                continue
            self.assertFalse(path.is_symlink(), f"unexpected symlink: {path}")
            if path.is_dir():
                continue
            self.assertNotIn(path.suffix.lower(), {".db", ".sqlite", ".sqlite3", ".dylib", ".so", ".exe"})
            text = path.read_text(encoding="utf-8")
            for token in forbidden_tokens:
                self.assertNotIn(token, text, f"forbidden token {token!r} found in {path.name}")

            if path.suffix == ".py":
                tree = ast.parse(text, filename=str(path))
                if path.name != "test_qq_local_vault.py":
                    for node in ast.walk(tree):
                        if isinstance(node, ast.Import):
                            for alias in node.names:
                                root_mod = alias.name.split(".")[0]
                                self.assertNotIn(root_mod, forbidden_runtime_imports, f"{root_mod} imported in {path.name}")
                        elif isinstance(node, ast.ImportFrom) and node.module:
                            root_mod = node.module.split(".")[0]
                            self.assertNotIn(root_mod, forbidden_runtime_imports, f"{root_mod} imported in {path.name}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
