# Single-pass translation with advisory warnings Implementation Plan

> **For agentic workers:** Use subagent-driven development and focused RED→GREEN tests for the tasks below.

**Goal:** Translate each requested cue once, preserve model output and original transcript timings, flag suspected non-Vietnamese output for manual edits, and allow later stages despite language warnings.

**Architecture:** Keep the existing seven-stage pipeline and string-map provider callbacks. Translation warnings remain in the existing translation_error/translation_needs_review metadata for compatibility, but no longer invalidate stage receipts or reject user edits/TTS/export. Technical failures (unavailable tools, malformed transport/JSON, empty SDK chunks or invalid waveform) remain real errors; do not fabricate replacement audio.

**Tech Stack:** Existing Vue/Tauri/Python, Ollama Qwen3B, Lingua advisory language detection, VieNeu and FFmpeg.

**Spec:** User explicitly requested one translation attempt, Vietnamese as the target, warning-only non-Vietnamese output, manual correction, and removal of the language-based step block.

## Constraints and verification
- Preserve transcript IDs and start/end timings; translation changes text only.
- Reuse saved/flagged output on normal resume; explicit user retranslation is one new attempt.
- Save foreign text rather than discarding it, use warnings for review, and continue remaining normal batches.
- Keep target vi and language detection, but remove language restrictions from generation grammar and speech eligibility.
- Preserve checkpoints, manual text/takes and actual technical audio validation.

## Tasks
- [x] Provider: one request per batch, ordinary JSON strings, retained foreign output; remove automatic retries and TTS language gate. Provider-focused RED→GREEN tests.
- [x] Pipeline/edit/import: accept text with advisory quality metadata; remove language-warning receipt/cache/TTS/export rejection. Integration tests for downstream continuation, timing preservation, resume and manual corrections. Missing legacy output remains pending; genuine text changes invalidate old selected audio.
- [x] UI/README: explain warnings are advisory; retain review filter, reasons and original cue numbering; controls remain usable. UI57/57 and build pass; checker optional in Python/bootstrap readiness,8PowerShell groups pass.
- [x] Full Python248tests(244passed,4skipped), focused integration9/9, independent review finding fixed with RED→GREEN. Actual Qwen3B one chat request for3cues retained French values with flags; actual flagged French TTS38400frames/48kHz/nonzero. Source timeline and user's project manifest unchanged. Testing documentation records technical-error and semantic-quality limits.
