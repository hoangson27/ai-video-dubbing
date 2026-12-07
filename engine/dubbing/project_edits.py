"""Validated project edits/imports and dependency invalidation."""
import math
import re
import shutil
import time
import uuid
import wave
from pathlib import Path

from . import providers
from .alignment import RATE, frame_count
from .jobs import digest, fingerprint, read_json, safe_tree
from .stages import invalidate, write_segments
from .voice_options import VOICE_OVERRIDES, selected_voice, validate_voice_metadata
from .presentation import normalize_presentation
from .consistency import duration_warning


TRANSLATION_REVIEW = 'Giữ bản dịch, lời đọc hoặc bản thu đã chọn. Hãy rà soát và chọn thay thế từng đoạn nếu cần.'
STALE_REPAIR = 'Đoạn hoặc dữ liệu đầu vào đã thay đổi trong lúc xử lý. Hãy rà soát và thử lại.'


def protected_translation(row):
    from .speech_edits import AUTO_PROMPT_VERSION

    override = row.get('speech_override') or {}
    return (row.get('translation_manual') or row.get('audio_manual') or row.get('manual_take_pending')
            or bool(override and (override.get('identity') or {}).get('prompt_version') != AUTO_PROMPT_VERSION))


def protected_source(row):
    return row.get('source_manual') or protected_translation(row)


def translation_repair_key(job, row):
    fields = ('id', 'text', 'start', 'end', 'translation', 'translation_manual', 'translation_stale',
              'translation_generation_issue', 'translation_error', 'translation_needs_review',
              'source_manual', 'speech_override', 'audio_manual', 'manual_take_pending',
              'manual_take_revision', 'audio_path', 'audio_key')
    return digest(job['id'], job['options'], job.get('settings'), {field: row.get(field) for field in fields})


