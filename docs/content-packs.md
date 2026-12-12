# Kotobit 词库与精选阅读内容包指南

本文档记录当前精选包、历史大词表的来源，以及导入词库、媒体和阅读内容的方法。

---

## 1. 当前精选内容

[考试专项八册](exam-books.md) 收录 3,104 个词目，覆盖 JLPT N4 至 N1、英语四级、六级、雅思和托福。每个词目都有双语例句、常用搭配和选词依据。

| 作品或主题 | 已收录的学习素材 |
| --- | --- |
| 《学生会也有洞！》 | 105 个词，校园原创双语例句、官方预告词位与角色资料 |
| 《葬送的芙莉莲》《药屋少女的呢喃》《画完这个再去死》 | 400、425、473 个词，按作品附官方视频 |
| 《こうしす！》 | 铁路公司日语原声、本站短片及整集学习 |
| 《Sol Levante》 | 17 段本作日本动画，配原创日语场景旁白与 50 个词和搭配 |
| 《太郎的火车》 | 15 段日本动画画面与 42 个词和搭配，配日语场景旁白 |
| 英语电影、日本生活 | 55 个电影原声镜头、9 段日本生活实拍，生活实拍覆盖 29 个词和搭配 |

英语进阶口语、英语影视短语和雅思／托福词库现分别收录 504、313、703 项。JLPT N1 和 N2 分别收录 603、547 项。2026 年 12 月 3 日这五套词库各补了 4 项，每项有原创双语例句，也能从已安装的影视包听对应的角色对白。

| 词库 | 本次可听原声的新收录项 |
| --- | --- |
| 进阶口语 | How's it looking、in progress、speed it up、synced |
| 英语影视短语 | like clockwork、freaked out、get tired of、broke my heart |
| 雅思／托福／六级 | robotics、overwrite、admit、passion |
| JLPT N1 | 根回し、確証、糸口、杞憂 |
| JLPT N2 | 当初、部署、口頭、復旧 |

