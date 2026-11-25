# Horizontal Studio Implementation Plan

> **For agentic workers:** Use superpowers:subagent-driven-development to implement the independent UI tasks, then integrate and review the complete application.

**Goal:** Replace the desktop dashboard with a five-column horizontal dubbing workflow usable by nontechnical users.

**Architecture:** Keep App.vue as the existing engine/state controller and reuse its command handlers. Separate compact cue editing, project browsing and column controls into Vue components; unify presentation through desktop design tokens and a horizontally scrolling board.

**Tech Stack:** Vue 3, TypeScript, existing Tauri 2 APIs, Vite, node:test and Vue renderers. No new packages.

**Spec:** docs/superpowers/specs/2026-11-20-horizontal-studio-design.md

## Global constraints

- Five work columns remain in one horizontal row at every supported desktop width.
- Vietnamese target and existing default models remain unchanged.
- Translation warnings remain advisory and do not gate speech/export.
- No user project modifications, model downloads, engine changes or git mutations.
- Preserve dirty drafts and all existing command guards.

## Review focus

- Thousands of cues must not become thousands of expanded form controls.
- A partial translation must remain readable while processing, with edits safely locked.
- Selecting a filtered cue must retain its actual ID/number and synchronize other columns.
- Project switches must not reuse another video's selected cue or player position.
- Small desktop windows must retain reachable column actions and a visible horizontal navigation.

## Task 1: Compact linked cue editors

**Files:** src/components/TranscriptEditor.vue; tests/translation-editor.test.mjs.

**Interface:** Keep existing draft models and command events. Add `view?: 'source' | 'translation' | 'voice'`, `selectedId?: string`, `embedded?: boolean`; emit `select: [segment: Segment]` and `seek: [segment: Segment]`. Compact paginated/searchable list; only selected cue has editing controls. Embedded view does not render global timer/export controls.

- [x] Add behavioral tests for selection, filtering/search, shared selection, busy guards and advisory warnings; observe expected failures.
- [x] Implement compact lists and context-specific forms without dropping source edits, per-cue voice override, imports or regeneration.
- [x] Verify focused UI tests.

## Task 2: Project library and setup/settings navigation

**Files:** src/components/ProjectLibrary.vue; src/components/SystemCheck.vue; src/components/SettingsForm.vue; tests/project-library.test.mjs.

**Interface:** ProjectLibrary consumes `{ jobs: Job[], currentId?: string, busy: boolean }`; emits `open: [job: Job]`, `refresh: []`, `create: []`, `openProject: []`, `deleteProject: [job: Job]`. Searchable library with contextual status/actions. Setup emphasizes one readiness/setup action; technical inventory and hardware stay available under details. Settings groups plain-language defaults and advanced paths without changing model contracts.

- [x] Add library search/status/event/empty-state tests and observe expected failures.
- [x] Implement library and simplify setup/settings presentation.
- [x] Run library and existing setup tests.

## Task 3: Horizontal board and design system

**Files:** src/App.vue; src/style.css; src/components/VideoSource.vue; src/components/PresentationEditor.vue; src/components/ProcessingTime.vue; src/components/WorkflowColumn.vue; src/studio.ts; tests/studio.test.mjs.

**Interface:** Board columns map to existing stages; WorkflowColumn consumes stage state/block text and forwards run/retry/import events. VideoSource accepts seek requests while preserving proxy limit handling. Existing ProcessMonitor stays available in a details dialog for complete seven-stage controls/logs/imports/management.

- [x] Add stage grouping/selection/primary-action guard tests and observe expected failures.
- [x] Replace sidebar and page split with top navigation, project toolbar and five columns. Bind all existing actions and drafts.
- [x] Add media seek and compact presentation/time displays. Apply shared visual tokens to all screens.
- [x] Run UI suite and production build.

## Task 4: Integrated verification and documentation

**Files:** README.md; docs/testing.md; this checklist.

- [x] Independent review of command wiring, draft protection, advisory flags and absent/partial project states.
- [x] Fix findings and run relevant regression checks.
- [x] Inspect native UI, horizontal overflow and cue interaction without processing user videos.
- [x] Record final test results, screenshots and remaining limitations; mark delivered tasks complete.

## Execution rulings

- User explicitly approved the horizontal column design and requested implementation now; continue autonomously with parallel UI tasks.
- Use the current checkout because it contains the project-local runtime and the authorized user working copy. The sandbox exposes .git read-only; no worktree, branch, stage, commit or push operations are required.


## Completion evidence

- UI suite: 106/106 passing (`.verification/horizontal-ui-final.log`). Production type check and Vite build: exit 0 (`.verification/horizontal-build-final.log`).
- Six full-App integration tests mount every Vue component with a synthetic 2696-cue job, saved empty/whitespace outputs, pending/null results, review flags, shared selection, drafts and processing locks.
- Native Tauri UI inspected at 1280×860 and maximized 1920×1030. A real saved project was opened for read-only visual checks; no processing, save, export, import or deletion action was triggered.
- Review findings fixed: proxy/preview leakage across projects, lost option/model drafts, review filter predicate mismatch, misleading library zero count, false whitespace dirty state, null draft rendering and wide-window column compression.
- UI startup initially failed because sandboxed child processes could not access loopback. Running only the test Vite/Tauri processes outside the sandbox resolved it; no Windows protection settings changed.
- Screenshot evidence is displayed in the chat's Computer Use results. No new application dependencies or engine changes.
