# Translation warning review implementation plan

> **For agentic workers:** Use subagent-driven-development for independent helpers/component tasks. Integrate and verify in this authorized checkout; do not mutate Git state or user projects.

**Goal:** Open a dedicated, editable warning review screen from the translation column, with useful filters and clear impact on the next speech step.

**Architecture:** Keep the existing horizontal board and shared translation drafts. A large review dialog contains a paginated cue list, saved warning details, the source text and an editable translation. A pure helper classifies saved warnings and predicts deterministic text prerequisites for speech; the dialog uses current drafts only as an explicitly unsaved preview. Reuse existing edit APIs for individual/bulk saves.

**Tech Stack:** Existing Vue/TypeScript/Python; no packages, inference or model downloads.

**Spec:** User requests clicking the translation filter “Cần kiểm tra” to open warning details, filter, edit and save there, and identify what affects voice generation. This explicit request authorizes implementation. Preserve manual edits, cached audio and the one-pass warning-only translation policy.

## Design

- Retain existing white/cool canvas, teal accent #176b87, text #172b3a, warning #8a5b12 and error #b33737, current system typeface and visible focus outlines.
- Wide dialog with horizontal filters and two adjacent panes: compact cue list with time/impact and detail editor. Use the app's existing dialog conventions; provide Escape, focus management and keyboard access.
- Filters: all review cues, needs correction for new speech, translation content, recognition/source, timing/alignment, unsaved edits. Include search and pagination for thousands of cues.
- Show saved warning reasons plus explicit speech impact. Missing/punctuation-only spoken text and stale translations require action; foreign/generation/source/timing flags alone do not introduce a language gate. Existing WAV reuse is conditional on a valid file and normal resume.
- Source text is contextual; translation editing/save happens in the dialog. Keep drafts when closing/filtering or when saving fails. Per-cue save/confirmation and “save all edits” use the shared drafts; no automatic retranslation.
- Successful save updates counters while keeping a clear selected-cue confirmation; bulk partial failures retain all unsaved values and identify the failed cue. Do not erase existing WAV when confirming unchanged translation.

## Tasks and interfaces

### 1. Warning semantics and pure tests

Files: `src/review.ts`, `tests/review.test.mjs` (worker); `src/workflow.ts` shared predicate integration (root).

Interfaces:
- `ReviewCategory = 'speech' | 'translation' | 'source' | 'timing'`.
- `ReviewWarning { code, category, title, detail, impact: 'required' | 'advisory', tts, action }` (all textual fields strings).
- `segmentReviewWarnings(segment, options?: Partial<Options>): ReviewWarning[]`.
- `speechReviewState(segment, options?: Partial<Options>, text?: string): { needsFix: boolean; label: string; detail: string; hasAudio: boolean }`.

- [x] Add RED tests for blank/punctuation, source silence, pending results, stale text, foreign/generation advisory, pronunciation transformations and conditional WAV reuse.
- [x] Implement deterministic classification, keeping pending cues out of warning counts and preserving saved raw values.
- [x] Review against backend guards and run focused tests.

### 2. Review screen and component tests

Files: `src/components/TranslationReview.vue`, `tests/translation-review.test.mjs` (worker).

Props: job: Job, busy: boolean; optional processing/pausing/error/notice/selectedId. Required `v-model:drafts` shared Record<string,string>. Events: close, select(Segment), save(Segment), saveAll(Segment[]), pause, source(Segment) to return to the source editor. Use the pure helper API above.

- [x] Add RED component behavior tests (open/close, filters, details, edit/save events, errors/draft preservation, read-only processing).
- [x] Build two-pane dialog, severity/impact labels, search, bounded pages and current draft preview.
- [x] Keep selected cured cue visible after save, show unsaved edits, guard blank/>2000 edits and preserve focus.
- [x] Focused test/SSR verification; root runs full visual/build checks.

### 3. App and save integration

Files: `src/App.vue`, `src/components/TranscriptEditor.vue`, existing App integration tests; `engine/dubbing/project_edits.py` and a focused regression if unchanged confirmation needs audio preservation.

- [x] Add opt-in detail event to the translation-column review button; preserve other column filters and synchronized follow behavior.
- [x] Mount review with shared drafts, project-safe close/selection, local save error/progress and pause support.
- [x] Implement one/bulk manual saves with sequential durability, clear invalid-input/partial-failure messages and no inference. Permit explicit confirmation of stale/reviewed unchanged text while preserving its WAV.
- [x] Test actual App handlers, warning counts, persisted flags, failure recovery and unchanged manual WAV.

### 4. Verification and documentation

- [x] Full UI tests, relevant/full Python tests as justified, TypeScript/Vite build and final review.
- [x] Render/inspect synthetic review fixture when available; never process/change saved user projects for UI QA.
- [x] Update README/testing with how to review and practical limits (warnings are not a guarantee of TTS success).

## Verified outcome — 26 November 2026

- Full UI suite: 167 passed, zero failures; `.verification/review-ui-full.log`.
- Full Python suite: 320 run, zero failures, four environment skips; `.verification/review-python-full.log`.
- TypeScript/Vite build passed; `.verification/review-build.log`.
- Synthetic Edge headless QA passed at 1280×860 and 1920×1030, including a long source, edit/save, saved-state confirmation and selecting later-page cues without moving the main page. Screens and report: `.verification/review-ui-qa/`.
- Independent final review found no remaining blockers. Unchanged translation confirmation preserves selected WAV; changed translation invalidates its recording. No packages, inference, Git mutations or saved user-project changes were needed.
