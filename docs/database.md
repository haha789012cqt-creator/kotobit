# Kotobit 数据库设计文档

Kotobit 使用 **SQLite 3** 单文件数据库（默认路径 `/data/kotobit.db`），启动时自动开启 `PRAGMA journal_mode = WAL`、`PRAGMA foreign_keys = ON` 与 `PRAGMA busy_timeout = 5000`，所有建表与幂等迁移逻辑位于 [backend/app/db.py](../backend/app/db.py)。

---

## 1. 数据隔离核心原则

Kotobit 通过两类字段实现「公共资源全站共享、个人数据彻底隔离」：
- **目录级隔离（`owner_user_id`）**：`decks` 与 `words` 中 `owner_user_id IS NULL` 表示全站公共词库/词条（如 24 套预置词库，共 60,740 词）；非空则仅创建者本人可见可写。每位用户注册后自动获得专属个人词库 `saved-u{user_id}`（「我的生词本」）。
- **用户态隔离（`user_id`）**：复习进度（`user_review_states`）、复习流水（`user_review_logs`）、每日学习计划（`user_study_plans`）、AI 工作台历史（`ai_history`）、阅读理解记录（`reading_passages`）与每日 AI 额度消耗（`ai_usage_logs`）全部强绑定 `user_id`。

---

## 2. 表结构总览（15 张实体业务表 + 2 张 FTS5 虚拟表）

### 2.1 用户、角色与鉴权（4 张）
| 表名 | 主键 / 唯一约束 | 核心字段 | 说明 |
| :--- | :--- | :--- | :--- |
| `roles` | `id` (TEXT PK) | `name`, `description`, `permissions_json`, `daily_ai_quota`, `is_system` | RBAC 角色定义；`-1` 表示不限每日 AI 额度 |
| `users` | `id` (PK), `phone` (UNIQUE) | `password_hash`, `display_name`, `role_id`, `permissions_override_json`, `daily_ai_quota_override`, `is_active`, `created_at`, `last_login_at` | 手机号+密码账号，支持按人单独覆写权限与额度 |
| `sessions` | `token_hash` (TEXT PK) | `user_id`, `expires_at` | 服务端会话表，Cookie 存明文随机 Token，库中仅存 SHA-256 哈希 |
| `ai_usage_logs` | `id` (PK) | `user_id`, `feature`, `created_at`, `pending` | 每日 AI 额度计数；调用前以 `pending=1` 事务占位，成功置 `0`，失败回滚删除 |

### 2.2 词库、词条与语境例句（5 张 + 2 张 FTS5 虚拟表）
| 表名 | 主键 / 唯一约束 | 核心字段 | 说明 |
| :--- | :--- | :--- | :--- |
| `decks` | `id` (TEXT PK) | `name`, `description`, `lang`(`en`/`ja`/`mixed`), `category`(`basic`/`real_life`/`anime`/`drama`/`custom`), `owner_user_id`, `meta_json` | 词库主表；公共词库 `owner_user_id IS NULL` |
| `words` | `id` (PK)；公共词 `(lang, text)` 唯一；私有词 `(owner_user_id, lang, text)` 唯一 | `lang`, `text`, `reading`, `pitch_or_pos`, `meaning_zh`, `meaning_en`, `register_tag`, `notes`, `tags_json`, `owner_user_id`, `mnemonic_json` | 词条主表；`mnemonic_json` 缓存全站共享的 AI 记忆卡片，避免重复消费额度 |
| `deck_words` | `(deck_id, word_id)` (复合 PK) | `sort_order` | 词库-词条多对多关联表；同一词条可挂入多本词书及个人生词本，零重复存储 |
| `media_assets` | `id` (TEXT PK) | `audio_path`, `image_path`, `duration_ms`, `mime_audio` | 音视频切片等导入包附带的媒体元数据 |
| `examples` | `id` (PK)；`(word_id, external_key)` 局部唯一 | `word_id`, `lang`, `source_type`, `sentence`, `reading_sentence`, `translation_zh`, `source_title`, `source_meta_json`, `media_id` | 语境例句表，区分 `real_life` / `anime` / `drama` / `ai` / `text` |
| `words_fts` *(FTS5)* | 外部内容表 `content='words'` | `text`, `reading`, `meaning_zh`, `meaning_en` (`tokenize='trigram'`) | 词条三元组全文检索索引，3 字符以上检索耗时 `< 40ms` |
| `examples_fts` *(FTS5)* | 外部内容表 `content='examples'` | `sentence`, `translation_zh`, `source_title` (`tokenize='trigram'`) | 例句三元组全文检索索引，通过触发器自动同步 |

### 2.3 FSRS 间隔记忆与学习计划（4 张）

