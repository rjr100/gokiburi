# gokiburi development conventions

gokiburi is a local, single-user Japanese reading practice app. Check [the specification](docs/SPEC.md), [architecture](docs/ARCHITECTURE.md) and [roadmap](docs/ROADMAP.md) before changing behavior. Keep the current milestone runnable and update the relevant docs when contracts or workflows change.

## Code and boundaries

- Python lives in `backend/src/gokiburi` and tests in `backend/tests`. Use type annotations, explicit Pydantic boundary models, and SQLAlchemy with short SQLite transactions. Use stable WaniKani IDs for links and UTC timestamps for persistence.
- React and strict TypeScript live in `frontend`. Use semantic HTML, Tailwind and native browser features for reader controls. Set `lang="ja"` on Japanese text, preserve exact text through annotation, and keep interactive terms keyboard and touch accessible.
- Keep WaniKani transport, the knowledge profile, Sudachi analysis and OpenAI transport independently testable. Keep prompt and response formats in the provider boundary. Scoring and retry decisions belong to the application.
- Preserve existing passages and cached progress when changing schemas or analysis policies. Update tests for any intentional change to tokenization, familiarity, coverage or API shapes. Define migration behavior before releasing persistent schema changes.

## Local configuration and tests

- Start the backend with `backend` as its working directory so `.env` and relative data paths resolve there. Keep provider keys exclusively server-side. Use placeholders in `.env.example` and exclude local `.env`, databases and build artifacts from Git.
- WaniKani uses read-only requests. Mock and live modes are selected independently for WaniKani and generation. Tests use deterministic fixtures, temporary databases and mocked HTTP; live credentials never form part of the ordinary test commands.
- Run backend checks from `backend` with `python -m pytest` after activating the repo virtual environment. In `frontend`, run `npm ci` after lockfile changes and verify with `npm test` and `npm run build`. For changes spanning the UI and API, also verify the app through the Vite proxy.
- Keep each milestone focused. Add schema, services or dependencies when a current deliverable uses them. Document user-visible behavior and any acceptance criteria that could not be verified.
