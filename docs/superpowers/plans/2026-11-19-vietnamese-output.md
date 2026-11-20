# Vietnamese translation output and pre-TTS validation

Historical plan: the retry and hard language gates here were superseded by the user's20/11 request. Current behavior is in `2026-11-20-single-pass-advisory-translation.md`: one automatic pass, retained output, advisory flags, no language-based TTS/export block.

User request: target language defaults to Vietnamese; fix generated translations and validate before TTS. Existing failure2269 contains Chinese and VieNeu normalization returns no chunks. Audit found36 CJK-containing automatic translations, some mixed with Vietnamese.

## Decisions
- Persist target_language=vi in normalized project options; current VieNeu workflow supports onlyvi. Old projects view/default tovi without a read-time write or spurious dirty state.
- Preserve the translation-v3 cache identity for the already-implicit Vietnamese target. Tightening the same output contract must selectively invalidate rejected lines, rather than retranslate2696 lines. Prompt/model version remains unchanged for this hotfix.
- Shared output validation rejects non-Latin letters and clear foreign-language output while accepting Vietnamese, decomposed marks, names, numbers and unaccented Vietnamese. This is an output/readability gate, not proof of semantic translation accuracy.
- The first structural repair still returned French for2269–2271. Preserve its report as result-structural-only.json, and require offline language identification plus Vietnamese confidence on the three final live samples. Lingua2.1.1 is pinned for the project's Python3.11, installed only in.dev, and included in automatic setup/inventory. Use measured conservative thresholds and preserve ambiguous names/unaccented text; this is not a guarantee of semantic accuracy.
- Prompt explicitly requests Vietnamese Latin text, per-ID correspondence, and no source/context copying. Bounded retries change feedback and preserve accepted IDs.
- Live ID21 still returned mixed Vietnamese/CJK after four retries; switching only the schema from unanchored shorthand to anchored Vietnamese/Latin character ranges produced the Vietnamese word automatically. Live ID1214 then exposed ASCII quotes/backslashes escaping the grammar string boundary, so generated values must use typographic quotes. Keep JSON/ID/output validation after inference regardless of grammar support.
- Pre-TTS validates language/script and actual normalized chunks before model loading. Invalid spoken input never becomes synthetic silence; genuine nonspoken source/translation retains the existing deliberate-silence policy.
- Repair uses normal code/API only, no hand-authored translation substitutions. Hold engine.lock, verify project-owned Ollama listener, back up project/translation, preserve unchanged texts/manual takes/oldWAV files, and synthesize2269–2271 as proof.
- User chose to keepQwen3B and mark unresolved errors instead of downloading7B. Stop speculative prompt changes/model upgrades. Persist translation_error with reasons, expose a filter in the existing editor, and block speech/cache/export until valid edit/retranslation clears the error. The scored sample report is preserved as result-language-detector-only.json: numerical language confidence and nonempty WAV are insufficient; human QA caught malformed French2269 and mixed/run-on2270. Mark those and other concretely observed defects without writing replacement translations.

## Tasks
- [x] RED→GREEN target defaults, rejection and old-project cache compatibility; UI defaults/dirty normalization.
- [x] Provider tests first, shared validator, adaptive retry feedback, normalized-input TTS guard.
- [x] Integration/full Python/UI/build verification and independent review. Final247Python(243passed,4skipped),56UI,TypeScript/Vitebuild,7PowerShellinventorygroups. Native app verified Vietnamese target and error filter.
- [x] Attempt automatic repair; preserve successes and old audio; mark unresolved/QA errors per user's choice. Verify known bad output is blocked before TTS. Final241 errors (237automatic+4QA),225 model-generated text changes,2471 preserved original translations,2268 oldWAV hashes unchanged.
- [x] README/testing record with exact counts and limits. User's newer e798 project recovered1892 incorrectly marked pending rows;802/803 plus seven observed source-alignment errors are marked,9total. No translation text changed by annotations. Native review filter9verified; earlier15596 snapshot241is historical.
