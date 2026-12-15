# yichen-qq-local-vault

macOS 新版 QQ（NTQQ 架构）本地数据库离线只读解析、检索、摘要素材聚合与结构化导出 Skill。支持自动识别并剥离 `QQ_NT DB` 1024 字节自定义头、按 SQLCipher 4（`HMAC_SHA1` / `HMAC_SHA256` / `HMAC_SHA512`）逐页校验解密、合并未 checkpoint 的已提交 `-wal` 日志帧，以及零第三方依赖解码 `40800` Protobuf 消息载荷。

将其与个人微信 [`yichen-wechat-local-vault`](../yichen-wechat-local-vault/README.md)、企业微信 [`yichen-wecom-local-vault`](../yichen-wecom-local-vault/SKILL.md) 配合使用，覆盖三大本地即时通讯数字资产沉淀工作流。

| 能力 | 状态与说明 |
| --- | --- |
| 数据集自动发现与格式探测 | 支持标准 `Tencent Files` 与 macOS QQ 容器目录，自动识别 `ntqq-sqlcipher4`、`ntqq-empty-header`（1024B 空头库）与明文 `sqlite` |
| 离线密钥校验与隔离存储 | 仅接受 `--key-stdin` / `--key-file` 离线导入，经第 1 页 HMAC + SQLite B-tree 头校验后以 `0600` 权限写入私密 Vault |
| 全量 / 增量快照与 WAL 合并 | 支持 `decrypt --mode full\|incremental` 及查询时 `--fresh` 自动按需刷新；校验 WAL 累积校验和并合并最后一次提交事务前的全部加密帧 |
| `40800` Protobuf 零依赖解析 | 还原文本、引用回复（含被引用原文预览）、图片、文件、视频、语音、表情、通话、系统提示与合并转发摘要，自动脱敏 CDN URL 鉴权参数 |
| 群聊 / 私聊 / 联系人 / 全文搜索 | 支持 `groups`（兼容 TEXT 与 Protobuf BLOB 群名）、`sessions`（群聊 + C2C 私聊）、`contacts`、`history`、`search` |
| 群聊日报素材包与多格式导出 | `digest-source` 按群统计活跃发言人与消息素材；`export` 支持 `markdown` / `json` / `jsonl`，独占创建 `0600` 文件防覆盖 |
| 本地媒体缓存只读映射 | `history --media` 在当前账号 `nt_data` 目录内只读核对 `Pic` / `File` / `Video` / `Ptt` 缓存存在性与字节大小，硬拦截路径越界 |

## 许可证与商业授权（Source-Available / 非 OSI 标准开源）

本目录随 [`mcncarl/yichen-skills`](https://github.com/mcncarl/yichen-skills) 仓库按根目录 [`LICENSE`](../LICENSE)（**Personal Learning and Non-Commercial Use License / 个人学习与非商业使用许可**）公开源码（Source-Available，有商用限制，非无限制 OSI 开源许可）：

- **个人非商业免费**：允许出于个人学习、研究与非商业个人工作流目的查看、克隆、学习与修改本代码，且仅限用于你有合法权限访问的本人本地数据。
- **商业使用须事先书面授权**：凡涉及客户交付、付费产品或 SaaS 服务集成、企业/团队内部部署、市场打包分发、课程资料打包或任何营利与商业运营用途，均须**事先取得作者明确的书面授权**。
- **商业授权申请入口**：
  - 邮箱：[gengdajin1101@gmail.com](mailto:gengdajin1101@gmail.com)（邮件主题请注明：`Commercial Authorization` 或 `商业授权`）
  - 微信：`yichen10801`（备用微信：`yichen365ai`，添加验证信息请备注：`Commercial Authorization` 或 `商业授权`）
  - 社群解锁：加入逸尘的付费社群 **TradeWinds** 可解锁本仓库内全部 Skills 的商用授权（具体范围以书面授权为准；详询上述邮箱或微信）。
  - 注意：仅发送邮件、好友请求或咨询不构成授权，收到明确书面授权后方可商用。

## 安全与隐私边界

- **纯离线、零注入、零网络**：不附加或调试 QQ 进程、不重签客户端、不读取或重放登录票据、不操作 QQ 界面、不发起任何外部网络请求。
- **源库严格只读**：绝不写回或清理 QQ 原始数据库目录；快照查询固定采用 SQLite URI `?mode=ro&immutable=1`。
- **默认隐藏敏感标识**：CLI 在 JSON 与 `--format text` 输出中默认隐藏本地账号路径、QQ 号、群号与 UID（显示为 `[群号已隐藏:xxxxxx]` 等短摘要），仅在显式传入 `--show-paths` 或 `--include-identifiers` 时输出。
- **私密文件权限**：密钥文件、明文数据库快照与导出报告均强制 `0600` 权限（快照与密钥目录 `0700`）。切勿将明文快照、密钥或真实聊天导出提交到 Git。

## 安装与依赖

使用 Skills CLI 直接安装本 Skill：

```bash
npx skills add mcncarl/yichen-skills --skill yichen-qq-local-vault
```

或将 `yichen-qq-local-vault` 目录复制到 `~/.agents/skills/` 或 `~/.claude/skills/`。

环境要求：
- macOS + Python 3.9+
- 离线加解密依赖：`pip install pycryptodome`（发现数据集与查询已解密快照仅需 Python 标准库）

## 快速上手

```bash
CLI=~/.agents/skills/yichen-qq-local-vault/scripts/vault_cli.py
EXPORT_DIR="$HOME/Library/Application Support/qq-local-vault/exports"

# 1. 查看本机 NTQQ 数据集与快照状态
python3 "$CLI" discover --format text
python3 "$CLI" status --format text

# 2. 从标准输入导入本人已持有的 16 位 NTQQ 数据库密钥（不进终端历史）
printf '%s' '<你的16位dbkey>' | python3 "$CLI" import-key --key-stdin

# 3. 解密核心数据库（合并已提交 WAL 帧）生成私密快照
python3 "$CLI" decrypt --mode full --format text

# 4. 查询群聊、会话、历史消息、跨群搜索与导出（--fresh 自动按需增量刷新）
python3 "$CLI" groups --fresh --limit 30 --format text
python3 "$CLI" sessions --fresh --type all --limit 20 --format text
python3 "$CLI" history --fresh --group "群名称或session_key" --limit 100 --format text
python3 "$CLI" search "关键词" --fresh --all --limit 50 --format text
python3 "$CLI" digest-source --fresh --since 24h --output "$EXPORT_DIR/qq-digest.md" --format text
python3 "$CLI" export --fresh --group "群名称或session_key" --export-format markdown --output "$EXPORT_DIR/group.md" --format text
```

详细数据库格式说明见 [`references/database-notes.md`](./references/database-notes.md)。

## 运行测试

```bash
python3 -B scripts/test_qq_local_vault.py
```

离线测试包含纯 Python SQLCipher 4 + WAL 构造器（无需外部二进制即可验证 `HMAC_SHA1` / `HMAC_SHA256` / `HMAC_SHA512` 加解密、WAL 帧合并、Protobuf 解码、路径隔离与 `0600` 权限门禁）；若本机已安装 `sqlcipher` CLI，还会自动加跑与官方 SQLCipher 4 二进制的真实互操作回归。
