# Kotobit 词库与精选阅读内容包指南

本文档说明 Kotobit 内置的 6 万+ 词库来源、内容包格式规范，以及如何通过命令行高速导入新词库与静态精选阅读文章。

---

## 1. 当前线上预置词库清单（24 套公共词库 · 60,740 唯一词）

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
