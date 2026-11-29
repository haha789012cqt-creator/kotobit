# Kotobit Architecture & Engineering Specification

> **Kotobit** (言葉 + Bit) — Lightweight bilingual (English & Japanese) vocabulary training, click-to-speak audio immersion, AI translation/screenshot workbench, and extensible scene-clip learning web app.

## 1. Deployment Target & Constraints

- **Target Host**: Alibaba Cloud ECS (`8.133.164.205`, Ubuntu 24.04 x86_64, 2 vCPU, 1.6 GiB RAM + 2 GB Swap, 34 GB free disk, Mainland China network).
- **Runtime Port**: Single Docker container exposed on `0.0.0.0:80 -> 8000` (replacing legacy `titan-city-web-1`).
- **Memory Budget**: `< 150 MB` resident RAM at steady state (single Uvicorn worker, SQLite embedded DB, no local ML/Whisper weights, frontend prebuilt as static SPA assets).
- **Network Reality**:
  - Direct reachable: GitHub, PyPI, NPM, Microsoft Edge TTS (`speech.platform.bing.com`), NewAPI LLM Gateway (`https://agent.abeamcn.com:9443/v1`).
  - Not directly reachable: Google / YouTube. All media clips and TTS audio are self-hosted on disk under persistent volume `/data/media/`.
- **Audio Scope**: Output-only **TTS (Text-to-Speech)** with disk caching + optional real media clip audio playback. No STT (speech-to-text) in v1.

---

## 2. System Architecture

- **Frontend**: React 19 + TypeScript + Vite + Tailwind CSS v4 (built to static files in `frontend/dist`, served directly by FastAPI with SPA history fallback).
- **Backend**: Python 3.12 + FastAPI + Uvicorn (1 worker) + SQLite (`WAL` mode + `FTS5`).
- **NLP**:
  - Japanese: `fugashi` + `unidic-lite` for fast offline tokenization, lemma extraction, and Hiragana furigana generation.
  - English: lightweight word/punctuation tokenizer preserving clickable word spans.
- **TTS Engine**: `edge-tts` with SHA-1 deterministic disk cache (`DATA_DIR/media/tts/{h[:2]}/{h}.mp3`). Frontend `<audio>` controls speed (`0.75x`, `1.0x`, `1.25x`) and fallback to browser `speechSynthesis` if offline.
- **AI Workbench**: OpenAI-compatible async `httpx` client pointing at `LLM_BASE_URL`:
  - Text translation + vocabulary extraction & expression correction: `deepseek-v4-flash` (configurable).
  - Screenshot vision OCR + translation + vocabulary extraction: `deepseek-v4-flash-vision-exp` (configurable).
  - Note: DeepSeek v4 models emit `reasoning_content`; always request `max_tokens >= 2048` and robustly extract JSON from `message.content`.

---

## 3. Data Model (Three-Layer Extensible Schema)

Designed so basic vocabulary decks work immediately on day 1, while future anime/drama/real-life scene clip packs plug in with zero schema changes.

### Tables (SQLite)

1. **`decks`**
   - `id TEXT PRIMARY KEY` (slug, e.g. `en-core-starter`, `ja-core-starter`, `custom-saved`, `anime-aot-s1`)
   - `name TEXT NOT NULL`
   - `description TEXT DEFAULT ''`
   - `lang TEXT NOT NULL CHECK(lang IN ('en', 'ja', 'mixed'))`
   - `category TEXT NOT NULL DEFAULT 'basic'` (`basic | anime | drama | real_life | custom`)
   - `cover_image TEXT DEFAULT ''`
   - `meta_json TEXT DEFAULT '{}'`
   - `created_at TEXT NOT NULL`
   - `updated_at TEXT NOT NULL`

2. **`words`**
   - `id INTEGER PRIMARY KEY AUTOINCREMENT`
   - `lang TEXT NOT NULL CHECK(lang IN ('en', 'ja'))`
   - `text TEXT NOT NULL` (headword / lemma)
   - `reading TEXT DEFAULT ''` (Hiragana for Japanese, IPA for English)
   - `pitch_or_pos TEXT DEFAULT ''` (e.g. `n. / v.` or `名・[0]` / `[1]`)
   - `meaning_zh TEXT NOT NULL`
   - `meaning_en TEXT DEFAULT ''`
   - `register_tag TEXT DEFAULT ''` (e.g. `daily`, `casual`, `polite`, `anime`, `business`)
   - `notes TEXT DEFAULT ''`
   - `tags_json TEXT DEFAULT '[]'`
   - `created_at TEXT NOT NULL`
   - `updated_at TEXT NOT NULL`
   - `UNIQUE(lang, text)`

3. **`deck_words`**
   - `deck_id TEXT NOT NULL REFERENCES decks(id) ON DELETE CASCADE`
   - `word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE`
   - `sort_order INTEGER DEFAULT 0`
   - `PRIMARY KEY (deck_id, word_id)`

