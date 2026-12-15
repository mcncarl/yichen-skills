#!/usr/bin/env python3
"""Read-only CLI for offline macOS NTQQ (QQ) local vault snapshots."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from qq_common import (
    choose_dataset,
    dataset_id,
    discover_datasets,
    file_fingerprint,
    find_key_file,
    inspect_dataset,
    iter_databases,
    latest_snapshot,
    load_config,
    load_passphrase,
    mask_identifier,
    save_validated_key,
    utc_now,
    validate_passphrase,
    vault_root,
)
from qq_crypto import decrypt_database
from qq_proto import extract_wire_strings, parse_40800


DIRECTION_LABELS = {
    0: "他人",
    1: "本人",
    2: "本人",
    3: "系统",
}

MEDIA_SUBDIRS = ("Pic", "File", "Video", "Ptt")


def _quote_ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def connect_ro(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return row is not None


def table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({_quote_ident(table)})")}


def format_ts(value) -> str:
    try:
        stamp = int(value or 0)
    except (TypeError, ValueError):
        return ""
    if stamp > 20_000_000_000:
        stamp //= 1000
    if stamp <= 0:
        return ""
    return datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M:%S")


def parse_time_arg(value: str | None) -> int | None:
    if not value:
        return None
    text = value.strip()
    rel = re.fullmatch(r"(\d+)\s*([smhdw])", text, re.I)
    if rel:
        amount = int(rel.group(1))
        unit = rel.group(2).lower()
        mult = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[unit]
        return int(time.time()) - amount * mult
    if text.isdigit():
        ts = int(text)
        return ts // 1000 if ts > 20_000_000_000 else ts
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return int(datetime.strptime(text, fmt).timestamp())
        except ValueError:
            continue
    raise SystemExit(f"无法解析时间参数: {value}")


def snapshot_path(explicit: str | None, *, args: argparse.Namespace | None = None) -> Path:
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_dir():
            raise SystemExit(f"快照目录不存在: {path}")
        return path
    if args is not None and getattr(args, "fresh", False):
        ds = choose_dataset(getattr(args, "data_dir", None))
        info = inspect_dataset(ds)
        ds_id = info["dataset_id"]
        snap = latest_snapshot()
        snap_manifest = load_manifest(snap) if snap else {}
        same_ds = snap is not None and snap_manifest.get("dataset_id") == ds_id
        snap_source_mtime = float(snap_manifest.get("source_latest_mtime") or 0.0) if same_ds else 0.0
        needs_refresh = (not same_ds) or (info["latest_mtime"] > snap_source_mtime + 1e-6)
        if needs_refresh:
            key_file = find_key_file(dataset_id_filter=ds_id)
            if key_file is None:
                if same_ds and snap is not None:
                    print(f"[qq-local-vault] 未找到数据集 {ds_id} 密钥，沿用既有快照 {snap.name}", file=sys.stderr)
                    return snap
                raise SystemExit("尚无可用解密快照且未找到已保存密钥；请先运行 import-key --key-stdin")
            dec_args = argparse.Namespace(
                data_dir=str(ds),
                snapshot=None,
                show_paths=False,
                include_identifiers=False,
                format="json",
                mode="incremental" if same_ds else "full",
                all_dbs=False,
                allow_corrupt=False,
                key_path=str(key_file),
            )
            with contextlib.redirect_stdout(sys.stderr):
                cmd_decrypt(dec_args)
    snap = latest_snapshot()
    if snap is None:
        raise SystemExit("尚无解密快照；请先运行 import-key 与 decrypt（或查询时加 --fresh）")
    return snap


def load_manifest(snapshot: Path) -> dict:
    manifest_file = snapshot / "manifest.json"
    if not manifest_file.is_file():
        return {}
    try:
        with manifest_file.open(encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def emit(data, fmt: str = "json", text_lines: list[str] | None = None) -> None:
    if fmt == "text" and text_lines is not None:
        print("\n".join(text_lines))
        return
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _write_private_output(out_path: Path, content: str) -> None:
    """Create a new export/digest file with mode 0600; never overwrite existing files."""
    if out_path.exists():
        raise SystemExit(f"拒绝覆盖已有输出文件: {out_path}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with out_path.open("x", encoding="utf-8") as handle:
            handle.write(content)
    except FileExistsError as exc:
        raise SystemExit(f"拒绝覆盖已有输出文件: {out_path}") from exc
    os.chmod(out_path, 0o600)


def load_profiles(snapshot: Path) -> dict[str, dict]:
    """Load uid -> {nickname, remark, qq} from profile_info.db when present."""
    path = snapshot / "profile_info.db"
    profiles: dict[str, dict] = {}
    if not path.is_file():
        return profiles

    with connect_ro(path) as conn:
        for table in ("profile_info_v6", "buddy_list"):
            if not table_exists(conn, table):
                continue
            cols = table_columns(conn, table)
            if "40002" not in cols:
                continue
            select_cols = [c for c in ("40001", "40002", "40006", "40007") if c in cols]
            quoted = ", ".join(_quote_ident(c) for c in select_cols)
            for row in conn.execute(f"SELECT {quoted} FROM {_quote_ident(table)} WHERE \"40002\" IS NOT NULL"):
                uid = str(row["40002"] or "").strip()
                if not uid:
                    continue
                entry = profiles.setdefault(uid, {"uid": uid, "qq": None, "nickname": "", "remark": ""})
                if "40001" in select_cols and row["40001"]:
                    entry["qq"] = str(row["40001"]).strip()
                if "40006" in select_cols and row["40006"] and not entry["nickname"]:
                    entry["nickname"] = str(row["40006"]).strip()
                if "40007" in select_cols and row["40007"] and not entry["remark"]:
                    entry["remark"] = str(row["40007"]).strip()
    return profiles


def _is_plausible_group_name(text: str) -> bool:
    s = text.strip()
    if not s or len(s) > 120:
        return False
    if s.startswith(("u_", "http://", "https://", "/")):
        return False
    if re.fullmatch(r"[0-9a-fA-F]{16,}", s):
        return False
    if re.fullmatch(r"\d+", s):
        return False
    return True


def load_group_names(snapshot: Path, known_group_ids: set[int]) -> dict[int, str]:
    """Extract group_id -> group_name from group_info.db across TEXT or BLOB schemas."""
    path = snapshot / "group_info.db"
    names: dict[int, str] = {}
    if not path.is_file():
        return names

    preferred_name_cols = ("remarkName", "group_remark", "60026", "groupName", "group_name", "60007", "name")
    preferred_id_cols = ("groupCode", "group_code", "group_id", "60001", "40030")

    with connect_ro(path) as conn:
        tables = [
            str(r[0])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        for table in tables:
            cols = [str(r[1]) for r in conn.execute(f"PRAGMA table_info({_quote_ident(table)})")]
            if not cols:
                continue
            try:
                rows = conn.execute(f"SELECT * FROM {_quote_ident(table)}").fetchall()
            except sqlite3.DatabaseError:
                continue
            for row in rows:
                gid: int | None = None
                if known_group_ids:
                    for col in cols:
                        val = row[col]
                        if isinstance(val, int) and val in known_group_ids:
                            gid = val
                            break
                        if isinstance(val, str) and val.isdigit() and int(val) in known_group_ids:
                            gid = int(val)
                            break
                if gid is None:
                    for col in preferred_id_cols:
                        if col in cols:
                            val = row[col]
                            if isinstance(val, int) and val >= 10000:
                                gid = val
                                break
                            if isinstance(val, str) and val.isdigit() and int(val) >= 10000:
                                gid = int(val)
                                break
                if gid is None or gid in names:
                    continue

                chosen = ""
                for col in preferred_name_cols:
                    if col in cols and isinstance(row[col], str) and _is_plausible_group_name(row[col]):
                        chosen = row[col].strip()
                        break
                if not chosen:
                    for col in cols:
                        val = row[col]
                        if isinstance(val, str) and _is_plausible_group_name(val):
                            chosen = val.strip()
                            break
                if not chosen:
                    for col in cols:
                        val = row[col]
                        if isinstance(val, (bytes, bytearray)) and val:
                            for candidate in extract_wire_strings(bytes(val)):
                                if _is_plausible_group_name(candidate):
                                    chosen = candidate
                                    break
                        if chosen:
                            break
                if chosen:
                    names[gid] = chosen
    return names


def fetch_group_summaries(snapshot: Path) -> list[dict]:
    msg_db = snapshot / "nt_msg.db"
    if not msg_db.is_file():
        raise SystemExit(f"快照缺少 nt_msg.db: {snapshot}")

    with connect_ro(msg_db) as conn:
        if not table_exists(conn, "group_msg_table"):
            return []
        rows = conn.execute(
            'SELECT "40027" AS session_key, COUNT(*) AS cnt, '
            'MIN("40050") AS first_ts, MAX("40050") AS last_ts, MAX("40030") AS group_id '
            'FROM group_msg_table WHERE "40027" IS NOT NULL '
            'GROUP BY "40027" ORDER BY MAX("40050") DESC'
        ).fetchall()

    known_gids = {int(r["group_id"]) for r in rows if r["group_id"]}
    group_names = load_group_names(snapshot, known_gids)

    items = []
    for r in rows:
        skey = int(r["session_key"])
        gid = int(r["group_id"] or 0)
        name = group_names.get(gid) or f"群聊#{skey}"
        items.append(
            {
                "chat_type": "group",
                "session_key": skey,
                "group_id_raw": gid,
                "group_name": name,
                "message_count": int(r["cnt"] or 0),
                "first_ts": int(r["first_ts"] or 0),
                "last_ts": int(r["last_ts"] or 0),
                "first_time": format_ts(r["first_ts"]),
                "last_time": format_ts(r["last_ts"]),
            }
        )
    return items


def fetch_c2c_summaries(snapshot: Path, profiles: dict[str, dict]) -> list[dict]:
    msg_db = snapshot / "nt_msg.db"
    if not msg_db.is_file():
        return []
    with connect_ro(msg_db) as conn:
        if not table_exists(conn, "c2c_msg_table"):
            return []
        rows = conn.execute(
            'SELECT "40027" AS session_key, COUNT(*) AS cnt, '
            'MIN("40050") AS first_ts, MAX("40050") AS last_ts, '
            'MAX("40030") AS peer_qq, MIN("40021") AS peer_uid '
            'FROM c2c_msg_table WHERE "40027" IS NOT NULL '
            'GROUP BY "40027" ORDER BY MAX("40050") DESC'
        ).fetchall()

    items = []
    for r in rows:
        skey = int(r["session_key"])
        peer_qq = int(r["peer_qq"] or 0)
        uid = str(r["peer_uid"] or "").strip()
        prof = profiles.get(uid, {})
        display = prof.get("remark") or prof.get("nickname") or f"私聊#{skey}"
        items.append(
            {
                "chat_type": "c2c",
                "session_key": skey,
                "peer_qq_raw": peer_qq,
                "peer_uid_raw": uid,
                "display_name": display,
                "message_count": int(r["cnt"] or 0),
                "first_ts": int(r["first_ts"] or 0),
                "last_ts": int(r["last_ts"] or 0),
                "first_time": format_ts(r["first_ts"]),
                "last_time": format_ts(r["last_ts"]),
            }
        )
    return items


def resolve_group_selector(groups: list[dict], selector: str) -> dict:
    needle = selector.strip()
    if not needle:
        raise SystemExit("请指定有效的 --group 参数")

    exact = [
        g
        for g in groups
        if str(g["session_key"]) == needle
        or (g["group_id_raw"] and str(g["group_id_raw"]) == needle)
        or g["group_name"] == needle
    ]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        candidates = ", ".join(f'{g["group_name"]}(session_key={g["session_key"]})' for g in exact[:10])
        raise SystemExit(f"命中多个群聊，请改用 session_key 精确指定: {candidates}")

    lower = needle.lower()
    fuzzy = [g for g in groups if lower in g["group_name"].lower()]
    if len(fuzzy) == 1:
        return fuzzy[0]
    if len(fuzzy) > 1:
        candidates = ", ".join(f'{g["group_name"]}(session_key={g["session_key"]})' for g in fuzzy[:10])
        raise SystemExit(f"关键词命中多个群聊，请改用 session_key 精确指定: {candidates}")
    raise SystemExit(f"未找到匹配的群聊: {selector}")


def _safe_nt_data_file(nt_data_root: Path, candidate: Path) -> Path | None:
    """Verify candidate is a regular file strictly inside nt_data_root without symlink escape."""
    try:
        resolved_root = nt_data_root.resolve(strict=True)
        resolved_target = candidate.resolve(strict=True)
    except OSError:
        return None
    if not resolved_target.is_relative_to(resolved_root):
        return None
    try:
        rel = candidate.relative_to(nt_data_root)
        cursor = nt_data_root
        for part in rel.parts:
            cursor = cursor / part
            if cursor.is_symlink():
                return None
    except ValueError:
        if candidate.is_symlink():
            return None
    return resolved_target if resolved_target.is_file() else None


def _resolve_media_cache(media_list: list[dict], nt_data_root: Path | None) -> list[dict]:
    enriched = []
    valid_root = nt_data_root if (nt_data_root is not None and nt_data_root.is_dir()) else None

    for item in media_list:
        copy_item = dict(item)
        local_rel = (item.get("local_path") or "").strip()
        filename = (item.get("filename") or "").strip()
        found_path: Path | None = None

        if valid_root is not None and local_rel:
            raw_path = Path(local_rel).expanduser()
            if raw_path.is_absolute():
                found_path = _safe_nt_data_file(valid_root, raw_path)
            elif ".." not in raw_path.parts:
                found_path = _safe_nt_data_file(valid_root, valid_root / raw_path)

        if found_path is None and valid_root is not None and filename:
            base_name = Path(filename).name
            if base_name and base_name not in (".", ".."):
                for subdir in MEDIA_SUBDIRS:
                    root = valid_root / subdir
                    if not root.is_dir() or root.is_symlink():
                        continue
                    for hit in root.rglob(base_name):
                        safe_hit = _safe_nt_data_file(valid_root, hit)
                        if safe_hit is not None:
                            found_path = safe_hit
                            break
                    if found_path is not None:
                        break

        copy_item["cached_exists"] = found_path is not None
        if found_path is not None:
            copy_item["cached_size"] = found_path.stat().st_size
            copy_item["cached_name"] = found_path.name
        enriched.append(copy_item)
    return enriched


def _resolve_sender_name(
    row: sqlite3.Row,
    is_group: bool,
    profiles: dict[str, dict],
    include_identifiers: bool,
) -> str:
    if is_group:
        card = (row["sender_card"] or "").strip()
        if card:
            return card
    nick = (row["sender_nick"] or "").strip()
    if nick:
        return nick
    uid = (row["sender_uid"] or "").strip()
    if uid and uid in profiles:
        prof = profiles[uid]
        name = prof.get("remark") or prof.get("nickname")
        if name:
            return name
    if row["sender_qq"]:
        return mask_identifier(row["sender_qq"], include_identifiers=include_identifiers, label="发送者") or "未知"
    if uid:
        return mask_identifier(uid, include_identifiers=include_identifiers, label="发送者") or "未知"
    return "未知"


def query_messages(
    snapshot: Path,
    *,
    is_group: bool,
    session_key: int | None,
    profiles: dict[str, dict],
    group_names: dict[int, str],
    start_ts: int | None = None,
    end_ts: int | None = None,
    limit: int | None = 100,
    offset: int = 0,
    include_media: bool = False,
    include_identifiers: bool = False,
    ascending: bool = True,
) -> list[dict]:
    msg_db = snapshot / "nt_msg.db"
    table = "group_msg_table" if is_group else "c2c_msg_table"
    manifest = load_manifest(snapshot)
    source_root = Path(manifest["source_root"]) if manifest.get("source_root") else None
    nt_data_root = source_root.parent / "nt_data" if source_root else None

    with connect_ro(msg_db) as conn:
        if not table_exists(conn, table):
            return []
        cols = table_columns(conn, table)
        card_expr = '"40090"' if (is_group and "40090" in cols) else "NULL"
        nick_expr = '"40093"' if "40093" in cols else "NULL"
        reply_expr = '"40850"' if "40850" in cols else "NULL"
        seq_expr = '"40003"' if "40003" in cols else "NULL"

        clauses = []
        params: list = []
        if session_key is not None:
            clauses.append('"40027" = ?')
            params.append(session_key)
        if start_ts is not None:
            clauses.append('"40050" >= ?')
            params.append(start_ts)
        if end_ts is not None:
            clauses.append('"40050" <= ?')
            params.append(end_ts)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        order_sql = 'ORDER BY "40050" ASC, "40001" ASC' if ascending else 'ORDER BY "40050" DESC, "40001" DESC'
        limit_sql = ""
        if limit is not None:
            limit_sql = "LIMIT ? OFFSET ?"
            params.extend([int(limit), int(offset)])

        sql = (
            f'SELECT "40001" AS msg_id, {seq_expr} AS msg_seq, "40027" AS session_key, '
            f'"40050" AS ts, "40013" AS direction, "40033" AS sender_qq, "40030" AS peer_id, '
            f'{card_expr} AS sender_card, {nick_expr} AS sender_nick, '
            f'"40020" AS sender_uid, {reply_expr} AS reply_seq, "40800" AS blob '
            f'FROM {_quote_ident(table)} {where_sql} {order_sql} {limit_sql}'
        )
        rows = conn.execute(sql, params).fetchall()

        reply_texts: dict[tuple[int, int], str] = {}
        if is_group and "40003" in cols:
            needed_replies = {
                (int(r["session_key"]), int(r["reply_seq"]))
                for r in rows
                if r["session_key"] is not None and r["reply_seq"]
            }
            for skey, rseq in needed_replies:
                ref_row = conn.execute(
                    'SELECT "40800" FROM group_msg_table WHERE "40027" = ? AND "40003" = ? LIMIT 1',
                    (skey, rseq),
                ).fetchone()
                if ref_row and ref_row[0]:
                    ref_parsed = parse_40800(ref_row[0])
                    if ref_parsed["text"]:
                        reply_texts[(skey, rseq)] = ref_parsed["text"][:100]

    messages: list[dict] = []
    for row in rows:
        parsed = parse_40800(row["blob"])
        skey = int(row["session_key"] or 0)
        peer_id = int(row["peer_id"] or 0)
        direction = int(row["direction"] or 0)
        sender_name = _resolve_sender_name(row, is_group, profiles, include_identifiers)

        item = {
            "msg_id": int(row["msg_id"]),
            "msg_seq": int(row["msg_seq"]) if row["msg_seq"] is not None else None,
            "chat_type": "group" if is_group else "c2c",
            "session_key": skey,
            "timestamp": int(row["ts"] or 0),
            "time": format_ts(row["ts"]),
            "direction": DIRECTION_LABELS.get(direction, str(direction)),
            "sender_name": sender_name,
            "sender_id": mask_identifier(row["sender_qq"], include_identifiers=include_identifiers, label="QQ"),
            "text": parsed["text"],
            "parse_status": parsed["status"],
        }
        if is_group:
            item["group_name"] = group_names.get(peer_id) or f"群聊#{skey}"
            item["group_id"] = mask_identifier(peer_id, include_identifiers=include_identifiers, label="群号")
        else:
            item["peer_id"] = mask_identifier(peer_id, include_identifiers=include_identifiers, label="QQ")

        reply_seq = int(row["reply_seq"] or 0)
        if reply_seq:
            item["reply_seq"] = reply_seq
            preview = reply_texts.get((skey, reply_seq))
            if preview:
                item["reply_preview"] = preview

        if include_media and parsed["media"]:
            item["media"] = _resolve_media_cache(parsed["media"], nt_data_root)

        messages.append(item)
    return messages


def cmd_discover(args: argparse.Namespace) -> int:
    datasets = discover_datasets(args.data_dir, ignore_config=args.data_dir is None)
    configured_dir = load_config().get("data_dir")
    default_id = dataset_id(Path(configured_dir).expanduser()) if configured_dir else None
    entries = []
    lines = [f"发现 {len(datasets)} 个 NTQQ 数据集:"]
    for ds in datasets:
        info = inspect_dataset(ds)
        is_default = default_id is not None and info["dataset_id"] == default_id
        entry = {
            "dataset_id": info["dataset_id"],
            "is_default": is_default,
            "database_count": info["database_count"],
            "formats": info["formats"],
            "hmac_algos": info["hmac_algos"],
            "wal_count": info["wal_count"],
            "total_bytes": info["total_bytes"],
            "latest_mtime_iso": info["latest_mtime_iso"],
        }
        if args.show_paths:
            entry["path"] = str(ds)
        entries.append(entry)
        tag = " [默认]" if is_default else ""
        suffix = f" path={ds}" if args.show_paths else ""
        lines.append(
            f"- {info['dataset_id']}{tag}: {info['database_count']} 个库, "
            f"WAL={info['wal_count']}, HMAC={','.join(info['hmac_algos']) or 'none'}, "
            f"最新同步={info['latest_mtime_iso'] or '未知'}{suffix}"
        )
    emit({"datasets": entries}, args.format, lines)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    ds = choose_dataset(args.data_dir)
    info = inspect_dataset(ds)
    ds_id = info["dataset_id"]
    key_file = find_key_file(dataset_id_filter=ds_id)
    snap = latest_snapshot()
    snap_manifest = load_manifest(snap) if snap else {}
    snap_source_mtime = float(snap_manifest.get("source_latest_mtime") or 0.0)
    needs_refresh = (snap is None) or (info["latest_mtime"] > snap_source_mtime + 1e-6)

    payload = {
        "dataset_id": ds_id,
        "database_count": info["database_count"],
        "formats": info["formats"],
        "hmac_algos": info["hmac_algos"],
        "wal_count": info["wal_count"],
        "total_bytes": info["total_bytes"],
        "latest_mtime_iso": info["latest_mtime_iso"],
        "has_key": key_file is not None,
        "key_file": str(key_file) if (key_file and args.show_paths) else (key_file.name if key_file else None),
        "latest_snapshot": str(snap) if (snap and args.show_paths) else (snap.name if snap else None),
        "snapshot_created_at": snap_manifest.get("created_at"),
        "needs_refresh": needs_refresh,
        "core_databases": [d for d in info["databases"] if d["is_core"]],
    }
    if args.show_paths:
        payload["data_dir"] = str(ds)

    lines = [
        f"数据集: {ds_id}",
        f"数据库: 共 {info['database_count']} 个 | 格式={info['formats']} | HMAC={','.join(info['hmac_algos']) or 'none'} | WAL={info['wal_count']}",
        f"源库最新修改: {info['latest_mtime_iso'] or '未知'}",
        f"已保存密钥: {'是 (' + key_file.name + ')' if key_file else '否（需先 import-key 导入 16 位密钥）'}",
        f"最新快照: {snap.name if snap else '尚无'} | 需要刷新: {'是' if needs_refresh else '否'}",
    ]
    if args.show_paths:
        lines.insert(1, f"源路径: {ds}")
    emit(payload, args.format, lines)
    return 0


def cmd_import_key(args: argparse.Namespace) -> int:
    ds = choose_dataset(args.data_dir)
    if args.key_stdin:
        raw = sys.stdin.read()
    elif args.key_file:
        key_src = Path(args.key_file).expanduser()
        if not key_src.is_file():
            raise SystemExit(f"密钥来源文件不存在: {key_src}")
        raw = key_src.read_text(encoding="utf-8")
    else:
        raise SystemExit("请使用 --key-stdin 或 --key-file 提供密钥，不要将密钥写在命令行参数中")

    passphrase = raw.rstrip("\r\n")
    if not passphrase:
        raise SystemExit("输入的密钥为空")

    validated = validate_passphrase(passphrase, ds)
    if not validated:
        raise SystemExit("密钥验证失败：未能通过本机 NTQQ 数据库首页 HMAC 与 SQLite 魔数校验")

    saved_path = save_validated_key(passphrase, ds, validated)
    payload = {
        "status": "saved",
        "dataset_id": dataset_id(ds),
        "key_file": saved_path.name,
        "validated_count": len(validated),
        "validated_databases": validated,
    }
    lines = [
        f"密钥验证通过并已保存（权限 0600）: {saved_path.name}",
        f"数据集: {payload['dataset_id']} | 通过校验数据库: {len(validated)} 个 ({', '.join(validated[:8])})",
    ]
    emit(payload, args.format, lines)
    return 0


def cmd_verify_key(args: argparse.Namespace) -> int:
    ds = choose_dataset(args.data_dir)
    ds_id = dataset_id(ds)
    explicit_key = Path(args.key_path).expanduser() if args.key_path else None
    passphrase = load_passphrase(dataset_id_filter=ds_id, explicit=explicit_key)
    validated = validate_passphrase(passphrase, ds)
    payload = {
        "valid": bool(validated),
        "dataset_id": ds_id,
        "validated_count": len(validated),
        "validated_databases": validated,
    }
    lines = [
        f"密钥校验结果: {'有效' if validated else '无效'} (数据集 {ds_id}, 命中 {len(validated)} 个库)"
    ]
    emit(payload, args.format, lines)
    return 0 if validated else 1


def cmd_decrypt(args: argparse.Namespace) -> int:
    ds = choose_dataset(args.data_dir)
    ds_id = dataset_id(ds)
    info = inspect_dataset(ds)
    explicit_key = Path(args.key_path).expanduser() if args.key_path else None
    passphrase = load_passphrase(dataset_id_filter=ds_id, explicit=explicit_key)

    prev_snap = latest_snapshot() if args.mode == "incremental" else None
    prev_manifest = load_manifest(prev_snap) if prev_snap else {}
    if prev_manifest.get("dataset_id") != ds_id:
        prev_snap = None
        prev_manifest = {}

    snapshots_root = vault_root() / "snapshots"
    snapshots_root.mkdir(parents=True, exist_ok=True)
    os.chmod(snapshots_root, 0o700)

    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
    dest_dir = snapshots_root / stamp
    if dest_dir.exists():
        stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f")
        dest_dir = snapshots_root / stamp
    dest_dir.mkdir(parents=True, exist_ok=False)
    os.chmod(dest_dir, 0o700)

    results: dict[str, dict] = {}
    prev_dbs = prev_manifest.get("databases", {})

    for rel, src_path in iter_databases(ds, core_only=not args.all_dbs):
        name = str(rel)
        wal_path = Path(str(src_path) + "-wal")
        fp = {
            "db": file_fingerprint(src_path),
            "wal": file_fingerprint(wal_path),
        }
        dest_file = dest_dir / name

        prev_entry = prev_dbs.get(name)
        prev_plain = (prev_snap / name) if prev_snap else None
        if (
            args.mode == "incremental"
            and prev_entry
            and prev_entry.get("status") in ("decrypted", "reused_unchanged")
            and prev_entry.get("fingerprint") == fp
            and prev_plain is not None
            and prev_plain.is_file()
        ):
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(prev_plain, dest_file)
            os.chmod(dest_file, 0o600)
            results[name] = {
                "status": "reused_unchanged",
                "output_bytes": dest_file.stat().st_size,
                "fingerprint": fp,
            }
            continue

        detail = decrypt_database(
            src_path,
            dest_file,
            passphrase,
            apply_wal=True,
            allow_corrupt=args.allow_corrupt,
        )
        detail["fingerprint"] = fp
        results[name] = detail

    manifest = {
        "version": 1,
        "contains_plaintext_qq_data": True,
        "created_at": utc_now(),
        "dataset_id": ds_id,
        "mode": args.mode,
        "all_dbs": bool(args.all_dbs),
        "source_root": str(ds.resolve()),
        "source_latest_mtime": info["latest_mtime"],
        "source_latest_mtime_iso": info["latest_mtime_iso"],
        "databases": results,
    }
    manifest_path = dest_dir / "manifest.json"
    with manifest_path.open("x", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.chmod(manifest_path, 0o600)

    decrypted_cnt = sum(1 for v in results.values() if v.get("status") == "decrypted")
    reused_cnt = sum(1 for v in results.values() if v.get("status") == "reused_unchanged")
    skipped_cnt = sum(1 for v in results.values() if v.get("status") == "skipped_empty_header")

    payload = {
        "status": "ok",
        "dataset_id": ds_id,
        "mode": args.mode,
        "snapshot": str(dest_dir) if args.show_paths else dest_dir.name,
        "decrypted_count": decrypted_cnt,
        "reused_count": reused_cnt,
        "skipped_empty_count": skipped_cnt,
        "databases": {
            k: {dk: dv for dk, dv in v.items() if dk != "fingerprint"}
            for k, v in results.items()
        },
    }
    lines = [
        f"快照生成完成: {dest_dir.name} (mode={args.mode})",
        f"新解密={decrypted_cnt}, 复用未变={reused_cnt}, 跳过空头={skipped_cnt}",
    ]
    emit(payload, args.format, lines)
    return 0


def cmd_groups(args: argparse.Namespace) -> int:
    snap = snapshot_path(args.snapshot, args=args)
    groups = fetch_group_summaries(snap)
    if args.query:
        q = args.query.strip().lower()
        groups = [
            g
            for g in groups
            if q in g["group_name"].lower()
            or q == str(g["session_key"])
            or (g["group_id_raw"] and q in str(g["group_id_raw"]))
        ]
    groups = groups[: args.limit]

    out = []
    lines = [f"共 {len(groups)} 个群聊（按最近消息倒序）:"]
    for g in groups:
        row = {
            "session_key": g["session_key"],
            "group_id": mask_identifier(g["group_id_raw"], include_identifiers=args.include_identifiers, label="群号"),
            "group_name": g["group_name"],
            "message_count": g["message_count"],
            "first_time": g["first_time"],
            "last_time": g["last_time"],
        }
        out.append(row)
        lines.append(
            f"- [{row['session_key']}] {row['group_name']} ({row['group_id']}) | "
            f"{row['message_count']} 条 | 最近 {row['last_time']}"
        )
    emit({"snapshot": snap.name, "count": len(out), "groups": out}, args.format, lines)
    return 0


def cmd_sessions(args: argparse.Namespace) -> int:
    snap = snapshot_path(args.snapshot, args=args)
    profiles = load_profiles(snap)
    items: list[dict] = []
    if args.type in ("all", "group"):
        for g in fetch_group_summaries(snap):
            items.append(
                {
                    "chat_type": "group",
                    "session_key": g["session_key"],
                    "peer_id": mask_identifier(g["group_id_raw"], include_identifiers=args.include_identifiers, label="群号"),
                    "title": g["group_name"],
                    "message_count": g["message_count"],
                    "last_ts": g["last_ts"],
                    "last_time": g["last_time"],
                }
            )
    if args.type in ("all", "c2c"):
        for c in fetch_c2c_summaries(snap, profiles):
            items.append(
                {
                    "chat_type": "c2c",
                    "session_key": c["session_key"],
                    "peer_id": mask_identifier(c["peer_qq_raw"], include_identifiers=args.include_identifiers, label="QQ"),
                    "title": c["display_name"],
                    "message_count": c["message_count"],
                    "last_ts": c["last_ts"],
                    "last_time": c["last_time"],
                }
            )
    items.sort(key=lambda x: x["last_ts"], reverse=True)
    items = items[: args.limit]
    lines = [f"最近会话 ({len(items)} 条):"]
    for it in items:
        tag = "群聊" if it["chat_type"] == "group" else "私聊"
        lines.append(f"- [{tag} #{it['session_key']}] {it['title']} | {it['message_count']} 条 | {it['last_time']}")
    emit({"snapshot": snap.name, "count": len(items), "sessions": items}, args.format, lines)
    return 0


def cmd_contacts(args: argparse.Namespace) -> int:
    snap = snapshot_path(args.snapshot, args=args)
    profiles = load_profiles(snap)
    items = list(profiles.values())
    if args.query:
        q = args.query.strip().lower()
        items = [
            p
            for p in items
            if q in (p.get("nickname") or "").lower()
            or q in (p.get("remark") or "").lower()
            or q in (p.get("qq") or "").lower()
        ]
    items.sort(key=lambda p: (p.get("remark") or p.get("nickname") or ""))
    items = items[: args.limit]

    out = []
    lines = [f"联系人 ({len(items)} 条):"]
    for p in items:
        row = {
            "nickname": p.get("nickname") or "",
            "remark": p.get("remark") or "",
            "qq": mask_identifier(p.get("qq"), include_identifiers=args.include_identifiers, label="QQ"),
            "uid": mask_identifier(p.get("uid"), include_identifiers=args.include_identifiers, label="UID"),
        }
        out.append(row)
        label = f"{row['remark']} ({row['nickname']})" if row["remark"] else row["nickname"]
        lines.append(f"- {label or '未命名'} | {row['qq'] or row['uid']}")
    emit({"snapshot": snap.name, "count": len(out), "contacts": out}, args.format, lines)
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    snap = snapshot_path(args.snapshot, args=args)
    profiles = load_profiles(snap)
    groups = fetch_group_summaries(snap)
    group_names = {g["group_id_raw"]: g["group_name"] for g in groups if g["group_id_raw"]}

    start_ts = parse_time_arg(args.start_time)
    end_ts = parse_time_arg(args.end_time)

    if args.group:
        chosen = resolve_group_selector(groups, args.group)
        is_group = True
        skey = chosen["session_key"]
        title = chosen["group_name"]
    elif args.chat is not None:
        skey = int(args.chat)
        match_group = next((g for g in groups if g["session_key"] == skey), None)
        if match_group:
            is_group = True
            title = match_group["group_name"]
        else:
            c2cs = fetch_c2c_summaries(snap, profiles)
            match_c2c = next((c for c in c2cs if c["session_key"] == skey), None)
            if not match_c2c:
                raise SystemExit(f"未找到 session_key={skey} 的会话")
            is_group = False
            title = match_c2c["display_name"]
    else:
        raise SystemExit("请指定 --group 或 --chat")

    messages = query_messages(
        snap,
        is_group=is_group,
        session_key=skey,
        profiles=profiles,
        group_names=group_names,
        start_ts=start_ts,
        end_ts=end_ts,
        limit=args.limit,
        offset=args.offset,
        include_media=args.media,
        include_identifiers=args.include_identifiers,
        ascending=True,
    )
    lines = [f"会话: {title} (session_key={skey}, 共返回 {len(messages)} 条)"]
    for m in messages:
        lines.append(f"[{m['time']}] {m['sender_name']}: {m['text']}")
    emit(
        {
            "snapshot": snap.name,
            "chat_type": "group" if is_group else "c2c",
            "session_key": skey,
            "title": title,
            "count": len(messages),
            "messages": messages,
        },
        args.format,
        lines,
    )
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    snap = snapshot_path(args.snapshot, args=args)
    profiles = load_profiles(snap)
    groups = fetch_group_summaries(snap)
    group_names = {g["group_id_raw"]: g["group_name"] for g in groups if g["group_id_raw"]}

    start_ts = parse_time_arg(args.start_time)
    end_ts = parse_time_arg(args.end_time)
    skey = None
    if args.group:
        skey = resolve_group_selector(groups, args.group)["session_key"]

    needle = args.query.strip().lower()
    all_msgs = query_messages(
        snap,
        is_group=True,
        session_key=skey,
        profiles=profiles,
        group_names=group_names,
        start_ts=start_ts,
        end_ts=end_ts,
        limit=None,
        include_media=False,
        include_identifiers=args.include_identifiers,
        ascending=False,
    )
    hits = [
        m
        for m in all_msgs
        if needle in (m["text"] or "").lower() or needle in (m["sender_name"] or "").lower()
    ][: args.limit]

    lines = [f"搜索「{args.query}」命中 {len(hits)} 条群聊消息:"]
    for m in hits:
        lines.append(f"[{m['time']}] ({m.get('group_name', '')}) {m['sender_name']}: {m['text']}")
    emit({"snapshot": snap.name, "query": args.query, "count": len(hits), "matches": hits}, args.format, lines)
    return 0


def cmd_digest_source(args: argparse.Namespace) -> int:
    snap = snapshot_path(args.snapshot, args=args)
    profiles = load_profiles(snap)
    groups = fetch_group_summaries(snap)
    group_names = {g["group_id_raw"]: g["group_name"] for g in groups if g["group_id_raw"]}

    since_ts = parse_time_arg(args.since)
    target_groups = [resolve_group_selector(groups, args.group)] if args.group else groups

    bundle_groups = []
    total_messages = 0
    for g in target_groups:
        msgs = query_messages(
            snap,
            is_group=True,
            session_key=g["session_key"],
            profiles=profiles,
            group_names=group_names,
            start_ts=since_ts,
            limit=args.limit_per_group,
            include_media=False,
            include_identifiers=args.include_identifiers,
            ascending=True,
        )
        if not msgs:
            continue
        speakers = Counter(m["sender_name"] for m in msgs)
        total_messages += len(msgs)
        bundle_groups.append(
            {
                "session_key": g["session_key"],
                "group_name": g["group_name"],
                "group_id": mask_identifier(g["group_id_raw"], include_identifiers=args.include_identifiers, label="群号"),
                "message_count": len(msgs),
                "speaker_count": len(speakers),
                "top_speakers": [{"name": k, "count": v} for k, v in speakers.most_common(5)],
                "messages": msgs,
            }
        )

    bundle = {
        "generated_at": utc_now(),
        "snapshot": snap.name,
        "since": args.since,
        "since_time": format_ts(since_ts) if since_ts else None,
        "active_group_count": len(bundle_groups),
        "total_messages": total_messages,
        "groups": bundle_groups,
    }

    if args.output:
        out_path = Path(args.output).expanduser()
        if out_path.suffix.lower() == ".md":
            md_lines = [
                f"# QQ 群聊摘要素材包 ({bundle['generated_at']})",
                "",
                f"- 快照: `{snap.name}`",
                f"- 起始时间: `{bundle['since_time'] or '全部'}`",
                f"- 活跃群数: {bundle['active_group_count']} | 消息总数: {bundle['total_messages']}",
                "",
            ]
            for bg in bundle_groups:
                md_lines.append(f"## {bg['group_name']} ({bg['message_count']} 条 / {bg['speaker_count']} 人)")
                md_lines.append("")
                for m in bg["messages"]:
                    md_lines.append(f"- `[{m['time']}]` **{m['sender_name']}**: {m['text']}")
                md_lines.append("")
            content = "\n".join(md_lines)
        else:
            content = json.dumps(bundle, ensure_ascii=False, indent=2) + "\n"
        _write_private_output(out_path, content)
        receipt = {
            "status": "written",
            "output": str(out_path),
            "active_group_count": bundle["active_group_count"],
            "total_messages": bundle["total_messages"],
        }
        emit(
            receipt,
            args.format,
            [f"已生成群聊摘要素材包: {out_path} ({bundle['active_group_count']} 个活跃群, {bundle['total_messages']} 条消息)"],
        )
        return 0

    lines = [f"群聊摘要素材 ({bundle['active_group_count']} 个活跃群, {bundle['total_messages']} 条消息):"]
    for bg in bundle_groups:
        lines.append(f"- {bg['group_name']}: {bg['message_count']} 条 / {bg['speaker_count']} 位发言人")
    emit(bundle, args.format, lines)
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    snap = snapshot_path(args.snapshot, args=args)
    out_path = Path(args.output).expanduser()
    if out_path.exists():
        raise SystemExit(f"拒绝覆盖已有导出文件: {out_path}")

    profiles = load_profiles(snap)
    groups = fetch_group_summaries(snap)
    group_names = {g["group_id_raw"]: g["group_name"] for g in groups if g["group_id_raw"]}
    start_ts = parse_time_arg(args.start_time)
    end_ts = parse_time_arg(args.end_time)

    if args.group:
        targets = [resolve_group_selector(groups, args.group)]
    elif args.all_groups:
        targets = groups
    else:
        raise SystemExit("请指定 --group 或 --all-groups")

    exported_records: list[dict] = []
    for g in targets:
        msgs = query_messages(
            snap,
            is_group=True,
            session_key=g["session_key"],
            profiles=profiles,
            group_names=group_names,
            start_ts=start_ts,
            end_ts=end_ts,
            limit=None,
            include_media=False,
            include_identifiers=args.include_identifiers,
            ascending=True,
        )
        exported_records.extend(msgs)

    if args.export_format == "jsonl":
        content = "\n".join(json.dumps(r, ensure_ascii=False) for r in exported_records) + ("\n" if exported_records else "")
    elif args.export_format == "markdown":
        md = [f"# QQ 群聊导出 ({utc_now()})", "", f"- 快照: `{snap.name}`", f"- 总消息数: {len(exported_records)}", ""]
        current_group = None
        for r in exported_records:
            gname = r.get("group_name") or f"群聊#{r['session_key']}"
            if gname != current_group:
                current_group = gname
                md.append(f"## {gname}")
                md.append("")
            md.append(f"- `[{r['time']}]` **{r['sender_name']}**: {r['text']}")
        content = "\n".join(md) + "\n"
    else:
        payload = {
            "exported_at": utc_now(),
            "snapshot": snap.name,
            "group_count": len(targets),
            "message_count": len(exported_records),
            "messages": exported_records,
        }
        content = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"

    _write_private_output(out_path, content)

    receipt = {
        "status": "exported",
        "output": str(out_path),
        "export_format": args.export_format,
        "group_count": len(targets),
        "message_count": len(exported_records),
    }
    emit(
        receipt,
        args.format,
        [f"导出完成: {out_path} ({len(targets)} 个群, {len(exported_records)} 条消息, 格式={args.export_format})"],
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-dir", default=argparse.SUPPRESS, help="显式指定 NTQQ nt_db 目录路径")
    common.add_argument("--snapshot", default=argparse.SUPPRESS, help="显式指定已解密快照目录路径")
    common.add_argument("--fresh", action="store_true", default=argparse.SUPPRESS, help="源库有更新时自动增量刷新快照后再查询")
    common.add_argument("--show-paths", action="store_true", default=argparse.SUPPRESS, help="显示真实本地目录路径")
    common.add_argument("--include-identifiers", action="store_true", default=argparse.SUPPRESS, help="输出原始 QQ 号/群号/UID")
    common.add_argument("--format", choices=("json", "text"), default=argparse.SUPPRESS, help="输出格式（默认 json）")

    parser = argparse.ArgumentParser(
        prog="vault_cli.py",
        description="macOS NTQQ (QQ) 本地数据库离线只读 Vault 命令行工具",
    )
    parser.add_argument("--data-dir", default=None, help="显式指定 NTQQ nt_db 目录路径")
    parser.add_argument("--snapshot", default=None, help="显式指定已解密快照目录路径")
    parser.add_argument("--fresh", action="store_true", default=False, help="源库有更新时自动增量刷新快照后再查询")
    parser.add_argument("--show-paths", action="store_true", default=False, help="显示真实本地目录路径")
    parser.add_argument("--include-identifiers", action="store_true", default=False, help="输出原始 QQ 号/群号/UID")
    parser.add_argument("--format", choices=("json", "text"), default="json", help="输出格式（默认 json）")

    sub = parser.add_subparsers(dest="command", required=True)

    p_disc = sub.add_parser("discover", parents=[common], help="发现本机 NTQQ nt_db 数据集")
    p_disc.set_defaults(func=cmd_discover)

    p_stat = sub.add_parser("status", parents=[common], help="检查数据源、密钥状态与快照新鲜度")
    p_stat.set_defaults(func=cmd_status)

    p_imp = sub.add_parser("import-key", parents=[common], help="离线校验并保存 16 位 NTQQ 数据库密钥")
    grp_imp = p_imp.add_mutually_exclusive_group(required=True)
    grp_imp.add_argument("--key-stdin", action="store_true", help="从标准输入读取密钥（推荐，防命令历史泄露）")
    grp_imp.add_argument("--key-file", help="从本地私密文本文件读取密钥")
    p_imp.set_defaults(func=cmd_import_key)

    p_ver = sub.add_parser("verify-key", parents=[common], help="校验已保存密钥对当前源库是否有效")
    p_ver.add_argument("--key-path", default=None, help="指定密钥文件路径")
    p_ver.set_defaults(func=cmd_verify_key)

    p_dec = sub.add_parser("decrypt", parents=[common], help="离线解密并合并 WAL 生成新明文快照")
    p_dec.add_argument("--mode", choices=("full", "incremental"), default="full", help="全量或增量刷新")
    p_dec.add_argument("--all-dbs", action="store_true", help="解密目录内全部非空 .db（默认仅核心 5 库）")
    p_dec.add_argument("--allow-corrupt", action="store_true", help="跳过非首页损坏页继续导出")
    p_dec.add_argument("--key-path", default=None, help="指定密钥文件路径")
    p_dec.set_defaults(func=cmd_decrypt)

    p_grp = sub.add_parser("groups", parents=[common], help="列出快照中的所有群聊及消息统计")
    p_grp.add_argument("--query", default=None, help="按群名、session_key 或群号筛选")
    p_grp.add_argument("--limit", type=int, default=100, help="返回群数量上限")
    p_grp.set_defaults(func=cmd_groups)

    p_ses = sub.add_parser("sessions", parents=[common], help="列出最近群聊与私聊会话")
    p_ses.add_argument("--type", choices=("all", "group", "c2c"), default="all", help="会话类型")
    p_ses.add_argument("--limit", type=int, default=50, help="返回数量上限")
    p_ses.set_defaults(func=cmd_sessions)

    p_con = sub.add_parser("contacts", parents=[common], help="查询联系人昵称与备注")
    p_con.add_argument("--query", default=None, help="按昵称或备注关键词筛选")
    p_con.add_argument("--limit", type=int, default=100, help="返回数量上限")
    p_con.set_defaults(func=cmd_contacts)

    p_his = sub.add_parser("history", parents=[common], help="读取指定群聊或私聊的历史消息")
    p_his.add_argument("--group", default=None, help="群名关键词、session_key 或群号")
    p_his.add_argument("--chat", type=int, default=None, help="按 session_key (40027) 指定会话")
    p_his.add_argument("--start-time", default=None, help="起始时间（如 24h、2026-03-01）")
    p_his.add_argument("--end-time", default=None, help="结束时间")
    p_his.add_argument("--limit", type=int, default=100, help="返回条数上限")
    p_his.add_argument("--offset", type=int, default=0, help="分页偏移")
    p_his.add_argument("--media", action="store_true", help="检查本地 nt_data 媒体缓存映射")
    p_his.set_defaults(func=cmd_history)

    p_sea = sub.add_parser("search", parents=[common], help="在单个群或全量群聊中检索消息")
    p_sea.add_argument("query", help="检索关键词")
    p_sea.add_argument("--group", default=None, help="限定某个群聊")
    p_sea.add_argument("--all", action="store_true", help="检索全部群聊（未指定 --group 时默认全量）")
    p_sea.add_argument("--start-time", default=None, help="起始时间")
    p_sea.add_argument("--end-time", default=None, help="结束时间")
    p_sea.add_argument("--limit", type=int, default=50, help="命中上限")
    p_sea.set_defaults(func=cmd_search)

    p_dig = sub.add_parser("digest-source", parents=[common], help="按群聚合并生成群聊日报/汇总素材包")
    p_dig.add_argument("--since", default="24h", help="起始时间窗（如 24h、7d、2026-03-20）")
    p_dig.add_argument("--group", default=None, help="可选：只聚合某一个群")
    p_dig.add_argument("--limit-per-group", type=int, default=200, help="单群最多纳入条数")
    p_dig.add_argument("--output", default=None, help="将素材包写入新私密文件（.json 或 .md，权限 0600）")
    p_dig.set_defaults(func=cmd_digest_source)

    p_exp = sub.add_parser("export", parents=[common], help="导出单群或全部群聊记录为新私密文件")
    p_exp.add_argument("--group", default=None, help="导出指定群聊")
    p_exp.add_argument("--all-groups", action="store_true", help="导出快照内所有群聊")
    p_exp.add_argument("--output", required=True, help="目标导出文件路径（权限 0600，拒绝覆盖已有文件）")
    p_exp.add_argument("--export-format", choices=("json", "jsonl", "markdown"), default="markdown", help="导出格式")
    p_exp.add_argument("--start-time", default=None, help="起始时间")
    p_exp.add_argument("--end-time", default=None, help="结束时间")
    p_exp.set_defaults(func=cmd_export)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
