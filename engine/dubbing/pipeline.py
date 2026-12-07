"""Engine protocol and mutation lifecycle. Stage work lives in focused helpers."""
import errno
import os
import re
import wave
from contextlib import contextmanager
from pathlib import Path

from . import perf_trace, providers
from .jobs import FOLDERS, STAGES, Jobs, digest, file_digest, fingerprint, safe_tree
from .media import Media, validate_video
from .project_edits import ProjectEdits
from .profile import sanitize_dev_settings
from .stages import StageRunner, invalidate
from .timing import RunTimer
from .voice_options import normalized_voice_options
from .presentation import normalize_presentation
from .presentation_jobs import prepare_presentation_preview
from .consistency import normalize_consistency_options
from .spoken import validate_pronunciations
from .text_workflow import TextWorkflow
from .speech_edits import SpeechEdits, refresh_speech_edits
from .timing_workflow import TimingWorkflow
from .warning_resolution import WarningWorkflow, repair_input_key


class Cancelled(RuntimeError):
    pass


class Paused(RuntimeError):
    pass


def describe(error):
    if isinstance(error, MemoryError):
        return "Hết bộ nhớ. Hãy đóng ứng dụng khác hoặc chọn model nhẹ hơn."
    if isinstance(error, OSError) and (error.errno == errno.ENOSPC or getattr(error, "winerror", 0) == 112):
        return "Không đủ dung lượng đĩa. Giải phóng bộ nhớ hoặc đổi thư mục dự án."
    return str(error) or type(error).__name__


def validated_speed(value):
    speed = float(value)
    if not .85 <= speed <= 1.20:
        raise ValueError("Tốc độ đọc phải từ 0,85× đến 1,20×.")
    return speed


def job_options(options):
    target = options.get('target_language', 'vi')
    if target != 'vi':
        raise ValueError('Ngôn ngữ đích hiện hỗ trợ tiếng Việt (vi).')
    language = options.get("source_language", "auto")
    if not isinstance(language, str) or not re.fullmatch(r"auto|[a-z]{2,3}", language):
        raise ValueError("Ngôn ngữ nguồn không hợp lệ.")
    result = {"source_language": language, 'target_language': target, **normalized_voice_options(options),
              "speed": validated_speed(options.get("speed", 1)), "style": str(options.get("style", "")).strip()[:500],
              "glossary": str(options.get("glossary", "")).strip()[:2500]}
    result.update(normalize_consistency_options(options))
    from .text_profile import normalize_text_profile
    text_profile = normalize_text_profile(options.get('text_profile'))
    if text_profile:
        result['text_profile'] = text_profile
    validate_pronunciations(result.get('pronunciations', ''))
    fit_speech = options.get('fit_speech_to_cues', True)
    if not isinstance(fit_speech, bool):
        raise ValueError('Tùy chọn tự căn lời đọc không hợp lệ.')
    result['fit_speech_to_cues'] = fit_speech
    automatic = options.get('auto_resolve_warnings', fit_speech)
    if not isinstance(automatic, bool):
        raise ValueError('Tùy chọn xử lý tự động cảnh báo không hợp lệ.')
    result['auto_resolve_warnings'] = automatic
    elastic = options.get('elastic_timing', False)
    if not isinstance(elastic, bool):
        raise ValueError('Tùy chọn co giãn video không hợp lệ.')
    if elastic:
        result['elastic_timing'] = True
    if automatic:
        result['fit_speech_to_cues'] = True
    track = options.get("audio_track")
    if track is not None:
        if not isinstance(track, int) or isinstance(track, bool) or track < 0:
            raise ValueError("Luồng âm thanh không hợp lệ.")
        result["audio_track"] = track
    return result


