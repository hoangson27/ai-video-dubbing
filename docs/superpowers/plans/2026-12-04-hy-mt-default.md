# Hy-MT Default Translation Implementation Plan

> **For agentic workers:** use execute with independent implementation units and a final review. Steps use checkbox syntax; no git mutations in this managed checkout.

**Goal:** Switch the application default and active project to the verified Hy-MT3 Q8_0 model with its own direct translation path.

**Architecture:** preserve Ollama's existing public translator interface and local ownership checks. Dispatch to model-specific plain translation for Hy-MT; keep the existing JSON path for other local models. Share checkpoint/receipt lifecycle and select prompt identity by model.

**Tech Stack:** Python, Vue/TypeScript, PowerShell installer, existing Ollama and GGUF; no new package dependency.

**Spec:** `docs/superpowers/specs/2026-12-04-hy-mt-default-design.md`.

## Constraints and review focus

- Canonical `hy-mt3:1.8b-q8_0`, official pinned GGUF/hash/size; preserve explicit user model selections and old model files.
- One request per cue, no JSON grammar/seconds pacing in Hy-MT prompt, no hidden retry; preserve IDs and full returned text.
- Confirmed source-relevant terminology and neutral consistent Vietnamese; no video-specific dictionary.
- Persist responses before cancellation-sensitive logging. Resume must skip already saved results, including empty/foreign results that need review.
- Model/prompt changes invalidate automatic results without losing manual translations, manual takes or source edits.
- All defaults, setup checks and runtime settings must agree; a dropdown/default change alone is incomplete.

## Task 1 — Python adapter and identity (root)

- [x] RED: direct Hy-MT plain prompt/parameters, one cue/request, profile/term relevance, raw text/error handling, cancellation checkpoint and resume.
- [x] Implement the direct path behind existing translator interface and model-specific prompt identity, preserving other models' JSON behavior.
- [x] GREEN: provider, profile, consistency, repair/resume and project integration regressions.

## Task 2 — Installer/default model (delegated)

- [x] RED: canonical default, verified pinned GGUF import, reuse, explicit custom model preservation, failure/partial download behavior.
- [x] Update setup/install/inventory/script defaults and focused tests; no broad dependency upgrades or unpinned execution.
- [x] GREEN: PowerShell setup/install/inventory tests; report all filesystem/network behavior.

## Task 3 — Frontend settings/defaults (delegated)

- [x] RED: new default and stored-default transition while keeping explicit other models and per-project settings predictable.
- [x] Update frontend settings/default UX and tests; explain actual settings persistence location to root.
- [x] GREEN: UI tests and production build.

## Final integration and active switch (root)

- [x] Verify/import canonical model from the already verified local GGUF; inspect runtime family/template/identity.
- [x] Apply global/active project model through supported settings/update path, retaining manual content and audio; back up before the authorized settings mutation.
- [x] Run full Python/UI/PowerShell checks and production build; Rust checks if native behavior changes.
- [x] Run a small real Hy-MT translation/preflight check using the production adapter, preserving active project text/audio.
- [x] Independent final review, fix actionable defects and verify changed paths; update user documentation and report remaining quality limits.
