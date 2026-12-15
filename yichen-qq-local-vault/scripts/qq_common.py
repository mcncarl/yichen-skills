#!/usr/bin/env python3
"""Shared paths, NTQQ dataset discovery, private key storage, and masking helpers."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

from qq_crypto import inspect_database_file, verify_key


DEFAULT_CONFIG_PATH = Path("~/.config/qq-local-vault.json").expanduser()
DEFAULT_VAULT_ROOT = Path("~/Library/Application Support/qq-local-vault").expanduser()
KNOWN_SEARCH_PATTERNS = (
    ("Documents/Tencent Files", "*/nt_qq/nt_db"),
    ("Library/Containers/com.tencent.qq/Data/Library/Application Support/QQ", "*/nt_db"),
    ("Library/Containers/com.tencent.qq/Data/Documents/Tencent Files", "*/nt_qq/nt_db"),
    ("Library/Application Support/QQ", "*/nt_db"),
)
CORE_DATABASES = (
    "nt_msg.db",
    "group_info.db",
    "profile_info.db",
    "files_in_chat.db",
    "rich_media.db",
)


def utc_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def config_path() -> Path:
    override = os.environ.get("QQ_LOCAL_VAULT_CONFIG")
    return Path(override).expanduser() if override else DEFAULT_CONFIG_PATH


def load_config() -> dict:
    path = config_path()
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        value = json.load(handle)
    return value if isinstance(value, dict) else {}


def vault_root() -> Path:
    override = os.environ.get("QQ_LOCAL_VAULT_DIR")
    if override:
        return Path(override).expanduser()
    configured = load_config().get("vault_dir")
    return Path(configured).expanduser() if configured else DEFAULT_VAULT_ROOT


def dataset_id(path: Path) -> str:
    return hashlib.sha256(str(path.resolve()).encode("utf-8")).hexdigest()[:12]


def _is_valid_nt_db_dir(path: Path) -> bool:
    if not path.is_dir():
        return False
    if path.parent.name == "global":
        return False
    return (path / "nt_msg.db").is_file()


def discover_datasets(explicit: str | None = None, *, ignore_config: bool = False) -> list[Path]:
    """Locate macOS NTQQ account nt_db directories containing nt_msg.db."""
    candidates: set[Path] = set()
    configured = explicit if explicit else (None if ignore_config else load_config().get("data_dir"))
    if configured:
        path = Path(configured).expanduser()
        if _is_valid_nt_db_dir(path):
            candidates.add(path.resolve())
        elif _is_valid_nt_db_dir(path / "nt_db"):
            candidates.add((path / "nt_db").resolve())
        elif _is_valid_nt_db_dir(path / "nt_qq" / "nt_db"):
            candidates.add((path / "nt_qq" / "nt_db").resolve())
        return sorted(candidates)

    home = Path.home()
    for rel_base, pattern in KNOWN_SEARCH_PATTERNS:
        base = home / rel_base
        if not base.exists():
            continue
        for match in base.glob(pattern):
            if _is_valid_nt_db_dir(match):
                candidates.add(match.resolve())
    return sorted(candidates)


def choose_dataset(explicit: str | None = None) -> Path:
    datasets = discover_datasets(explicit)
    if not datasets:
        raise SystemExit(
            "未发现本机 NTQQ 数据集；请确认 QQ 已在本机登录过，或用 --data-dir 指定包含 nt_msg.db 的 nt_db 目录"
        )
    if len(datasets) > 1 and not explicit and not load_config().get("data_dir"):
        labels = ", ".join(dataset_id(path) for path in datasets)
        raise SystemExit(f"发现多个 NTQQ 数据集 ({labels})；请用 --data-dir 明确指定")
    return datasets[0]


def iter_databases(dataset: Path, *, core_only: bool = False):
    """Yield (relative_path, absolute_path) for .db files in dataset."""
    if core_only:
        for name in CORE_DATABASES:
            path = dataset / name
            if path.is_file():
                yield Path(name), path
        return

    for path in sorted(dataset.glob("*.db")):
        if not path.is_file() or path.name.endswith(("-wal", "-shm")):
            continue
        yield path.relative_to(dataset), path


def file_fingerprint(path: Path) -> dict | None:
    """Fast content + stat fingerprint for incremental refresh comparisons."""
    if not path.exists():
        return None
    stat = path.stat()
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        head = handle.read(4096)
        hasher.update(head)
        if stat.st_size > 4096:
            handle.seek(max(0, stat.st_size - 4096))
            hasher.update(handle.read(4096))
    return {
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "edge_sha256": hasher.hexdigest(),
    }


def inspect_dataset(dataset: Path) -> dict:
    """Summarize all databases, HMAC formats, WAL files, and latest mtime."""
    formats: dict[str, int] = {}
    hmac_algos: set[str] = set()
    databases = []
    wal_count = 0
    total_bytes = 0
    latest_mtime = 0.0

    for relative, path in iter_databases(dataset, core_only=False):
        info = inspect_database_file(path)
        fmt = info["format"]
        formats[fmt] = formats.get(fmt, 0) + 1
        if info["hmac_algo"]:
            hmac_algos.add(info["hmac_algo"])
        stat = path.stat()
        total_bytes += stat.st_size
        latest_mtime = max(latest_mtime, stat.st_mtime)

        wal_path = Path(str(path) + "-wal")
        has_wal = wal_path.is_file() and wal_path.stat().st_size > 0
        wal_size = wal_path.stat().st_size if wal_path.is_file() else 0
        if has_wal:
            wal_count += 1
            total_bytes += wal_size
            latest_mtime = max(latest_mtime, wal_path.stat().st_mtime)

        databases.append(
            {
                "name": str(relative),
                "format": fmt,
                "hmac_algo": info["hmac_algo"],
                "size": stat.st_size,
                "has_wal": has_wal,
                "wal_size": wal_size,
                "is_core": relative.name in CORE_DATABASES,
            }
        )

    latest_mtime_iso = (
        datetime.fromtimestamp(latest_mtime).astimezone().isoformat(timespec="seconds")
        if latest_mtime > 0
        else None
    )
    return {
        "dataset_id": dataset_id(dataset),
        "database_count": len(databases),
        "formats": formats,
        "hmac_algos": sorted(hmac_algos),
        "wal_count": wal_count,
        "total_bytes": total_bytes,
        "latest_mtime": latest_mtime,
        "latest_mtime_iso": latest_mtime_iso,
        "databases": databases,
    }


def validate_passphrase(passphrase: str, dataset: Path) -> list[str]:
    """Validate passphrase against every non-empty NTQQ SQLCipher4 db in dataset."""
    validated: list[str] = []
    for relative, path in iter_databases(dataset, core_only=False):
        info = inspect_database_file(path)
        if info["format"] == "ntqq-sqlcipher4" and verify_key(passphrase, path):
            validated.append(str(relative))
    return validated


def find_key_file(
    *,
    dataset_id_filter: str | None = None,
    explicit: Path | None = None,
) -> Path | None:
    if explicit is not None:
        return explicit if explicit.exists() else None
    private_dir = vault_root() / "private"
    if not private_dir.exists():
        return None
    candidates = sorted(private_dir.glob("keys-*.json"), reverse=True)
    legacy = private_dir / "keys.json"
    if legacy.exists():
        candidates.append(legacy)
    if not dataset_id_filter:
        return candidates[0] if candidates else None
    for candidate in candidates:
        try:
            with candidate.open(encoding="utf-8") as handle:
                payload = json.load(handle)
            if payload.get("dataset_id") == dataset_id_filter:
                return candidate
        except (OSError, json.JSONDecodeError):
            continue
    return None


def save_validated_key(
    passphrase: str,
    dataset: Path,
    validated: list[str],
    destination: Path | None = None,
) -> Path:
    """Persist a validated passphrase with strict 0600 permissions; never overwrite."""
    if not validated:
        raise ValueError("拒绝保存未通过数据库首页校验的密钥")
    if destination is None:
        stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f")
        destination = vault_root() / "private" / f"keys-{stamp}.json"
    if destination.exists():
        raise FileExistsError(f"拒绝覆盖已有密钥文件: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(destination.parent, 0o700)
    payload = {
        "version": 1,
        "dataset_id": dataset_id(dataset),
        "captured_at": utc_now(),
        "passphrase_hex": passphrase.encode("utf-8").hex(),
        "passphrase_len": len(passphrase.encode("utf-8")),
        "validated_databases": validated,
    }
    with destination.open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.chmod(destination, 0o600)
    return destination


def load_key_record(
    *,
    dataset_id_filter: str | None = None,
    explicit: Path | None = None,
) -> tuple[Path, dict]:
    key_path = find_key_file(dataset_id_filter=dataset_id_filter, explicit=explicit)
    if key_path is None or not key_path.exists():
        raise SystemExit(
            "尚未导入该数据集的解密密钥；请先运行 import-key --key-stdin 导入 16 位 NTQQ 密钥"
        )
    mode = key_path.stat().st_mode & 0o777
    if mode & 0o077:
        raise SystemExit(f"密钥文件权限过宽 ({oct(mode)})，请先改为 0600: {key_path}")
    with key_path.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict) or not payload.get("passphrase_hex"):
        raise SystemExit(f"密钥文件格式无效: {key_path}")
    return key_path, payload


def load_passphrase(
    *,
    dataset_id_filter: str | None = None,
    explicit: Path | None = None,
) -> str:
    _, payload = load_key_record(dataset_id_filter=dataset_id_filter, explicit=explicit)
    try:
        return bytes.fromhex(str(payload["passphrase_hex"])).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        raise SystemExit(f"密钥文件解码失败: {exc}") from exc


def list_snapshots(root: Path | None = None) -> list[Path]:
    snapshots = (root or vault_root()) / "snapshots"
    if not snapshots.exists():
        return []
    return sorted(path for path in snapshots.iterdir() if path.is_dir())


def latest_snapshot(root: Path | None = None) -> Path | None:
    snaps = list_snapshots(root)
    return snaps[-1] if snaps else None


def mask_identifier(value, *, include_identifiers: bool = False, label: str = "标识") -> str | None:
    if value is None or value == "":
        return None
    text = str(value)
    if include_identifiers:
        return text
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:6]
    return f"[{label}已隐藏:{digest}]"
