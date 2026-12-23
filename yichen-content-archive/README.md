# 逸尘内容归档

[English](README.en.md) · [平台限制](references/platforms.md) · [资料库与选项](references/library.md)

把指定的公开内容存成本地资料库。支持抖音、小红书、X、公众号、微博、B 站、快手、TikTok、Instagram 和 Threads。每条内容都有来源和保存状态，图片、视频和字幕按平台能力保存。再次运行会跳过已保存的内容并补齐缺项。

**个人非商业使用免费。** 公司内部业务、员工或 Agent 的经营性使用、客户交付等商用均须事先取得书面授权。详见[许可协议](LICENSE)和[来源与许可声明](THIRD_PARTY_NOTICES.md)。归档软件的授权不包含所保存内容的使用权。

## 从链接开始

把本目录放到 Agent 的技能目录。命令行使用 Python 3.9 以上版本，在本目录运行。先预览再决定要不要下载。预览不联网。

```bash
python3 scripts/archive.py save --from links.txt --preview
python3 scripts/archive.py save --from links.txt --collection 调研资料
python3 scripts/archive.py save "单条链接" --media images
python3 scripts/archive.py search 关键词 --since 2026-01-01
python3 scripts/archive.py status
```

清单用 UTF-8 文本，每行一条链接。保存时默认包含视频，可用 `--media none` 只存文字。资料库默认在 `~/Documents/content-archive`，用 `--library` 指定其他目录。先看资料库的 `index.md`，再打开每条内容的 `content.md`。

## 和其他工具配合

- [Yichen Research](https://github.com/mcncarl/yichen-research-skill) 可以先找资料、核对来源。只想查看或分析时不必归档。
- [yichen-bookmarks-export](https://github.com/mcncarl/yichen-skills/tree/main/yichen-bookmarks-export) 经授权导出收藏链接。本配件只接收用户提供的链接或文件。仅同意导出时不启动下载。
- [yichen-asr](https://github.com/mcncarl/yichen-skills/tree/main/yichen-asr) 可以按需转写。装好后加 `--transcribe whisper`，本机转写无 API 费用。带 `--transcribe stepfun` 会把声音交给付费服务，只有明确选用并获准付费时才能调用。

X 和 B 站的视频最高存 720P。图片里的字搜不到，图文笔记的内容常常在图上，可以让 AI 打开那几张图看。

保存时不读取浏览器登录信息。遇到平台验证会暂停。平台有时会把图片和视频转给别家的下载网络，归档只跟平台自己给出的转交，不带身份信息。X 链接通过 FxTwitter 读取，该服务会收到帖子标识。分享资料库前检查来源链接中的访问参数和私人笔记。

## 离线测试

```bash
python3 -IB -m unittest discover -s tests -t .
```
