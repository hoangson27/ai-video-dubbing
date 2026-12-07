"""Durable stage execution shared by automatic and manual workflows."""
import os
import shutil
import time
import uuid
import wave
from pathlib import Path

from . import perf_trace, providers
from .alignment import RATE, align, frame_count, write_silence
from .jobs import STAGES, digest, fingerprint, read_json, safe_tree, write_json
from .voice_options import selected_voice, validate_voice_metadata
from .presentation import normalize_presentation, presentation_key, write_subtitles
from .spoken import SPOKEN_TEXT_VERSION, prepare_spoken_text, spoken_input


def model_signature(directory, paths):
    return [fingerprint(path) for name in paths if (path := directory / name).is_file()]


def invalidate(job, stage, *, translations=False, keep_alignment_before=False, preserve_protected=False):
    affected = STAGES[STAGES.index(stage):]
    for name in affected:
        record = job["stages"][name]
        record["status"] = "stale" if record.get("key") or record["status"] != "pending" else "pending"
        record.pop("error", None)
        record.pop('reason', None)
    if translations:
        from .project_edits import protected_translation

        for item in job["segments"]:
            if not item.get("translation_manual") and not (preserve_protected and protected_translation(item)):
                item["translation_stale"] = True
    job["output"] = None
    if 'align' in affected:
        job.pop('pause_reason', None)
    artifacts = job.get("artifacts", {})
    artifacts.pop("presentation_preview", None)
    if "align" in affected and not keep_alignment_before and "alignment_before" in artifacts:
        # Send a cleared value to clients that merge incremental artifact updates.
        artifacts["alignment_before"] = ""
    job["revision"] = job.get("revision", 0) + 1


def write_segments(path, segments, key):
    fields = ("id", "start", "end", "text", "translation", "source_manual", "translation_manual", "translation_stale",
              "translation_error", "translation_needs_review", "translation_generation_issue", "duration_warning", "asr_warning", "asr_metadata",
              "spoken_text", "spoken_text_version", "speech_quality", "translation_prompt_version",
              "voice_gender", "voice_gender_confidence", "voice_gender_key", "voice_gender_override", "voice_used")
    write_json(path, {"key": key, "segments": [{key: item[key] for key in fields if key in item} for item in segments]})
    def stamp(value):
        milliseconds = round(value * 1000)
        seconds, ms = divmod(milliseconds, 1000)
        minutes, second = divmod(seconds, 60)
        hour, minute = divmod(minutes, 60)
        return f"{hour:02}:{minute:02}:{second:02},{ms:03}"
    translated = path.parent.name == "04-translation"
    srt = "\n\n".join(f"{index}\n{stamp(item['start'])} --> {stamp(item['end'])}\n{item.get('translation', '') if translated else item['text']}" for index, item in enumerate(segments, 1))
    temporary = path.with_suffix(".part.srt")
    temporary.write_text(srt + "\n", encoding="utf-8")
    temporary.replace(path.with_suffix(".srt"))


