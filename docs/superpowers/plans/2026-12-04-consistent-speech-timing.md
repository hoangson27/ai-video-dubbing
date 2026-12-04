# Consistent Speech Timing Implementation Plan

> **For agentic workers:** Use execute with independent implementation units and a final independent review. Steps use checkbox syntax. User approved the design and requested execution; continue without another approval gate. No git mutations in this managed dirty checkout.

**Goal:** Measure and fit speech without cutting content, distinguish timing information from actionable findings, and require approval before shortened speech is used.

**Architecture:** A shared Python timing planner/receipt drives rendering, publishing gates and frontend summaries. Speech edits have their own proposed/approved inputs, separate from translation. Existing per-cue audio, project persistence, local Ollama, Vue and checkpoints are reused.

**Tech Stack:** Python, NumPy/WAV/FFmpeg, existing Ollama, Vue/TypeScript. No added dependencies.

**Spec:** `docs/superpowers/specs/2026-12-04-consistent-speech-timing-design.md` (approved 04/12/2026).

## Global constraints

- Preserve user changes, originals, translations/subtitles, source cue IDs/times, manual takes and exports.
- Maximum fitting speed 1.3; tail gap at most .75 s; no audio truncation, including within 20 ms tolerance.
- Text estimate is information; valid WAV measurements supersede it. Info does not count as a warning.
- Overflow blocks align/publish, not TTS; collect all findings and pause with reason `timing_review_required`.
- Proposed text never participates in TTS until explicitly applied. No hidden model retry/download/cloud.
- Listing/opening add no timing WAV scans, model calls or writes. Explicit operations verify actual files.

## Review focus

- Retimed output can exceed its predicted frame count: measure real output; never trim to claim success.
- Overlap/containment/tied starts can collapse a slot; diagnose source boundaries instead of demanding extreme shortening.
- A neighboring cue or approved speech change invalidates old timing/group receipts and proposals.
- Publish/current-preview/direct-mux cannot reuse an old clipped dubbed file merely because its stage says ready.
- Pause/cancel and rejected/stale proposals preserve old audio/manual history and never silently apply content.

## Shared interfaces

- Segment `audio_measurement`: `{frames, rate, audio_key, fingerprint}`; `timing_quality`: `{version,key,dependency_key,status,findings,metrics}`.
- Finding: `{code,severity:info|warning|error,phase:estimate|measured|aligned,blocks:string[],segment_ids:string[],message,action,metrics,key}`.
- Timing summary: `{total,measured,ready,adjusted,blocked,review,pending}` (counts of distinct cues).
- Segment `speech_proposal` and `speech_override` store text, base/context identity, state, receipt/history. Only a valid approved override changes speech input.
- `spoken.spoken_input(segment, options)` returns prepared approved speech or prepared translation; stale approved edits raise an actionable validation error.
- Engine actions `propose_spoken_text`, `apply_spoken_text`, `clear_spoken_text` return the updated job through the existing protocol. Requests use `job_id`, `segment_id`, and `text` for applying. No automatic model calls on apply/clear.

## Task 1 — Shared timing and renderer (independent)

Files: create `engine/dubbing/speech_timing.py`; modify `engine/dubbing/alignment.py`; tests `test_speech_timing.py`, `test_alignment_gaps.py`, related alignment tests.

- [x] RED: assert overflow leaves previous destination intact and reports every failing cue; an informational gap/speed does not block; source overlap differs from audio collision; retime rounding cannot truncate; ties/containment/end bounds are stable.
- [x] Implement pure plan using stored/injected measurements; expose `measure_audio(path,audio_key=None)`, `build_plan(segments,duration,measurements,*,options=None,fit_speech_to_cues=False)`, `assess_project_timing(job)` (no I/O) and `timing_dependency(...)`.
- [x] `align(...)` retains its existing dict-like result for compatibility and adds `.report` with full quality/summary. Add keyword `options=None`; `AlignmentNeedsReview` carries `.report`, and no new destination is published on unresolved findings.
- [x] Rendering verifies actual fitted frame lengths and retains entire input. Structured findings, not translated warning strings, are authoritative.
- [x] GREEN: focused timing/alignment tests with real FFmpeg where appropriate; report callable shapes to root before integration.

## Task 2 — Approved speech input and rewrite workflow (independent)

Files: modify `engine/dubbing/spoken.py`; create `engine/dubbing/speech_edits.py`; tests `test_speech_edits.py` and spoken tests. Root integrates stage/edit/jobs callers.

- [x] RED: proposal does not alter spoken input/audio/translation; approval changes only spoken input; dependency changes reject stale apply/use; clearing restores translation speech; preserve quantity/name/negation guards; unavailable helper and unchanged output are explicit.
- [x] Implement shared `spoken_input(segment,options)` and input/base-key helpers; implement `SpeechEdits` mixin actions and `refresh_speech_edits(job)` with no file I/O for projections.
- [x] Use local installed `qwen2.5:3b` editing helper by explicit proposal operation, one request per cue, separate prompt identity/receipt; no dependency/model downloads, no translation model replacement. Save completed response/proposal before cancellation-sensitive logging.
- [x] Applying text validates Vietnamese/normalizer/confirmed terms; invalidates only corresponding voice/timing/group, preserves manual take history and requires an explicit switch/confirmation for manual recordings.
- [x] GREEN: meaningful focused tests; give root exact interfaces/invalidation contracts. Root performs live capability checks.

