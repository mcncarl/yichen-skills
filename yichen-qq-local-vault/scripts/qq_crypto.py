#!/usr/bin/env python3
"""Offline NTQQ SQLCipher4 + WAL page-level decryption primitives."""

from __future__ import annotations

import hashlib
import hmac
import os
import struct
from pathlib import Path


CUSTOM_HEADER_SIZE = 1024
PAGE_SIZE = 4096
SALT_LEN = 16
KDF_ITER = 4000
SQLITE_MAGIC = b"SQLite format 3\x00"
NTQQ_MARKER = b"QQ_NT DB"


def _require_aes():
    try:
        from Crypto.Cipher import AES
    except ImportError as exc:
        raise SystemExit(
            "缺少 pycryptodome 依赖（Crypto.Cipher.AES）；请先在当前 Python 环境执行: pip install pycryptodome"
        ) from exc
    return AES


def parse_ntqq_header(data: bytes, file_size: int | None = None) -> dict:
    """Detect database format and HMAC/reserve geometry from leading bytes."""
    total_size = len(data) if file_size is None else int(file_size)
    if data.startswith(SQLITE_MAGIC):
        return {
            "format": "sqlite",
            "custom_header": 0,
            "hmac_algo": None,
            "hmac_len": 0,
            "reserve": 0,
            "file_size": total_size,
        }

    if len(data) >= CUSTOM_HEADER_SIZE and NTQQ_MARKER in data[:128]:
        header = data[:CUSTOM_HEADER_SIZE]
        if b"HMAC_SHA512" in header:
            hmac_algo, hmac_len, reserve = "sha512", 64, 80
        elif b"HMAC_SHA256" in header:
            hmac_algo, hmac_len, reserve = "sha256", 32, 48
        else:
            hmac_algo, hmac_len, reserve = "sha1", 20, 48

        if total_size == CUSTOM_HEADER_SIZE:
            fmt = "ntqq-empty-header"
        elif total_size >= CUSTOM_HEADER_SIZE + PAGE_SIZE:
            fmt = "ntqq-sqlcipher4"
        else:
            fmt = "unknown"

        return {
            "format": fmt,
            "custom_header": CUSTOM_HEADER_SIZE,
            "hmac_algo": hmac_algo,
            "hmac_len": hmac_len,
            "reserve": reserve,
            "file_size": total_size,
        }

    return {
        "format": "unknown",
        "custom_header": 0,
        "hmac_algo": None,
        "hmac_len": 0,
        "reserve": 0,
        "file_size": total_size,
    }


def inspect_database_file(path: Path) -> dict:
    """Inspect a single .db file without modifying it."""
    size = path.stat().st_size
    with path.open("rb") as handle:
        head = handle.read(CUSTOM_HEADER_SIZE)
    return parse_ntqq_header(head, file_size=size)


def derive_keys(passphrase: str | bytes, salt: bytes) -> tuple[bytes, bytes]:
    """Derive SQLCipher4 AES-256 page key and HMAC key via PBKDF2-HMAC-SHA512."""
    if len(salt) != SALT_LEN:
        raise ValueError(f"salt length must be {SALT_LEN} bytes")
    raw = passphrase.encode("utf-8") if isinstance(passphrase, str) else bytes(passphrase)
    if not raw:
        raise ValueError("passphrase must not be empty")
    page_key = hashlib.pbkdf2_hmac("sha512", raw, salt, KDF_ITER, dklen=32)
    hsalt = bytes(byte ^ 0x3A for byte in salt)
    mac_key = hashlib.pbkdf2_hmac("sha512", page_key, hsalt, 2, dklen=32)
    return page_key, mac_key


def page_hmac(
    mac_key: bytes,
    ciphertext: bytes,
    iv: bytes,
    page_no: int,
    hmac_algo: str = "sha1",
) -> bytes:
    """Compute SQLCipher4 per-page HMAC over ct || iv || le32(page_no)."""
    digest = hmac.new(mac_key, digestmod=hmac_algo)
    digest.update(ciphertext)
    digest.update(iv)
    digest.update(struct.pack("<I", page_no))
    return digest.digest()


