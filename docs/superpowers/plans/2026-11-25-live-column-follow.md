# Follow live translation and voice output

> The later synchronized-column-follow plan supersedes the independent-column UI behavior. Structured engine cue IDs remain in use.

User request: keep the translation/voice column list moving to the latest processed cue, rather than adding another copy of the footer progress message.

## Design

- Automatically reveal the current output's page and scroll vertically inside its column while its processing stage is active.
- Use optional structured `segment_id` on existing progress events. Translation completion counts are not cue indexes; cached/manual voice rows must still produce progress IDs.
- Keep follow state local to each editor. Following must not change selected cue, draft text, video position, horizontal board position or other columns.
- Offer `Theo dõi mới nhất`; turning it off holds the reading position, turning it on reveals the newest cue again. Manual inspection pauses following. Switching projects resets it.
- Keep pagination, manual editing, advisory language flags, pause/resume and existing footer progress intact. No model or dependency changes and no processing of user data for verification.

## Tasks

- [x] Add structured cue IDs to translation batch and voice progress, with synthetic backend regression tests.
- [x] Add local editor following, page switching, vertical scrolling and pause/resume control, with component behavior tests.
- [x] Wire App progress state and verify real App events with a synthetic long-video fixture.
- [x] Run complete UI suite, relevant Python checks and production build; document results.


## Verification

- UI suite: 122/122 passing, `.verification/live-follow-ui.log`; seven real-App integration tests passed, `.verification/live-follow-integration.log`.
- Six current backend progress tests passed, `.verification/live-follow-python.log`; agent also ran 58 related project/translation regressions after the final cursor fix. Full backend suite before the final cursor refinement ran 253 tests: 249 pass, 4 skip.
- Production TypeScript + Vite build passed, `.verification/live-follow-build.log`; git diff --check passed.
- Independent review has no remaining P1/P2 findings. Fixed cached final-result jumps, sticky-control overlap and automatic first-selection horizontal scrolling.
- No native UI automation or user-video processing was performed for this follow-up; verification uses synthetic backend data and full Vue component mounts.