class ProjectEdits:
    def translation_repair_target(self, job, cue_id, revision, key, *, automatic):
        row = self.find_segment(job, cue_id)
        if job.get('revision', 0) != revision or translation_repair_key(job, row) != key:
            raise ValueError(STALE_REPAIR)
        if automatic and protected_translation(row):
            raise ValueError(TRANSLATION_REVIEW)
        return row

    def reconcile_translation(self, job, *, identity=None, automatic=False):
        """A partial edit cannot bless old automatic results under a new model/context."""
        if job.get("translation_key") and job["translation_key"] != (self.translation_signature(job, identity) if identity is not None else self.stage_key(job, "translate")):
            invalidate(job, "translate", translations=True, preserve_protected=automatic)

    @staticmethod
    def validate_wav(path, duration=None, *, source_audio=False):
        with wave.open(str(path), "rb") as wav:
            if wav.getcomptype() != "NONE" or wav.getnchannels() != 1 or wav.getsampwidth() != 2:
                raise ValueError("Audio phải là WAV PCM mono 16-bit.")
            rates = (16_000, RATE) if source_audio else (RATE,)
            if wav.getframerate() not in rates or wav.getnframes() <= 0:
                raise ValueError("Tần số hoặc thời lượng WAV không hợp lệ.")
            seconds = wav.getnframes() / wav.getframerate()
            if duration is not None and abs(seconds - duration) > max(.5, duration * .02):
                raise ValueError("Thời lượng audio thay thế không khớp video.")
            remaining = wav.getnframes()
            while remaining:
                requested = min(remaining, 65_536)
                if len(wav.readframes(requested)) != requested * 2:
                    raise ValueError("Tệp WAV bị thiếu dữ liệu.")
                remaining -= requested
        return seconds

    @staticmethod
    def validate_segments(segments, duration):
        if not isinstance(segments, list) or not segments or len(segments) > 100_000:
            raise ValueError("Transcript phải có ít nhất một đoạn hợp lệ.")
        seen = set()
        result = []
        for item in segments:
            identity = item.get("id") if isinstance(item, dict) else None
            if not isinstance(identity, str) or not identity or len(identity) > 120 or identity in seen:
                raise ValueError("ID đoạn transcript bị trùng hoặc không hợp lệ.")
            seen.add(identity)
            text = item.get("text")
            if not isinstance(text, str) or not text.strip() or len(text) > 20_000:
                raise ValueError("Lời gốc không được trống hoặc quá 20.000 ký tự.")
            try:
                start, end = float(item["start"]), float(item["end"])
            except (ValueError, KeyError, TypeError) as error:
                raise ValueError("Mốc thời gian không hợp lệ.") from error
            if not math.isfinite(start) or not math.isfinite(end) or not 0 <= start < end <= duration + .05:
                raise ValueError("Mốc thời gian phải nằm trong thời lượng video.")
            if start >= min(end, duration):
                raise ValueError("Mốc thời gian phải nằm trong thời lượng video.")
            validate_voice_metadata(item)
            result.append(dict(item, id=identity, start=start, end=min(end, duration), text=text.strip()))
        return result

    @staticmethod
    def parse_srt(path):
        text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").strip()
        def seconds(value):
            hour, minute, second, ms = map(int, re.split(r"[:,.]", value))
            if minute > 59 or second > 59:
                raise ValueError("Mốc thời gian SRT không hợp lệ.")
            return hour * 3600 + minute * 60 + second + ms / 1000
        result = []
        for block in re.split(r"\n\s*\n", text):
            lines = block.splitlines()
            if len(lines) < 3:
                raise ValueError("Cấu trúc SRT không hợp lệ.")
            match = re.fullmatch(r"(\d{2,}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(\d{2,}:\d{2}:\d{2}[,.]\d{3})", lines[1].strip())
            if not match:
                raise ValueError("Mốc thời gian SRT không hợp lệ.")
            result.append({"id": lines[0].strip(), "start": seconds(match[1]), "end": seconds(match[2]), "text": "\n".join(lines[2:]).strip()})
        return result

    def edit_source(self, job, request, *, automatic=False):
        from .consistency import sentence_context
        item = self.find_segment(job, request.get("segment_id"))
        if automatic and protected_source(item):
            raise ValueError('Giữ đoạn nguồn có nội dung hoặc giọng đã duyệt. Hãy rà soát cảnh báo.')
        changed = self.validate_segments([dict(item, text=request.get("text"), start=request.get("start"), end=request.get("end"))], job["metadata"]["duration"])[0]
        text_changed = item["text"] != changed["text"]
        timing_changed = (item["start"], item["end"]) != (changed["start"], changed["end"])
        if not text_changed and not timing_changed:
            return
        identity = self.effective_translation_identity(job, resolve_model=False)
        self.reconcile_translation(job, identity=identity, automatic=automatic)
        related = {row_id for group in sentence_context(job['segments'], [item['id']]) for row_id in group['ids']}
        if item.get('audio_manual') and not item.get('manual_take_revision'):
            from .manual_audio import clear_selected_audio
            clear_selected_audio(item)
        previous_duration = item['end'] - item['start']
        item.update(text=changed["text"], start=changed["start"], end=changed["end"])
        if not automatic:
            item['source_manual'] = True
        item['duration_warning'] = duration_warning(item, previous_duration if timing_changed else None)
        item.setdefault("edits", []).append({"kind": "source_repair" if automatic else "source",
                                             "created": time.time(), "revision": job.get("revision", 0) + 1})
        if text_changed:
            item.pop('asr_warning', None)
            related.update(row_id for group in sentence_context(job['segments'], [item['id']]) for row_id in group['ids'])
            related.add(item['id'])
            invalidate(job, "translate")
            for segment in job["segments"]:
                if segment['id'] in related:
                    segment['translation_needs_review'] = True
                    if not segment.get('translation_manual') and not (automatic and protected_translation(segment)):
                        segment['translation_stale'] = True
            job['text_profile_proposal'] = None
            job['translation_repair'] = None
            if job.get('translation_key'):
                job['translation_key'] = self.translation_signature(job, identity)
                job['stages']['translate']['key'] = job['translation_key']
        elif job["options"].get("voice_mode", "single") == "gender" and item.get("voice_gender_override", "auto") == "auto":
            invalidate(job, "synthesize")
        else:
            invalidate(job, "align")
        output = self.jobs.directory(job["id"]) / "03-transcript" / f"transcript-edit-{uuid.uuid4().hex[:12]}.json"
        write_segments(output, job["segments"], job["stages"]["transcribe"].get("key"))
        job["artifacts"]["transcript"] = str(output)
        job["stages"]["transcribe"].update(status="ready", manual=True)
        if job.get("translation_key"):
            self.persist_translation(job)
        job["status"] = "edited"

    def update_project(self, job, request):
        from .pipeline import job_options
        before_presentation = normalize_presentation(job.get("presentation"))
        presentation = before_presentation
        if "presentation" in request:
            supplied = request["presentation"]
            if not isinstance(supplied, dict):
                raise ValueError("Cấu hình âm thanh và phụ đề không hợp lệ.")
            merged = dict(before_presentation, **supplied)
            for section in ("audio", "subtitles"):
                if section in supplied:
                    if not isinstance(supplied[section], dict):
                        raise ValueError("Cấu hình âm thanh và phụ đề không hợp lệ.")
                    merged[section] = dict(before_presentation[section], **supplied[section])
            presentation = normalize_presentation(merged)
        before_options = dict(job["options"])
        before_options.setdefault('target_language', 'vi')
        before_options.setdefault('fit_speech_to_cues', False)
        before_options.setdefault('auto_resolve_warnings', before_options['fit_speech_to_cues'])
        before_settings = dict(job.get("settings", {}))
        option_patch = dict(request.get('options') or {})
        if 'fit_speech_to_cues' in option_patch and 'auto_resolve_warnings' not in option_patch:
            option_patch['auto_resolve_warnings'] = option_patch['fit_speech_to_cues']
        options = job_options(dict(before_options, **option_patch))
        settings = dict(before_settings, **(request.get("settings") or {}))
        before_penalty = providers.translation_repeat_penalty(self.settings)
        after_penalty = providers.translation_repeat_penalty(dict(self.settings, **settings))
        for field in ("hardware_mode", "asr_device", "translation_device", "tts_device"):
            if field in settings and settings[field] not in ("auto", "cpu", "gpu"):
                raise ValueError("Thiết bị xử lý không hợp lệ.")
        mode = request.get("mode", job["mode"])
        if mode not in ("auto", "manual"):
            raise ValueError("Chế độ xử lý không hợp lệ.")
        overrides = request.get("voice_overrides", {})
        if not isinstance(overrides, dict) or len(overrides) > len(job["segments"]):
            raise ValueError("Danh sách sửa nhãn giọng không hợp lệ.")
        by_id = {item["id"]: item for item in job["segments"]}
        for identity, label in overrides.items():
            if not isinstance(identity, str) or identity not in by_id or label not in VOICE_OVERRIDES:
                raise ValueError("ID đoạn hoặc nhãn giọng không hợp lệ.")
        changed_overrides = {identity: label for identity, label in overrides.items()
                             if by_id[identity].get("voice_gender_override", "auto") != label}
        before_voices = {item["id"]: selected_voice(item, before_options) for item in job["segments"]}
        optional_defaults = {'character_names': '', 'addressing': '', 'pronunciations': '', 'fit_speech_to_cues': False,
                             'auto_resolve_warnings': False, 'elastic_timing': False}
        changed_options = {key for key in before_options.keys() | options.keys()
                           if before_options.get(key, optional_defaults.get(key)) != options.get(key, optional_defaults.get(key))}
        changed_settings = {key for key in settings if before_settings.get(key, self.settings.get(key)) != settings[key]}
        if before_penalty == after_penalty:
            changed_settings.discard('translation_repeat_penalty')
        presentation_changed = presentation != before_presentation
        fit_changed = bool({'fit_speech_to_cues', 'auto_resolve_warnings'} & changed_options)
        alignment_before = None
        if fit_changed:
            previous_mix = job['artifacts'].get('dubbed')
            alignment_before = (previous_mix if previous_mix and Path(previous_mix).is_file() else
                                job['artifacts'].get('alignment_before'))
        job.update(options=options, settings=settings, mode=mode, presentation=presentation)
        for identity, label in changed_overrides.items():
            by_id[identity]["voice_gender_override"] = label
        if "audio_track" in changed_options:
            job.pop("audio_revision", None)
            invalidate(job, "extract", translations=True)
        elif "source_language" in changed_options or changed_settings & {"whisper_model", "asr_device", "hardware_mode"}:
            invalidate(job, "transcribe", translations=True)
        elif changed_options & {"style", "glossary", 'target_language', 'character_names', 'addressing'} or changed_settings & {"ollama_model", "translation_device", 'translation_repeat_penalty'}:
            invalidate(job, "translate", translations=True)
        elif 'text_profile' in changed_options:
            from .consistency import translation_profile
            from .text_profile import confirmed_terms, term_in_source
            before_profile = translation_profile(before_options).get('text_profile')
            after_profile = translation_profile(options).get('text_profile')
            if before_profile != after_profile:
                before_terms = {row['source']: row for row in confirmed_terms(before_options)}
                after_terms = {row['source']: row for row in confirmed_terms(options)}
                changed_terms = [source for source in before_terms.keys() | after_terms.keys()
                                 if (before_terms.get(source) or {}).get('translation')
                                 != (after_terms.get(source) or {}).get('translation')]
                topic_changed = (before_profile or {}).get('topic', '') != (after_profile or {}).get('topic', '')
                for row in job['segments']:
                    if not row.get('translation_manual') and (topic_changed or any(
                            term_in_source(source, row['text']) for source in changed_terms)):
                        row['translation_stale'] = True
                invalidate(job, 'translate')
                if job.get('translation_identity'):
                    job['translation_key'] = self.translation_signature(job, job['translation_identity'])
                    job['stages']['translate']['key'] = job['translation_key']
                    if all(isinstance(row.get('translation'), str) and not row.get('translation_stale') for row in job['segments']):
                        job['stages']['translate']['status'] = 'ready'
            else:
                invalidate(job, 'synthesize')
        elif changed_options & {"voice", "speed", "voice_mode", "male_voice", "female_voice", 'pronunciations'} or changed_settings & {"tts_model_path", "tts_device"}:
            invalidate(job, "synthesize")
        elif fit_changed or 'elastic_timing' in changed_options or "alignment" in changed_settings:
            invalidate(job, "align")
            if alignment_before:
                job['artifacts']['alignment_before'] = alignment_before
        elif changed_settings & {"output_format", "output_dir"}:
            invalidate(job, "mux")
        elif presentation_changed:
            invalidate(job, "mux")
        if changed_overrides:
            invalidate(job, "synthesize")
        for item in job["segments"]:
            if (before_voices[item["id"]] != selected_voice(item, options) or "speed" in changed_options
                    or changed_settings & {"tts_model_path", "tts_device", "hardware_mode"}):
                if item.get('audio_manual'):
                    from .manual_audio import clear_selected_audio
                    clear_selected_audio(item, require_confirmation=False)
                else:
                    item['audio_key'] = None
        if changed_overrides:
            self.persist_voice_assignments(job)
        self.settings.update(settings)
        job["status"] = "edited" if changed_options or changed_settings or changed_overrides or presentation_changed else "ready"

    @staticmethod
    def find_segment(job, identity):
        item = next((item for item in job["segments"] if item["id"] == identity), None)
        if item is None:
            raise ValueError("Không tìm thấy đoạn lời thoại.")
        return item

    def confirm_manual_take(self, job, request):
        from .manual_audio import select_manual_take
        from .speech_quality import assess_text
        from .spoken import spoken_input

        item = self.find_segment(job, request.get('segment_id'))
        choices = [take.get('audio_path') for take in item.get('manual_takes', [])]
        if item.get('audio_manual'):
            choices.append(item.get('audio_path'))
        selected = request.get('audio_path') or item.get('audio_path') or next((value for value in reversed(choices) if value), None)
        if not isinstance(selected, str) or selected not in choices:
            raise ValueError('Chọn một bản thu tay đã lưu của đoạn này để xác nhận.')
        path = Path(selected)
        directory = self.jobs.directory(job['id']).resolve()
        if not path.is_absolute() or not path.resolve().is_relative_to(directory):
            raise ValueError('Bản thu tay phải thuộc thư mục dự án.')
        safe_tree(path)
        self.validate_wav(path)
        assessment = assess_text(dict(item, speech_quality=None), job['options'], use_manual_take=False)
        if assessment['status'] in ('pending', 'blocked'):
            raise ValueError('Cần sửa lời đọc trước khi xác nhận bản thu: '
                             + '; '.join(issue['message'] for issue in assessment['blockers']))
        select_manual_take(item, job['options'], path, spoken_input(item, job['options']))
        self.measure_segment_audio(item)
        invalidate(job, 'align')
        if self.voices_valid(job):
            job['stages']['synthesize'].update(status='ready', key=self.stage_key(job, 'synthesize'))
        job['status'] = 'edited'
        self.persist_translation(job)

    @staticmethod
    def validate_translation_edits(job, edits):
        if not isinstance(edits, list) or not edits or len(edits) > len(job['segments']):
            raise ValueError('Danh sách bản sửa không hợp lệ.')
        by_id = {item['id']: item for item in job['segments']}
        seen = set()
        validated = []
        for edit in edits:
            identity = edit.get('id') if isinstance(edit, dict) else None
            if not isinstance(identity, str) or identity not in by_id or identity in seen:
                raise ValueError('ID đoạn cần lưu bị trùng hoặc không tồn tại.')
            text = edit.get('text')
            if not isinstance(text, str) or not text.strip() or len(text) > 2000:
                raise ValueError(f'Đoạn {identity}: bản dịch phải có từ 1 đến 2.000 ký tự.')
            seen.add(identity)
            validated.append((by_id[identity], text.strip()))
        return validated

    def apply_translation_edit(self, job, item, text, action, generation_issue=None):
        issue = generation_issue or self.translation_warning(item['text'], text, job['options'].get('target_language', 'vi'))
        if action == 'retranslate_segment' and text == item.get('translation') and not item.get('translation_generation_issue'):
            issue = issue or item.get('translation_error')
        text_changed = text != item.get('translation')
        if text_changed:
            from .manual_audio import clear_selected_audio
            clear_selected_audio(item)
        item.update(translation=text, translation_stale=False, translation_needs_review=bool(issue), translation_error=issue,
                    translation_manual=action == 'edit_segment', translation_generation_issue=generation_issue)
        item['duration_warning'] = duration_warning(item)
        item.setdefault('edits', []).append({'kind': action, 'created': time.time(), 'revision': job.get('revision', 0) + 1})

    def finish_translation_edits(self, job, identity):
        if all(isinstance(segment.get('translation'), str) and not segment.get('translation_stale')
               for segment in job['segments']):
            job['translation_identity'] = identity if identity is not None else self.effective_translation_identity(job)
            job['translation_key'] = self.translation_signature(job, job['translation_identity'])
            job['stages']['translate'].update(status='ready', key=job['translation_key'])
        else:
            job['stages']['translate']['status'] = 'stale'

    def edit_segments(self, job, edits):
        identity = self.effective_translation_identity(job, resolve_model=False)
        self.reconcile_translation(job, identity=identity)
        for item, text in edits:
            self.apply_translation_edit(job, item, text, 'edit_segment')
        invalidate(job, 'synthesize')
        self.finish_translation_edits(job, identity)
        self.persist_translation(job)
        job['status'] = 'edited'
        # The context manager commits and publishes the batch once at its boundary.
        self.boundary()

    def segment_action(self, job, request, *, automatic=False):
        if request['action'] == 'retranslate_segment':
            with self.translation_scope(job):
                return self._segment_action(job, request, automatic=automatic)
        return self._segment_action(job, request, automatic=automatic)

    def _segment_action(self, job, request, *, automatic):
        action = request["action"]
        item = self.find_segment(job, request.get("segment_id"))
        if automatic and protected_translation(item):
            raise ValueError(TRANSLATION_REVIEW)
        # Manual edits preserve the saved weight receipt when the configuration
        # matches. Processing verifies actual weights later; saving needs no daemon.
        identity = self.effective_translation_identity(job, resolve_model=False) if action == 'edit_segment' else None
        self.reconcile_translation(job, identity=identity, automatic=automatic)
        if action == "regenerate_segment":
            if not item.get("translation") or item.get("translation_stale"):
                raise ValueError("Đoạn chưa có bản dịch hợp lệ.")
            self.preflight_speech(job, segment_ids=[item['id']], use_manual_take=False)
            from .manual_audio import archive_manual_take
            archive_manual_take(item)
            signature = self.tts_key()
            self.ensure_voice_assignments(job, target_id=item["id"])
            speech = self.speech_provider(signature)
            output = self.jobs.directory(job["id"]) / "05-voice" / f"take-{uuid.uuid4().hex}.wav"
            voice = selected_voice(item, job["options"])
            self.speech_file(speech, item["translation"], dict(job["options"], voice=voice), signature, output, segment=item)
            item.update(audio_path=str(output), audio_key=self.segment_audio_key(item, job["options"], signature), audio_manual=False, warning=None, voice_used=voice)
            item.pop('manual_take_pending', None)
            item.pop('manual_take_revision', None)
            self.measure_segment_audio(item)
            invalidate(job, "align")
            if self.voices_valid(job):
                job["stages"]["synthesize"].update(status="ready", key=self.stage_key(job, "synthesize"))
        else:
            generation_issue = None
            if action == "retranslate_segment":
                cue_id = item['id']
                revision, key = job.get('revision', 0), translation_repair_key(job, item)
                existing = {row['id']: row['translation'] for row in job['segments']
                            if row['id'] != item['id'] and isinstance(row.get('translation'), str)
                            and not row.get('translation_stale')}
                self.start_response_capture(job)
                saved = False

                def accepted(batch):
                    nonlocal saved
                    if saved or cue_id not in batch:
                        self.persist_response_records(job, batch)
                        return
                    row = self.translation_repair_target(job, cue_id, revision, key, automatic=automatic)
                    text = batch[cue_id]
                    if not isinstance(text, str):
                        raise ValueError('Nội dung bản dịch không hợp lệ.')
                    self.persist_response_records(job, batch)
                    self.apply_translation_edit(job, row, text, action, getattr(batch, 'issues', {}).get(cue_id))
                    row['translation_prompt_version'] = providers.translation_prompt_version(self.settings)
                    invalidate(job, 'synthesize')
                    self.finish_translation_edits(job, identity)
                    self.persist_translation(job)
                    saved = True
                    self.save_event(job)
                    self.boundary()

                result = self.translation_provider().translate(job["segments"], job["options"], self.log,
                                                                             target_id=item["id"], existing=existing,
                                                                             on_batch=accepted)
                accepted(result)
                if not saved:
                    raise ValueError('Model chưa trả nội dung cho đoạn cần dịch lại.')
                job['status'] = 'edited'
                self.boundary()
                return
            else:
                text = request.get("text", "")
            if not isinstance(text, str) or (action != 'retranslate_segment' and (not text.strip() or len(text) > 2000)):
                raise ValueError("Bản dịch phải có từ 1 đến 2.000 ký tự.")
            text = text if action == 'retranslate_segment' else text.strip()
            self.apply_translation_edit(job, item, text, action, generation_issue)
            invalidate(job, "synthesize")
            self.persist_translation(job)
            self.finish_translation_edits(job, identity)
        job["status"] = "edited"
        # working() durably saves and publishes the final edit before returning.
        if action != 'edit_segment':
            self.save_event(job)
        self.boundary()

    def import_artifact(self, job, request):
        path = Path(request["path"])
        if not path.is_absolute() or not path.is_file() or path.is_symlink():
            raise ValueError("Chọn tệp nhập từ đường dẫn tuyệt đối hợp lệ.")
        stage = request.get("stage")
        if stage not in ("extract", "transcribe", "translate", "synthesize"):
            raise ValueError("Bước nhập không hợp lệ.")
        if not job.get("metadata"):
            raise ValueError("Cần chạy bước đọc video trước khi nhập kết quả.")
        if stage in ("translate", "synthesize"):
            self.reconcile_translation(job)
        directory = self.jobs.directory(job["id"])
        if stage in ("extract", "synthesize"):
            self.validate_wav(path, job["metadata"]["duration"] if stage == "extract" else None, source_audio=stage == "extract")
            folder = "02-audio" if stage == "extract" else "05-voice"
            output = directory / folder / f"import-{uuid.uuid4().hex}.wav"
            shutil.copy2(path, output)
            if stage == "extract":
                job["artifacts"]["source_audio"] = str(output)
                job["audio_revision"] = digest("import", fingerprint(output))
                invalidate(job, "transcribe", translations=True)
            else:
                item = self.find_segment(job, request.get("segment_id"))
                if not item.get("translation") or item.get("translation_stale"):
                    raise ValueError("Đoạn chưa có bản dịch hợp lệ.")
                from .manual_audio import select_manual_take
                from .spoken import spoken_input
                select_manual_take(item, job['options'], output, spoken_input(item, job['options']))
                self.measure_segment_audio(item)
                invalidate(job, "align")
        else:
            if path.suffix.lower() == ".srt":
                rows = self.parse_srt(path)
            elif path.suffix.lower() == ".json":
                rows = read_json(path)
                if isinstance(rows, dict):
                    rows = rows.get("segments")
            else:
                raise ValueError("Chỉ nhập transcript hoặc bản dịch dạng JSON/SRT.")
            if stage == "transcribe":
                segments = self.validate_segments(rows, job["metadata"]["duration"])
                for item in segments:
                    item["source_manual"] = True
                    for key in ("translation", "audio_path", "audio_key", "translation_manual", 'translation_error', 'translation_needs_review',
                                'spoken_text', 'spoken_text_version', 'duration_warning', 'translation_generation_issue'):
                        item.pop(key, None)
                output = directory / "03-transcript" / f"import-{uuid.uuid4().hex}.json"
                write_segments(output, segments, digest("manual", segments))
                job["segments"] = segments
                job['text_profile_proposal'] = None
                job['translation_repair'] = None
                job["artifacts"]["transcript"] = str(output)
                invalidate(job, "translate", translations=True)
            else:
                if not isinstance(rows, list) or not rows:
                    raise ValueError("Bản dịch nhập không hợp lệ.")
                updates = {}
                for row in rows:
                    identity = row.get("id") if isinstance(row, dict) else None
                    item = self.find_segment(job, identity)
                    text = row.get("translation", row.get("text"))
                    if identity in updates or not isinstance(text, str) or not text.strip() or len(text) > 2000:
                        raise ValueError("ID hoặc nội dung bản dịch không hợp lệ.")
                    if path.suffix.lower() == ".srt" and (abs(row["start"] - item["start"]) > .05 or abs(row["end"] - item["end"]) > .05):
                        raise ValueError("Mốc thời gian bản dịch SRT không khớp transcript.")
                    updates[identity] = text.strip()
                for identity, text in updates.items():
                    item = self.find_segment(job, identity)
                    issue = self.translation_warning(item['text'], text, job['options'].get('target_language', 'vi'))
                    item.update(translation=text, translation_manual=True, translation_stale=False,
                                                           translation_error=issue, translation_needs_review=bool(issue),
                                                           audio_path=None, audio_key=None, audio_manual=False, translation_generation_issue=None)
                    item['duration_warning'] = duration_warning(item)
                    item.pop('spoken_text', None)
                    item.pop('spoken_text_version', None)
                invalidate(job, "synthesize")
                job["translation_identity"] = self.effective_translation_identity(job)
                job["translation_key"] = self.stage_key(job, "translate")
                self.persist_translation(job)
        ready = True
        if stage == "translate":
            ready = all(isinstance(item.get('translation'), str)
                        and not item.get("translation_stale") for item in job["segments"])
        if stage == "synthesize":
            ready = self.voices_valid(job)
        job["stages"][stage].update(status="ready" if ready else "stale", manual=stage in ("extract", "transcribe"), key=self.stage_key(job, stage))
        job["revision"] = job.get("revision", 0) + 1
        job["status"] = "edited"
