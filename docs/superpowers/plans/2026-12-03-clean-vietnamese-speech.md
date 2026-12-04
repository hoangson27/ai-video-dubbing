# Clean Vietnamese speech Implementation Plan

> **For agentic workers:** Use superpowers:subagent-driven-development for the independent quality, provider/profile and UI tasks; root integrates the stage lifecycle and ASR changes. Use focused failing tests before production changes and a final independent review. Execute continuously under the user's “triển khai đi” authorization; no second plan approval.

**Goal:** Produce inspectable, consistent Vietnamese speech text from multilingual sources and prevent known untranslated/dropped words from reaching new speech/export.

**Architecture:** Reuse the current seven stages, source/translation/spoken layers and project preferences. Add authoritative Python quality assessments, a confirmed project text profile with an explicit proposal workflow, compact translation context and selected-ID repair. Preserve existing artifacts and read-only loading; adapt UI to backend assessments.

**Tech Stack:** Existing Python 3.11, Vue/TypeScript/Tauri, local Whisper/Ollama/VieNeu. No new dependencies or model downloads.

**Spec:** `docs/superpowers/specs/2026-12-03-multilingual-source-clean-vietnamese-speech-design.md` (approved 03/12/2026).

## Global Constraints

- Multiple source languages; Vietnamese translation and speech only.
- One model call per requested translation group; explicit selected repair, no automatic retry loop.
- Preserve source/model output, manual text/takes, stable IDs/timings and existing exports.
- Opening/listing projects never writes or contacts a model. Read assessments may use bounded local checks; SDK normalization runs at explicit preflight/generation.
- Existing configured models/runtime remain; no git mutations, installs or user-project rewrites during verification.
- Work in this authorized checkout: project-local .dev runtime and paths are authoritative and .git is read-only in the current sandbox. Do not create an unusable parallel runtime/worktree.

## Review Focus

- Foreign proper names, abbreviations and Vietnamese source echoes must remain usable with explicit pronunciation rules.
- Old cached/manual WAVs must not bypass a new known-loss check or be deleted by a failed preflight.
- Partial repair must preserve good/manual cues, retain raw output and survive pause/cancel without rerunning saved groups.
- Profile proposals are untrusted suggestions with source evidence; unsupported/hallucinated terms and conflicting names cannot become confirmed automatically.
- UI drafts/options must not display a saved assessment as if it validated a changed draft.

## Interfaces shared between tasks

- `options.text_profile`: optional `{version: 1, topic: str, terms: [{source: str, translation: str, spoken: str, source_ids: str[], status: 'proposed'|'confirmed'}]}`. Max 128 terms, fields <=240 chars, topic <=1000, max 12 source IDs each; empty profiles omitted.
- `dubbing.text_profile.normalize_text_profile(value) -> dict | None`; `confirmed_terms(options) -> list[dict]`; `profile_windows(segments) -> list[list[dict]]`, max 8 evenly distributed windows, max 12 cues / 3000 source characters per window.
- `dubbing.text_profile.propose_profile_window(rows, settings, emit) -> dict`: one Ollama request, evidence-checked proposed terms; root owns persistence/actions.
- `dubbing.speech_quality.assess_text(segment, options, *, check_normalizer=False) -> dict`: `{version, key, source, translation, pronunciations, spoken_text, status: pending|ready|review|blocked, blockers:[{code,message}], warnings:[{code,message}]}`. Include enough option signature information for UI to reject stale receipts. `check_normalizer=True` checks actual VieNeu text normalization, no inference.
- Segment view optionally includes `speech_quality`; job view includes `text_quality_summary`: `{processed, ready, blocked, review}`. Ready counts no blockers and a string result; review can overlap ready. Summary describes checks, not semantic certainty.
- New engine actions: `repair_translations {job_id, segment_ids?: string[]}` (default blocked nonmanual rows); `propose_text_profile {job_id}`; both return Job. `update_project.options.text_profile` accepts confirmed user edits; proposals are stored separately as `job.text_profile_proposal`.
- Provider `TranslationBatch` may carry raw response records; stage persists bounded raw request/response records in `04-translation` and exposes only the artifact reference, not full transcripts in UI snapshots.

