# Project Optimization Implementation Plan

> **For agentic workers:** Use focused implementation tasks, regression tests and an independent final review. The user's instruction to optimize the reviewed project authorizes implementation of the concrete optimizations described in the preceding review.

**Goal:** Reduce avoidable saving, voice classification and waveform processing costs while preserving project data, manual edits, cache reuse and resumability.

**Architecture:** Extend the existing JSON Lines engine with a batch translation edit action. Reuse the existing voice journal, bounded NumPy waveform operations and project list summaries. Keep the current Vue/Tauri/Python structure and existing project format compatible.

**Tech Stack:** Vue/TypeScript, Tauri/Rust, Python 3.11, NumPy, FFmpeg.

## Global constraints

- Work in the current user-provided checkout; no commits, pushes, installs or model runs are needed. Git metadata is read-only in this environment.
- Preserve manual translations and WAVs when text is unchanged, invalidate dependent outputs when it changes, retain review warnings and offline model receipts.
- Preserve atomic manifest replacement, journal recovery, cancellation and pause checkpoints. Do not trade durable checkpoints for speed.
- Audio output must retain the current gain, rounding, fade, timing, PCM mono 16-bit/48 kHz format and bounded memory use.
- Use synthetic fixtures and the bundled toolchain. Keep benchmarks distinct from end-to-end AI performance claims.
- Independent agents own disjoint files; root integrates API/UI/native changes and runs complete validation.

## Task 1: Batch translation editing (root)

- [x] Add regression tests for multiple edits in one request, duplicate/missing IDs and invalid text rejected before edits, unchanged-text WAV retention, changed-text invalidation, offline receipt behavior, one final project event and a bounded persistence count.
- [x] Add `edit_segments` to Python dispatch, the native allowlist and typed frontend bridge. Validate the entire request before modifying cues, reconcile once, update all requested cues, persist translation once and publish once.
- [x] Use one batch request for Save All; keep single-save behavior, drafts and failure feedback coherent.
- [x] Update native/UI contract tests and benchmark the same synthetic 2,696-cue fixture.

## Task 2: Durable gender classification without per-cue snapshots

- [x] Verify classification survives pause/failure/reload without reclassifying completed cues.
- [x] Replace per-cue full transcript/translation/manifest/event writes with existing `save_segment_progress` records. Regenerate artifacts at a boundary; publish bounded snapshots while retaining live progress.
- [x] Run voice mode/journal/resume tests and repeat the persistence benchmark.

## Task 3: Waveform processing and default-speed conversion

- [x] Compare normalized PCM against the previous algorithm on silence, tiny clips, fades, full-scale samples and multiple blocks; verify cancellation.
- [x] Use lazy imported NumPy operations in bounded blocks with safe integer accumulation and matching rounding.
- [x] Skip the FFmpeg subprocess for speed 1 only after validating the complete input WAV format/data; preserve conversion for other inputs/speeds.
- [x] Run audio/media regressions and the same 30-second normalization benchmark.

## Task 4: Correct, lightweight project library summaries

- [x] Reproduce the missing review badge using actual list API shape, including journal recovery.
- [x] Add summary counts with warning semantics matching the existing UI; consume the summary count when cues are absent and keep loaded-project behavior correct.
- [x] Avoid unnecessary segment deep copies/path conversion for a summary where possible without weakening validation of returned paths.
- [x] Run project persistence/library/UI tests.

## Task 5: Integration and verification

- [x] Review the combined diff for API allowlists, batch atomicity/error paths, cancellation, cache identity, journal generations and summary consistency.
- [x] Run production frontend build, complete UI suite, complete Python suite with a short canonical TEMP directory, and relevant Rust tests with the offline toolchain.
- [x] Have a fresh reviewer inspect the complete change; resolve concrete findings and rerun affected checks.
- [x] Record benchmark results and material environment limits in docs/testing.md; deliver concise measured results and limitations.

## Review resolution — 2026-12-02

The independent reviewer found one PCM fast-path validation gap: `wave.open` does not enforce byte rate, block alignment or an exact 16-bit declaration. The fix validates the raw PCM `fmt` core before bypassing FFmpeg. New failing regressions were followed by green audio/media tests, and the independent reviewer rechecked valid and malformed inputs on 2026-12-02. No actionable findings remain. Final validation on 2026-12-02: production build passed, 199 UI tests passed, the complete Python suite ran 364 tests with no failures and 5 environment/live-test skips, and 21 supported Rust tests passed with the known sandbox TCP-owner query filtered out. Evidence and benchmark limitations are recorded in docs/testing.md. All implementation tasks are complete; changes remain in the user's checkout for review without commits or pushes.
