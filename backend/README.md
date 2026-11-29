# Kotobit backend

Run from the repository root with Python 3.12 and an SQLite build that supports FTS5:

```sh
uv venv --python 3.12 /tmp/kotobit-venv
uv pip install --python /tmp/kotobit-venv/bin/python -r backend/requirements.txt
/tmp/kotobit-venv/bin/python -m pytest backend/tests
DATA_DIR="$PWD/data" /tmp/kotobit-venv/bin/python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --workers 1
```

Settings load from the repository `.env` and then the working-directory `.env`; exported variables take precedence. The local `DATA_DIR` override above avoids writing to the container's `/data` path. API docs are served at `/docs`. Startup creates the database and loads both starter packs if there are no words.

- `GET /api/words` returns `{items, total, limit, offset}`. Decks, example search, and review queue return arrays. `POST /api/nlp/analyze` returns `{tokens}`.
- Review statistics use UTC calendar days. Due counts exclude new words; mastered means a review card with at least 21 days of FSRS stability. Preview intervals are deterministic and use a single 10-minute learning/relearning step.
- Example search uses a literal, case-insensitive FTS5 trigram query for three or more characters and falls back to a substring scan for shorter queries.
- `import_pack_dict` imports a validated JSON pack. Its optional media callback receives a pack-relative filename and returns its saved path relative to `DATA_DIR/media`. The helper makes database writes atomic; a future ZIP caller must handle extraction and filesystem cleanup. This step exposes no pack-upload or AI workbench endpoint.
