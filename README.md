# gokiburi

gokiburi is a local Japanese reading practice app designed to generate passages around the kanji and vocabulary you have learned in WaniKani.

This foundation includes a FastAPI health endpoint and a React starter page with a static Japanese sample. The page checks the API through Vite. WaniKani synchronization, SQLite persistence, passage generation, and the interactive reader are planned in the [roadmap](docs/ROADMAP.md).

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

Open [gokiburi](http://127.0.0.1:5173). The page should show **Local API connected** and two **Mock** modes. You can also check [health JSON](http://127.0.0.1:8000/api/v1/health) or open the [FastAPI OpenAPI schema](http://127.0.0.1:8000/openapi.json).

## Configuration

The scaffold runs without an `.env` file. To override defaults, copy `backend/.env.example` to `backend/.env` and run the API from `backend`. Exported environment variables take precedence.

| Setting | Default | Purpose |
| --- | --- | --- |
| `GOKIBURI_WANIKANI_MODE` | `mock` | Selects the profile source. |
| `GOKIBURI_GENERATION_MODE` | `mock` | Selects the generation source. |
| `GOKIBURI_DATA_DIR` | `data` | Directory reserved for the SQLite cache and passages. Relative paths resolve from `backend`. |
| `WANIKANI_API_TOKEN` | Unset | Server-side read-only WaniKani token for the sync milestone. |
| `OPENAI_API_KEY` | Unset | Server-side OpenAI key for the generation milestone. |
| `OPENAI_MODEL` | Unset | Structured Outputs-capable model for the generation milestone. |

The health endpoint reports the configured modes. Both modes in this scaffold run locally without contacting WaniKani or OpenAI. Fixture synchronization and fixture generation arrive with their respective milestones.

## Run checks

With the virtual environment active, run `python -m pytest` from `backend`. From `frontend`, run `npm test` and `npm run build`. The build includes TypeScript checking.

## Project references

- [Product specification](docs/SPEC.md)
- [Architecture, data model and API](docs/ARCHITECTURE.md)
- [Implementation roadmap](docs/ROADMAP.md)
- [Development conventions](AGENTS.md)