「根回し」可在《こうしす！》第 2 话约 17 分 04 秒听到。「like clockwork」对应 *Elephants Dream* 约 4 分 31 秒的对白。20 项共用 18 段原声音频，日语来自 `anime-kosys.zip`，英语来自 `en-scene-clips.zip`。两套原声包与通用词库都安装后，同一个公共词条会同时显示教学例句和带出处的影视例句。[在复习中听原声](video-learning.md#在复习中听原声)

查看[本轮四部动漫的词位](anime-pv-cues-dec03.md)、[逐词片段的来源](anime-trailer-sources.md)、[分集预告核对表](anime-episode-cues.md)和[本站视频包](video-learning.md)。生产实例最终安装哪些包，可在词库列表中查看。

### 历史大词表配置（24 套公共词库 · 60,740 唯一词）

下表记录项目曾使用的大规模词表。各条的数字来自该配置，适合核对旧库或准备批量导入。

### 英语词库（去重 35,066 词 · 11 套）
| 词库 ID | 名称 | 分类 | 词量 | 数据来源 |
| :--- | :--- | :--- | ---: | :--- |
| `en-daily-spoken` | 英语日常用语与高频口语 3800 句 | 日常口语 | 3,689 | OpenSubtitles 影视高频口语 + IELTS-oral-900 + FCE/PTE 常用短语 |
| `en-essential-3600` | 英语生活必备 3600 核心词（带例句） | 日常口语 | 3,591 | 4000 Essential English Words + ECDICT 中文释义与音标 |
| `en-drama-friends` | 美剧《老友记 Friends》全 10 季高频词 | 影视剧集 | 2,200 | 《老友记》全 10 季剧本词频统计 + 原剧台词例句 + ECDICT |
| `en-tv-subtlex-5000` | 美剧与电影通用口语高频 5000 词 | 影视剧集 | 5,000 | SUBTLEX-US 5,100 万词美国影视字幕词频 Top 1–5000 |
| `en-cinema-extended-5000` | 经典欧美影视进阶词汇 5000 词 | 影视剧集 | 5,000 | SUBTLEX-US 影视字幕词频 5001–10000 |
| `en-coca-01-5000` | COCA 美国当代核心词 1–5000 | 高频与分级 | 5,000 | COCA 20000 语料库分层 |
| `en-coca-02-10000` | COCA 美国当代进阶词 5001–10000 | 高频与分级 | 5,000 | COCA 20000 语料库分层 |
| `en-coca-03-20000` | COCA 美国当代高阶词 10001–20000 | 高频与分级 | 7,633 | COCA 20000 语料库分层 |
| `en-oxford-5000` | 牛津核心 5000 词（Oxford 5000） | 高频与分级 | 5,459 | Oxford 5000 权威词表 |
| `en-ecdict-extended-10k` | 英语原版阅读与文学扩展 10000 词 | 高频与分级 | 10,000 | ECDICT 开源词典高频扩充词表 |
| `en-core-starter` | 英语高频语境核心词 | 高频与分级 | 1,224 | 自建全例句入门核心词库 |

### 日语词库（去重 25,674 词 · 13 套）
| 词库 ID | 名称 | 分类 | 词量 | 数据来源 |
| :--- | :--- | :--- | ---: | :--- |
| `anime-kusuriya` | 《药屋少女的呢喃》日语核心词库 | 动漫二次元 | 861 | 宫廷、草药毒物医理、推理查案主题精选（全员带原作氛围例句） |
| `anime-frieren-s1` | 《葬送的芙莉莲》日语核心词库 | 动漫二次元 | 893 | 旅途、魔法、时间与伙伴羁绊主题精选（全员带原作氛围例句） |
| `anime-spyxfamily` | 《间谍过家家》日语日常与喜剧词库 | 动漫二次元 | 605 | 家庭生活、校园喜剧与谍战日常（全员带双语例句） |
| `anime-shinkai-ghibli` | 经典日漫电影词库（你的名字 / 千与千寻） | 动漫二次元 | 577 | 青春日常、自然意象与幻想高频词（全员带双语例句） |
| `ja-anime-general-10k` | 日语动漫与影视通用高频 10000 词 | 动漫二次元 | 10,000 | OpenSubtitles 日语字幕词频 × JMdict 常用词典 + 简体中文释义 |
| `ja-daily-spoken` | 日语日常用语与高频口语 3200 句 | 日常口语 | 3,300 | OpenSubtitles 日语最高频口语短句 + 离线假名注音 |
| `ja-jlpt-n5` ~ `ja-jlpt-n1` | JLPT N5 / N4 / N3 / N2 / N1（5 册） | 高频与分级 | 14,336 | 开源 JLPT 分级词库，含假名、声调/词性与中文释义 |
| `ja-common-extended` | 日语现代常用进阶扩展词库 | 高频与分级 | 9,000 | JMdict 现代日语核心常用扩展词表 |
| `ja-core-starter` | 日语高频语境核心词 | 高频与分级 | 1,224 | 自建全例句入门核心词库 |

---

## 2. 词库内容包规范（`kotobit-pack-v1`）

单份 JSON 词库包结构如下（也可打包成包含 `pack.json` 与 `media/` 切片音频/图片的 ZIP 包通过网页端导入）：

```json
{
  "schema": "kotobit-pack-v1",
  "deck": {
    "id": "anime-my-show",
    "name": "《某部动漫》日语核心词库",
    "description": "词库简介",
    "lang": "ja",
    "category": "anime"
  },
  "words": [
    {
      "lang": "ja",
      "text": "手がかり",
      "reading": "てがかり",
      "pitch_or_pos": "名词",
      "meaning_zh": "线索，头绪",
      "register_tag": "anime",
      "examples": [
        {
          "source_type": "anime",
          "sentence": "この香りこそが一番の手がかりです。",
          "translation_zh": "这股香气才是最关键的线索。",
          "source_title": "药屋少女的呢喃"
        }
      ]
    }
  ]
}
```

### 命令行高速批量导入大词库
对于几千至数万词的大型公共词库，推荐使用内置 CLI 直接事务写入数据库（绕过 50 MB HTTP 上传限制，20 秒内可写入数万条）：

```bash
# 本地运行
PYTHONPATH=backend python3 -m app.bulk_import packs/anime_kusuriya_pack.json

# Docker 容器内运行
docker exec kotobit sh -c "PYTHONPATH=/app/backend python3 -m app.bulk_import /data/import_staging/*.json"
```

### 将文本词库升级为影视原声片段

新的视频字段、开放授权影片片段和可直接安装的词库见 [视频背词](video-learning.md)。

在仓库根目录运行。需要 Python 3.12 和支持 WebP、MP3 编码的 `ffmpeg`。`--words` 可传同语种的词条 JSON 数组，也可直接传已有的 `kotobit-pack-v1` JSON；输出词库由 `--deck-id`、`--deck-name` 和 `--category` 指定。

```bash
python3.12 tools/clip_pack_builder.py \
  --video episode-01.mkv --srt episode-01.ja.ass --zh-srt episode-01.zh.srt \
  --words packs/anime_frieren_pack.json --lang ja --category anime \
  --deck-id anime-frieren-clips --deck-name '葬送的芙莉莲 · 原声例句' \
  --context-before 1 --context-after 2 --context-gap-ms 4500 --max-clip-ms 18000 \
  --keep-unmatched --output frieren-clips.zip
```

- **一段话切片**：两种字幕参数都接受 UTF-8 的 SRT、ASS、SSA。不指定上下文时，每个命中字幕单独切片，取重叠最多的中文字幕。设定 `--context-before` 或 `--context-after` 后，先向前、再向后扩展；相邻字幕间隔默认不超过 4.5 秒，整段默认不超过 18 秒。原声音频覆盖整个窗口，中文字幕按时间拼接窗口内重叠的内容，截图仍取命中字幕的中点。`source_meta` 记录窗口与命中字幕的起止毫秒数及窗口字幕条数。
- **词条和例句**：保留读音、词性、标签等词条字段。命中的词使用新片段；`--keep-unmatched` 保留未命中词和原有文本例句，不复制 JSON 中引用的媒体。`--max-examples-per-word` 默认跨集保留每词前 2 个片段。日语可用 `fugashi` 和 `unidic-lite` 匹配词典形（例如「描く」命中「描いて」）；未安装时仍可按字面匹配。
- **多集输入**：重复 `--video`、`--srt`，按顺序配对；`--zh-srt` 也按顺序，缺失位置可填 `-`。单个 `--source-title` 用于多个命令行剧集时会加上文件名或集序号。也可使用 `--episodes-manifest episodes.json`，文件内容例如 `[{"video":"ep1.mkv","srt":"ep1.ja.ass","zh_srt":"ep1.zh.srt","source_title":"第 1 集"}]`；后两个字段可省略，路径相对于清单文件。两种方式可混用，命令行剧集排在清单剧集之前。
- **导入**：网页上传上限为 50 MiB。仅在直接导入服务器时用 `--no-size-limit` 跳过该上限；ZIP 仍须符合 2,000 个条目和解压后 60 MiB 的限制。用 `PYTHONPATH=backend python3.12 -m app.bulk_import frieren-clips.zip` 导入公共词库，确保 `DATA_DIR` 与服务一致。

---

## 3. 静态精选阅读文章导入（`import_reading`）

精选真题、原著与影视/动漫剧本文章维护在 [packs/curated_reading_passages.json](../packs/curated_reading_passages.json)，支持通过 `slug` 幂等更新，并自动将 `target_words` 关联至公共词库中的真实 `word_id`：

```bash
# 本地运行
PYTHONPATH=backend python3 -m app.import_reading packs/curated_reading_passages.json

# Docker 容器内运行
docker exec kotobit sh -c "PYTHONPATH=/app/backend python3 -m app.import_reading /data/curated_reading_passages.json"
```

导入的文章会自动标记为 `source_kind = 'curated'`、`is_public = 1`，在前端阅读文库中与 `AI 生成`、`自定义导入` 文章清晰分区展示。

已安装的旧动漫包若需要校订日文和中译，请参见[旧例句原位修订](anime-example-errata.md)。该流程保留数据库中原有的例句编号。

### 日语词汇的朗读

词条的 `reading` 可填写单一的平假名或片假名读音。例如同一字形「人気」，表示“人的气息”的词卡填「ひとけ」，表示“人气”的词卡填「にんき」。词卡、听写和磨耳朵连播会按该词条的读音发声；点例句中的一个词时使用分词返回的读音。同一字形的不同读音分别缓存，云端合成和设备语音回退使用同一份发音文本。

已有例句录音优先播放。整句的合成朗读保留原文；词条读音留空或含备注、罗马字、多个候选时也按原文朗读。英语单词始终用英文拼写发声，IPA 可继续用作学习标注。

英语三册和日语 N1/N2 已安装词库的词头、读音、释义与例句可用第三轮清单原位校订。[英语与 JLPT 修订及部署命令](english-jlpt-errata.md)