## Task 1: Text cleaning and authoritative speech assessment

Files: new `engine/dubbing/speech_quality.py`, `engine/dubbing/spoken.py`, the VieNeu normalization boundary in `providers.py`; new `engine/tests/test_speech_quality.py` and related spoken tests.

- [x] RED: multilingual non-Latin leftovers, English/French source echo, Vietnamese echo/names/numbers, profile pronunciations, stale receipts, actual normalizer dropping words, silent cue and old WAV cases.
- [x] Implement deterministic NFC/whitespace/punctuation cleanup and confirmed-profile pronunciation rules with user rules taking precedence. Preserve display translation.
- [x] Implement bounded, cached local checks and SDK preflight; distinguish hard blockers from uncertain semantics/duration/source warnings. Pronunciation-resolved foreign names are allowed.
- [x] GREEN: focused tests, no inference/download; report actual commands/results.

## Task 2: Compact multilingual translation and evidence-based profile proposals

Files: new `engine/dubbing/text_profile.py`; `providers.py` OllamaTranslator/TranslationBatch only; focused provider/profile tests.

- [x] RED: one compact context representation, bad saved translations excluded as examples, schema/IDs/timings preserved, raw response receipt, profile validation/evidence/conflicts, long source bounded across timeline.
- [x] Implement profile interfaces above with lazy provider imports, explicit one-call proposal per window and source-verified terms. Proposals never self-confirm.
- [x] Simplify prompt, include only confirmed terms relevant to the group, preserve one-request behavior and raw responses. Keep structural recovery/error behavior.
- [x] GREEN: provider and profile regression tests. Coordinate prompt version/cache compatibility with root.

## Task 3: Stage lifecycle, selective repair and profile persistence

Owner root. Files: `stages.py`, `pipeline.py`, `project_edits.py`, `jobs.py`, `review_summary.py`; new integration tests.

- [x] RED: all-range preflight before model/voice allocation; cached WAV/direct mux/export/preview protections; explicit repair does not touch good/manual rows; readonly assessment; legacy prompt receipts remain usable without hidden regeneration.
- [x] Add option validation, safe job-view assessment/summary, write_segments metadata and selected engine actions. Profile proposal windows checkpoint after each response; replay skips already persisted windows.
- [x] Add Python-authoritative preflight to synthesize/regenerate/export/preview and block known loss with IDs/reasons while keeping artifacts. Preserve manual takes and explicit silence semantics.
- [x] Repair selected nonmanual IDs once in bounded groups; store raw response, persist after each group, reuse unchanged speech and retain unselected translations. Explicitly selected manual entries require deliberate single-cue action.
- [x] Integrate profile edits with translation versus spoken-only invalidation and protect source manual edits/unchanged downstream cues.
- [x] GREEN: lifecycle tests and relevant existing integration tests; update tests that intentionally asserted superseded warning-only behavior.

## Task 4: Existing UI integration

Files: `src/workflow.ts`, `native.ts`, `review.ts`, `App.vue`, `components/{ProjectOptions,TranscriptEditor,TranslationReview}.vue` and appropriate tests. Do not restructure components or redesign layout.

- [x] RED: backend blockers/summary reflected in UI, draft receipts not trusted, repair action/selection/loading, profile proposal confirmation/persistence and error handling.
- [x] Expose source/translation/spoken distinctions and processed/ready/blocked/review counts. Use backend normalization result; retain conservative legacy fallback when receipt absent.
- [x] Wire selected repair and profile proposal actions through App; permit confirming/editing proposed terms. Preserve shared drafts, pagination, manual audio and existing loading lifecycle.
- [x] GREEN: UI tests and TypeScript/Vite build.

