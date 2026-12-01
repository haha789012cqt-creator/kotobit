# 字幕点词与离线词典

在词卡例句、整句译文或阅读材料中点一个日语或英语词。系统先查当前账号能看的课程词与私人词，保留原有的例句、收藏、熟识状态和相近课程词。课程中没有匹配词条时，面板才显示独立的「离线词典」。

- **英语**优先采用 ECDICT 的实际命中，缺项时再查中文维基词典。例如 `went` 既有「go 的过去式」条目，也可从词形索引看到 `go` 的中文义项。释义和音标保留来源数据的写法。
- **日语**使用中文维基词典。先查表记、已核实的词形与词元，再用分词返回的单项假名读音。比如同形的「人気」，`にんき` 对应人气或名声，`ひとけ` 对应有人活动的气息。仅靠读音找到的候选会标明「按读音匹配」，用选单核对表记和义项。字幕的实际语境仍由学习者判断。
- 释义旁显示真实数据来源和许可，可以打开原条目或 ECDICT 项目，以及对应许可证。原文中的繁简字和英语音标保留原貌。一次最多展示八个候选词条，每个词条最多十六条义项。
- 具有词库写入权限时可点「存为私人词条」。只保存所选词头的读音、词性和中文义项，进入当前账号的生词本。已有同形私人词时沿用原记录，保留用户的释义、笔记和 FSRS 状态。新建的词条单独保留初始释义的来源、许可及链接，修改个人笔记后仍可查看；导出个人词库时来源会随导出的笔记字段带出。
- 离线词典安装在本站服务端，无需调用模型或第三方查词接口。打开词典和浏览候选都不会新增课程词或 FSRS 流水。缺少某份离线文件时仍可查询课程词和其他已安装词源。

## 来源

中文维基词典贡献者，CC BY-SA 4.0；数据来自 Kaikki/Wiktextract 的 2026-11-01 版本。[中文维基词典](https://zh.wiktionary.org/) · [许可](https://creativecommons.org/licenses/by-sa/4.0/)

ECDICT，skywind3000 与贡献者；Copyright (c) 2025 Linwei。使用提交 `39cfb9672c0906b63569e0453c2e6abfb9ab182a` 的 MIT 许可。[ECDICT](https://github.com/skywind3000/ECDICT) · [固定版本 LICENSE](https://github.com/skywind3000/ECDICT/blob/39cfb9672c0906b63569e0453c2e6abfb9ab182a/LICENSE)

## 验证

```sh
python -m pytest -q backend/tests/test_offline_dictionary.py
npm --prefix frontend run build
KOTOBIT_BROWSER_TESTS=1 python -m pytest -q backend/tests/test_dictionary_browser.py
```

使用小型临时 SQLite 文件验证读音分流、词形回退、来源版本、授权和并发收藏，浏览器测试使用本地服务与手机宽度的 Chrome。