def decrypt_slot(
    slot: bytes,
    page_no: int,
    page_key: bytes,
    mac_key: bytes,
    *,
    hmac_algo: str = "sha1",
    hmac_len: int = 20,
    reserve: int = 48,
) -> tuple[bytes, bool]:
    """Decrypt one 4096-byte SQLCipher4 page slot (1-based page_no)."""
    if len(slot) != PAGE_SIZE:
        raise ValueError(f"slot must be exactly {PAGE_SIZE} bytes")
    if page_no < 1:
        raise ValueError("page_no must be >= 1")

    aes_cls = _require_aes()
    iv_start = PAGE_SIZE - reserve
    mac_start = iv_start + 16
    mac_end = mac_start + hmac_len
    iv = slot[iv_start:mac_start]
    expected_mac = slot[mac_start:mac_end]

    if page_no == 1:
        ciphertext = slot[SALT_LEN:iv_start]
    else:
        ciphertext = slot[0:iv_start]

    mac_ok = hmac.compare_digest(
        page_hmac(mac_key, ciphertext, iv, page_no, hmac_algo=hmac_algo),
        expected_mac,
    )
    plaintext_body = aes_cls.new(page_key, aes_cls.MODE_CBC, iv).decrypt(ciphertext)
    if page_no == 1:
        plain_page = SQLITE_MAGIC + plaintext_body + (b"\x00" * reserve)
    else:
        plain_page = plaintext_body + (b"\x00" * reserve)
    return plain_page, mac_ok


def verify_key(passphrase: str | bytes, db_path: Path) -> bool:
    """Verify passphrase against page 1 header and HMAC of an NTQQ database."""
    try:
        size = db_path.stat().st_size
        if size < CUSTOM_HEADER_SIZE + PAGE_SIZE:
            return False
        with db_path.open("rb") as handle:
            buf = handle.read(CUSTOM_HEADER_SIZE + PAGE_SIZE)
    except OSError:
        return False

    info = parse_ntqq_header(buf[:CUSTOM_HEADER_SIZE], file_size=size)
    if info["format"] != "ntqq-sqlcipher4":
        return False

    slot1 = buf[CUSTOM_HEADER_SIZE : CUSTOM_HEADER_SIZE + PAGE_SIZE]
    salt = slot1[:SALT_LEN]
    try:
        page_key, mac_key = derive_keys(passphrase, salt)
        plain, mac_ok = decrypt_slot(
            slot1,
            1,
            page_key,
            mac_key,
            hmac_algo=info["hmac_algo"],
            hmac_len=info["hmac_len"],
            reserve=info["reserve"],
        )
    except ValueError:
        return False

    if not mac_ok:
        return False
    if not plain.startswith(SQLITE_MAGIC):
        return False
    declared_page_size = int.from_bytes(plain[16:18], "big")
    if declared_page_size == 1:
        declared_page_size = 65536
    if declared_page_size != PAGE_SIZE:
        return False
    if plain[20] < info["reserve"]:
        return False
    return plain[100] in (0x02, 0x05, 0x0A, 0x0D)


def _wal_checksum(buf: bytes, endian: str, s0: int = 0, s1: int = 0) -> tuple[int, int]:
    """SQLite native WAL cumulative checksum."""
    words = struct.unpack(f"{endian}{len(buf) // 4}I", buf)
    for index in range(0, len(words), 2):
        s0 = (s0 + words[index] + s1) & 0xFFFFFFFF
        s1 = (s1 + words[index + 1] + s0) & 0xFFFFFFFF
    return s0, s1


