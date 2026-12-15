# gokiburi

gokiburi is a local Japanese reading practice app designed to generate passages around the kanji and vocabulary you have learned in WaniKani.

The app syncs WaniKani progress into a local SQLite cache, builds a knowledge profile, and uses that profile to estimate Japanese vocabulary and kanji coverage. It ships with a mock account for trying sync without an API token. The Japanese sample on the home page is static. Generation and the interactive reader are upcoming [roadmap milestones](docs/ROADMAP.md).

## Run locally

Use Python 3.12 or newer and Node.js 24 LTS (Node.js 22.12+ on the Node 22 line also satisfies the frontend requirements). Install dependencies from the package registries on your first setup. The Python installation includes Sudachi’s core dictionary, which is a sizable download. [Vite runtime requirements](https://vite.dev/guide/)

If you use `nvm`, run `nvm install` once from this repository to install its Node version. Run `nvm use` in each terminal where you work on the frontend.

From the repository root, start the API in one terminal.

```bash
python3 -m venv .venv
source .venv/bin/activate
cd backend
python -m pip install -e '.[dev]'
python -m uvicorn gokiburi.main:create_app --factory --reload --host 127.0.0.1 --port 8000
```

From the repository root, start Vite in another terminal.

```bash
cd frontend
npm ci
npm run dev
```

Open [gokiburi](http://127.0.0.1:5173) and select **Sync WaniKani**. The first mock sync should show the `mock-reader` account, 5 subjects, 4 assignments and 3 review records. Another sync checks for changes, so the bundled fixture returns zero new records. **Full refresh** fetches all pages again. The page shows the time of the last successful sync, including after a restart or a failed refresh.

## Sync your WaniKani account

1. Copy `backend/.env.example` to `backend/.env` if you have yet to create it.
2. Obtain a read-only v2 personal access token. Leave the write permissions unchecked if creating a new token. [WaniKani API Tokens](https://www.wanikani.com/settings/personal_access_tokens), [WaniKani authentication reference](https://docs.api.wanikani.com/20170710/#authentication)
3. Set `GOKIBURI_WANIKANI_MODE=live` and set `WANIKANI_API_TOKEN` to the token in `backend/.env`. Restart the backend from `backend`, reload the app and select **Sync WaniKani**.

Each source has its own cache, `backend/data/gokiburi-mock.sqlite3` or `backend/data/gokiburi-live.sqlite3` by default. If a refresh fails, follow the error shown and try again after fixing the configuration or waiting for the rate limit to reset. Select **Full refresh** to reconcile removed records. If you switch to a different WaniKani account, point `GOKIBURI_DATA_DIR` to a new directory so both accounts retain their own caches.

For scripts and debugging, use [sync status](http://127.0.0.1:8000/api/v1/sync/status) or the [OpenAPI schema](http://127.0.0.1:8000/openapi.json).

```bash
curl -X POST http://127.0.0.1:8000/api/v1/sync
curl -X POST http://127.0.0.1:8000/api/v1/sync \
  -H 'Content-Type: application/json' -d '{"full": true}'
```

## View your knowledge profile

Open the [gokiburi homepage](http://127.0.0.1:5173) and look for **Knowledge profile** below the WaniKani sync controls. It shows learned, recently learned, well-established and unlearned counts by subject type, plus any vocabulary flagged for practice. The cards use your cached profile and refresh after a successful sync. The [JSON summary](http://127.0.0.1:8000/api/v1/knowledge/summary) is also available for scripts and debugging.

Backend analysis uses the same profile to score passages. See [the analysis policy and examples](docs/ARCHITECTURE.md#knowledge-profile-and-analysis) for the versioned kana baseline, Sudachi dictionary and coverage rules.

## Configuration

Mock mode runs without an `.env` file. Exported environment variables take precedence over values in `backend/.env`.

| Setting | Default | Purpose |
| --- | --- | --- |
| `GOKIBURI_WANIKANI_MODE` | `mock` | Selects bundled fixtures or the `live` WaniKani API. |
| `GOKIBURI_GENERATION_MODE` | `mock` | Setting reserved for the generation milestone. |
| `GOKIBURI_DATA_DIR` | `data` | Directory for the SQLite cache. Relative paths resolve from `backend`. |
| `WANIKANI_API_TOKEN` | Unset | Server-side read-only WaniKani token for live sync. |
| `OPENAI_API_KEY` | Unset | Server-side OpenAI key for the generation milestone. |
| `OPENAI_MODEL` | Unset | Structured Outputs-capable model for the generation milestone. |

## Run checks

With the virtual environment active, run `python -m pytest` from `backend`. From `frontend`, run `npm test` and `npm run build`. The build includes TypeScript checking.

## Project references

- [Product specification](docs/SPEC.md)
- [Architecture, data model and API](docs/ARCHITECTURE.md)
- [Implementation roadmap](docs/ROADMAP.md)
- [Development conventions](AGENTS.md)
