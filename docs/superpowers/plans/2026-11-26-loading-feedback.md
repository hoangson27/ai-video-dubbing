# Loading feedback

User requests loading states wherever asynchronous work needs feedback. Preserve the existing five-column layout, local processing policy and all draft/save semantics. Implement directly in this authorized checkout; no Git or user-project mutations.

Design: reuse the current teal/white palette, system font, spacing and buttons. A small decorative spinner plus a plain Vietnamese action label appears only on the active action/target. Use aria-busy on its button or region and a polite status message for the active command. Show real counters for bulk saves and existing real pipeline/setup progress. Do not invent percentages, delay completed actions, block the whole UI with an overlay, or animate unrelated disabled controls. Respect reduced motion.

Shared contract: optional OperationFeedback { action, target?, label } from src/loading.ts; a decorative LoadingSpinner.vue. Root owns command lifecycle and media URL request states; components display them. Pending states clear on success, failure, dialog cancellation and stale preview/project switches. Media requests stay independently usable while processing.

- [x] Add shared spinner and operation contract.
- [x] Add targeted editing/review/options/presentation feedback.
- [x] Add setup/library/source/processing-detail feedback.
- [x] Integrate command, preview, bulk progress and top-level feedback in App.
- [x] Verify pending/error/cancellation/repeat-click behavior, full UI tests/build and synthetic visual QA. Document the outcome.

Verified: 189/189 UI tests, TypeScript/Vite build and diff whitespace check passed. Five synthetic Edge headless screenshots passed at 1280×860/1920×1030, including reduced motion and success/error transitions; no runtime errors or horizontal overflow. Root inspected the bulk-review and library screenshots. Independent lifecycle review found no blockers. Evidence: `.verification/loading-ui-full.log`, `loading-build.log`, `loading-diff-check.log`, `loading-ui-qa/report.{md,json}`. No model work, native app control or saved user-project changes.