4. **`media_assets`** (optional media attached to scene examples)
   - `id TEXT PRIMARY KEY` (UUID or deterministic pack asset id)
   - `audio_path TEXT DEFAULT ''` (relative path under `DATA_DIR/media/`, e.g. `clips/aot-s1/001.mp3`)
   - `image_path TEXT DEFAULT ''` (relative path under `DATA_DIR/media/`, e.g. `clips/aot-s1/001.webp`)
   - `duration_ms INTEGER DEFAULT 0`
   - `mime_audio TEXT DEFAULT 'audio/mpeg'`
   - `created_at TEXT NOT NULL`

5. **`examples`** (`1:N` per word — supports text, anime, drama, real-life, AI)
   - `id INTEGER PRIMARY KEY AUTOINCREMENT`
   - `word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE`
   - `lang TEXT NOT NULL CHECK(lang IN ('en', 'ja'))`
   - `source_type TEXT NOT NULL DEFAULT 'real_life'` (`text | anime | drama | real_life | ai`)
   - `sentence TEXT NOT NULL`
   - `reading_sentence TEXT DEFAULT ''` (optional ruby/kana hint)
   - `translation_zh TEXT NOT NULL`
   - `source_title TEXT DEFAULT ''` (e.g. `Friends S01E03`, `进击的巨人 EP01`, `咖啡馆点单`)
   - `source_meta_json TEXT DEFAULT '{}'` (episode, timestamp, speaker, register)
   - `media_id TEXT REFERENCES media_assets(id) ON DELETE SET NULL`
   - `external_key TEXT DEFAULT ''` (for idempotent pack re-imports)
   - `created_at TEXT NOT NULL`

6. **`review_states`** (FSRS-5 scheduling state per word)
   - `word_id INTEGER PRIMARY KEY REFERENCES words(id) ON DELETE CASCADE`
   - `state INTEGER NOT NULL DEFAULT 0` (`0=New, 1=Learning, 2=Review, 3=Relearning`)
   - `stability REAL NOT NULL DEFAULT 0.0`
   - `difficulty REAL NOT NULL DEFAULT 0.0`
   - `reps INTEGER NOT NULL DEFAULT 0`
   - `lapses INTEGER NOT NULL DEFAULT 0`
   - `last_review_at TEXT`
   - `due_at TEXT NOT NULL`

7. **`review_logs`**
   - `id INTEGER PRIMARY KEY AUTOINCREMENT`
   - `word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE`
   - `rating INTEGER NOT NULL CHECK(rating IN (1, 2, 3, 4))` (`1=Again, 2=Hard, 3=Good, 4=Easy`)
   - `reviewed_at TEXT NOT NULL`

8. **`examples_fts`** (`FTS5` virtual table indexing `sentence`, `translation_zh`, `source_title` for millisecond search across tens of thousands of subtitle/example lines).

---

## 4. Extensible Content Pack Protocol (`kotobit-pack-v1`)

Future anime, drama, or themed vocabulary packs are imported via JSON or ZIP (`pack.json` + optional `media/` folder) without changing application code:

```json
{
  "schema": "kotobit-pack-v1",
  "deck": {
    "id": "anime-starter-demo",
    "name": "动漫高频台词精选",
    "description": "包含日常与二次元高频表达",
    "lang": "ja",
    "category": "anime"
  },
  "words": [
    {
      "lang": "ja",
      "text": "大丈夫",
      "reading": "だいじょうぶ",
      "pitch_or_pos": "形動 [3]",
      "meaning_zh": "没关系；不要紧；安全",
      "register_tag": "daily",
      "tags": ["N5", "高频"],
      "examples": [
        {
          "external_key": "anime-demo-001",
          "source_type": "anime",
          "sentence": "心配しないで、きっと大丈夫だから。",
          "translation_zh": "别担心，一定没问题的。",
          "source_title": "动漫场景示例",
          "source_meta": { "register": "口语", "emotion": "安慰" },
          "media": {
            "audio": "media/001.mp3",
            "image": "media/001.webp",
            "duration_ms": 2800
          }
        }
      ]
    }
  ]
}
```

---

## 5. REST API Contract

- **Health**:
  - `GET /api/health` -> `{status, version, db_words, db_decks, llm_configured}`
- **Decks**:
  - `GET /api/decks` -> list decks with word count & due count
  - `POST /api/decks` -> create custom deck
  - `DELETE /api/decks/{deck_id}` -> delete custom deck
- **Words & Search**:
  - `GET /api/words?deck_id=&lang=&q=&source_type=&limit=&offset=` -> paginated word list with examples & review state
  - `GET /api/words/{word_id}` -> full word detail + all examples (with media URLs) + review state
  - `POST /api/words` -> create/upsert word (with optional initial example and deck attachment)
  - `PATCH /api/words/{word_id}` -> update word fields
  - `DELETE /api/words/{word_id}` -> delete word
  - `POST /api/words/{word_id}/examples` -> add an example to a word
  - `GET /api/examples/search?q=&lang=&source_type=` -> FTS5 full-text search across examples/subtitles
