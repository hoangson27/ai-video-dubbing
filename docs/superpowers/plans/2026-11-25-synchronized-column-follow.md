# Synchronized source, translation and voice following

The user revised live following so all three transcript columns move together during translation or synthesis.

## Design

- App owns one shared follow preference and passes the same progress cue ID to source, translation and voice editors.
- Each column reveals the same transcript page/cue and scrolls vertically within its own viewport. Different row heights do not imply identical scroll offsets.
- Disabling follow or manually inspecting any column pauses all three. Enabling follow in any column clears local sibling filters and returns the group to the current cue.
- Following preserves selected cue, drafts, source playback position and horizontal board position. Stage changes with the same ID must retrigger pending follow guards.
- Same-project checkpoints preserve the shared paused preference; a different project resets following on and clears stale progress.
- The standalone editor keeps independent behavior unless synchronized following is requested. Engine progress protocol and AI processing are unchanged.

## Tasks

- [x] Verify old independent-column behavior fails synchronized integration expectations.
- [x] Add controlled shared follow state and source-column support, retaining standalone defaults.
- [x] Cover same-ID stage transitions, group pause/resume, sibling search/review filters, manual selection and final cue 2696.
- [x] Run full UI suite, production build, diff checks and final review.


## Verification

- 125/125 UI tests passed (`.verification/sync-follow-ui.log`), including 30 editor tests and 8 real-App integration tests using 2696 synthetic cues.
- TypeScript and Vite production build passed (`.verification/sync-follow-build.log`). Diff whitespace checks passed.
- Independent final review found no remaining concrete defects. No engine/model changes or user-video processing in this follow-up.
