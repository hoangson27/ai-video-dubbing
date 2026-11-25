# Horizontal video dubbing studio

The user approved a redesign with five work columns visible beside each other, ordered left to right: Video gốc, Lời gốc, Bản dịch, Giọng đọc, Kết quả. This replaces the previous mixed row/column dashboard. Implement in the existing checkout so the user's project-local development runtime and saved projects continue working.

## Product design

- A compact top navigation switches between Bàn làm việc, Video của tôi, Thiết lập, and Cài đặt. No permanent side rail.
- The working board is a single horizontal, non-wrapping row. Each column has a heading, stage state, independently scrolling content and contextual actions. At smaller desktop widths scroll horizontally; never stack the workflow vertically. A named column navigator brings offscreen columns into view.
- Source video and basic options occupy column one. Recognition/source edits occupy column two. Translation review occupies column three. Per-cue speech/audio and alignment occupy column four. Presentation preview and export history occupy column five.
- Transcript lists are compact and paginated/searchable. Only the selected cue opens an editor. Source/translation/voice columns share a selected cue. Selecting a timestamp seeks the source player; incompatible 90-second proxy previews must explain their limit.
- The fixed project toolbar owns automatic run, safe pause, resume, mode, optional stop-after and unsaved-change status. Detailed seven-stage controls, artifact imports, logs and cleanup remain accessible in a project detail dialog.
- New projects default to Vietnamese target, automatic hardware and the existing default models. Existing model, voice mode, source track and glossary options remain available.
- Existing projects, drafts, checkpoint/resume, imports, individual cue operations, volume/style settings, output versions, project folder operations and recycle-bin deletion remain supported.
- Language review flags are advisory. Never add a language-based retry or block speech/export. Technical failures remain distinct from warnings and pending work.
- No dependency or model downloads, project-data migrations, engine rewrites, OS changes, commits or pushes as part of this redesign.

## Visual system

Use a quiet light desktop workspace with a dark media viewport: canvas #EDF1F5, surface #FFFFFF, field #F5F7FA, ink #172B3A, muted #526579, action #176B87. Status uses labeled icons and green/amber/red, never color alone. Segoe UI Variable/Segoe UI supports Vietnamese locally. The workflow columns, rather than decorative cards, provide the hierarchy. Use consistent focus rings, 14–15px body text and readable disabled reasons.

## Verification

Verify no-project and 2696-cue projects, partial outputs, review-only filtering/search, cross-column selection, busy edit locks with safe pause, unsaved drafts, project switching, missing source files, setup failure logs, full-width horizontal scrolling and repeated export controls. Run all existing UI tests and production build, then inspect the actual desktop interface at available widths without processing or modifying user projects.