def iter_committed_wal_frames(
    wal_bytes: bytes,
    page_size: int = PAGE_SIZE,
) -> list[tuple[int, int, bytes]]:
    """Return validated committed WAL frames up to the last commit marker."""
    if len(wal_bytes) < 32:
        return []
    magic = struct.unpack(">I", wal_bytes[:4])[0]
    if magic == 0x377F0682:
        endian = "<"
    elif magic == 0x377F0683:
        endian = ">"
    else:
        return []

    declared_size = struct.unpack(">I", wal_bytes[8:12])[0]
    if declared_size == 1:
        declared_size = 65536
    if declared_size != page_size:
        return []

    hs0, hs1 = _wal_checksum(wal_bytes[:24], endian, 0, 0)
    exp_hs0, exp_hs1 = struct.unpack(">II", wal_bytes[24:32])
    if (hs0, hs1) != (exp_hs0, exp_hs1):
        return []

    salt = wal_bytes[16:24]
    frame_size = 24 + page_size
    frames: list[tuple[int, int, bytes]] = []
    s0, s1 = hs0, hs1
    offset = 32

    while offset + frame_size <= len(wal_bytes):
        header = wal_bytes[offset : offset + 24]
        page_data = wal_bytes[offset + 24 : offset + frame_size]
        pgno, commit_pages = struct.unpack(">II", header[:8])
        if pgno < 1 or header[8:16] != salt:
            break
        s0, s1 = _wal_checksum(header[:8], endian, s0, s1)
        s0, s1 = _wal_checksum(page_data, endian, s0, s1)
        fs0, fs1 = struct.unpack(">II", header[16:24])
        if (s0, s1) != (fs0, fs1):
            break
        frames.append((pgno, commit_pages, page_data))
        offset += frame_size

    last_commit = -1
    for idx, (_, commit_pages, _) in enumerate(frames):
        if commit_pages > 0:
            last_commit = idx
    return frames[: last_commit + 1] if last_commit >= 0 else []


def _normalize_sqlite_journal_mode(handle) -> None:
    """Clear WAL journal mode flags on page 1 so standalone snapshots open cleanly."""
    handle.seek(0)
    head = bytearray(handle.read(100))
    if len(head) >= 20 and head.startswith(SQLITE_MAGIC):
        changed = False
        if head[18] == 2:
            head[18] = 1
            changed = True
        if head[19] == 2:
            head[19] = 1
            changed = True
        if changed:
            handle.seek(0)
            handle.write(head)


