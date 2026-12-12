# 考试专项词库

在「词库与扩展」中选择「考试专项」，点「学这本」查看词卡，或在词汇筛选区点「练这本」。入口是 `#packs?tab=exams`。八册均归到「高频与分级」。这批是按用法筛选的补充材料，不能代替完整考试大纲。原有 N1、N2 精选和英语混合词库仍可使用。

## 2026 年 12 月选词结果

| 词库 | 词条 | 与原有公共词条共享 | 额外日中字幕 | 有英语材料页码 |
| --- | ---: | ---: | ---: | ---: |
| [N4 生活与校园](../packs/exams/ja-jlpt-n4-scenes.json) | 311 | 22 | 19 | — |
| [N3 情境与表达](../packs/exams/ja-jlpt-n3-scenes.json) | 478 | 122 | 28 | — |
| [N2 搭配与辨义](../packs/exams/ja-jlpt-n2-scenes.json) | 308 | 54 | 1 | — |
| [N1 语感与进阶](../packs/exams/ja-jlpt-n1-scenes.json) | 356 | 95 | 11 | — |
| [四级核心搭配](../packs/exams/en-cet4-focus.json) | 472 | 0 | — | 154 |
| [六级阅读进阶](../packs/exams/en-cet6-focus.json) | 462 | 0 | — | 100 |
| [雅思话题词汇](../packs/exams/en-ielts-focus.json) | 324 | 0 | — | 46 |
| [托福学术语境](../packs/exams/en-toefl-focus.json) | 393 | 0 | — | 177 |

共 3,104 个词目，八册之间按语言和词头去重。按导入前的公共词库计算，新增 2,811 个词，293 个词沿用原有身份、释义和学习进度。每个词有一个原创双语语境和一组搭配，另有 59 条按字幕时间窗配对的例句。已经收录的同一段原声不重复导入。

## 选词与校对

- 日语来源为 [Open Anki JLPT Decks](https://github.com/jamsinclair/open-anki-jlpt-decks/tree/1ad66734417aca9dbcca6b2d5ee440cb13ab3ba0/src) 的 N1 至 N4 分册。词表源自社区整理，等级供备考参考。按词形与假名匹配 UniDic，排除孤立词缀、姓名、数字碎片、N5 重叠词、部分过于简单的外来词和已有进阶册的重复词。用站内动画对白和主题例句辅助筛选。词卡「选词依据」可查到分册及原记录位置。[词表许可](../packs/exams/OPEN-ANKI-LICENSE.txt)
- 动漫情境例句为原创。标有《こうしす！》的附加台词取自[站内双语字幕](../packs/series/anime-kosys)，保留剧集、时间窗和原作链接。原作 © OPAP-JP contributors，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用，Kotobit 整理断行并配中译。见[剧集和署名记录](episode-library.md)。
- 英语先匹配 [ECDICT 的考试标签](https://github.com/skywind3000/ECDICT/tree/39cfb9672c0906b63569e0453c2e6abfb9ab182a)，排除初中过易词、非原形、专名和站内已有词。再核对公开备考词表或考试材料。1,522 词可在 [Qwerty Learner 的对应考试词表](https://github.com/RealKai42/qwerty-learner/tree/06dcad0c3dfc25e709dfe0413483c03d4277f8da/public/dicts) 中核对，477 词可在下列资料中定位到页，两组有交集。只取词目归属和出现位置。美式读音从 [CMUdict](https://github.com/cmusphinx/cmudict/tree/74790861f652b15e4ac49015a90074ad62a27690) 转为宽式 IPA，结合例句词性校正异读，例如名词 subject、动词 associate。[CMUdict 许可](../packs/exams/CMUDICT-LICENSE.txt) · [ECDICT 许可](../packs/dictionaries/ECDICT-LICENSE.txt)
- 四、六级采用 [liut969 的真题词频统计](https://github.com/liut969/CET/tree/a5f3484c924c17f706ac75dcb15113b7f56af060)，属于第三方整理。雅思依据 [IELTS 学术类样题](https://ielts.org/take-a-test/preparation-resources/sample-test-questions/academic-test)中的口语、听力文本。托福采用 ETS 公开练习卷 [1](https://www.ets.org/pdfs/toefl/toefl-ibt-full-length-practice-test-1.pdf) 和 [2](https://www.ets.org/pdfs/toefl/toefl-ibt-full-length-practice-test-2.pdf)。页码按 PDF 物理页计，`sample.form` 记录实际出现的词形。样题中出现的词不代表官方规定必考或高频。原题、整套词书和第三方例句未打包。
- 原创内容采用项目配置的文本模型辅助起草和逐项复核。检查词性、搭配、义项一致性、双语对应和语境自然度，淘汰不合格候选并对部分条目重写。另按规则逐词检查读音、目标词、完整例句、重复项和资料记录。仍可能有语境或分级争议，未经外部母语教师逐条审定。

## 恢复与验证

在已初始化的环境中，从仓库根目录执行。已安装词库使用相同词条 ID，例句用稳定的 external_key 去重。不要去掉保留已有词条的选项，以免用专项释义覆盖既有公共释义。

```sh
PYTHONPATH=backend python -m app.bulk_import --keep-existing-words packs/exams/*.json
python -m pytest -q backend/tests/test_exam_books.py
npm --prefix frontend run build
KOTOBIT_BROWSER_TESTS=1 python -m pytest -q backend/tests/test_exam_books.py
```

每份扩展包含词库元数据、词目、选词来源和例句。服务器发布应用镜像时沿用挂载的数据卷，首次上线这批数据需另行导入。重复执行不会增加重复例句。若曾手工修改专项例句，请先比对外部键和内容，再决定是否覆盖。
