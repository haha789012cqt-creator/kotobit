# 英语与 JLPT 词库第三轮原位校订

本轮核查了英语进阶、影视惯用语、雅思托福和 JLPT N1/N2 五份公开包的 2,650 个词与例句，每份按位置和相对难度另抽 24 条逐句复读。采用 53 处内容修订，涵盖 4 个词头、5 个英语词性读音、21 个释义、1 个日语词性、5 个例句原文和 17 个中译。词条总数不变。逐行可查词库、原词、旧值、新值和理由。[第三轮修订清单](../backend/app/errata/english-jlpt-20261201-round3.json)

- **英语读音与搭配**。用例同时出现或容易混淆的名词与动词，分别标明 `permit`、`suspect`、`export`、`attribute`、`elaborate` 的常见读法。`by far the best` 强调程度，地址上的 `care of` 意为转交。四个词头改为 `as far as I know`、`break a record`、`give in to`、`in the event of`。[剑桥发音词典](https://dictionary.cambridge.org/pronunciation/english/attribute) · [by far](https://dictionary.cambridge.org/dictionary/english/by-far) · [care of](https://dictionary.cambridge.org/dictionary/english/in-care-of)
- **英语中译**。补上留在中文里的英语表达，区分 `keep our fingers crossed` 表达的愿望与忐忑心情。`exercise regime` 保留原文搭配，中文使用“锻炼方案”。`regime`、`infection` 同时收录在两份英语公包中，两边同步采用同一词义。两个附加的源文件位置在数据库中仍对应这两个公共词。[regime](https://dictionary.cambridge.org/dictionary/english/regime) · [keep your fingers crossed](https://dictionary.cambridge.org/dictionary/english/keep-fingers-crossed)
- **日语词形与语境**。让「赤らむ」「果てる」「思い切り」的例句实际呈现对应词形，校正「相手取る」的词性及「つまずく」「オノマトペ」等词的释义。1,142 个日语词按词典合法读音或构词复核，已有假名与东京型声调维持原注。未采用仅属措辞调整的 `elderly` 释义建议。[JMdict](https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project) · [赤らむ](https://kotobank.jp/word/赤らむ-422899) · [国立国语研究所拟声拟态词资料](https://www2.ninjal.ac.jp/Onomatope/)

## 已安装数据库

新安装直接使用更新后的五份 JSON。已安装词库先用第三轮命令核对旧数据，再原位应用。默认轮次仍为第一轮，第二轮命令继续有效。

```sh
PYTHONPATH=/app/backend python -m app.correct_examples --round 3 --dry-run
PYTHONPATH=/app/backend python -m app.correct_examples --round 3 --apply
PYTHONPATH=/app/backend python -m app.correct_examples --round 3 --dry-run
```

可加 `--database /path/to/kotobit.db` 指定现有文件。每次报告最多有 48 个目标，包括 18 条例句、26 个词条、4 组改名。其中 `give into` 的词头和对应例句作为一组核对、写入。返回码 0 表示审定目标都已匹配，2 表示另有跳过项，1 表示执行遇到错误并回滚。

所有定位均核对公共归属、词库标识、类别和语言。每个词条须匹配该来源的完整词义、读音、词性、语域、笔记和标签快照。`regime`、`infection` 允许两种经过审定的初始快照，并要求对应的来源词库也确有该词条。此规则兼容两种公共包安装顺序。

改名保留原 `words.id`。普通收藏对公共词的引用和词序保留。命令只接受清单中审定的单条原例句；出现额外例句、例句挂接媒体、读音注解、来源变动或人工改译时，该组跳过。目标拼写与同语言现有记录相撞（含英文大小写变体及私人目标）时报告 `name_conflict`。源词还属于另一未授权的公共词库时报告 `shared_public_word`。已经改好的词头也要符合审定词条和例句快照，才会报告 `already`。所有修改在同一 SQLite 事务中完成。

## 复核

以 `c4e2c31` 的五份原包重建了临时库，含 2,442 个去重公共词、2,650 条例句。为四个待改名词各加入一条 FSRS 状态和复习日志后，dry-run 得到 48 个 `would_update`，apply 得到 48 个 `updated`，再次 apply 得到 48 个 `already`。逐字段核对确认 2,650 项词库成员关系、四组学习状态与日志保留，外键和完整性检查通过。回归测试另覆盖英文大小写改名、中日同形词、同库及跨库重名、私人词、人工编辑、媒体和中途写入失败。

```sh
python -m pytest -q backend/tests/test_multilingual_errata.py backend/tests/test_content_errata.py backend/tests/test_word_errata.py
```
