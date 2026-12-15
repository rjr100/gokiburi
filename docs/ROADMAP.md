# gokiburi implementation roadmap

Each milestone has a runnable entry point, acceptance criteria, tests and a documentation update. Keep routine checks independent of live credentials. Retain the mock path as new capabilities land.

## 0. Repository foundation

- **Deliver.** FastAPI app factory and settings, a React/Vite/Tailwind page, a proxied health request, the selected stack dependencies, and project docs.
- **Accept.** A fresh setup starts both servers and the browser displays the API connection status and mock modes. Startup needs no credentials, database or provider calls.
- **Verify.** Pytest covers default modes, `.env` loading, environment precedence and health output. Vitest covers connected and error states. The TypeScript check and Vite production build pass.
- **Document.** Keep installation, local commands and current scope in the README. Record proposed contracts in the specification and architecture.

## 1. WaniKani sync and SQLite cache (complete)

- **Deliver.** Implement the read-only WaniKani client, representative JSON fixtures, the initial SQLite schema, and manual sync and status endpoints. Provide a small UI sync control once the endpoints work.
- **Accept.** From an empty fixture database, manual sync loads user data and all pages. A second incremental sync updates changed rows without duplication. The cache and last successful cursor survive a failed final page or restart. Hidden records, a full refresh, and differing live account IDs have defined outcomes.
- **Verify.** Test multi-page collections, empty pages, cross-origin pagination, retry budgets and resets, 401/403, 429 and 5xx, idempotent and stale upserts, foreign keys, concurrent sync requests and transactional rollback. Use mocked HTTP, a temporary SQLite file, and a frontend test for a failed refresh with usable cached data.
- **Document.** Add read-only token setup, fixture and live mode commands, cache locations and sync recovery steps.

The [README sync walkthrough](../README.md#sync-your-wanikani-account) covers switching to a live account. The automated checks exercise live request behavior through mocked HTTP and the bundled mock workflow runs through the local UI.

## 2. Knowledge profile and Sudachi analysis (complete)

- **Deliver.** Implement the profile builder, the knowledge summary endpoint, an initial kana baseline and deterministic Japanese body analysis. Use a hand-scored Japanese corpus to compare split modes before committing to one.
- **Accept.** The profile distinguishes unlearned, recent, established and problematic items, including kana vocabulary. Analysis preserves the source text and yields distinct token-based vocabulary and character-based kanji coverage. It produces sufficient metadata for ruby and contextual glosses.
- **Verify.** Test stage and review thresholds, hidden items, matching and inflection, kana-only familiarity, homographs, compounds, proper nouns, unrecognized terms, `々`, mixed knowledge, empty denominators and exact coverage boundary comparisons. Check lossless rendering for whitespace and supplementary Unicode characters.
- **Document.** Record the resolved dictionary and analyzer policy versions, baseline entries and tracked limitations with examples.

The [analysis policy](ARCHITECTURE.md#knowledge-profile-and-analysis) records the corpus comparison, supported lookup evidence and limitations. The [knowledge summary walkthrough](../README.md#view-your-knowledge-profile) explains how to inspect a synced profile.

## 3. Generation orchestration and passage storage

- **Deliver.** Implement Pydantic request and output models, a deterministic fixture generator, bounded retries with independent scoring, an OpenAI Responses adapter, and passage creation and library APIs.
- **Accept.** Mock mode supports all three formats and runs through the same analysis and storage path as the live adapter. Generation saves one accepted candidate. Exhaustion leaves the library untouched. Stored text, glosses and scores survive a restart and sync refresh. A configured live provider uses Structured Outputs and the same acceptance checks.
- **Verify.** Script candidates that pass initially, pass after feedback, and exhaust the attempt budget. Cover refusals, incomplete and malformed output, deadlines, provider failures, sparse profiles and zero targets. Verify generation inputs, snapshot consistency, stable library pagination and transactional storage without live calls. Assess a small live sample during an opt-in integration check for naturalness, translation and grammar fit.
- **Document.** Add model and key setup, independent mock toggles, generation limits, failure behavior and API examples.

## 4. Reader and library UI

- **Deliver.** Implement the generation form, progress and errors, responsive reader, interactive glosses and saved passage library. Add browser-local preferences for furigana and translations.
- **Accept.** A learner can sync, generate, read and reopen a saved passage. The reader shows the two coverage measures, unfamiliar words and actual reinforcement items. All three furigana options, translation and word help work with keyboard, pointer and narrow screens.
- **Verify.** Test option mapping and validation, retry feedback, focus and keyboard interaction, ruby modes, translation visibility, library navigation and URL reload. Run a browser check using fixture sources at desktop and mobile widths.
- **Document.** Add a short walkthrough and explain how coverage and reinforcement are computed.

## 5. MVP release checks

- **Deliver.** A repeatable local setup and a validated mock workflow, with opt-in live-provider checks and focused fixes from sample reading sessions.
- **Accept.** A new local setup completes the mock workflow without credentials. With suitable tokens, real WaniKani progress changes the generation profile and the resulting reading material. The app preserves working cached data and saved passages during provider errors. Corrections from the sample review are reflected in the spec and tests.
- **Verify.** Run backend and frontend suites, frontend production build, fresh mock install and restart, keyboard and mobile smoke tests, and an opt-in WaniKani sync and OpenAI generation. Compare representative early and established learner profiles for difficulty and reinforcement behavior.
- **Document.** Collect setup, operating limits, local data migration and recovery guidance, and the known coverage and grammar limitations in the README and linked docs.