| 表名 | 主键 | 核心字段 | 说明 |
| :--- | :--- | :--- | :--- |
| `user_review_states` | `(user_id, word_id)` | `state`(0新/1学/2复/3重), `stability`, `difficulty`, `reps`, `lapses`, `last_review_at`, `due_at` | FSRS-5 记忆状态；「一键斩词标熟」将 `stability` 置为 3650 天；`lapses >= 1` 汇总入顽固错题本 |
| `user_review_logs` | `id` (PK) | `user_id`, `word_id`, `rating`(1–4), `reviewed_at` | 每次复习评分流水，支撑今日复习统计、连续打卡天数与 90 天热力图 |
| `user_review_receipts` | `(user_id, request_id)` | `log_id`（唯一）、`result_json` | 保存一次评分的原始回执，关联的复习流水删除时同步删除 |
| `user_study_plans` | `user_id` (PK) | `active_deck_id`, `daily_new_goal`, `daily_review_goal`, `updated_at` | 每位用户的每日学习计划与主攻词书配置 |

刷题时，选择题、听写和闪卡先保存评分，再更新本轮计数和错题队列。网络失败或请求超时后，可以在当前题点「重试」。客户端沿用同一评分和请求编号，收到保存回执后即可继续。正常的闪卡回炉会创建新评分。手机刷新或暂离后的同一轮恢复见[继续上次练习](practice-resume.md)。

`POST /api/review/submit` 的可选字段 `request_id` 接受 1 至 80 位英文字母、数字、连字符或下划线。同一用户再次提交相同请求，服务端返回第一次的结果。将同一编号用于不同词或评分会得到 HTTP 409。评分流水、FSRS 状态与回执在同一事务内写入。已有数据库在启动时自动创建回执表，旧客户端可以继续省略请求编号。

### 2.4 AI 历史与阅读理解（2 张）
| 表名 | 主键 / 唯一约束 | 核心字段 | 说明 |
| :--- | :--- | :--- | :--- |
| `ai_history` | `id` (PK) | `user_id`, `kind`(`translate`/`image`/`correct`), `input_text`, `target_lang`, `thumbnail_path`, `result_json`, `starred`, `created_at` | 按用户隔离的 AI 工作台翻译/识图/纠错历史与 320px 私有缩略图路径 |
| `reading_passages` | `id` (PK)；`slug` 非空局部唯一 | `user_id`, `lang`, `deck_id`, `deck_name`, `style`, `length`(`short`/`medium`/`long`/`extra_long`), `source_kind`(`ai`/`curated`/`custom`), `source_label`, `slug`, `difficulty`, `topic`, `title`, `title_zh`, `target_word_ids_json`, `target_words_json`, `segments_json`, `questions_json`, `last_answers_json`, `last_score`, `last_total`, `is_public` | 存储静态精选文章、AI 现场生成文章与用户自定义粘贴精读文章 |

---

## 3. 容量与性能基准（线上实测）

- **60,740 词 + 94,592 词库关联 + 11,273 例句 + 双 FTS5 索引**：`kotobit.db` 体积约 **69 MB**（均值约 1.1 KB/词）。
- **关键索引**：
  - `words_by_lang_owner(lang, owner_user_id, id)`
  - `deck_words_by_deck_order(deck_id, sort_order, word_id)` & `deck_words_by_word(word_id)`
  - `user_review_logs_by_user_time(user_id, reviewed_at)`
  - `reading_passages_by_user(user_id, id DESC)` & `reading_passages_public(is_public, id DESC)`
- **实测延迟**：FTS 词条检索 ~34 ms、15 词批量出题（含 3 干扰项）~51 ms、健康检查 ~32 ms。

## 共享阅读的个人答卷

`reading_quiz_attempts` 以 `(user_id, passage_id, revision)` 为主键，保存该学习者在对应版本上的答案、分数、题数与提交时间。公开范围控制文章的可见性，成绩只按登录者读取。旧版保存在文章上的作者成绩会在初始化时迁移。题目内容发生变化时，文章递增 `quiz_revision`；以前版本的答卷仍保存在数据库中，当前题目显示本版成绩。

## 隔天回想与个人笔记

服务启动时追加两张独立表，既有复习流水和调度不需要转换。两张表均通过外键关联账号和词条，删除所属对象时级联清除。

- `user_beacon` 以账号、北京时间日期和词条编号为主键。每天最多五个位置，保存上次学习日期、提示状态、首次结果、补练状态、版本和上一次请求编号。未提交的题目不下发答案。原始拼写输入不会写入此表。
- `user_word_notes` 以账号和词条编号为主键。正文独立于共享词条的 notes 字段，保留版本号和 UTC 修改时间。清空时保留空正文和版本号，避免旧页面重新写入已经清除的笔记。搜索列表排除空正文。
- 学习记录从 `user_review_logs` 汇总，按时间和流水编号倒序取最近 12 次。个人笔记接口需要复习权限，查询检查词条可见性，更新校验当前账号与版本。笔记搜索用 POST 请求体传递搜索词，响应带有禁止缓存的标头。

[灯塔与日历](today.md#记忆灯塔) · [错题本与私人笔记](practice-resume.md#错题本与私人笔记)