def decrypt_database(
    source: Path,
    destination: Path,
    passphrase: str | bytes,
    *,
    apply_wal: bool = True,
    allow_corrupt: bool = False,
    max_mac_mismatches: int = 8,
) -> dict:
    """Decrypt an NTQQ SQLCipher4 database (plus committed WAL frames) into a new file."""
    if destination.exists():
        raise FileExistsError(f"拒绝覆盖已有输出文件: {destination}")

    info = inspect_database_file(source)
    fmt = info["format"]
    if fmt == "ntqq-empty-header":
        return {
            "status": "skipped_empty_header",
            "format": fmt,
            "hmac_algo": info["hmac_algo"],
            "pages": 0,
            "wal_frames_applied": 0,
            "mac_mismatches": 0,
            "wal_mac_mismatches": 0,
            "output_bytes": 0,
        }
    if fmt not in ("ntqq-sqlcipher4", "sqlite"):
        raise ValueError(f"不支持的数据库格式 ({fmt}): {source.name}")

    wal_path = Path(str(source) + "-wal")
    wal_frames = (
        iter_committed_wal_frames(wal_path.read_bytes(), PAGE_SIZE)
        if apply_wal and wal_path.exists()
        else []
    )

    destination.parent.mkdir(parents=True, exist_ok=True)
    part_path = destination.parent / f".{destination.name}.part"
    if part_path.exists():
        raise FileExistsError(f"存在未清理临时文件: {part_path}")

    pages_written = 0
    wal_applied = 0
    mac_mismatches = 0
    wal_mac_mismatches = 0
    bad_pages: list[int] = []

    try:
        with source.open("rb") as src, part_path.open("w+b") as out:
            if fmt == "sqlite":
                while True:
                    slot = src.read(PAGE_SIZE)
                    if len(slot) < PAGE_SIZE:
                        break
                    out.write(slot)
                    pages_written += 1

                final_pages = None
                for pgno, commit_pages, page_data in wal_frames:
                    target_offset = (pgno - 1) * PAGE_SIZE
                    out.seek(0, os.SEEK_END)
                    end_pos = out.tell()
                    if target_offset > end_pos:
                        out.write(b"\x00" * (target_offset - end_pos))
                    out.seek(target_offset)
                    out.write(page_data)
                    wal_applied += 1
                    if commit_pages > 0:
                        final_pages = commit_pages
                if final_pages is not None:
                    out.truncate(final_pages * PAGE_SIZE)
                _normalize_sqlite_journal_mode(out)
                out.seek(0, os.SEEK_END)
                output_bytes = out.tell()
            else:
                src.seek(CUSTOM_HEADER_SIZE)
                first_slot = src.read(PAGE_SIZE)
                if len(first_slot) != PAGE_SIZE:
                    raise ValueError(f"数据库首页不完整: {source.name}")

                salt = first_slot[:SALT_LEN]
                page_key, mac_key = derive_keys(passphrase, salt)
                hmac_algo = info["hmac_algo"]
                hmac_len = info["hmac_len"]
                reserve = info["reserve"]

                plain1, mac_ok1 = decrypt_slot(
                    first_slot,
                    1,
                    page_key,
                    mac_key,
                    hmac_algo=hmac_algo,
                    hmac_len=hmac_len,
                    reserve=reserve,
                )
                if not mac_ok1 or not plain1.startswith(SQLITE_MAGIC):
                    raise ValueError("密钥校验失败（第 1 页 HMAC 或 SQLite 魔数不匹配）")
                out.write(plain1)
                pages_written = 1

                page_no = 2
                while True:
                    slot = src.read(PAGE_SIZE)
                    if len(slot) < PAGE_SIZE:
                        break
                    plain, mac_ok = decrypt_slot(
                        slot,
                        page_no,
                        page_key,
                        mac_key,
                        hmac_algo=hmac_algo,
                        hmac_len=hmac_len,
                        reserve=reserve,
                    )
                    if not mac_ok:
                        mac_mismatches += 1
                        if len(bad_pages) < 20:
                            bad_pages.append(page_no)
                        if not allow_corrupt and mac_mismatches > max_mac_mismatches:
                            raise ValueError(
                                f"页 HMAC 失配过多 ({mac_mismatches} > {max_mac_mismatches})，"
                                "请核对密钥或启用 --allow-corrupt"
                            )
                    out.write(plain)
                    pages_written += 1
                    page_no += 1

                final_pages = None
                for pgno, commit_pages, enc_page in wal_frames:
                    plain_wal, wal_ok = decrypt_slot(
                        enc_page,
                        pgno,
                        page_key,
                        mac_key,
                        hmac_algo=hmac_algo,
                        hmac_len=hmac_len,
                        reserve=reserve,
                    )
                    if not wal_ok:
                        wal_mac_mismatches += 1
                        if not allow_corrupt and (
                            pgno == 1 or (mac_mismatches + wal_mac_mismatches) > max_mac_mismatches
                        ):
                            raise ValueError(f"WAL 第 {pgno} 页 HMAC 校验失败")
                    target_offset = (pgno - 1) * PAGE_SIZE
                    out.seek(0, os.SEEK_END)
                    end_pos = out.tell()
                    if target_offset > end_pos:
                        out.write(b"\x00" * (target_offset - end_pos))
                    out.seek(target_offset)
                    out.write(plain_wal)
                    wal_applied += 1
                    if commit_pages > 0:
                        final_pages = commit_pages

                if final_pages is not None:
                    out.truncate(final_pages * PAGE_SIZE)

                _normalize_sqlite_journal_mode(out)
                out.seek(0, os.SEEK_END)
                output_bytes = out.tell()

        os.chmod(part_path, 0o600)
        os.replace(part_path, destination)
    except Exception:
        if part_path.exists():
            part_path.unlink()
        raise

    return {
        "status": "decrypted",
        "format": fmt,
        "hmac_algo": info["hmac_algo"],
        "pages": pages_written,
        "wal_frames_applied": wal_applied,
        "mac_mismatches": mac_mismatches,
        "wal_mac_mismatches": wal_mac_mismatches,
        "bad_pages_sample": bad_pages,
        "output_bytes": output_bytes,
    }
