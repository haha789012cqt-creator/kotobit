# 点词查询使用的离线词典

学习词库负责选词、例句和复习进度。遇到课程未收录的字幕词，应用还可以查两份本机只读索引。索引中保留词头、读音或音标、词性、中文释义及来源提供的词形。课外释义按来源展示，普通查词不调用翻译模型。

| 来源与版本 | 词头数 | 说明 |
| --- | ---: | --- |
| 中文维基词典，2026-11-01 转储 | 日语 112,302；英语 86,905 | 同形异读分别保存。旧式「改札口【かいさつぐち】」等明确标出的读音也纳入索引。释义保留原有简繁写法。 |
| ECDICT，`39cfb967` | 英语 769,015 | 保留来源的音标和中文义项，使用原数据的复数、时态等标记建立索引。例如输入 *went* 可查到原形 *go*。 |

两份英语数据有重叠，表内按来源单独计数。词形和读音索引不增加课程词数。「已有多少词可复习」仍以词库里的真实词条为准。

## 安装

对应的 SQLite 快照已压缩放在仓库，两个下载文件合计约 40.5 MB。管理员从项目根目录执行以下命令，`DATA_DIR` 指向站点实际使用的数据卷。

```sh
PYTHONPATH=backend python3.12 -m app.install_dictionary packs/dictionaries/manifest.json
```

可用 `--only ecdict` 或 `--only zhwiktionary` 安装一份。安装器先查压缩包 SHA-256、磁盘余量，再流式解压，核验成品大小、SHA-256、SQLite 格式与可读性后原子替换。相同成品可重复安装。词典放在 `DATA_DIR/dictionaries/`，视频目录和个人复习数据库均可独立备份。[大小、校验值及原始来源清单](../packs/dictionaries/manifest.json)

## 重建与归属

**中文维基词典。** 数据由中文维基词典贡献者撰写，经 Kaikki / Wiktextract 从 2026-11-01 转储提取。本站整理日、英词条中的中文释义、读音及检索拼法，所分发的这份索引依 CC BY-SA 4.0 提供。条目页面的历史记录列出贡献者。原始提取文件会随上游更新，本次输入的 SHA-256 见清单。[Kaikki 来源与许可](https://kaikki.org/zhwiktionary/) · [转储版本](https://kaikki.org/zhwiktionary/rawdata.html) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)

**ECDICT。** 使用 skywind3000/ECDICT 及贡献者的固定发布提交，Copyright (c) 2025 Linwei。本站按源表整理音标、中文释义与词形。原始 MIT 许可随快照分发，完整文本也保存在数据库元数据中。[固定版源文件](https://github.com/skywind3000/ECDICT/blob/39cfb9672c0906b63569e0453c2e6abfb9ab182a/ecdict.csv) · [MIT 许可](../packs/dictionaries/ECDICT-LICENSE.txt)

```sh
python3.12 tools/build_lookup_dictionary.py raw-wiktextract-data.jsonl.gz zhwiktionary.sqlite3 --snapshot 2026-11-01
python3.12 tools/build_lookup_dictionary.py ecdict.csv ecdict.sqlite3 --source-type ecdict --snapshot 39cfb9672c0906b63569e0453c2e6abfb9ab182a
```

## 动画字幕验收样本

以《こうしす！》87 段已收录原声中的名词、动词、形容词、形状词及副词为样本，按不同的表记、词元和读音组合去重，共 321 项。课程词表按表记或词元命中 98 项，附加词典按表记或词元再命中 186 项；另有 23 项只找到读音候选。读音候选保留多个可能词头，供学习者结合剧情判断。
