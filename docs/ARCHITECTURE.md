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

`gokiburi.main` exposes health, sync and the knowledge summary, `gokiburi.wanikani` handles upstream transport, and `gokiburi.sync` and `gokiburi.storage` manage the SQLite cache. `gokiburi.knowledge_cache` loads a committed profile for the API, `gokiburi.knowledge` builds it without persistence dependencies, and `gokiburi.text_analysis` analyzes body blocks against it. The React sync panel uses the local API through Vite. The table also describes planned components for later milestones.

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

Each WaniKani source has a SQLite file under `GOKIBURI_DATA_DIR`. `gokiburi-mock.sqlite3` and `gokiburi-live.sqlite3` keep fixture and live data isolated. The first cache access initializes schema version `1` using SQLite’s `user_version`. The cache enables foreign keys on every connection and stores timestamps in UTC. The API serializes them with a `Z` suffix. Add explicit migrations before advancing `user_version`. A cache with an unsupported version produces an actionable error. [SQLAlchemy SQLite dialect](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html)

| Table | Initial fields and constraints |
| --- | --- |
| `wanikani_user` | Singleton row with upstream user ID, username, level, granted level when available, and update timestamp. A live database is bound to the first successfully synced upstream ID. A different ID produces a clear error and requires a different data directory. |
| `subjects` | Upstream ID as primary key; subject type, written form, level, meanings and readings with acceptance flags as JSON, parts of speech, hidden timestamp, active state and upstream update timestamp. Profile lookups respect the cached user’s granted level when available. |
| `assignments` | Upstream ID as primary key, unique subject foreign key, current SRS stage, lesson start, pass, availability and burn timestamps, hidden/active state, upstream update timestamp. |
| `review_statistics` | Upstream ID as primary key, unique subject foreign key, meaning and reading correct/incorrect counters, hidden/active state, upstream update timestamp. Store upstream counts to support future changes to the weak-item policy. |
| `sync_runs` | Run ID, kind (incremental or full), start and finish times, outcome, collection counts and sanitized error code. A successful run ID identifies the profile version. |
| `sync_cursors` | Collection name as primary key, UTC cursor and successful run foreign key. Cursors advance in the same commit as the cached data. |
| `passages` (planned) | Passage ID, Japanese title, type, topic, requested options, profile run and policy version, source mode, optional model identifier, attempt count, creation timestamp, and versioned JSON for the ordered translated blocks, glosses, segments and measured coverage. Index by creation time and ID for library pagination. |

Persist stable WaniKani subject references when a token has a confident match. Keep annotations and scores as generated so the library remains usable after a profile refresh or dictionary change. Future SRS history can record timestamped transitions against those subject IDs, and review forecasts can use assignment availability. Cumulative statistics cannot reconstruct a full review history. Detailed analytics can later use dated observations and upstream review events.

## Sync protocol