- **Review (FSRS-5)**:
  - `GET /api/review/queue?deck_id=&lang=&limit=20` -> due + new cards with examples
  - `POST /api/review/submit` -> `{word_id, rating: 1|2|3|4}` -> updates FSRS state and returns next due interval preview
  - `GET /api/review/stats` -> today reviewed, due count, mastered count, streak
- **TTS & NLP**:
  - `POST /api/tts` -> `{text, lang, voice?}` -> returns `{audio_url, cached, voice}`
  - `POST /api/nlp/analyze` -> `{text, lang}` -> returns clickable tokens with Japanese furigana/lemma or English spans
- **AI Workbench**:
  - `POST /api/ai/translate` -> `{text, target_lang: "zh"|"en"|"ja", include_vocab: true}` -> translation + breakdown + saveable vocab items
  - `POST /api/ai/translate-image` -> multipart file upload (`image`) + `target_lang` -> OCR original text + translation + saveable vocab items
  - `POST /api/ai/correct` -> `{text, lang: "en"|"ja", context?: "daily"|"business"|"casual"}` -> corrected sentence, diff/reasons, natural native alternatives
  - `POST /api/ai/micro-story` -> `{word_ids: int[], lang: "en"|"ja", level?: string}` -> short reading passage weaving target vocabulary + Chinese translation
- **Extensible Packs**:
  - `POST /api/packs/import` -> multipart upload (`.json` or `.zip` following `kotobit-pack-v1`) -> idempotent import report `{deck_id, words_upserted, examples_upserted, media_saved}`
  - `GET /api/packs/export/{deck_id}` -> export deck as `kotobit-pack-v1` JSON
- **Static Media**:
  - `GET /media/{path}` -> serves cached TTS MP3s and imported clip audio/images with long `Cache-Control` headers.

---

## 6. v2 Multi-User Auth, Data Isolation & Lightweight RBAC

Designed for single-container SQLite with zero external session stores (no Redis).

### 6.1 Authentication
- **Credentials**: Phone number + password (`hashlib.scrypt` with random 16-byte salt, constant-time verification).
- **Session**: Opaque 32-byte random token stored as SHA-256 hash in SQLite `sessions` table, delivered via `HttpOnly`, `SameSite=Lax` cookie (`kotobit_session`, 30-day TTL).
- **Pre-seeded Admin**: Configured via `.env` (`ADMIN_PHONE`, `ADMIN_PASSWORD`, `ADMIN_DISPLAY_NAME`) and upserted on startup (never hardcoded in git).
- **Self-Registration**: `POST /api/auth/register` creates a new user assigned to system role `user` (default permissions: `[]`, default `daily_ai_quota: 0`, waiting for admin approval/configuration).

### 6.2 Roles, Permissions & Quotas
- **Permission Keys**:
  - `vocab.read`: View public & personal decks/words, search examples, play TTS, Japanese NLP furigana
  - `vocab.write`: Manage personal saved deck, custom decks, personal words & examples
  - `review.use`: Personal FSRS-5 spaced repetition queue, submit & stats
  - `ai.translate`: AI text translation
  - `ai.vision`: AI screenshot OCR translation
  - `ai.correct`: AI expression correction
  - `ai.story`: AI micro-story generation
  - `packs.import`: Import JSON/ZIP content packs (admin -> public pack; non-admin -> private pack)
  - `admin.access`: Access Admin Console (view users, manage roles/permissions & daily AI quotas)
- **System Roles**:
  - `admin`: All permissions + unlimited AI quota (`daily_ai_quota = -1`), protected from deletion or removing `admin.access`.
  - `user`: Default registration role (`permissions = []`, `daily_ai_quota = 0`), customizable by admin at any time.
- **Custom Roles**: Admin can create/edit/delete additional roles (e.g. `vip`, `member`, `trial`) with arbitrary permission sets and default daily AI quotas, and optionally override individual user quotas or permissions.

### 6.3 Data Isolation Boundary
- **Shared Public Layer** (`owner_user_id IS NULL`): Seed decks, admin-imported anime/drama packs, TTS disk cache, media clip assets. Read-only for non-admin users.
- **User Private Layer** (`owner_user_id = user.id` / `user_id = user.id`):
  - Personal saved deck (`saved-u{user_id}`) and user-created decks/words
  - Per-user FSRS progress (`user_review_states`) and review history (`user_review_logs`)
  - Per-user daily AI consumption (`ai_usage_logs`) enforced against effective `daily_ai_quota` (`-1` unlimited, `0` blocked, `>0` daily UTC-day or Asia/Shanghai-day cap; use Asia/Shanghai local day so Chinese users see midnight reset cleanly!).

### 6.4 Auth & Admin API Contract
- `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`
- `GET /api/admin/permissions`
- `GET /api/admin/roles`, `POST /api/admin/roles`, `PATCH /api/admin/roles/{role_id}`, `DELETE /api/admin/roles/{role_id}`
- `GET /api/admin/users`, `POST /api/admin/users`, `PATCH /api/admin/users/{user_id}`

