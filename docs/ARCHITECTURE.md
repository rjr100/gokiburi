# gokiburi architecture

gokiburi runs as one FastAPI process and a React frontend. The browser uses relative `/api/v1` URLs. In development, Vite forwards those requests to `127.0.0.1:8000`. The API controls settings, external connections and SQLite writes. Both development servers bind to loopback. The app is designed for one learner on a trusted local machine.

```mermaid
flowchart LR
    Browser[React reader and generator form] --> API[FastAPI]
    API --> Sync[Sync service]
    Sync --> WK[WaniKani client or fixture]
    Sync --> DB[(SQLite)]
    API --> Generate[Generation service]
    Generate --> Profile[Knowledge profile]
    Profile --> DB
    Generate --> Provider[OpenAI client or fixture]
    Generate --> Analyzer[SudachiPy analyzer]
    Generate --> DB
    API --> DB
```

## Code boundaries

The scaffold contains `gokiburi.config`, `gokiburi.main`, the FastAPI health endpoint and a React page that exercises the development proxy. The module names below describe planned responsibilities. Introduce files and types as the roadmap reaches their first caller.

| Component | Responsibility and test boundary |
| --- | --- |
| WaniKani client | Retrieve and validate API resource pages and the user record. Own request timeouts, revision headers, pagination and retry decisions. Test with `httpx.MockTransport` and a controllable clock for delays. |
| Sync service and persistence | Coordinate collection fetches and staged upserts through SQLAlchemy. Verify atomicity, cursor handling and repeat-sync behavior with a temporary SQLite file. |
| Knowledge profile | Build an immutable in-memory view of one committed sync. Expose kanji membership, vocabulary lookup, stages and reinforcement candidates. Test with typed fixture data without SQLite or HTTP. |
| Text analyzer | Convert Japanese blocks to lossless render segments and deterministic coverage given a knowledge profile. Test against the real Sudachi core dictionary and explicit Japanese examples. |
| Content generator | Build prompts and convert Responses API output into Pydantic candidate models. A fixture implementation returns the same shapes. Test request assembly and provider outcomes without paid requests. |
| Generation service | Take a profile snapshot, call the generator, validate with the analyzer, apply generation limits, and persist accepted output. Test with scripted candidates and a temporary SQLite database when testing writes. |
| React UI | Own input, loading states, inline word interactions, and reader preferences. Render API segments as text and semantic `ruby` elements. The browser can persist reader preferences in local storage. |

Use Pydantic at API and provider boundaries, and SQLAlchemy models for persisted state. Pass source clients, analyzer inputs and SQLAlchemy sessions explicitly. Keep SQLite queries in the sync and passage paths that need them. Use synchronous SQLAlchemy operations in synchronous request handlers or offload them from async handlers. Keep transactions short, with no external requests during a write transaction.

## Storage plan

Use a SQLite file per WaniKani source under `GOKIBURI_DATA_DIR`. `gokiburi-mock.sqlite3` and `gokiburi-live.sqlite3` keep test profiles and live data isolated. Generation mode is per passage, so a learner can test the reader with fixture output using a real synced profile. SQLite foreign keys should be enabled on each connection. Add a schema version and a migration approach with the first persisted feature. Store timestamps in UTC and serialize them with a `Z` suffix at the API boundary.

| Table | Initial fields and constraints |
| --- | --- |
| `wanikani_user` | Singleton row with upstream user ID, username, level, granted level when available, and update timestamp. A live database is bound to the first successfully synced upstream ID. A different ID produces a clear error and requires a different data directory. |
| `subjects` | Upstream ID as primary key; subject type, written form, level, accepted meanings and readings as JSON, hidden/active state, upstream update timestamp. Index lookup by type and normalized written form when persisted matching needs it. |
| `assignments` | Upstream ID as primary key, unique subject foreign key, current SRS stage, lesson start, pass, availability and burn timestamps, hidden/active state, upstream update timestamp. |
| `review_statistics` | Upstream ID as primary key, unique subject foreign key, meaning and reading correct/incorrect counters, hidden/active state, upstream update timestamp. Store upstream counts to support future changes to the weak-item policy. |
| `sync_runs` | Run ID, kind (incremental or full), start and finish times, outcome, collection counts and sanitized error code. A successful run ID identifies the profile version. |
| `sync_cursors` | Collection name as primary key, UTC cursor and successful run foreign key. Cursors advance in the same commit as the cached data. |
| `passages` | Passage ID, Japanese title, type, topic, requested options, profile run and policy version, source mode, optional model identifier, attempt count, creation timestamp, and versioned JSON for the ordered translated blocks, glosses, segments and measured coverage. Index by creation time and ID for library pagination. |

Persist stable WaniKani subject references when a token has a confident match. Keep annotations and scores as generated so the library remains usable after a profile refresh or dictionary change. Future SRS history can record timestamped transitions against those subject IDs, and review forecasts can use assignment availability. Cumulative statistics cannot reconstruct a full review history. Detailed analytics can later use dated observations and upstream review events.

## Sync protocol

