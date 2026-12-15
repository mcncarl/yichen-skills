---
name: yichen-qq-local-vault
description: Read, decrypt, query, search, summarize, and export local macOS QQ (NTQQ architecture) desktop databases offline into a private read-only vault, and map message images, files, voice, and video to the client's local nt_data cache. Use when the user asks to parse QQ本地数据、QQ聊天记录、NTQQ数据库、QQ群聊日报、QQ群聊/私聊搜索或导出 on macOS without controlling the QQ app.
---

# yichen-qq-local-vault：QQ（NTQQ）本地数据 Vault

纯离线读取 macOS 新版 QQ（NTQQ 架构）本地数据库，自动剥离 `QQ_NT DB` 1024 字节自定义头、按 SQLCipher 4 逐页校验并解密（自动适配 `HMAC_SHA1` / `HMAC_SHA256` / `HMAC_SHA512`），合并已提交的 `-wal` 日志帧生成不可变私密明文快照，再统一提供群聊列表、最近会话、联系人、历史记录、全文检索、群聊摘要素材包和文件导出能力。

将其与个人微信 `yichen-wechat-local-vault`、企业微信 `yichen-wecom-local-vault` 分开使用；三者的容器结构、自定义头与消息编码互不兼容。

## 强制边界与隐私规范

- **只读源库**：绝不修改、写回、覆盖或删除 QQ 数据目录（如 `~/Documents/Tencent Files/<账号>/nt_qq/nt_db/` 或沙盒容器目录）中的任何原始数据库与 `-wal` 文件。
- **不碰进程、界面与网络**：本 Skill 仅做纯离线文件读取与加解密，不附加/注入 QQ 进程、不重签名 `/Applications/QQ.app`、不提取登录票据、不发起任何网络请求，也不操作客户端界面或发送 QQ 消息。
- **密钥隔离**：用户本人已合法持有的 16 位数据库密钥只能通过 `--key-stdin` 或本地私密文件 `--key-file` 导入；经数据库首页 SQLCipher 4 HMAC 与 SQLite B-tree 校验通过后，以 `0600` 权限独占写入 `~/Library/Application Support/qq-local-vault/private/keys-<时间戳>.json`（父目录 `0700`）。严禁在命令行参数、对话回复或日志中暴露明文密钥。
- **标识默认脱敏**：CLI 默认隐藏完整账号目录路径（需 `--show-paths`）及原始 QQ 号、群号、UID（需 `--include-identifiers`）。日常查询优先通过 `dataset_id`、`session_key`（`40027`）或群名称定位，不将原始账号信息打印进公开日志或工作区。
- **不可变私密产物**：每次 `decrypt` 创建新的时间戳快照目录（目录 `0700`、文件 `0600`）；每次 `export` / `digest-source --output` 以独占模式创建 `0600` 私密文件并拒绝覆盖已有文件。明文快照、密钥和聊天导出均属敏感隐私数据，切勿放入代码仓库、公共临时目录或网盘。
- **媒体缓存路径隔离**：`history --media` 仅在当前账号对应的本地 `nt_data` 缓存根目录内做只读存在性与大小核对，拒绝任何 `..` 路径穿越或指向 `nt_data` 外部的软链接。

## 入口与环境

```bash
SKILL_DIR="${CODEX_HOME:-$HOME/.codex}/skills/yichen-qq-local-vault"
python3 "$SKILL_DIR/scripts/vault_cli.py" status --format text
```

运行依赖：
- Python 3.9+。
- 发现数据集（`discover` / `status`）与查询已有明文快照（`groups` / `sessions` / `contacts` / `history` / `search` / `digest-source` / `export`）仅使用 Python 标准库。
- 密钥校验与离线解密（`import-key` / `verify-key` / `decrypt` / `--fresh`）需要 `pycryptodome`（`pip install pycryptodome`）。不要自动安装依赖，缺少时先向用户说明。

## 标准工作流

1. **探测与新鲜度检查**：先跑 `discover` 或 `status --format text`，确认本机 NTQQ 数据集、`has_key` 与 `needs_refresh`。若本机存在多个账号数据集，使用 `--data-dir` 明确指定包含 `nt_msg.db` 的 `nt_db` 目录，不要猜测账号。
2. **离线导入并校验密钥**：通过标准输入导入用户已持有的 16 位 `dbkey`（全程不落终端命令历史与输出日志）：
   ```bash
   printf '%s' '<你的16位dbkey>' | python3 "$SKILL_DIR/scripts/vault_cli.py" import-key --key-stdin
   ```
3. **生成或增量刷新明文快照**：
   - 首次或全量重建：`decrypt --mode full`（默认解密 `nt_msg.db`、`group_info.db`、`profile_info.db`、`files_in_chat.db`、`rich_media.db`，自动跳过 1024B 纯头空库并合并已提交 `-wal` 帧；加 `--all-dbs` 可覆盖目录内全部非空库）。
   - 依赖最新聊天时：在查询或导出命令上直接加 `--fresh`（当源库或 `-wal` 有更新时自动执行增量解密，回执写入 `stderr`，`stdout` 保持纯净 JSON/文本），或单独运行 `decrypt --mode incremental`。
   - 超大历史库若存在偶发 freelist 损坏页，可在用户确认后显式传 `--allow-corrupt`。
4. **只读查询、汇总与私密导出**：所有查询均以 `?mode=ro&immutable=1` 只读打开静止明文快照，不对运行中的源库使用 `immutable`。

## 常用命令速查

```bash
CLI="$SKILL_DIR/scripts/vault_cli.py"
EXPORT_DIR="$HOME/Library/Application Support/qq-local-vault/exports"

# 1. 发现与体检（默认隐藏真实账号路径）
python3 "$CLI" discover --format text
python3 "$CLI" status --format text

# 2. 密钥校验与快照解密（全量 / 增量）
python3 "$CLI" verify-key --format text
python3 "$CLI" decrypt --mode full --format text
python3 "$CLI" decrypt --mode incremental --format text

# 3. 群聊列表、最近会话与联系人（查最新消息加 --fresh）
python3 "$CLI" groups --fresh --limit 50 --format text
python3 "$CLI" sessions --fresh --type all --limit 30 --format text
python3 "$CLI" contacts --query "关键词" --format text

# 4. 单群/私聊历史、跨群全文检索、群聊日报素材包与导出
python3 "$CLI" history --fresh --group "群名或session_key" --start-time "2026-03-01" --limit 100 --format text
python3 "$CLI" history --group "群名或session_key" --media --limit 50 --format text
python3 "$CLI" search "关键词" --fresh --all --limit 50 --format text
python3 "$CLI" digest-source --fresh --since 24h --output "$EXPORT_DIR/digest-24h.md" --format text
python3 "$CLI" export --fresh --group "群名或session_key" --export-format markdown --output "$EXPORT_DIR/group-chat.md" --format text
```

数据库加密结构、WAL 合并规则与 `40800` Protobuf 消息字段说明见 [references/database-notes.md](references/database-notes.md)。

## 离线测试与验证

```bash
python3 -B "$SKILL_DIR/scripts/test_qq_local_vault.py"
python3 -m py_compile "$SKILL_DIR"/scripts/*.py
```
