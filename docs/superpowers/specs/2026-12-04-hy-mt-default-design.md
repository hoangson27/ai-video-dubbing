# Hy-MT3 default translation switch

Status: implementation authorized by the user's request to switch, after the completed 65aeb998 model/flow experiment and the explicit recommendation of a dedicated direct adapter.

Goal: make Hy-MT3-1.8B Q8_0 the default translation model and use the tested direct translation approach. Canonical local Ollama name: `hy-mt3:1.8b-q8_0`. Keep the experimental alias available; do not remove Qwen or user data.

Chosen approach: model-specific direct adapter through the existing local Ollama transport, with one request per cue, code-owned IDs/timestamps, bounded prompt, confirmed relevant terms and a neutral consistent style. Rejected: changing the model name while retaining the old grouped JSON prompt; the experiment showed meaning displacement and repetition.

The source/target language handling remains multilingual-source to Vietnamese. No cooking dictionary or Chinese ASR replacement rules are built into the product. Preserve source text, explicit glossary/profile configuration, manual edits, manual take history, raw response receipts, cancellation and resume semantics. There are no hidden repair retries.

Hy-MT direct generation uses 2048 context, bounded output, Tencent's tested temperature/top-p/top-k/repetition policy; prompt identity is model-specific. Other selected local models retain the existing grouped JSON adapter and legacy cache behavior. Returned raw text is not stripped of foreign words to manufacture a pass.

Default/setup paths must all select the canonical Hy-MT name. Fresh setup downloads the official pinned Tencent Q8_0 GGUF (revision 02969629feae5b30a9c084179517a5de188f8862, SHA-256 03e246991a57d31fe01ac203331e032eabd327ffd0098e570411b811f6119af8, 1908528448 bytes), verifies it and imports it locally. Reuse the already verified local file/blob on this machine. Explicit custom models remain selectable.

Changing the active project model invalidates only automatic translations/downstream work; manual translations and saved recordings/history remain. Do not overwrite the source transcript or automatically re-run all translation/TTS as part of this settings switch.

This change does not implement ASR re-decoding, caption OCR, speech-unit regrouping or a new alignment policy. The experiment's meaning/ASR/clipping limitations remain visible and are not claimed solved by the model switch.
