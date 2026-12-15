# macOS 新版 QQ（NTQQ）本地数据库格式说明

## 适用范围

- macOS 新版 QQ（NTQQ 架构）。
- 常见本地数据目录（`nt_db`）：
  - `~/Documents/Tencent Files/<账号>/nt_qq/nt_db`
  - `~/Library/Containers/com.tencent.qq/Data/Library/Application Support/QQ/<账号目录>/nt_db`
  - `~/Library/Containers/com.tencent.qq/Data/Documents/Tencent Files/<账号>/nt_qq/nt_db`
  - `~/Library/Application Support/QQ/<账号目录>/nt_db`
- 账号数据集以存在 `nt_msg.db`（且父目录不为 `global`）为识别条件。
- 与个人微信 `com.tencent.xinWeChat`、企业微信 `com.tencent.WeWorkMac` 的数据库容器与加密参数均不兼容。

## 加密与自定义头结构

NTQQ 本地加密数据库在标准 SQLCipher 4 页面序列前带有一个 **1024 字节**的自定义文件头（包含 `QQ_NT DB` 标记与 HMAC 算法标识）：

1. **自定义头（`0..1023` 字节）**：
   - 包含 `QQ_NT DB` 标识及 `HMAC_SHA1`、`HMAC_SHA256` 或 `HMAC_SHA512` 字符串。
   - 部分尚未写入业务表的初始化库（如空的 `recent_contact.db`）文件总大小恰好为 `1024` 字节（识别为 `ntqq-empty-header`，解密时安全跳过）。
2. **SQLCipher 4 分页参数（自偏移 `1024` 起，每页 `4096` 字节）**：
   - 密钥派生：`PBKDF2-HMAC-SHA512`，迭代次数 `kdf_iter = 4000`，第 1 页前 16 字节为 `salt`，派生 32 字节 `page_key`（AES-256-CBC）；再以 `salt ^ 0x3A` 迭代 2 次派生 32 字节 `mac_key`。
   - 页尾保留区（`reserve`）：
     - `HMAC_SHA1`：`hmac_len = 20`，`reserve = 48`（16B IV + 20B HMAC + 12B 对齐填充）
     - `HMAC_SHA256`：`hmac_len = 32`，`reserve = 48`（16B IV + 32B HMAC）
     - `HMAC_SHA512`：`hmac_len = 64`，`reserve = 80`（16B IV + 64B HMAC）
   - 每页 HMAC 计算范围：`ciphertext || iv || little_endian_uint32(page_no)`（第 1 页密文从偏移 16 开始，其余页从偏移 0 开始；页号从 1 起算）。

## WAL 日志帧合并

QQ 运行期间最新消息通常驻留在同名 `*.db-wal` 文件中，其页面载荷同样按对应数据库页号使用上述 SQLCipher 4 参数加密（不含 1024B 自定义头）：

1. 解析 32 字节 WAL 文件头（校验魔数 `0x377F0682` / `0x377F0683`、页大小 `4096` 与头部累积校验和）。
2. 逐帧读取 `24 + 4096` 字节帧，核对 `salt` 与 SQLite 原生累积校验和，截断在最后一个 `commit_pages > 0` 的已提交事务边界，忽略未提交尾部。
3. 按帧头记录的 `pgno` 对 4096B 载荷逐页校验 HMAC 并解密，覆盖写入新建明文快照对应页偏移，按最终 `commit_pages` 截断，并将第 1 页第 18/19 字节的 WAL journal 标志归一化为 `1`，使离线快照可独立以 `?mode=ro&immutable=1` 打开。

## 核心数据库与列映射

NTQQ SQLite 表大量使用数字字符串作为列名（如 `"40001"`、`"40800"`），查询前须通过 `PRAGMA table_info` 检查实际列集合：

### `nt_msg.db`
- `group_msg_table`（群聊消息）与 `c2c_msg_table`（私聊消息）常见列：
  - `"40001"`：消息主键 ID
  - `"40003"`：会话内消息序号 `msg_seq`（用于关联引用回复）
  - `"40013"`：发送方向（`0` 他人，`1`/`2` 本人，`3` 系统）
  - `"40020"`：发送者内部 `uid`（`u_...`）
  - `"40021"`：对端标识 / 会话 peer
  - `"40027"`：会话整数键 `session_key`
  - `"40030"`：群号或对端 QQ 号
  - `"40033"`：发送者 QQ 号
  - `"40050"`：消息时间戳（秒或毫秒，自动归一）
  - `"40090"`：群名片（`group_msg_table`）
  - `"40093"`：发送者昵称
  - `"40850"`：被引用消息的 `msg_seq`
  - `"40800"`：Protobuf 编码的消息元素序列（wire field `40800` 重复段）

### `group_info.db` 与 `profile_info.db`
- `group_info.db`：保存群号与群名称/群备注（不同客户端小版本可能存储在明文 TEXT 列或 Protobuf BLOB 列中，`vault_cli.py` 同时兼容两种形态）。
- `profile_info.db`：`profile_info_v6` / `buddy_list` 保存联系人 `"40001"`（QQ 号）、`"40002"`（`uid`）、`"40006"`（昵称）、`"40007"`（备注）。

### `40800` Protobuf 常见内部字段
- `45002`：元素类型（`1` 文本、`2` 图片、`4` 语音、`6` 表情、`7` 视频、`8` 文件、`22` 系统、`28` 贴纸、`48` 通话）
- `45101`：文本内容
- `45402` / `45403` / `45405` / `45411` / `45412` / `45419`：文件名、相对路径、字节大小、宽高与扩展名
- `45802` / `45803` / `45804`：CDN 媒体链接（自动脱敏 `rkey`、`authkey`、`token`、`sig`、`secret` 参数）
- `45812`：相对于账号 `nt_data` 的本地缓存子路径（仅允许在 `nt_data` 根目录内部只读核验）
- `47401` / `47413`：引用回复关联 ID 与摘要文本
- `47901`：合并转发或富文本卡片元数据（自动拦截含 `DOCTYPE` / `ENTITY` 的不安全 XML）
- `48151` / `48152` / `48153`：音视频通话类型、时长与状态描述
- `80900`：系统提示文本