## Task 5: ASR boundary/source preservation and verification

Owner root. Files: `asr_chunks.py`, `providers.py` ASR only, source option UI and focused tests; README/testing docs.

- [x] RED: punctuation-equivalent duplicates, split/merged boundary hypotheses for spaced/unspaced text, genuine repeated utterances, cancellation mid-generator, and unsupported language validation.
- [x] Remove only confidently aligned duplicates and retain ambiguous hypotheses with metadata/review; maintain absolute timestamps/checkpoints. Expose multilingual supported choices without fetching models.
- [x] GREEN: focused ASR and multilingual integration fixtures; no automatic source homophone replacements.
- [x] Run Python/UI/build suites, independent final review and fix real findings. Verify the original d4147508 project hash unchanged.
- [x] Use isolated copies for local-model comparisons of compact prompts on multilingual examples and the diagnosed batch; record request count/time and quality limitations. Do not claim audio/meaning quality from unit tests alone.

## Progress ledger / rulings

- 03/12/2026: User approved the design and execution. Implementation proceeds in the current authorized checkout to retain project-local runtime; no git mutations.
- Existing one-pass policy is preserved. Quality blocks known text loss; explicit repair is a new user-requested operation, not a hidden retry.
- Plan and spec are durable recovery state; check this ledger and git diff before redispatching completed work after compaction.
- Task 1 implemented; 23 focused checks initially passed. Independent review found numeric loss, cross-script/casefold term matching, conflicting aliases, title-case sentence bypass and stale SDK-loss evidence. Fix round 1 is active with the original implementer; report `.verification/clean-speech/quality-report.md`.
- Task 2 implemented; 66 focused tests initially passed. Review fix round 1 restores accepted examples so uninterrupted and resumed requests match; 40 focused checks passed. Report `profile-report.md`.
- Task 3 implemented (preflight, read-only assessment, selected repair/resume, raw receipts, profile persistence and manual-source retention). Initial RED reproduced seven missing behaviors; latest integration run 64/64 passed (`integration-second.log`).
- Task 4 implemented; 203 UI tests and production build passed. Backend assessment invalidated by draft edits, selected repair/resume and editable profile proposals covered by four mounted-App tests. Report `ui-report.md`.
- Task 5 ASR implementation complete; 64 focused checks passed, including split cues, Unicode punctuation, real repeats, mid-generator cancellation and supported language checks. Report `asr-report.md`.
- Ruling: only the explicitly compatible prompt upgrade vi-dubbing-2 -> vi-dubbing-3 may reuse unchanged completed receipts; arbitrary future prompt changes remain invalidating. Original offline-identity test remains in force.
- Ruling: read-only views add computed speech assessments; persistence tests compare the same view projection rather than requiring derived view fields to be stored on disk.
- 03/12/2026 final: numeric loss and all nine integration-review findings fixed and regression checked. Python 440 tests pass (5 skips), UI 207 pass, production build passes, Rust 21 pass (known host listener test filtered). See docs/testing.md and .verification/clean-speech/final-verdict.md. Root completed the final follow-up when review agents reached usage limits.

- Language flexibility: replaced fixed EN/FR/VI checks and per-language markers with dynamic installed-catalog discovery and bounded Vietnamese/source comparison. Translation groups and cross-language context use ASR evidence without a language allowlist.
- Live checks complete on isolated artifacts: diagnosed group 1 request / 8.49 s, eight-language sample 8 requests / 5.50 s, nonempty CPU TTS WAV. These establish request/checkpoint/normalizer behavior only; Qwen 3B still makes meaning errors. No semantic accuracy, listening acceptance, native interaction or full long-video performance claim. Synthetic 2,696-cue listing measured separately.
- Original project SHA-256 unchanged: a10347919e5bc522d59a7ab31feb091acfcde61e1e9d8fee02a78ea1aa86e0fe. No user-data rewrite, git mutation, dependency download or model switch.