class Engine(WarningWorkflow, TimingWorkflow, SpeechEdits, TextWorkflow, StageRunner, ProjectEdits):
    def __init__(self, data_dir, settings, cancel_path, send, pause_path=None):
        self.data_dir = Path(data_dir)
        self.settings = sanitize_dev_settings(settings, self.data_dir)
        self.media = Media(self.settings)
        self.jobs = Jobs(self.data_dir, self.settings.get("projects_dir"),
                         allowed_root=self.data_dir if self.settings.get("dev_mode") is True else None)
        self.cancel_path = Path(cancel_path) if cancel_path else None
        self.pause_path = Path(pause_path) if pause_path else None
        self.send = send
        self.job = None
        self._whisper_session = None
        self._translation_session = None
        self._translation_process_guard = None
        self._vieneu_session = None
        self.processing_timer = None
        self.speech_cache = self.data_dir / "cache" / "speech"
        self.transcript_cache = self.data_dir / "cache" / "transcripts"

    def checkpoint(self):
        if self.cancel_path and self.cancel_path.is_file():
            raise Cancelled("Đã hủy tác vụ.")

    def whisper_for_inference(self):
        if self.job is None or os.environ.get('AIVD_WHISPER_SESSION_REUSE') == '0':
            return None
        if self._whisper_session is None:
            self._whisper_session = providers.WhisperSession()
        return self._whisper_session

    def close_whisper_session(self):
        session, self._whisper_session = self._whisper_session, None
        if session is not None:
            session.close()

    @contextmanager
    def translation_scope(self, job, *, repair_group=False):
        from .hy_mt import uses_direct_translation
        from .ollama_session import TranslationSession

        model = self.settings.get('ollama_model') or providers.OLLAMA_DEFAULT_MODEL
        if isinstance(model, str):
            model = model.strip()
            if ':' not in model:
                model += ':latest'
        if (self._translation_session is not None or
                (repair_group and os.environ.get('AIVD_HYMT_SESSION_REUSE') != '1') or
                not isinstance(model, str) or not uses_direct_translation(model)):
            yield
            return
        session = TranslationSession(self.settings, job['options'], exclusive_guard=self._translation_process_guard)
        self._translation_session = session
        try:
            yield
        finally:
            self._translation_session = None
            session.close()

    def translation_provider(self):
        translator = providers.OllamaTranslator(self.settings)
        if self._translation_session is not None:
            translator.session = self._translation_session
        return translator

    def speech_provider(self, signature):
        if (self.job is None or os.environ.get('AIVD_VIENEU_SESSION_REUSE') != '1'
                or providers.device_mode(self.settings, 'tts') != 'cpu'):
            self.close_vieneu_session()
            return super().speech_provider(signature)
        if self._vieneu_session is None:
            from .vieneu_session import VieNeuCpuSession
            self._vieneu_session = VieNeuCpuSession(self.settings, self.data_dir, self.log)
        return self._vieneu_session.borrow(signature)

    def close_vieneu_session(self):
        session, self._vieneu_session = self._vieneu_session, None
        if session is not None:
            session.close()

    def stage_mux(self, job, verify_packets=False, **kwargs):
        self.close_vieneu_session()
        return super().stage_mux(job, verify_packets=verify_packets, **kwargs)

    def boundary(self):
        self.checkpoint()
        if self.pause_path and self.pause_path.is_file():
            raise Paused("Đã tạm dừng sau khi lưu kết quả hiện tại.")

    def save_event(self, job):
        refresh_speech_edits(job)
        resolution = job.get('warning_resolution')
        if resolution and resolution.get('state') in ('running', 'paused'):
            resolution['input_key'] = repair_input_key(job)
        if self.processing_timer is not None and self.processing_timer.job is job:
            self.processing_timer.snapshot()
        self.jobs.save(job)
        self.send({"type": "project", "data": self.jobs.view(job)})

    def log(self, level, message):
        self.checkpoint()
        if self.job:
            self.jobs.log(self.job, level, message)
        self.send({"type": "log", "level": level, "message": message})

    def progress(self, stage, progress, message, segment_id=None):
        self.checkpoint()
        event = {"type": "progress", "stage": stage, "progress": progress, "message": message}
        if segment_id is not None:
            event["segment_id"] = str(segment_id)
        self.send(event)

    @contextmanager
    def working(self, job, *, prepare_source=False, timed=False, save_started=True):
        from . import projection_reuse

        self.jobs.recover(job)
        global_settings = self.settings
        self.settings = dict(global_settings, **job.get("settings", {}))
        if global_settings.get("dev_mode") is True:
            # A snapshot cannot turn off dev isolation or claim native daemon ownership.
            self.settings.update(dev_mode=True, dev_root=global_settings["dev_root"],
                                 ollama_owned=global_settings.get("ollama_owned", False))
        self.settings = sanitize_dev_settings(self.settings, self.data_dir)
        if isinstance(self.media, Media):
            self.media.settings = self.settings
        job.update(status="running", error=None, cancel_path=str(self.cancel_path) if self.cancel_path else None)
        self.job = job
        self.processing_timer = RunTimer(job) if timed else None
        failure = None
        projection_token = projection_reuse.begin(job.get('id'))
        try:
            if timed:
                self.save_event(job)
            elif save_started:
                self.jobs.save(job)
            self.initialize_workflow(job, prepare_source=prepare_source)
            refresh_speech_edits(job)
            self.checkpoint()
            yield
        except Paused:
            job.update(status="paused", error=None)
        except Exception as error:
            failure = error
            job.update(status="cancelled" if isinstance(error, Cancelled) else "failed", error=describe(error))
            try:
                self.jobs.log(job, "warning" if isinstance(error, Cancelled) else "error", describe(error))
            except OSError:
                # Preserve the processing error if the same storage failure prevents logging.
                pass
            raise
        finally:
            try:
                try:
                    self.close_vieneu_session()
                    self.close_whisper_session()
                    self.jobs.clean(job)
                except Exception as error:
                    if failure is None:
                        failure = error
                        job.update(status="failed", error=describe(error))
                        raise
                finally:
                    if self.processing_timer is not None:
                        self.processing_timer.finish(job.get('status'))
                    try:
                        self.save_event(job)
                    except Exception:
                        if failure is None:
                            raise
            finally:
                projection_reuse.end(projection_token)
                self.settings = global_settings
                if isinstance(self.media, Media):
                    self.media.settings = global_settings
                self.job = None
                self.processing_timer = None

    def initialize_workflow(self, job, *, prepare_source=False):
        directory = self.jobs.directory(job["id"])
        for folder in FOLDERS:
            safe_tree(directory / folder)
            (directory / folder).mkdir(exist_ok=True)
        # Historical manifests omitted this flag when fitting was disabled.
        job["options"] = job_options({'fit_speech_to_cues': False, **job.get("options", {})})
        job["presentation"] = normalize_presentation(job.get("presentation"))
        job.setdefault("mode", "auto")
        job.setdefault("revision", 0)
        job.setdefault("settings", {})
        job.setdefault("stages", {stage: {"status": "pending"} for stage in STAGES})
        job.setdefault("artifacts", {})
        job.setdefault("exports", [])
        job.setdefault("metadata", None)
        if prepare_source:
            self.prepare_source_subtitles(job)
        # Legacy checkpoints remain authoritative until explicitly replaced; no model work is needed to migrate.
        if prepare_source and (not self.jobs.is_project(job) or job.get("provenance", "").startswith("legacy")):
            if job["segments"] and not job.get("legacy_prepared"):
                metadata = self.media.probe(self.source_for(job))
                job["metadata"] = metadata
                job["stages"]["probe"].update(status="ready", key=self.stage_key(job, "probe"))
                audio = job["artifacts"].get("source_audio")
                if not audio or not Path(audio).is_file():
                    self.stage_extract(job)
                job["stages"]["extract"].update(status="ready", key=self.stage_key(job, "extract"))
                from .stages import write_segments
                transcript = directory / "03-transcript" / "legacy-transcript.json"
                write_segments(transcript, job["segments"], "legacy")
                job["artifacts"]["transcript"] = str(transcript)
                job["stages"]["transcribe"].update(status="ready", manual=True, key="legacy")
                if all(item.get("translation") for item in job["segments"]):
                    for item in job["segments"]:
                        item["translation_manual"] = True
                    self.persist_translation(job)
                    job["stages"]["translate"].update(status="ready", manual=True, key="legacy")
                job["legacy_prepared"] = True

    def path(self, source):
        path = Path(source)
        if not path.is_absolute() or (os.name == "nt" and str(path).startswith("\\\\")):
            raise ValueError("Chọn video từ đường dẫn tuyệt đối trên ổ đĩa cục bộ.")
        path = path.resolve()
        validate_video(path)
        return path

    def source_for(self, job, *, original=False):
        source = self.path(job["source"])
        actual = fingerprint(source)
        expected = job["fingerprint"]
        if (actual[1:] != expected[1:] if job.get("source_mode") == "copy" else actual != expected):
            raise ValueError("Video nguồn đã thay đổi. Hãy chọn lại tệp và tạo dự án mới.")
        prepared = job.get("artifacts", {}).get("subtitle_clean_source")
        return self.path(prepared) if prepared and not original else source

    @perf_trace.timed("source.prepare")
    def prepare_source_subtitles(self, job):
        if not job.get("source_subtitles_pending") or not isinstance(self.media, Media):
            return
        self.progress("source_subtitles", 0, "Đang dò phụ đề trên video gốc…")
        source = self.source_for(job, original=True)
        metadata = self.media.probe(source)
        job.pop("source_subtitle_warning", None)
        try:
            from .subtitle_detection import detect_subtitle_region
            region = detect_subtitle_region(self.media, source, metadata)
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            region = None
            job["source_subtitle_warning"] = "Không kiểm tra được phụ đề dính trên hình."
            self.jobs.log(job, "warning", str(error))
        directory = self.jobs.directory(job["id"]) / "01-source"
        safe_tree(directory)
        if region or metadata.get("has_subtitle_tracks"):
            self.progress("source_subtitles", 0, "Đang xóa phụ đề gốc…")
        try:
            result = self.media.remove_source_subtitles(source, metadata, region, directory)
        except (RuntimeError, ValueError) as error:
            if region is None:
                raise
            job["source_subtitle_warning"] = "Đã phát hiện chữ nhưng không xử lý được vùng phụ đề dính trên hình."
            self.jobs.log(job, "warning", str(error))
            result = self.media.remove_source_subtitles(source, metadata, None, directory)
        if result:
            path, prepared = result
            selected = job["options"].get("audio_track")
            original_tracks = sorted(track["index"] for track in metadata["audio_tracks"])
            prepared_tracks = sorted(track["index"] for track in prepared["audio_tracks"])
            if selected in original_tracks:
                job["options"]["audio_track"] = prepared_tracks[original_tracks.index(selected)]
            job["artifacts"]["subtitle_clean_source"] = str(path)
            presentation = normalize_presentation(job.get("presentation"))
            presentation["subtitles"]["enabled"] = True
            job["presentation"] = presentation
            metadata = prepared
        job["metadata"] = metadata
        job.pop("source_subtitles_pending", None)

    def dispatch(self, request):
        self.checkpoint()
        if request.get("pause_path"):
            self.pause_path = Path(request["pause_path"])
        action = request.get("action")
        if action == "check":
            from .system_check import check
            return check(self.settings, self.data_dir)
        if action == "list_jobs":
            return self.jobs.list()
        if action == "open_project":
            job = self.jobs.open_project(request["path"])
            self.save_event(job)
            return self.jobs.view(job)
        if action == "probe":
            return self.media.probe(self.path(request["source"]))
        if action == "prepare_preview":
            source = self.path(request["source"])
            if request.get("job_id"):
                job = self.jobs.load(request["job_id"])
                if source != self.source_for(job, original=True):
                    raise ValueError("Video đã chọn không khớp nguồn của dự án.")
                source = self.source_for(job)
            directory = self.data_dir / "previews"
            directory.mkdir(parents=True, exist_ok=True)
            output = directory / f"{digest('proxy-v2', fingerprint(source))}.mp4"
            if not output.is_file():
                part = output.with_suffix(".part.mp4")
                try:
                    self.media.preview(source, part)
                    self.checkpoint()
                    part.replace(output)
                finally:
                    part.unlink(missing_ok=True)
            return {"path": str(output)}
        if action == "preview_voice":
            options = job_options(request)
            speech = providers.VieNeuSpeech(self.settings, self.data_dir, self.log)
            return {"path": str(self.speech_file(speech, "Xin chào! Đây là bản nghe thử giọng đọc cho ứng dụng lồng tiếng video.", options, self.tts_key()))}
        if action == "create_project" or (action == "run" and not request.get("job_id")):
            job = self.jobs.create(self.path(request["source"]), job_options(request.get("options", {})),
                                   settings=self.settings, copy_source=bool(request.get("copy_source")),
                                   new_project=bool(request.get("new_project")),
                                   prepare_subtitles=request.get("prepare_subtitles") is True)
            self.prepare_source_subtitles(job)
            self.save_event(job)
            if action == "create_project":
                return self.jobs.view(job)
        elif action in {"run", "run_stage", "get_job", "export", "edit_segment", "edit_segments", "retranslate_segment", "regenerate_segment", "update_project", "edit_source_segment", "import_artifact", "migrate_project", "relink_source", "preview_presentation", "repair_translations", "propose_text_profile", "confirm_manual_take", "propose_spoken_text", "apply_spoken_text", "clear_spoken_text", "resolve_warnings"}:
            job = self.jobs.load(request.get("job_id"))
        else:
            raise ValueError("Thao tác Python Engine không hợp lệ.")
        if action == "get_job":
            return self.jobs.view(job)
        if action == "migrate_project":
            migrated = self.jobs.migrate(job)
            self.save_event(migrated)
            return self.jobs.view(migrated)
        timed = action in ("run", "run_stage", "export", "resolve_warnings")
        previous_status = job.get('status', 'ready')
        edits = self.validate_translation_edits(job, request.get('edits')) if action == 'edit_segments' else None
        with self.working(job, prepare_source=timed, timed=timed, save_started=action != 'edit_segments'):
            if action in ("run", "run_stage"):
                self.run(job, bool(request.get("verify_packets")), stage=request.get("stage") if action == "run_stage" else None,
                         force=bool(request.get("force")), stop_after=request.get("stop_after"), mode=request.get("mode"))
            elif action == "export":
                self.export(job, bool(request.get("verify_packets")))
            elif action == "update_project":
                self.update_project(job, request)
            elif action == 'repair_translations':
                self.repair_translations(job, request)
            elif action == 'propose_text_profile':
                self.propose_text_profile(job)
            elif action == 'confirm_manual_take':
                self.confirm_manual_take(job, request)
            elif action == 'resolve_warnings':
                self.resolve_warnings(job, request)
            elif action in ('propose_spoken_text', 'apply_spoken_text', 'clear_spoken_text'):
                getattr(self, action)(job, request)
            elif action == "preview_presentation":
                prepare_presentation_preview(self, job, request)
                job['status'] = previous_status if previous_status != 'running' else 'ready'
            elif action == "edit_source_segment":
                self.edit_source(job, request)
            elif action == 'edit_segments':
                self.edit_segments(job, edits)
            elif action == "import_artifact":
                self.import_artifact(job, request)
            elif action == "relink_source":
                source = self.path(request["source"])
                if not job.get("source_sha256"):
                    raise ValueError("Dự án cũ chưa lưu SHA-256 để xác minh nguồn. Hãy tạo dự án mới cho video đã chọn.")
                if file_digest(source) != job["source_sha256"]:
                    raise ValueError("Video đã chọn không khớp nội dung nguồn của dự án.")
                job.update(source=str(source), source_mode="reference", fingerprint=fingerprint(source),
                           original_fingerprint=fingerprint(source), status="ready")
            else:
                self.segment_action(job, request)
        return self.jobs.view(job)