## Task 3 — Timing and approval UX (independent)

Files: `src/workflow.ts`, `src/review.ts`, `src/App.vue`, create `src/components/TimingReview.vue`, existing styles/components as needed; tests under `tests/`.

- [x] RED: adjusted info excluded from warning counts/translation repair; separate timing blockers; enabling fit saves then aligns exactly once only with ready audio; no rerun on mount; candidate requires apply; drafts/error state preserved.
- [x] Use authoritative `timing_quality`/summary types; preserve fallback for legacy strings and stale/pending receipts. Do not classify new findings by parsing Vietnamese messages.
- [x] Add compact summary and paginated timing review, source-boundary action, full cue audio playback, proposed vs current speech editor, explicit apply/clear and useful unavailable state.
- [x] Checkbox copy `Tự căn lời đọc, giữ đủ nội dung`; save then start full align when audio ready, otherwise explain pending TTS. Keep existing look and no large warning toast/banner.
- [x] GREEN: UI tests and production build; root integrates backend endpoints independently.

## Task 4 — Pipeline, groups, persistence and publish gates (root)

Files: `stages.py`, `pipeline.py`, `text_workflow.py`, `project_edits.py`, `jobs.py`, `review_summary.py`, `manual_audio.py`, `presentation_jobs.py`; create focused `speech_groups.py` if helpful; integration tests.

- [x] RED: failed timing pauses with full receipt and no new dubbed/output; explicit direct mux/export/current preview rejects legacy clipped/stale reports; list/open no new WAV/model work; applying override affects one voice/group and keeps manual/export history.
- [x] Persist durations with TTS/cache/import and journal, route all speech preparation/key/manual-revision callers through `spoken_input`, refresh approved/proposed context consistently.
- [x] Integrate timing projections into list/view with the same severity/count contract, suppress superseded text estimates/legacy alignment strings only when a current structured result exists.
- [x] Implement bounded deterministic grouping for eligible fragments only (same voice/speed, no manual takes/content errors/overlap, gap ≤.25s, ≤6 cues/12s), one real TTS attempt per group with reusable keyed owned WAV and member mapping; no source/ID/caption modification.
- [x] Use separate timing-review pause and gates across every publish path; new align signature invalidates old clipped results without overwriting old artifacts.
- [x] GREEN: full Python suite, full UI/build, focused native check only if native protocol requires edits.

## Task 5 — Real verification and independent review

- [x] Snapshot latest project and run production flow on an isolated clone; record all model/TTS calls, before/after timing findings, retained/full audio and publish behavior. Source project hashes unchanged.
- [x] Test live helper on selected Vietnamese cues; record shorter candidates, hard guards, unhelpful responses and semantic limits. No candidate automatically applied to user project.
- [x] Verify approved candidate synthesis/measurement and grouped speech on clone; summarize speed/gap and remaining boundary/semantic issues. Do not claim human listening if not performed.
- [x] Benchmark 2,696-cue read-only listings; run required tests/build and review complete changes with a fresh independent reviewer. Fix findings and rerun affected checks.
- [x] Update README/testing/spec status/plan ledger; report changed behavior, verification and remaining limits with artifact links.

## Completion evidence

Implemented and technically verified 04/12/2026. Python 497 tests: 492 passed, 5 skipped; UI 235/235, production build and native Rust 22/22 passed. Final independent review has no important findings. Live clone: individual plan 59 blocked, grouped plan 29 blocked; publication correctly pauses. Source project/video unchanged; no human listening acceptance. Full evidence and limits: `.verification/timing/REPORT.md`.

## Follow-up — Default on and choose before synthesis

User requested default `true` and moving the control before voice creation. New projects from both UI paths and direct engine creation enable fitting. Existing projects retain their stored choice; historical omitted flags retain the previous disabled meaning. Explicit false must survive normalization, unrelated edits and resume. Move the existing control from Result to Voice before synthesis actions; preserve save/align-on-enable behavior and the automatic pipeline order. No extra model calls on open or speculative timing checks before WAV exists.

- [x] Verify new-project grouping without an explicit enable action, retained false/legacy state, both UI creation paths, and the mounted control before voice creation.
- [x] Update backend defaults/normalization and move the existing UI control with clear timing copy.
- [x] Run affected checks, full UI/Python/build as needed, independent review, and update guidance/results.

Follow-up verified: Python 499 tests (494 passed, 5 skipped), UI 237/237, production build and diff check passed. Independent review found no important issue and reran 2 backend compatibility and 3 UI tests. No native protocol change or real-project mutation. Evidence: `.verification/timing-default/REPORT.md`.
