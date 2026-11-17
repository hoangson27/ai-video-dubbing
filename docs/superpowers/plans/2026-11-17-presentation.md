# Audio Levels and Subtitle Styling Implementation Plan

> **For agentic workers:** Use superpowers:subagent-driven-development or superpowers:executing-plans. Track steps below.

**Goal:** Independent original/dubbed percentage levels and translated subtitle styling, saved per project and applied to preview/export.

**Architecture:** Add validated presentation data, an FFmpeg composition helper, and a Vue editor panel. Root integrates persistence, cache invalidation, preview routing and native permission registration. Reuse existing AI checkpoints and avoid changing source files.

**Tech Stack:** Python3.11, FFmpeg/libass, Vue3/TypeScript, Tauri2.

**Spec:** ../specs/2026-11-17-presentation-design.md

## Global Constraints
- No source separation or burned-pixel removal; no new AI/model installation.
- Original/dubbed audio each 0–100%, default100; subtitles default disabled.
- Keep user staging and all unrelated workspace changes; no commit/push. Work in the already active shared checkout because existing uncommitted features are required dependencies of this task.
- Do not run or modify user video/projects. Verify with generated fixtures and scratch copies under .verification; own .dev/engine.lock for real smoke if needed.

## Review Focus
- Source audio offset/nonzero video start, stereo, 0% and mute-both output must preserve duration.
- Percentages must affect real PCM amplitude without amix normalization or limiter auto gain.
- Unicode/ASS override text, Windows paths, missing fonts and invalid style settings must be handled safely.
- Presentation changes must preserve ASR, translation, TTS and aligned checkpoints; stale drafts must block export.
- Preview and export must agree, cancelled render must stop its process, originals must remain intact.

## Task1 — Presentation contract and subtitle artifacts
- [x] RED: behavioral validation/default/ASS escaping/typography tests.
- [x] Create engine/dubbing/presentation.py, tests/test_presentation.py.
- [x] Interfaces: normalize_presentation(value=None)->dict; presentation_key(value)->str; write_subtitles(segments, presentation, ass_path, srt_path=None)->None. Normalized keys exactly match spec. Sidecars use UTF8 and ASS PlayRes1920×1080.
- [x] GREEN and self-review; report output. No staging/commit.

## Task2 — FFmpeg composition
- [x] RED: real sine-wave mixing levels/stereo/silence and styled-render tests using generated short video.
- [x] Create engine/dubbing/presentation_media.py, tests/test_presentation_media.py.
- [x] Interface render_presentation(media, source, metadata, dubbed, destination, presentation, subtitle_path=None, audio_track=None, start=0.0, duration=None, checkpoint=None, on_progress=None)->None. Source absolute Path; metadata same probe dict; dubbed aligned PCM WAV. Full export copies video when subtitles disabled; preview with duration always renders compatible short H264 and seeks accurately. Subtitle-enabled full export renders once. Use original source audio, not ASR artifact; respect video_start and selected stream. Finite exact levels, amix normalize0 and limiter level0. Validate output against expected dimensions/fps/duration; own child cleanup on cancellation.
- [x] GREEN and self-review; report output. No edits to media.py/stages.py/pipeline.py or shared contract file.

## Task3 — Vue panel and wiring
- [x] RED: editor defaults/bindings/draft-save-export behavior tests.
- [x] Create src/presentation.ts and src/components/PresentationEditor.vue; extend workflow Job type, native actions, App wiring and scoped CSS.
- [x] Contract: job.presentation; update_project optional presentation; preview_presentation {job_id,presentation?,start?,duration?}->Job with artifacts.presentation_preview. Parent calls mediaUrl for that artifact. Root owns Python/Rust engine integration; UI agent owns App/native.ts/workflow.ts.
- [x] Panel includes original/dubbed controls, enabled/font/size/color/outline/shadow/bold/italic/position/margin, Save, 10-second preview from selected start, video player. Use existing panel design. Dirty presentation blocks both export and automatic run until saved; normal get_job events must not discard drafts.
- [x] UI tests + production build; report output. No backend edits.

## Task4 — Persistence and native integration (root)
- [x] RED tests for update_project validation/atomicity and mux-only invalidation plus read-only defaults.
- [x] Normalize presentation on create/view/update, include it in mux key, render in publish, write versioned ASS/SRT sidecars, add preview action with validated range and registered artifact.
- [x] Native Rust action allow-list/timeout and generated-media registration; native request validates project ownership through existing mechanisms.
- [x] Focused tests and required native checks.

## Task5 — Acceptance and review
- [x] Full Python/UI suites, frontend build, appropriate Rust checks.
- [x] Real generated-media export + preview at80%/90%, subtitles with Vietnamese, source hash unchanged, presentation update does not call AI.
- [x] Independent code review and resolve findings.
- [x] README/testing evidence, final ledger completion, report test instructions.

## Ledger
- Design reflects user's correction and explicit implementation approval. Defaults100/100 apply to missing presentation; subtitle burn-in is opt-in. Existing worktree retained, no Git mutations.

- Completed: contract9, renderer18 real FFmpeg, integration8, fullPython191 (187pass/4skip), UI49, native21, productionfrontendbuild. Independent review approved after rotation/VFR/cancellation fixes and legacy metadata fallback.
- Live proof: .verification/presentation-live/result.json verifies80/90 saved levels, streamcopy + VietnameseASSburn exports, unsaved50/60 late preview, unchanged source/aligned hashes, no AI calls.
- Visual QA limitation: Computer Use could not reliably identify the browser URL and stopped; no desktop/narrow visual-pass claim. Synthetic ignored harness retained; its own Vite server stopped.
