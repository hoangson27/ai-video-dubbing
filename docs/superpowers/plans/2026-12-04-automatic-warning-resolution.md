# Automatic Warning Resolution Implementation Plan

> **For agentic workers:** Use execute with independent implementation units and final independent review. User explicitly authorized automatic source/translation/shortened-speech changes with undo history. No further approval gate. No git mutation in this dirty managed checkout.

**Goal:** Rename the option to Xử lý tự động cảnh báo and attempt all warning categories with validation, bounded retries and undo.

**Architecture:** A WarningWorkflow engine mixin coordinates existing translation, speech and timing components. Separate source-window repair adapter provides confidence and word timing; portable pre-run snapshots plus owned history enable restoration. Existing UI/native endpoints display actual outcomes.

**Tech Stack:** Python, existing faster-whisper/Ollama/VieNeu/FFmpeg, Vue/TypeScript/Tauri. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-04-automatic-warning-resolution-design.md`

## Global constraints

- No cloud/downloads or hidden retries on list/open. Preserve all audio and exports. Snapshot before mutation.
- At most 2 shortening candidates per cue/run. PCM fit max1.3x, tail .75s, groups max6 cue/12s.
- Existing validators decide whether an issue is resolved. Unverifiable issues retain explicit reasons; no blanket clearing.
- Source mapping stable IDs; no guessed timestamps/word-length timing. Pause/cancel checkpoint and resume.

## Review focus

- Auto flag never bypasses preflight/publish gates; unresolved blockers cannot export.
- Restoring history cannot open arbitrary paths, restore live locks/timers or delete new files.
- Cancel after a model response preserves it; repeat opening a job never schedules work.
- Source repair does not misassign recognized words across cue boundaries or silently drop duplicates.
- Neighbor/voice/input changes invalidate attempts without unbounded retry; manual content/takes have a recoverable before state.

## Task 1 — Source repair adapter (independent)

Files: new `engine/dubbing/source_repair.py`; `providers.py` optional detailed source recognition; tests `test_source_repair.py`.

Interface: `repair_source_warnings(engine, job, issues) -> list[dict]`, issue `{segment_id,code}` and outcome `{segment_id,code,status:fixed|unresolved,reason}`. Reads owned source WAV; can ensure source extract if needed; uses engine.edit_source/persistence and checkpoint/boundary. No whole-transcript replacement. Expose optional detailed recognition while default providers.transcribe behavior remains compatible. Root invokes after snapshot and orchestrates translation/TTS afterwards.

- [ ] RED tests source confidence/mapping/overlap/cancel/unchanged IDs and no model downloads.
- [ ] Implement per-window installed Whisper recognition and evidence-based text/time repair.
- [ ] Focused GREEN and report exact interfaces/limits.

## Task 2 — UI and native bridge (independent)

Files: `src/App.vue`, `workflow.ts`, `native.ts`, new warning result component if needed, `src-tauri/src/engine.rs`, related UI tests.

API actions `resolve_warnings {job_id}` and `restore_warning_resolution {job_id,resolution_id}` -> Job. Shape is in spec. Save option `{auto_resolve_warnings:enabled,fit_speech_to_cues:enabled}`; fallback display master flag ?? fit flag ?? false. New create defaults both true. Enable with source segments -> resolve action once; no segments -> save only. Keep cancel/pause/dirty-draft safeguards. UI may run repair despite content/timing blockers; never bypass publication. Root owns backend schema/defaults.

- [ ] RED tests master defaults/choice before TTS, action ordering, pause/cancel, outcomes/undo, no run on mount.
- [ ] Implement copy, actions/results/owned history restore bridge and scoped gating.
- [ ] Full UI/build and focused native checks; preserve other agents' files.

## Task 3 — Orchestrator, snapshots and bounded content/timing repair (root)

Files: new `engine/dubbing/warning_resolution.py`; pipeline/stages/project_edits/jobs/speech_edits integration; tests `test_warning_resolution.py`.

- [ ] RED inventory coverage, snapshots and owned restoration, automatic text/manual audio lifecycle, error revalidation, attempts/resume and no read-side work.
- [ ] Implement master flag compatibility/defaults, API dispatch, portable pre-run snapshots and restore, no arbitrary-path requests.
- [ ] Prepare source/content before TTS, repair all selected translation warnings (including manual under new authorized mode), revalidate approved speech or regenerate manual audio as needed.
- [ ] Fit through existing renderer; auto shorten bounded candidates, synthesize affected rows, remeasure; preserve unresolved reasons and gates.
- [ ] GREEN focused then full Python; preserve existing test intent with explicit auto-off fixtures where needed.

## Task 4 — Verify and document

- [ ] Independent complete-change review; fix findings and rerun affected checks.
- [ ] Clone live smoke of real model/TTS, auto apply and undo; source manifest/video hashes unchanged.
- [ ] Full Python/UI/build/native appropriate to edits; update README/testing and verification report.
