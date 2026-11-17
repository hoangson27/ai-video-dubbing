# Two voice modes

User-selected behavior: keep a fixed TTS voice, or estimate the source voice per audio segment and route it to two user-selected presets, one male and one female. This is perceived voice classification, not speaker identity or voice cloning.

## Design

- Existing projects default to `voice_mode=single`. `voice` remains the fixed/fallback preset. `male_voice` and `female_voice` are required only for `gender` mode.
- Classify source audio lazily before synthesis. Preserve ASR and translations when mode/voice mappings change. Store prediction, confidence, classifier/audio/timing key and a separate manual override per segment.
- Use one effective-voice selector for generation, regeneration, stage validity and WAV cache keys. Reuse audio whose text/model/effective voice/speed is unchanged.
- Use the pinned Apache-2.0 author-owned Common Voice ONNX classifier, approximately 95 MB, on CPU. Explicit Setup downloads and verifies weights; inference stays offline. The author's evaluation is English, so other languages and difficult audio require review.
- Short, silent or uncertain regions use `unknown` and the fallback voice. The editor lets users select Auto, male, female or fallback for each segment. It does not promise to separate overlapping speakers.
- Keep the classifier optional for single-voice readiness; expose missing optional model and an explicit setup button. Preset gender comes from SDK metadata, never from a person's name.
- Save overrides through the existing `update_project` operation. Validate all IDs/labels before mutation; only invalidate synthesis and later stages.

## Work and validation

- [x] Confirm the user wants two representative voices rather than one distinct preset per speaker.
- [x] Find and verify an ungated compact model with pinned revision, file hash and documented preprocessing.
- [x] Implement model installation, optional readiness and explicit preset metadata; test local containment/receipt/preprocessing/uncertainty.
- [x] Implement UI modes, voice selection/preview, setup entry and per-segment correction; verify real App handlers preserve translation drafts.
- [x] Complete backend per-segment cache/override/invalidation integration and regression tests.
- [x] Run native ONNX classification on existing English/Chinese fixtures and newly generated male/female preset fixtures.
- [x] Verify real mixed-source synthesis, switching back to single voice and selective regeneration.
- [x] Run relevant suites/build, independent review, and record actual results/limitations in docs/testing.md.

Model: `prithivMLmods/Common-Voice-Gender-Detection-ONNX`, revision `8d7fc28d26889a8763098f9e49fed002b15d2d3f`, INT8 ONNX SHA-256 `8ef0097a3d52219a71de74a52d35bdf4eafa96e560e5735b2c4cb31113c480b5`.

Runtime/model/clip/log artifacts remain under ignored `.dev` and `.verification`. Do not mutate a running project, reinstall the AI stack, stop user services or publish the changes as part of this feature.

## Final verification

- Frontend31/31 tests passed and production build succeeded. New App regressions verified override/draft preservation, saved-project readiness gates and legacy option normalization; each was observed failing before its fix.
- Full Python suite122 tests:119 passed,3 skipped (two opt-in live tests and one host-disallowed symlink). Includes13 backend voice-mode cases and16 classifier/setup cases. Native ONNX real smoke, real TTS and real video export ran separately.
- PowerShell installer/inventory/dev-profile/controller fixtures32 checkpoints passed; three additional mocked merge probes confirmed optional `required=false` behavior. One installer junction branch used its existing fixture fallback.
- Actual CPU classifier recognized author-labelled male/female preset fixtures and routed a mixed-source test project through real VieNeu. Unknown used fallback, male-map changes reused female WAV, override regeneration used the requested voice, and switching to single routed all segments to the fixed preset. First uncached fixture run27.047s. A later9.391s run also exported MP4 and confirmed source SHA256 and video packet hashes were preserved; these times are not pipeline/model benchmarks.
- Final independent review reports both P2s fixed (alternate-entrypoint optional readiness and false dirty state for old options), with no remaining must-fix in scope.
- Evidence: `.verification/voice-mode/live-proof/result.json`, `voice-mode-ui-green.log`, `voice-mode-python-final.log`, `voice-mode-frontend-build-final.log`, `voice-mode-ps/summary.json`, `voice-gender-smoke.log`, `voice-mode-fixtures.log`.

Limits: English-trained classifier, estimates per existing transcript segment, no overlapping-speaker separation or per-person identity. Low-confidence/short/silent regions fall back; users can correct all labels. Actual mixed-source test imported transcript/translation to isolate the new feature and did not contact/start Ollama. The existing Turbo ASR and translation pipeline have their own earlier verification.
