# 迁移旧流程

| 原来的任务 | 现在的入口 |
| --- | --- |
| 读取一篇公开文章 | [yichen-wechat-reader](../../yichen-wechat-reader/README.md) 中的 `scripts/read.py` |
| 保存为 Markdown 并下载配图 | 阅读器加 `--output-dir` 和 `--images`，选择一个尚不存在的目录 |
| 统计本地历史清单 | [analyze_history.py](../scripts/analyze_history.py) 和 [输出说明](output-schema.md) |
| 按账号归档或调用接口 | [查看适用范围](../README.md#按账号整理或接入程序) |

旧下载器收到 URL 或文件清单不会发出请求。`start_wxdown_service.py` 仅报告原服务入口已停用。保留旧版导出的文件和索引，新阅读器不修改原归档。

## 维护合集

阅读器的源代码在[独立仓库](https://github.com/mcncarl/yichen-wechat-reader)维护。审核待引入的提交后，在合集根目录执行以下命令。第一条从本机独立仓库的 HEAD 导入指定文件，并更新[版本和校验值](../../scripts/reader.lock.json)。后两条离线校验内容并运行测试。

```bash
python3 scripts/sync_wechat_reader.py --source ../yichen-wechat-reader --update
python3 scripts/sync_wechat_reader.py
python3 -IB -m unittest discover -s yichen-wechat-reader/tests
```
