# Kotobit backend

Run from the repository root with Python 3.12 and an SQLite build that supports FTS5:

```sh
uv venv --python 3.12 /tmp/kotobit-venv
uv pip install --python /tmp/kotobit-venv/bin/python -r backend/requirements.txt
/tmp/kotobit-venv/bin/python -m pytest backend/tests
DATA_DIR="$PWD/data" /tmp/kotobit-venv/bin/python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --workers 1
```

Settings load from the repository `.env` and then the working-directory `.env`; exported variables take precedence. The local `DATA_DIR` override above avoids writing to the container's `/data` path. API docs are served at `/docs`. Startup loads both starter packs if there are no public words.

## Authentication and upgrades

- Set `ADMIN_PHONE` and `ADMIN_PASSWORD` before first startup to bootstrap an administrator. Restarting with the same phone preserves its stored password; use the admin user API to reset it.
- Sign in via `POST /api/auth/login`; the `kotobit_session` cookie lasts `SESSION_TTL_DAYS` (30 by default). Leave `COOKIE_SECURE=false` for local HTTP, and set it to `true` for HTTPS deployments.
- Newly registered users inherit the `user` role (initially no permissions and zero quota). Manage roles and user overrides at `/api/admin`; a `null` override restores the role default.
- Back up `kotobit.db` before upgrading. Startup migrates the v1 catalog, assigns the legacy saved deck to the configured admin, and moves v1 review history to that admin when the new review-state table is empty.
- AI quotas reset at midnight in Asia/Shanghai. Only successful calls count; in-flight requests temporarily reserve a slot so concurrent calls cannot bypass the limit.

## API behavior

- `GET /api/words` returns `{items, total, limit, offset}`. Decks, example search, and review queue return arrays. `POST /api/nlp/analyze` returns `{tokens}`.
- Review statistics use UTC calendar days. Due counts exclude new words; mastered means a review card with at least 21 days of FSRS stability. Preview intervals are deterministic and use a single 10-minute learning/relearning step.
- Example search uses a literal, case-insensitive FTS5 trigram query for three or more characters and falls back to a substring scan for shorter queries.
- The AI workbench (`/api/ai`) uses the configured text and vision models. Set `LLM_BASE_URL` and `LLM_API_KEY`; missing credentials return 503. Screenshot uploads accept PNG, JPEG, WebP, or GIF up to 8 MiB.
- `GET /api/reading` accepts `source_kind=ai` or `source_kind=curated` alongside the existing visibility filters. AI generation supports the `extra_long` reading length in English and Japanese.
- `POST /api/packs/import` accepts a multipart `file` containing a `kotobit-pack-v1` JSON or ZIP, up to 50 MiB. ZIPs may contain up to 2,000 entries and 60 MiB uncompressed, using stored or deflated entries. Admin imports are public; other imports and their clips are private to the owner. Only referenced media is saved. `GET /api/packs/export/{deck_id}` emits JSON with media paths but without the media files; a JSON-only import does not install media.

## Import curated reading passages

From the repository root, point the importer at the same `DATA_DIR` as the running app. The database must already have a user; the earliest admin is used for new passages, or the earliest user if there is no admin.

```sh
DATA_DIR="$PWD/data" PYTHONPATH=backend /tmp/kotobit-venv/bin/python -m app.import_reading passages1.json passages2.json
```

Each UTF-8 JSON file contains a passage array or an object with a `passages` array. Passages require `slug`, `lang`, `style`, `length`, `difficulty`, `source_label`, `title`, `title_zh`, `segments`, `questions`, and `target_words`. The `deck_id`, `deck_name`, and `topic` fields are optional. Segments and questions use the existing reading schemas; target words can be text strings or objects with `text` and optional `reading` and `meaning_zh`.

Imports publish passages under `scope=public&source_kind=curated`. Reusing a slug updates the passage without changing its ID, owner, or creation time. Target words link only to matching public catalog entries in the passage language; unmatched terms are skipped.

## Build a clip pack

Use Python 3.12 and `ffmpeg` with WebP and MP3 encoding support. The word-list JSON is an array such as `[{"text":"outtake","meaning_zh":"花絮"}]`. Omit `--zh-srt` if you don't have Chinese subtitles; the examples will mark the translation as unavailable.

```sh
python3.12 tools/clip_pack_builder.py --video episode.mp4 --srt episode.en.srt \
  --zh-srt episode.zh.srt --words words.json --lang en --category drama \
  --deck-id drama-episode-1 --deck-name "Episode 1" --output episode.zip
```
