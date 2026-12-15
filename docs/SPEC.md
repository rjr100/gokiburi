# gokiburi product specification

gokiburi is a local, single-user Japanese reading practice app. It uses the learner’s WaniKani progress to generate fresh material at a chosen level of difficulty. The MVP covers synchronization, generation, reading and a passage library. Review scheduling, analytics dashboards, writing practice, accounts and hosted deployment are outside the MVP.

## Learner workflow

1. Start gokiburi with the mock profile or configure a read-only WaniKani token and select **Sync WaniKani**. Show the data source, last successful sync, and current sync state. A failed refresh leaves the previous profile usable with its original timestamp. Live generation requires a successful profile sync first, while saved passages remain readable regardless of sync or provider availability.
2. Select a format, a topic, a length, a grammar level, an unfamiliar vocabulary target and reinforcement preferences. Submit the request and show progress while gokiburi generates and checks the passage. Disable duplicate submission while the request is pending.
3. Open an accepted passage in the reader, see estimated coverage, look up individual words, and display furigana and English as needed. Save every accepted passage automatically.
4. Reopen saved passages from a newest-first library. Each entry shows its Japanese title, type and date. The reader shows the stored text, annotations and coverage using the profile from generation time.

## Knowledge profile

- Sync the WaniKani user, subjects, assignments and review statistics. Keep each subject’s WaniKani ID, type, written form, readings and accepted meanings where available. Link progress to subject IDs so homographs and reading variants can coexist. Include vocabulary and kana vocabulary. Retain radical records in the cache while using kanji and vocabulary for reading coverage.
- Derive the following initial policy from visible assignments. WaniKani identifies stage 0 as unstarted and uses stage 5 as the first passing stage. [WaniKani assignments API](https://docs.api.wanikani.com/20170710/#assignments)

| State shown in gokiburi | Rule | Counts toward coverage |
| --- | --- | --- |
| Unlearned | No visible assignment, a lesson that has yet to start, or stage 0 | No |
| Recently learned | Started and currently at stages 1–4 | Yes |
| Well-established | Started and currently at stages 5–9 | Yes |

- “Recently learned” is a stage-based definition. An item that drops to Apprentice becomes eligible for reinforcement again. Exclude hidden and inactive subjects from the profile and hidden or inactive assignments from familiarity. Respect the user’s cached subscription level when available. A cached item disappearing from an API response requires reconciliation before it can affect coverage.
- Flag a learned vocabulary item as problematic when either applicable review dimension has at least five recorded answers and a wrong-answer rate of at least 30%. Use meaning and reading counters separately, use meaning reviews for kana vocabulary, and ignore hidden or inactive review statistics. This flag can overlap either learned state. Prefer relevant items with the strongest evidence and avoid repeating a word solely to satisfy the preference.
- WaniKani progress is partial evidence of what the learner knows. Count common kana function words and a small set of basic kana vocabulary as assumed familiar using a versioned list keyed by normalized form and part of speech. Leave other kana words eligible for the same familiarity checks as kanji words. Show that coverage includes this baseline and reflects estimated familiarity.

## Generation controls

| Control | Initial behavior |
| --- | --- |
| Format | Short story, dialogue, or standalone sentences. Dialogue has distinct speaker turns. Standalone sentences can share a topic and remain understandable independently. Default to short story. |
| Topic | A preset (daily life, food, travel, school, or hobbies) or custom text up to 200 characters after trimming. Default to daily life. |
| Length | Short (60–120), medium (121–250), long (251–400). Count Japanese body Unicode code points including punctuation and excluding whitespace, titles and speaker labels. Default to short. |
| Grammar | JLPT N5, N4, N3, N2 or N1. N5 is the default. Treat the level as a writing instruction and evaluate it with representative samples. |
| Unfamiliar vocabulary | Integer from 0% to 30%, default 10%. Treat the selected value as the upper bound on the share of unfamiliar vocabulary occurrences. |
| Reinforcement | Independent options for recently learned and problematic vocabulary. Default to recent on and problematic off. Show targets actually used, when topic and grammar make them natural. |

The provider returns a Japanese title, ordered Japanese body blocks with aligned English translations, optional dialogue speaker labels, and contextual vocabulary entries. Vocabulary entries give the relevant block, surface form, reading when available, English meaning in context, and optional usage explanation. The app renders these as text. It matches entries to locally identified word spans and discards unlinked or ambiguous glosses.

### Coverage and acceptance

- Independently tokenize each Japanese body block with SudachiPy. Score vocabulary by occurrence, so repeated unfamiliar words still affect the score. Count lexical tokens, including Japanese proper nouns and eligible out-of-dictionary terms. Exclude spaces, punctuation, standalone numbers, non-Japanese fragments, particles and auxiliaries. A term from the baseline or a matching learned vocabulary entry is familiar. Match inflected words via dictionary form and use normalized forms and readings to resolve variants where the evidence supports it. A known kanji inside a compound does not establish familiarity with that compound.
- Count familiar kanji by ideograph occurrence against learned kanji subjects. For `々` directly following a kanji, count a repeat of that kanji. A known word may contribute unfamiliar kanji and an unfamiliar compound may contain only familiar kanji. Report each count and its denominator. Show “Unavailable” for a zero denominator. Round percentages only for display and compare raw ratios for acceptance.
- Accept a structurally valid passage within the requested length range when unfamiliar vocabulary is at or below the selected limit and unfamiliar kanji is at or below 5% of kanji occurrences. A zero denominator skips the corresponding percentage check. Require Japanese body content and at least one scorable lexical token or kanji. The kanji limit is an initial product rule to keep the writing close to what the learner has studied.
- Budget up to three candidate generations for one submission, including the first. After a structurally invalid or overly difficult candidate, give the generator concise feedback on the unmet constraints and a small list of troublesome items. Stop immediately for refusals and missing credentials. After exhaustion, show the unmet bounds and measured coverage from the closest structurally valid candidate when available. Ask the learner to adjust settings or try again. Only accepted passages enter the library.
- Evaluate naturalness, translation fidelity, explanation accuracy and grammar fit through sample reviews. Tokenization and coverage checks enforce script and lexical constraints. JLPT grammar labels are estimates, and glosses and readings can need correction where context is ambiguous.

## Reading experience

- Use large Japanese type, a comfortable line length and line height, and a layout that works on narrow phones and desktop. Mark Japanese and English content with the appropriate language. Keep controls keyboard accessible with visible focus and meaningful names.
- Offer three furigana modes. **Off** hides readings. **Unfamiliar kanji** shows readings for spans containing at least one unfamiliar kanji. **All** shows readings for all kanji-containing spans with a reliable reading. Use semantic ruby markup. A span may include okurigana or both familiar and unfamiliar kanji. Unresolved readings stay unannotated.
- Highlight unfamiliar vocabulary and indicate reinforcement items. Give interactive words a cue beyond color and support touch, keyboard and pointer access. Open an explanation showing the word, reading and English meaning or usage in context. Use an applicable WaniKani gloss as fallback. When ambiguous or unavailable, show the surface and available reading with a clear missing-explanation state.
- Keep English translations hidden by default. A single control reveals or hides each translation alongside its Japanese block. Remember furigana and translation preferences on the same browser.
- Show estimated vocabulary and kanji coverage with counts, and list recent or problematic vocabulary used by the passage. A saved passage explains that coverage was calculated at generation time.

## MVP acceptance

- With both sources mocked, a fresh local install can sync a deterministic profile, generate a passage through the real analyzer, and reopen it after an API restart without any provider calls or tokens.
- With a read-only WaniKani token, manual sync stores all relevant pages and safely resumes from the last successful refresh. Auth errors, throttling, missing assignments and hidden subjects have actionable outcomes. A partially failed sync preserves the last usable profile and its cursors.
- Generation accepts every supported option and validates the actual body independently. Japanese test fixtures cover inflection, kana-only familiarity, homographs, compounds, mixed kanji knowledge and punctuation. Unsupported or too-difficult output observes the retry limit and stays out of the library.
- Readers can toggle English and all three furigana modes, open word help with keyboard and touch, identify unfamiliar versus reinforced vocabulary, and reopen the same text and saved coverage from the library.