class StageRunner:
    def current_translation_identity(self, *, resolve_model=True):
        if not resolve_model:
            return providers.translation_identity(self.settings, resolve_model=False)
        session = getattr(self, '_translation_session', None)
        if session is not None:
            return session.identity()
        return providers.translation_identity(self.settings)

    def effective_translation_identity(self, job, *, resolve_model=True):
        current = self.current_translation_identity(resolve_model=resolve_model)
        saved = job.get("translation_identity")
        # Completed text remains a usable receipt after a prompt-only upgrade.
        # New/forced translation uses the current policy; opening/resuming old
        # projects must not silently translate every otherwise unchanged cue.
        if (isinstance(saved, dict) and saved.get('prompt_version') == 'vi-dubbing-2'
                and current.get('prompt_version') == 'vi-dubbing-3'):
            fields = ('provider', 'model', 'repeat_penalty')
            same_model = all(current.get(field) == saved.get(field) for field in fields)
            same_weights = current.get('digest') is None or current.get('digest') == saved.get('digest')
            if (same_model and same_weights and job.get('translation_key')
                    and job.get('translation_key') == self.translation_signature(job, saved)):
                return dict(saved)
        # Missing weights/service cannot disprove the receipt for completed work.
        # A changed known digest, configured model, provider or prompt always wins.
        if current.get("digest") is None and isinstance(saved, dict) and saved.get("digest"):
            if all(current.get(field) == saved.get(field) for field in ("provider", "model", "prompt_version", 'repeat_penalty')):
                return dict(saved)
        return current

    @staticmethod
    def translation_signature(job, identity):
        from .consistency import translation_profile

        # Vietnamese was implicit in translation-v3; making it explicit must not
        # discard all previously validated checkpoint lines.
        if job['options'].get('target_language', 'vi') != 'vi':
            raise ValueError('Ngôn ngữ đích hiện hỗ trợ tiếng Việt (vi).')
        values = ("translation-v3", [(item["id"], item["text"]) for item in job["segments"]],
                  job["options"]["style"], job["options"]["glossary"], identity)
        profile = translation_profile(job['options'])
        return digest(*values, profile) if profile else digest(*values)

    def stage_key(self, job, stage):
        options = job["options"]
        records = job["stages"]
        if stage == "probe":
            return digest("probe-v1", job.get("source_sha256", job["fingerprint"]))
        if stage == "extract":
            return digest("extract-v1", records["probe"].get("key"), options.get("audio_track"), job.get("audio_revision"))
        if stage == "transcribe":
            model = providers.whisper_model_path(self.settings, self.data_dir)
            return digest("asr-v3", records["extract"].get("key"), options["source_language"], str(model),
                          model_signature(model, providers.WHISPER_FILES), providers.WHISPER_VERSION,
                          providers.CT2_VERSION, providers.device_mode(self.settings, "asr"))
        if stage == "translate":
            return self.translation_signature(job, self.effective_translation_identity(job))
        if stage == "synthesize":
            if options.get("voice_mode", "single") == "gender":
                base = digest("speech-gender-v1", self.tts_key(), options["speed"],
                              [(item["id"], item.get("translation"), selected_voice(item, options)) for item in job["segments"]])
            else:
                base = digest("speech-v2", self.tts_key(), options["voice"], options["speed"],
                          [(item["id"], item.get("translation")) for item in job["segments"]])
            rules = options.get('pronunciations', '').strip()
            return digest('speech-pronunciation-v1', base, rules, SPOKEN_TEXT_VERSION) if rules else base
        if stage == "align":
            version = 'align-elastic-v1' if options.get('elastic_timing') else 'align-complete-speech-v1'
            return digest(version, [(item["id"], item["start"], item["end"], item.get("audio_key"), item.get("audio_path")) for item in job["segments"]], job["metadata"]["duration"], self.settings.get("alignment"), bool(options.get('fit_speech_to_cues')))
        return digest("mux-v3", records["align"].get("key"), self.settings.get("output_format", "auto"),
                      job.get("source_sha256", job["fingerprint"]), presentation_key(job.get("presentation")),
                      options.get("audio_track"))

    def valid_stage(self, job, stage):
        record = job["stages"][stage]
        if record["status"] != "ready":
            return False
        label = {"extract": "source_audio", "transcribe": "transcript", "translate": "translation", "align": "dubbed"}.get(stage)
        if label and not Path(job["artifacts"].get(label, "")).is_file():
            return False
        if stage == 'translate' and any(not isinstance(item.get('translation'), str) or item.get('translation_stale')
                                        for item in job['segments']):
            return False
        if stage in ('synthesize', 'align', 'mux') and not self.voices_valid(job):
            return False
        if stage in ('align', 'mux') and not self.alignment_current(job, verify_files=True):
            return False
        if stage == "mux" and (not job.get("output") or not Path(job["output"]).is_file()):
            return False
        return record.get("manual") or record.get("key") == self.stage_key(job, stage)

    def voices_valid(self, job):
        from .manual_audio import manual_take_status
        if not self.voice_assignments_valid(job):
            return False
        signature = self.tts_key()
        for item in job["segments"]:
            manual = manual_take_status(item, job['options'])
            if manual:
                if manual != 'confirmed':
                    return False
                continue
            expected = self.segment_audio_key(item, job["options"], signature)
            if not item.get("audio_path") or (not item.get("audio_manual") and item.get("audio_key") != expected):
                return False
            try:
                if not frame_count(Path(item["audio_path"])):
                    return False
            except (OSError, ValueError, wave.Error, EOFError):
                return False
        return bool(job["segments"])

    @staticmethod
    def segment_audio_key(item, options, signature):
        text = item.get('translation')
        spoken = spoken_input(item, options)
        key = digest(signature, spoken, selected_voice(item, options), options["speed"])
        if spoken != text:
            key = digest(key, SPOKEN_TEXT_VERSION)
        if not providers.contains_speech(item.get('text')) and not providers.contains_speech(item.get('translation')):
            return digest(key, 'nonspoken-silence-v1', max(1, round((item['end'] - item['start']) * RATE)))
        return key

    @staticmethod
    def voice_assignment_key(item, audio, classifier_id):
        return digest("voice-gender-v1", fingerprint(audio), item["start"], item["end"], classifier_id)

    def voice_assignments_valid(self, job):
        if job["options"].get("voice_mode", "single") != "gender":
            return True
        automatic = [item for item in job["segments"] if item.get("voice_gender_override", "auto") == "auto"]
        if not automatic:
            return True
        audio = Path(job["artifacts"].get("source_audio", ""))
        if not audio.is_file():
            return False
        from .voice_gender import CLASSIFIER_ID
        return all(item.get("voice_gender_key") == self.voice_assignment_key(item, audio, CLASSIFIER_ID)
                   and item.get("voice_gender") in ("male", "female", "unknown") for item in automatic)

    def persist_voice_assignments(self, job):
        transcript = job["artifacts"].get("transcript")
        if transcript:
            write_segments(Path(transcript), job["segments"], job["stages"]["transcribe"].get("key"))
        translation = job["artifacts"].get("translation")
        if translation:
            self.persist_translation(job, Path(translation))
        self.save_event(job)

    def ensure_voice_assignments(self, job, *, target_id=None):
        if job["options"].get("voice_mode", "single") != "gender":
            return
        automatic = [item for item in job["segments"] if item.get("voice_gender_override", "auto") == "auto"
                     and (target_id is None or item["id"] == target_id)]
        if not automatic:
            return
        audio = Path(job["artifacts"].get("source_audio", ""))
        if not audio.is_file():
            if not job.get("metadata"):
                raise ValueError("Cần đọc video và tách âm thanh gốc trước khi phân loại giọng.")
            self.log("info", "Chuẩn bị âm thanh gốc để phân loại giọng; giữ nguyên lời gốc đã sửa.")
            self.stage_extract(job)
            job["stages"]["extract"].update(status="ready", key=self.stage_key(job, "extract"))
            self.save_event(job)
            audio = Path(job["artifacts"]["source_audio"])
        from .voice_gender import CLASSIFIER_ID, VoiceGenderClassifier
        classifier = None
        have_assignments = False
        try:
            for item in automatic:
                key = self.voice_assignment_key(item, audio, CLASSIFIER_ID)
                if item.get("voice_gender_key") == key and item.get("voice_gender") in ("male", "female", "unknown"):
                    # A previous process may have saved only the journal, so
                    # cached assignments also need publishing to the artifacts.
                    have_assignments = True
                    continue
                self.checkpoint()
                if classifier is None:
                    classifier = VoiceGenderClassifier(self.data_dir)
                result = classifier.classify(audio, item["start"], item["end"])
                metadata = {"voice_gender": result["gender"], "voice_gender_confidence": result["confidence"], "voice_gender_key": key}
                validate_voice_metadata(metadata)
                item.update(metadata)
                have_assignments = True
                if self.jobs.is_project(job):
                    self.jobs.save_segment_progress(job, item)
                else:
                    self.jobs.save(job)
                self.progress("synthesize", 51, f"Phân loại giọng đoạn {item['id']}: {item['voice_gender']}.")
                self.boundary()
        finally:
            if have_assignments:
                # Keep per-cue checkpoints durable, but rebuild full artifacts
                # and publish a project snapshot only at completion/pause/error.
                self.persist_voice_assignments(job)

    def run_one(self, job, stage, force=False, verify_packets=False):
        if stage not in STAGES:
            raise ValueError("Bước xử lý không hợp lệ.")
        self.boundary()
        from .warning_resolution import automatic_warnings
        automatic_align = stage == 'align' and automatic_warnings(job['options'])
        if stage in ('translate', 'synthesize'):
            try:
                self.prepare_warning_inputs(job, source_only=stage == 'translate')
            finally:
                self.close_whisper_session()
        if stage in ('synthesize', 'align', 'mux') and not automatic_align:
            try:
                self.preflight_speech(job)
            except ValueError as error:
                job['stage'] = stage
                job['stages'][stage].update(status='failed', error=str(error))
                self.save_event(job)
                raise
        if not force and self.valid_stage(job, stage):
            if stage == 'transcribe':
                perf_trace.count('asr.stage_cache_hit')
            return
        prerequisites = {"probe": (), "extract": ("probe",), "transcribe": ("extract",),
                         "translate": ("transcribe",), "synthesize": ("translate",),
                         "align": ("probe",) if automatic_align else ("probe", "synthesize"),
                         "mux": ("probe", "translate", "align")}
        for prerequisite in prerequisites[stage]:
            if not self.valid_stage(job, prerequisite):
                raise ValueError(f"Cần chạy bước {prerequisite} trước bước {stage}.")
        # A rerun never discards source edits without an explicit new import.
        if stage == "transcribe" and any(item.get("source_manual") for item in job["segments"]):
            raise ValueError("Lời gốc có chỉnh sửa thủ công. Nhập transcript mới để thay thế có chủ đích.")
        invalidate(job, stage, keep_alignment_before=stage == "align")
        record = job["stages"][stage]
        record.update(status="running", error=None)
        record.pop("manual", None)
        job["stage"] = stage
        self.save_event(job)
        started = time.monotonic()
        try:
            with perf_trace.span("stage." + stage):
                getattr(self, "stage_" + stage)(job, force=force, verify_packets=verify_packets)
            record.update(status="ready", key=job["translation_key"] if stage == "translate" else self.stage_key(job, stage), error=None,
                          duration_ms=round((time.monotonic() - started) * 1000))
            job["revision"] = job.get("revision", 0) + 1
            self.save_event(job)
            self.boundary()
        except Exception as error:
            from .pipeline import Paused
            if isinstance(error, Paused):
                if record["status"] != "ready":
                    record["status"] = "paused"
            else:
                record.update(status="failed", error=str(error), duration_ms=round((time.monotonic() - started) * 1000))
            raise

    def run(self, job, verify_packets=False, *, stage=None, force=False, stop_after=None, mode=None):
        if mode is not None:
            if mode not in ("auto", "manual"):
                raise ValueError("Chế độ xử lý không hợp lệ.")
            job["mode"] = mode
        if stop_after is not None and stop_after not in STAGES:
            raise ValueError("Bước dừng không hợp lệ.")
        stages = (stage,) if stage else STAGES
        if not stage and not force and job["stages"]["transcribe"].get("manual") and self.valid_stage(job, "transcribe"):
            stages = tuple(name for name in STAGES if name != "extract")
        if not stage and job["mode"] == "manual":
            stages = (next((name for name in stages if not self.valid_stage(job, name)), "mux"),)
        for name in stages:
            self.run_one(job, name, force=force, verify_packets=verify_packets)
            if name == stop_after:
                break
        job.update(status="completed" if self.valid_stage(job, "mux") else "ready", error=None)
        self.save_event(job)

    def stage_probe(self, job, **_):
        self.progress("probe", 3, "Đọc thông tin video và luồng âm thanh.")
        metadata = self.media.probe(self.source_for(job))
        if not metadata["audio_tracks"]:
            raise ValueError("Video không có luồng âm thanh.")
        if metadata["duration"] * 96_000 >= 2**32 - 44:
            raise ValueError("Video quá dài đối với định dạng WAV PCM 48 kHz.")
        selected = job["options"].get("audio_track")
        if selected is not None and selected not in [item["index"] for item in metadata["audio_tracks"]]:
            raise ValueError("Luồng âm thanh đã chọn không tồn tại.")
        job["metadata"] = metadata
        path = self.jobs.directory(job["id"]) / "01-source" / "metadata.json"
        write_json(path, metadata)
        job["artifacts"]["metadata"] = str(path)

    def stage_extract(self, job, **_):
        self.progress("extract", 10, "Tách âm thanh nguồn để nhận dạng và nghe lại.")
        directory = self.jobs.directory(job["id"])
        output = directory / "02-audio" / f"source-{uuid.uuid4().hex[:12]}.wav"
        part = output.with_suffix(".part.wav")
        metadata = dict(job["metadata"])
        selected = job["options"].get("audio_track")
        if selected is not None:
            metadata["audio_tracks"] = [item for item in metadata["audio_tracks"] if item["index"] == selected]
        try:
            self.media.extract(self.source_for(job), metadata, part)
            self.checkpoint()
            self.validate_wav(part, job["metadata"]["duration"], source_audio=True)
            part.replace(output)
        finally:
            part.unlink(missing_ok=True)
        job["artifacts"]["source_audio"] = str(output)
        job.pop("audio_revision", None)

    def stage_transcribe(self, job, force=False, **_):
        from .project_edits import protected_source

        self.progress("transcribe", 20, "Nhận dạng lời thoại bằng faster-whisper.")
        key = self.stage_key(job, "transcribe")
        cached = self.transcript_cache / f"{key}.json"
        segments = None
        if not force and cached.is_file():
            data = read_json(cached)
            if data.get("key") == key:
                segments = data.get("segments")
        if segments is None:
            perf_trace.count('asr.transcript_cache_miss')
            checkpoint_path = self.jobs.directory(job['id']) / '03-transcript' / f'asr-{key}.checkpoint.json'
            safe_tree(checkpoint_path)
            if force:
                checkpoint_path.unlink(missing_ok=True)
            def partial(completed, total):
                job['stages']['transcribe'].update(completed=completed, total=total, progress_unit='chunks')
                self.progress('transcribe', 20 + 10 * completed / total, f'Nhận dạng {completed}/{total} khối âm thanh.')
                self.boundary()
            segments = providers.transcribe(Path(job["artifacts"]["source_audio"]), self.settings,
                                            job["options"]["source_language"], self.data_dir, self.log,
                                            checkpoint_path=checkpoint_path, checkpoint=self.checkpoint, on_partial=partial,
                                            session=self.whisper_for_inference())
        else:
            perf_trace.count('asr.transcript_cache_hit')
        self.checkpoint()
        segments = self.validate_segments(segments, job["metadata"]["duration"])
        def content(row):
            return row['text'], row['start'], row['end']
        previous = {}
        current = {}
        for row in job['segments']:
            previous.setdefault(content(row), []).append(row)
        for row in segments:
            current.setdefault(content(row), []).append(row)
        protected = [row for row in job['segments'] if protected_source(row) or row.get('manual_takes')
                     or row.get('speech_edit_history')]
        unmapped = [row['id'] for row in protected if len(previous.get(content(row), [])) != 1
                    or len(current.get(content(row), [])) != 1]
        if unmapped:
            raise ValueError('Cần đối chiếu lời nguồn để giữ bản sửa tay/bản thu của đoạn ' + ', '.join(unmapped) + '.')
        changed = [(row['id'], content(row)) for row in job['segments']] != [(row['id'], content(row)) for row in segments]
        for row in segments:
            candidates = previous.get(content(row), [])
            old = candidates[0] if len(candidates) == 1 and len(current[content(row)]) == 1 else None
            if old:
                # Identical recognized cues retain intentional edits and takes.
                retained = {field: value for field, value in old.items()
                            if field not in ('text', 'start', 'end', 'id', 'asr_metadata', 'asr_warning')}
                row.update(retained)
        write_json(cached, {"key": key, "segments": [
            {field: row[field] for field in ('id', 'text', 'start', 'end', 'asr_metadata', 'asr_warning') if field in row}
            for row in segments]})
        output = self.jobs.directory(job["id"]) / "03-transcript" / f"transcript-{uuid.uuid4().hex[:12]}.json"
        write_segments(output, segments, key)
        job["segments"] = segments
        job["artifacts"]["transcript"] = str(output)
        job['stages']['transcribe'].update(completed=len(segments), total=len(segments), progress_unit='segments')
        if changed:
            job['text_profile_proposal'] = None
            job['translation_repair'] = None

    @perf_trace.timed("translation.persist_artifacts")
    def persist_translation(self, job, output=None):
        directory = self.jobs.directory(job["id"])
        output = output or directory / "04-translation" / f"translation-{uuid.uuid4().hex[:12]}.json"
        write_segments(output, job["segments"], job.get("translation_key"))
        job["artifacts"]["translation"] = str(output)

    def stage_translate(self, job, force=False, **_):
        with self.translation_scope(job):
            return self._stage_translate(job, force)

    def _stage_translate(self, job, force):
        from .consistency import duration_warning
        from .project_edits import STALE_REPAIR, protected_translation

        target_language = job['options'].get('target_language', 'vi')
        for item in job['segments']:
            issue = item.get('translation_error')
            if not issue and (item.get('translation') or item.get('translation_manual')):
                issue = self.translation_warning(item['text'], item.get('translation'), target_language)
            item['translation_error'] = issue
            item['duration_warning'] = duration_warning(item)
            if issue:
                item['translation_needs_review'] = True
        output = self.jobs.directory(job['id']) / '04-translation' / f'translation-{uuid.uuid4().hex[:12]}.json'
        # Persist every existing error before contacting a model, including rows
        # later than the first failing request. New pending rows are still pending.
        self.persist_translation(job, output)
        self.save_event(job)
        identity = self.current_translation_identity() if force else self.effective_translation_identity(job)
        key = self.translation_signature(job, identity)
        old_key = job.get("translation_key")
        def keep_translation(row):
            return row.get('translation_manual') or (not force and protected_translation(row))

        if old_key != key:
            for item in job["segments"]:
                if not keep_translation(item):
                    item["translation_stale"] = True
        job["translation_key"] = key
        job["translation_identity"] = identity
        existing = {item["id"]: item["translation"] for item in job["segments"]
                    if isinstance(item.get('translation'), str)
                    and (keep_translation(item) or (not force and not item.get("translation_stale")))}
        cached_ids = set(existing)
        record = job["stages"]["translate"]
        record.update(completed=len(existing), total=len(job["segments"]))
        segments = job['segments']
        ids = {item["id"]: item for item in segments}
        revision = job.get('revision', 0)
        protected_ids = {cue_id for cue_id, row in ids.items() if keep_translation(row)}
        positions = {identity: index for index, identity in enumerate(ids)}
        # Final results repeat cached lines and earlier batch callbacks.
        progress_translations = dict(existing)
        self.start_response_capture(job)

        @perf_trace.timed("translation.commit_callback")
        def accepted(batch):
            with perf_trace.span("translation.accept_validate_and_apply"):
                if not isinstance(batch, dict) or any(identity not in ids or not isinstance(text, str)
                                                      for identity, text in batch.items()):
                    raise ValueError("Nhóm bản dịch không hợp lệ.")
                if (job.get('revision', 0) != revision or job['segments'] is not segments or len(segments) != len(ids)
                        or any(segments[positions[cue_id]] is not ids[cue_id] or ids[cue_id]['id'] != cue_id
                               for cue_id in batch)):
                    raise ValueError(STALE_REPAIR)
                self.persist_response_records(job, batch)
                progress_ids = []
                generation_issues = getattr(batch, 'issues', {})
                for identity, text in batch.items():
                    item = ids[identity]
                    if identity in protected_ids or keep_translation(item):
                        continue
                    if identity not in progress_translations or progress_translations[identity] != text:
                        progress_ids.append(identity)
                    progress_translations[identity] = text
                    same_text = text == item.get('translation')
                    previous_generation_issue = item.get('translation_generation_issue')
                    generation_issue = generation_issues.get(identity, previous_generation_issue if identity in cached_ids else None)
                    issue = generation_issue or self.translation_warning(item['text'], text, target_language)
                    if same_text and not previous_generation_issue:
                        issue = issue or item.get('translation_error')
                    if not same_text:
                        from .manual_audio import clear_selected_audio
                        clear_selected_audio(item)
                    needs_review = bool(issue) or (same_text and not previous_generation_issue and bool(item.get('translation_needs_review')))
                    item.update(translation=text, translation_stale=False, translation_error=issue, translation_needs_review=needs_review,
                                translation_generation_issue=generation_issue)
                    if identity not in cached_ids:
                        item['translation_prompt_version'] = providers.translation_prompt_version(self.settings)
                    item['duration_warning'] = duration_warning(item)
                    existing[identity] = text
            record["completed"] = len(existing)
            self.persist_translation(job, output)
            self.save_event(job)
            segment_id = max(progress_ids, key=positions.get, default=None)
            self.progress("translate", 38 + 12 * len(existing) / max(1, len(ids)), f"Đã nhận kết quả {len(existing)}/{len(ids)} đoạn.",
                          segment_id=segment_id)
            self.boundary()

        self.progress("translate", 38, f"Tiếp tục dịch {len(existing)}/{len(ids)} đoạn đã lưu.")
        try:
            result = self.translation_provider().translate(job["segments"], job["options"], self.log,
                                                                       existing=existing, on_batch=accepted)
        except providers.TranslationContentExhausted as error:
            for identity in error.failed_ids:
                item = ids.get(identity)
                if item is not None and not item.get('translation') and not item.get('translation_error'):
                    item.update(translation_error=f'Chưa có bản dịch hợp lệ: {error.reason}. Hãy chỉnh sửa hoặc dịch lại.',
                                translation_needs_review=True)
            self.persist_translation(job, output)
            self.save_event(job)
            raise
        accepted(result)
        if len(existing) != len(ids):
            raise ValueError("Còn đoạn chưa có bản dịch hợp lệ; các nhóm thành công đã được lưu.")

    def tts_key(self):
        model = providers.tts_model_path(self.settings, self.data_dir)
        files = [f"onnx_update/{file}" for file in providers.TTS_ONNX_FILES]
        files.extend(f"update/{file}" for file in providers.TTS_GPU_FILES)
        files += ["denoiser.onnx", "speaker_encoder.onnx", "voices_v3_turbo.json"]
        return digest("tts-v2", str(model), model_signature(model, files), providers.VIENEU_VERSION,
                      model_signature(self.data_dir / "models" / "vieneu-codec-gpu", providers.TTS_GPU_CODEC_FILES),
                      providers.device_mode(self.settings, "tts"))

    def speech_provider(self, signature):
        return providers.VieNeuSpeech(self.settings, self.data_dir, self.log)

    @staticmethod
    @perf_trace.timed("translation.validate_text")
    def translation_warning(source, text, target_language='vi'):
        providers.validate_target_language(target_language)
        try:
            return providers.translation_issue(source, text, target_language)
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            from .pipeline import Cancelled, Paused
            if isinstance(error, (Cancelled, Paused)):
                raise
            return f'Chưa kiểm tra được ngôn ngữ bản dịch: {error}'

    def speech_file(self, speech, text, options, signature, output=None, *, segment=None):
        spoken = spoken_input(dict(segment, translation=text), options) if segment is not None else prepare_spoken_text(text, options)
        if segment is not None:
            key = self.segment_audio_key(dict(segment, translation=text), options, signature)
        else:
            key = digest(signature, spoken, options["voice"], options["speed"])
            if spoken != text:
                key = digest(key, SPOKEN_TEXT_VERSION)
        nonspoken = segment is not None and not providers.contains_speech(segment.get('text')) and not providers.contains_speech(text)
        if nonspoken:
            silence_frames = max(1, round((segment['end'] - segment['start']) * RATE))
        output = output or self.speech_cache / f"tts-{key}.wav"
        output.parent.mkdir(parents=True, exist_ok=True)
        try:
            selected = False
            if (segment is not None and segment.get('audio_path')
                    and Path(segment['audio_path']).resolve() == output.resolve()
                    and segment.get('audio_key') == key and segment.get('audio_measurement')):
                from .speech_timing import measure_audio
                selected = measure_audio(output, key) == segment['audio_measurement']
            if selected or self.audio_cache_valid(output, key):
                if segment is not None and not segment.get('audio_manual'):
                    segment.update(spoken_text=spoken, spoken_text_version=SPOKEN_TEXT_VERSION)
                return output
        except (OSError, ValueError, EOFError, wave.Error):
            pass
        raw = output.with_suffix(".raw.part.wav")
        part = output.with_suffix(".part.wav")
        try:
            self.checkpoint()
            if nonspoken:
                with wave.open(str(part), 'wb') as audio:
                    audio.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
                    write_silence(audio, silence_frames, self.checkpoint)
            else:
                speech.synthesize(spoken, options["voice"], raw)
                self.checkpoint()
                self.media.retime(raw, part, options["speed"])
            self.checkpoint()
            if not frame_count(part):
                raise RuntimeError("VieNeu-TTS tạo tệp âm thanh rỗng.")
            part.replace(output)
            self.record_audio_cache(output, key)
            if segment is not None:
                segment.update(spoken_text=spoken, spoken_text_version=SPOKEN_TEXT_VERSION)
        except (OSError, RuntimeError, ValueError, wave.Error, EOFError) as error:
            from .pipeline import Cancelled, Paused
            if isinstance(error, (Cancelled, Paused)):
                raise
            self.checkpoint()
            if segment is None:
                raise
            message = (f"Đoạn {segment['id']} ({segment['start']:.3f}–{segment['end']:.3f} giây), "
                       f"giọng {options['voice'] or 'mặc định'}, tốc độ {options['speed']:.2f}×: {error}")
            raise RuntimeError(message) from error
        finally:
            raw.unlink(missing_ok=True)
            part.unlink(missing_ok=True)
        return output

    @perf_trace.timed("tts.synthesize_pass")
    def stage_synthesize(self, job, force=False, **_):
        try:
            self.prepare_warning_inputs(job)
        finally:
            self.close_whisper_session()
        self.preflight_speech(job, use_manual_take=not force)
        self.ensure_voice_assignments(job)
        signature = self.tts_key()
        speech = None
        directory = self.jobs.directory(job["id"]) / "05-voice"
        total = len(job["segments"])
        voice_snapshot = (self.jobs.voice_validation_snapshot(job)
                          if not force and os.environ.get('AIVD_VOICE_JOURNAL_NOOP_SKIP') == '1' else None)
        last_event = time.monotonic()
        for index, item in enumerate(job["segments"]):
            voice = selected_voice(item, job["options"])
            options = dict(job["options"], voice=voice)
            key = self.segment_audio_key(item, job["options"], signature)
            current = Path(item["audio_path"]) if item.get("audio_path") else None
            valid = False
            invalid_current = False
            if current and (item.get("audio_key") == key or item.get("audio_manual")) and not force:
                try:
                    from .speech_timing import measure_audio
                    actual = measure_audio(current, item.get('audio_key'))
                    saved = item.get('audio_measurement')
                    invalid_current = isinstance(saved, dict) and saved != actual
                    valid = not invalid_current
                    if invalid_current:
                        item['audio_measurement_error'] = {'code': 'audio_stale', 'actual': actual}
                        if item.get('audio_manual'):
                            raise ValueError('Bản thu tay đã thay đổi so với bản đã xác nhận. Hãy nhập hoặc xác nhận lại bản thu.')
                except (OSError, ValueError, wave.Error, EOFError):
                    if item.get('audio_manual'):
                        raise ValueError('Bản thu tay không còn khớp tệp đã xác nhận. Hãy nhập lại bản thu trước khi tiếp tục.')
            if not valid:
                from .manual_audio import archive_manual_take
                archive_manual_take(item)
                cached = self.speech_cache / f"tts-{key}.wav"
                cache_valid = False
                try:
                    cache_valid = not force and not invalid_current and self.audio_cache_valid(cached, key)
                except (OSError, ValueError, wave.Error, EOFError):
                    pass
                if not cache_valid:
                    if speech is None:
                        speech = self.speech_provider(signature)
                    if force or invalid_current:
                        cached = directory / f"take-{uuid.uuid4().hex}.wav"
                    cached = self.speech_file(speech, item["translation"], options, signature, cached, segment=item)
                owned = cached
                if not cached.is_relative_to(directory):
                    owned = directory / f"voice-{uuid.uuid4().hex}.wav"
                    shutil.copy2(cached, owned)
                item.update(audio_path=str(owned), audio_key=key, audio_manual=False, warning=None, voice_used=voice)
                item.pop('manual_take_pending', None)
                if cache_valid:
                    perf_trace.count("tts.reused_shared_wav")
            elif not item.get("audio_manual"):
                item["voice_used"] = voice
            if valid:
                perf_trace.count("tts.reused_selected_wav")
            if not item.get('audio_manual'):
                item.update(spoken_text=spoken_input(item, options),
                            spoken_text_version=SPOKEN_TEXT_VERSION)
            self.measure_segment_audio(item)
            perf_trace.count("tts.pass_output_frames", item.get("audio_duration_frames", 0))
            job["stages"]["synthesize"].update(completed=index + 1, total=total)
            if self.jobs.is_project(job):
                if (valid and voice_snapshot is not None
                        and self.jobs.voice_checkpoint_matches(voice_snapshot, job, index, item)):
                    perf_trace.count('store.voice_journal_noop')
                else:
                    # After a new commit, replay reports this pass's progress.
                    # Keep subsequent records so its durable counter advances as before.
                    voice_snapshot = None
                    self.jobs.save_segment_progress(job, item)
            else:
                self.jobs.save(job)
            if index % 10 == 0 or index + 1 == total or time.monotonic() - last_event >= 1:
                self.send({"type": "project", "data": self.jobs.view(job)})
                last_event = time.monotonic()
            self.progress("synthesize", 52 + 29 * (index + 1) / max(total, 1), f"Giọng đọc {index + 1}/{total} đoạn.",
                          segment_id=item["id"])
            self.boundary()

    def stage_align(self, job, **_):
        from .warning_resolution import automatic_warnings
        if automatic_warnings(job['options']) and not getattr(self, '_warning_active', False):
            self.resolve_warnings(job, {'_automatic': True})
        else:
            self.align_speech(job, elastic=job['options'].get('elastic_timing', False))

    def stage_mux(self, job, verify_packets=False, **_):
        self.preflight_speech(job)
        self.preflight_timing(job)
        if not self.valid_stage(job, 'align'):
            raise ValueError('Cần cập nhật giọng và đồng bộ trước khi xuất mới.')
        presentation = normalize_presentation(job.get("presentation"))
        self.progress("mux", 94, "Trộn âm thanh và ghi phụ đề lên video." if presentation['subtitles']['enabled']
                      else "Trộn âm thanh và ghép với luồng hình gốc.")
        output = self.publish(job, self.source_for(job), job["metadata"], Path(job["artifacts"]["dubbed"]), verify_packets)
        job["output"] = str(output)
        job["exports"].append({"path": str(output), "created": time.time(), "revision": job.get("revision", 0),
                               "presentation": presentation,
                               "stages": {name: record.get("key") for name, record in job["stages"].items()}})

    def publish(self, job, source, metadata, dubbed, verify_packets):
        from .elastic_timing import alignment_timeline

        self.preflight_timing(job)
        if Path(dubbed).resolve() != Path(job['artifacts']['dubbed']).resolve():
            raise ValueError('Audio xuất chưa được xác minh theo bản đồng bộ hiện tại.')
        directory = self.jobs.directory(job["id"])
        output_dir = directory / "07-output" if self.jobs.is_project(job) else self.data_dir / "exports"
        output_dir.mkdir(parents=True, exist_ok=True)
        errors = []
        presentation = normalize_presentation(job.get("presentation"))
        timeline = alignment_timeline(job['alignment_receipt']['report'], metadata['duration'])
        segments = timeline.captions(job['segments']) if timeline else job['segments']
        stem = f"{Path(job['source']).stem[:55]} - co gian" if timeline else source.stem[:70]
        configured = self.settings.get("output_format", "auto")
        suffixes = ("." + configured,) if configured in ("mp4", "mkv") else (".mp4", ".mkv")
        for suffix in suffixes:
            self.checkpoint()
            temporary = output_dir / f".dub-{job['id']}-{uuid.uuid4().hex}{suffix}"
            captions_ass = temporary.with_suffix('.ass')
            captions_srt = temporary.with_suffix('.srt')
            job["pending_output"] = str(temporary)
            self.jobs.save(job)
            try:
                write_subtitles(segments, presentation, captions_ass, captions_srt)
                try:
                    self.media.mux(source, metadata, dubbed, temporary, presentation=presentation,
                                   subtitle_path=captions_ass, audio_track=job.get('options', {}).get('audio_track'),
                                   checkpoint=self.checkpoint,
                                   **({'timeline': timeline} if timeline else {}),
                                   on_progress=lambda value: self.progress('mux', 94 + 5 * value, 'Đang xuất video.'))
                except RuntimeError as error:
                    self.checkpoint()
                    errors.append(f"{suffix[1:].upper()} · {error}")
                    if suffix == ".mp4":
                        if len(suffixes) > 1:
                            perf_trace.count("export.container_fallback")
                        self.log("warning", "Không xuất được MP4 với cấu hình hiện tại. Đang thử MKV.")
                    continue
                if verify_packets and not timeline and not presentation['subtitles']['enabled']:
                    self.log("info" if self.media.packet_digest(source) == self.media.packet_digest(temporary) else "warning", "Đã kiểm tra SHA-256 payload video.")
                self.source_for(job)
                self.checkpoint()
                revision = len(job.get("exports", [])) + 1
                output = output_dir / f"{stem} - VI - v{revision:03}{suffix}"
                while any(path.exists() for path in (output, output.with_suffix('.ass'), output.with_suffix('.srt'))):
                    revision += 1
                    output = output_dir / f"{stem} - VI - v{revision:03}{suffix}"
                moved = []
                try:
                    for candidate, target in ((captions_ass, output.with_suffix('.ass')),
                                              (captions_srt, output.with_suffix('.srt')), (temporary, output)):
                        candidate.rename(target)
                        moved.append(target)
                except BaseException:
                    for candidate in moved:
                        candidate.unlink(missing_ok=True)
                    raise
                job['artifacts']['subtitles_ass'] = str(output.with_suffix('.ass').resolve())
                job['artifacts']['subtitles_srt'] = str(output.with_suffix('.srt').resolve())
                job.pop("pending_output", None)
                return output.resolve()
            finally:
                temporary.unlink(missing_ok=True)
                captions_ass.unlink(missing_ok=True)
                captions_srt.unlink(missing_ok=True)
        raise RuntimeError("Không thể xuất video. " + " | ".join(errors))

    def export(self, job, verify_packets=False):
        self.preflight_speech(job)
        if not self.valid_stage(job, "translate"):
            raise ValueError("Bản dịch chưa hợp lệ. Hãy chạy bước dịch trước khi xuất.")
        stages = ('mux',) if self.valid_stage(job, 'align') and self.voices_valid(job) else ('synthesize', 'align', 'mux')
        for stage in stages:
            self.run_one(job, stage, force=stage == "mux", verify_packets=verify_packets)
        job.update(status="completed", error=None)
        self.save_event(job)