1. Use the fixed HTTPS WaniKani v2 origin, server-side bearer authentication and the `Wanikani-Revision: 20170710` header. Fetch `/user`, `/subjects`, `/assignments` and `/review_statistics`. Follow `pages.next_url` until null, check that each link stays on the expected origin and collection path, reject cycles, and keep redirects disabled when sending credentials. Apply timeouts and bound retries for transient network failures, 429 and 5xx. When available, use `Retry-After` or the WaniKani epoch reset header within the sync time budget. Fail promptly on bad credentials or permissions and surface a sanitized message. [WaniKani API reference](https://docs.api.wanikani.com/20170710/)
2. Serialize manual syncs within the single API process. Stage all pages and validate subject links before opening the write transaction. Upsert newer upstream records by ID. With full sync, reconcile absent items as inactive only after completing pagination successfully. Apply hidden flags from either subjects or progress records. Continue serving the previous committed state while fetching.
3. Use `updated_after` for subsequent collection syncs, based on the previous successful run’s start time with a small overlap (initially one minute) to cover strict timestamp boundaries and normal skew. The overlap permits repeated records, so writes must be idempotent and older data must not replace newer rows. Commit fetched changes, run metadata and cursors together. Record failure separately without changing cached data or cursors. A manually requested full refresh can repair missed changes or reconcile removed items. [WaniKani incremental filters](https://docs.api.wanikani.com/20170710/#leveraging-the-updated_after-filter)

## Generation and analysis protocol

1. Validate input, load the latest committed profile into memory, and release the database session. Use a bounded set of topic-relevant learned terms and reinforcement targets in the prompt. Include applicable grammar and difficulty instructions. Send the task, topic and selected Japanese language items to the provider while retaining identity, review history and credentials on the server.
2. Parse the provider result with `client.responses.parse(..., text_format=...)` and a Pydantic response model. Choose a configurable model with Structured Outputs support. Request `store=False` and set output and time limits. Handle refusal, incomplete response, schema failure and provider failure explicitly. Disable automatic SDK retries so three generation attempts also cap outbound generation requests for a submission. [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses), [Responses API reference](https://developers.openai.com/api/reference/resources/responses/methods/create/)
3. Analyze each Japanese body block with SudachiPy core, initially using SplitMode C to keep recognized compounds intact. Use surface form and offsets for display, dictionary/normalized forms for matching, and contextual readings where available. Normalize orthography only in lookup keys. For inflections, match on the base lexeme and consider base readings when comparing dictionary variants. Preserve distinctions between unrelated homophones and kanji spellings. Resolve segmentation changes against a versioned test corpus before changing the default split mode. [SudachiPy API reference](https://worksapplications.github.io/sudachi.rs/python/api/sudachipy.html)
4. Compute the independent counts specified in [SPEC.md](SPEC.md). Emit ordered segments including punctuation and whitespace gaps so joining surfaces reproduces the original text. Include reading, familiarity, unfamiliar-kanji and reinforcement flags where applicable. Use block and segment identifiers for glossary links so the browser can render directly without translating Python character offsets into JavaScript string indexes. The analyzer owns familiarity classification. AI glosses are supplemental and are attached only when they can be located in the original text.
5. Apply structural, length and measured coverage checks. Give bounded feedback on a retryable candidate failure. On acceptance, save the passage and its analysis in one transaction. On exhaustion, return structured detail about the unmet constraints. If profile data refreshes during generation, the in-memory snapshot and its version keep the analysis consistent.

## API contract

JSON endpoints share the `/api/v1` prefix. Health is the scaffold endpoint. The remaining shapes summarize planned contracts and are expected to gain complete Pydantic schemas with implementation.

| Method and path | Request and response | Milestone |
| --- | --- | --- |
| `GET /health` | `200` with `status`, `wanikani_mode` and `generation_mode`. Reports application liveness and configured modes. | Foundation |
| `GET /sync/status` | `200` with source mode, sync state, most recent run outcome and last successful sync time. | Sync |
| `POST /sync` | Optional JSON body with `full` (default `false`). Returns `200` with the completed run and collection counts, `409` if a sync is running, or a sanitized failure. | Sync |
| `GET /knowledge/summary` | `200` with profile version, sync timestamp, known and total counts by subject type, and recent, established and problematic counts. `409` when the selected source has no usable profile. | Profile |
| `POST /passages` | Accept `content_type`, `topic` with `kind` and `value`, `length`, `jlpt_level`, `max_unfamiliar_vocabulary_percent`, `reinforce_recent` and `reinforce_problematic`. `201` with the complete accepted passage. | Generation |
| `GET /passages` | Newest-first summaries with opaque `cursor` and bounded `limit` (default 20, max 50). Return `items` and `next_cursor`. | Generation |
| `GET /passages/{id}` | `200` with passage metadata, request settings, translated blocks, analysis segments, glossary, coverage and reinforcement results. `404` for an unknown ID. | Generation |

Use FastAPI’s `422` response for request validation and `detail` objects with a stable `code`, a human-readable `message` and optional structured data for domain failures. Use `409` for missing profiles and concurrent syncs, `422` with `difficulty_target_unmet` when valid candidates exceed the bounds, and `502` or `503` for invalid, unavailable or misconfigured upstream operations as appropriate. Return the best available measurements with a difficulty failure. Browser-facing errors and logs exclude tokens, upstream response bodies, and prompts.

## Highest-risk implementation areas

| Challenge | What to verify early |
| --- | --- |
| Incremental sync | Pagination, overlapping cursors, hidden and removed items, partial errors, account identity and per-source database isolation. Test multi-page fixtures and a failed final page before a live test. |
| Japanese segmentation and matching | Conjugations, okurigana, ambiguity, kana function words, proper nouns, out-of-dictionary terms, compound boundaries and `々`. Establish expected per-token statuses against hand-scored samples. |
| Difficulty and natural writing | Strict lexical or kanji ceilings can conflict with topic, length and higher-level grammar. Measure coverage independently, cap attempts, and review representative Japanese and translation pairs before finalizing defaults. |
| Reading annotations | Ruby and interactive word segments must keep Japanese text intact across mobile wrapping, punctuation and mixed readings. Verify with a real browser, keyboard and touch-sized layouts. |
| Future data integrity | Keep stable upstream IDs and timestamps. Distinguish current-state caches and later historical observations so analytics does not infer unavailable events. |
