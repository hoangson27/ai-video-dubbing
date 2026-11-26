# Pipeline consistency implementation plan

> **For agentic workers:** Use subagent-driven-development for the independent engine tasks; integrate UI and verify the complete pipeline in the current authorized checkout. No git mutations.

**Goal:** Improve consistency and resumability of video recognition, one-pass Vietnamese translation, speech generation and alignment with existing local models.

**Architecture:** Keep cue IDs/timings authoritative. Add optional project-level translation/pronunciation preferences, read-only sentence context, an explicit versioned spoken form, bounded use of inter-cue silence, resumable ASR chunks and small voice checkpoint records. Existing engine commands and horizontal UI remain the entry points.

**Tech Stack:** Existing Python 3.11/Vue/TypeScript/Tauri; no new packages or model downloads.

**Spec:** User-approved assessment in this chat: improve shared names/addressing/context; retranslation context; spoken text/pronunciation; duration fit; incremental ASR; reduce full-manifest writes while preserving recovery.

## Constraints

- Qwen 3B/faster-whisper/VieNeu stay the configured defaults. Each requested translation gets one model request; language flags remain advisory.
- Preserve subtitle IDs, original start/end, raw model output, manual source/translation/audio and existing exports. No automatic user-project migration or reprocessing.
- Empty optional preferences preserve legacy option comparisons and cache signatures where compatible.
- Extra context never becomes new translated IDs or permits moving meanings between unrelated cues.
- Disk optimizations retain per-cue recovery and safe cancellation. Journal replay on reads must not write project files.
- All verification uses synthetic fixtures or temporary workspace data, not processing the user's saved projects.

## Interfaces

- Options add optional flat strings `character_names` (4000 chars), `addressing` (1000), `pronunciations` (4000). Empty values normalize compatibly with legacy projects.
- `consistency.py` owns profile normalization and bounded sentence-context/duration helpers. Translation signatures include nonempty names/addressing; pronunciations affect only speech.
- `spoken.py` owns `prepare_spoken_text(text, options)` and a version constant. Rules use `source = spoken form` lines, literal word-boundary replacements, longest first. Raw translation is kept; segments may expose `spoken_text`/`spoken_text_version` for inspection.
- `Jobs.save_segment_progress(job, segment)` appends/replays bounded per-cue speech metadata with job/revision validation; periodic/terminal `save` writes full snapshots. Used by TTS instead of saving the full job every cue.
- Providers transcribe may accept optional checkpoint/cancellation/progress arguments; stage owns checkpoint identity/path. Chunk boundaries preserve absolute time; IDs finalize before translation.

## Task 1: Translation context and safe edits

Owner: translation worker. Files: new consistency.py; providers.py **OllamaTranslator only**; stages.py **translation_signature/stage_translate helpers only**; project_edits.py; new focused tests.

- [x] RED tests for names/addressing persistence, bounded sentence context, partial retranslation receiving neighboring Vietnamese excluding target, long prompt bounds, source/timing edit warnings.
- [x] Build deterministic bounded context groups without changing IDs/times; retain single-pass requests/schema. Include profile and explicit first-pass duration/length hints.
- [x] Fix targeted retranslation context; retain warning-only behavior and raw values. Add advisory timing-budget changes without forced translation reruns.
- [x] Include profile changes in invalidation, pronunciation changes in speech invalidation; handle option key removals.
- [x] Focused tests and review.

## Task 2: Spoken text and timing fit

Owner: speech worker. Files: new spoken.py; alignment.py; stages.py **segment_audio_key/speech_file/stage_synthesize only**; new focused tests.

- [x] RED tests for pronunciation rules, Unicode digits, cache/manual audio behavior, spoken metadata, inter-cue gaps/overlap/end constraints.
- [x] Derive and persist spoken form/version while retaining raw translation; share exact cache inputs between validation and generation.
- [x] Extend speech into bounded available silence before the next cue before applying existing speed/cut fallback. Keep original cue metadata and actionable warnings.
- [x] Call save_segment_progress once available; preserve progress IDs/event throttling and checkpoint boundaries.
- [x] Focused tests and review.

## Task 3: ASR resume and voice checkpoint storage

Owner: persistence/ASR worker. Files: jobs.py; new ASR helper; providers.py **transcribe only**; stages.py **stage_transcribe only**; focused tests/test fixture signature updates.

- [x] RED tests for interrupted chunk resume, model/source identity mismatches, overlap/time offsets, empty/silent chunks and final stable IDs.
- [x] Reuse one model across bounded overlapping audio chunks, persist completed chunk results, check cancellation, preserve useful ASR diagnostics and report partial progress.
- [x] RED tests for per-cue journal replay, incomplete tail, job/revision mismatch, path validation, failed append/save, readonly loading and snapshot consolidation.
- [x] Implement save_segment_progress with periodic full snapshot, keeping terminal saves and old manifest compatibility.
- [x] Focused tests and review.

## Task 4: Controller/UI integration and verification

Owner: root. Files: pipeline.py option validation; stages.py artifact allowlist; workflow.ts/App.vue/ProjectOptions.vue/TranscriptEditor.vue; docs; UI/integration tests.

- [x] Expose optional names/addressing/pronunciation controls and actual spoken text; show source/duration advisories with existing review controls.
- [x] Preserve legacy empty-field comparisons and draft persistence; command model unchanged.
- [x] Verify cross-stage invalidation, checkpoint resume, raw-vs-spoken text and cached/manual result reuse.
- [x] Full Python/UI suites, production build, independent final review, isolated persistence benchmark and documentation.

## Execution notes

Work proceeds in place to retain the project-local dev runtime. Shared large files are divided by named methods; workers must not replace/reformat whole files. Root integrates imports and shared interfaces. No installer/build-tool/model/OS changes are part of this task.