1. Use the fixed HTTPS WaniKani v2 origin, server-side bearer authentication and the `Wanikani-Revision: 20170710` header. Fetch `/user`, `/subjects`, `/assignments` and `/review_statistics`. Follow `pages.next_url` until null, check that each link stays on the expected origin and collection path, reject cycles, and keep redirects disabled when sending credentials. Apply timeouts and bound retries for transient network failures, 429 and 5xx. When available, use `Retry-After` or the WaniKani epoch reset header within the sync time budget. Fail promptly on bad credentials or permissions and surface a sanitized message. [WaniKani API reference](https://docs.api.wanikani.com/20170710/)
2. Serialize manual syncs within the single API process. The mock transport serves paginated bundled JSON to the same client. Stage all pages and validate subject links before opening the write transaction. Upsert subjects by upstream ID and progress by subject ID, keeping the newest upstream data and the current progress record ID. A full sync reconciles absent items as inactive after pagination completes. Hidden flags are cached separately. Status reads remain available while a sync is running.
3. Use `updated_after` for subsequent collection syncs, based on the previous successful run’s start time with a small overlap (initially one minute) to cover strict timestamp boundaries and normal skew. The overlap permits repeated records, so writes must be idempotent and older data must not replace newer rows. Commit fetched changes, run metadata and cursors together. Record failure separately without changing cached data or cursors. A manually requested full refresh can repair missed changes or reconcile removed items. [WaniKani incremental filters](https://docs.api.wanikani.com/20170710/#leveraging-the-updated_after-filter)

## Knowledge profile and analysis

The knowledge profile is an immutable view of the latest successful sync. The loader reads that run, the cached user and the linked subject records in one SQLite read transaction. Counts include radicals in the summary, while reading coverage uses kanji and vocabulary. The profile builder and analyzer also work with in-memory fixtures. Profile policy version `1` uses the stages and review thresholds in [the specification](SPEC.md#knowledge-profile).

Analyzer policy version `1` uses SudachiPy `0.6.11`, Sudachi’s core dictionary `20260723`, and SplitMode C. Both package versions are pinned and emitted with the analyzer and baseline policy versions. The [hand-scored corpus](../backend/tests/fixtures/japanese_analysis.json) shows why C is the default. In the test profile, `国家公務員` is unfamiliar even though `国家`, `公務`, `員` and `公務員` are familiar. Modes A and B split the compound in that sentence and credit all the pieces. Mode C preserves one unfamiliar occurrence. All modes count the same original kanji. [SudachiPy project documentation](https://github.com/WorksApplications/sudachi.rs/tree/develop/python)

Kana baseline version `1` applies only when the surface spelling is kana. The entries use Sudachi’s normalized form and coarse part of speech. Particles and auxiliaries are grammar tokens and stay outside vocabulary coverage.

| Sudachi part of speech | Normalized entries |
| --- | --- |
| Pronoun | 私, 貴方, 此れ, 其れ, 彼れ, どれ, 此処, そこ, 彼処, どこ |
| Noun | いつも, こと, 皆 |
| Adverb | 直ぐ, 迚も, もう, 未だ, ゆっくり, 沢山 |
| Conjunction | そして |
| Interjection | 今日は, 有り難う, 御早う |
| Adjective | 良い, 無い |

The analyzer preserves each block’s original text and emits stable block and segment identifiers, contextual readings, vocabulary familiarity, matched subject IDs, unfamiliar kanji and reinforcement flags. For example, `読み` can match learned `読む` while still flagging `読` as unfamiliar kanji. Inflections use dictionary forms, and homographs use readings inferred from the contextual token and compatible dictionary entries. Variants require matching normalized forms, readings and parts of speech. When a reading or sense remains ambiguous, the analyzer leaves the subject unresolved. A unique, exact WaniKani spelling can match an out-of-dictionary token while its reading stays unset.

Vocabulary percentages include assumed-familiar occurrences and expose their count. Kanji percentages count original ideographs, including a direct `々` repeat, independently of vocabulary. For example, `時々` contributes two occurrences of `時`; `㍿` can be a lexical token without adding literal kanji occurrences. Empty denominators have no percentage. Difficulty checks compare raw integer counts with the requested percentage. Sudachi can split a WaniKani expression differently or choose a plausible reading that misses the intended sense, so these scores estimate coverage.

## Generation protocol

1. Validate input, load the latest committed profile into memory, and release the database session. Use a bounded set of topic-relevant learned terms and reinforcement targets in the prompt. Include applicable grammar and difficulty instructions. Send the task, topic and selected Japanese language items to the provider while retaining identity, review history and credentials on the server.
2. Parse the provider result with `client.responses.parse(..., text_format=...)` and a Pydantic response model. Choose a configurable model with Structured Outputs support. Request `store=False` and set output and time limits. Handle refusal, incomplete response, schema failure and provider failure explicitly. Disable automatic SDK retries so three generation attempts also cap outbound generation requests for a submission. [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses), [Responses API reference](https://developers.openai.com/api/reference/resources/responses/methods/create/)
3. Use the local analyzer to score the ordered Japanese body blocks. Use block and segment identifiers for glossary links so the browser can render segments directly. Attach AI glosses only when they can be located unambiguously in the original text.
4. Apply structural, length and measured coverage checks. Give bounded feedback on a retryable candidate failure. On acceptance, save the passage and its analysis in one transaction. On exhaustion, return structured detail about the unmet constraints. If profile data refreshes during generation, the in-memory snapshot and its version keep the analysis consistent.

## API contract

JSON endpoints share the `/api/v1` prefix. Health, sync and the knowledge summary are implemented. The passage rows describe planned contracts.

| Method and path | Request and response | Milestone |
| --- | --- | --- |
| `GET /health` | `200` with `status`, `wanikani_mode` and `generation_mode`. Reports application liveness and configured modes. | Foundation |
| `GET /sync/status` | `200` with `source`, `state`, `last_success_at`, `latest_run` and `user`. The run contains its kind, outcome, timestamps, received counts on success and a sanitized error on failure. | Sync |
| `POST /sync` | Optional JSON body with `full` (default `false`). The first sync automatically loads all pages. Returns `200` with updated status and the completed run, `409` if a sync is running or the cache belongs to another account, or a sanitized upstream or storage failure. | Sync |
| `GET /knowledge/summary` | `200` with `source`, `profile_version`, `profile_policy_version`, `synced_at`, `by_subject_type` and `totals`. Counts include `total`, `known`, `unlearned`, `recently_learned`, `well_established` and `problematic`. `409` with `knowledge_profile_missing` before a successful sync. | Profile |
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
