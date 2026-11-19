import unittest
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import providers
from dubbing.jobs import read_json
from test_workflow import tone
import wave


class TTSResumeTests(unittest.TestCase):
    def setUp(self):
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.engine = fixture.engine

    def create(self):
        project = self.fixture.create(new_project=True)
        self.engine.dispatch({"action": "update_project", "job_id": project["id"],
                              "options": {"voice": "Hải Đăng"}})
        return project

    def punctuation_checkpoint(self, project, *, manual=False):
        job = self.engine.jobs.load(project["id"])
        item = job["segments"][1]
        item.update(translation="«", translation_stale=False, translation_manual=manual,
                    audio_path=None, audio_key=None, audio_manual=False)
        job.update(status="failed", stage="synthesize", output=None)
        job["stages"]["synthesize"].update(status="failed", completed=1, total=2)
        for stage in ("align", "mux"):
            job["stages"][stage]["status"] = "stale"
        self.engine.persist_translation(job)
        self.engine.jobs.save(job)
        return self.engine.jobs.load(project["id"])

    def test_resume_repairs_only_bad_automatic_translation_and_reuses_good_voice(self):
        project = self.create()
        self.engine.dispatch({"action": "run", "job_id": project["id"]})
        job = self.punctuation_checkpoint(project)
        good_voice = Path(job["segments"][0]["audio_path"])
        good_bytes = good_voice.read_bytes()
        saved_translation = Path(job["artifacts"]["translation"])
        saved_bytes = saved_translation.read_bytes()
        self.assertFalse(self.engine.valid_stage(job, "translate"),
                         "A ready receipt cannot validate a punctuation-only translation of speech.")
        batches = []

        class RepairTranslator:
            def __init__(self, settings):
                pass

            def translate(self, segments, options, emit, *, existing=None, on_batch=None):
                result = dict(existing or {})
                missing = [item["id"] for item in segments if item["id"] not in result]
                batches.append((dict(result), missing))
                batch = {identity: "Đã sửa " + identity for identity in missing}
                result.update(batch)
                if on_batch:
                    on_batch(batch)
                return result

        with patch.object(providers, "transcribe", side_effect=AssertionError("ASR reran")), \
                patch.object(providers, "OllamaTranslator", RepairTranslator):
            done = self.engine.dispatch({"action": "run", "job_id": project["id"]})
        self.assertEqual(done["status"], "completed")
        self.assertEqual(batches, [({"0": "Việt 0"}, ["1"])])
        self.assertEqual([item["translation"] for item in done["segments"]], ["Việt 0", "Đã sửa 1"])
        self.assertEqual(done["segments"][0]["audio_path"], str(good_voice))
        self.assertEqual(good_voice.read_bytes(), good_bytes)
        self.assertEqual(self.fixture.calls["tts"], 3)
        self.assertEqual(saved_translation.read_bytes(), saved_bytes)
        self.assertEqual(read_json(Path(done["artifacts"]["translation"]))["segments"][1]["translation"], "Đã sửa 1")

    def test_mid_synthesis_failure_keeps_checkpoints_and_retry_names_only_failed_segment(self):
        project = self.create()
        translated = self.engine.dispatch({"action": "run", "job_id": project["id"], "stop_after": "translate"})
        translation = Path(translated["artifacts"]["translation"])
        translation_bytes = translation.read_bytes()
        calls = []
        failing = True

        class Speech:
            def __init__(self, *_):
                pass

            def synthesize(self, text, voice, destination):
                calls.append((text, voice))
                tone(destination, .1)
                if text == "Việt 1" and failing:
                    raise RuntimeError("VieNeu-TTS trả về sóng âm trống hoặc không hợp lệ.")

        with patch.object(providers, "transcribe", side_effect=AssertionError("ASR reran")), \
                patch.object(providers, "VieNeuSpeech", Speech):
            with self.assertRaises(RuntimeError) as raised:
                self.engine.dispatch({"action": "run", "job_id": project["id"]})
            failed = self.engine.jobs.load(project["id"])
            self.assertEqual(failed["status"], "failed")
            self.assertEqual(failed["stages"]["translate"]["status"], "ready")
            self.assertEqual(failed["stages"]["synthesize"]["completed"], 1)
            self.assertEqual(failed["stages"]["synthesize"]["error"], str(raised.exception))
            self.assertEqual([item["translation"] for item in failed["segments"]], ["Việt 0", "Việt 1"])
            first_voice = Path(failed["segments"][0]["audio_path"])
            first_bytes = first_voice.read_bytes()
            self.assertFalse(failed["segments"][1].get("audio_path"))
            self.assertEqual(translation.read_bytes(), translation_bytes)
            self.assertFalse(list(self.fixture.root.rglob("*.part.wav")))
            failing = False
            done = self.engine.dispatch({"action": "run", "job_id": project["id"]})
        self.assertEqual(done["status"], "completed")
        self.assertEqual(self.fixture.calls["translate"], 1)
        self.assertEqual(calls, [("Việt 0", "Hải Đăng"), ("Việt 1", "Hải Đăng"), ("Việt 1", "Hải Đăng")])
        self.assertEqual(done["segments"][0]["audio_path"], str(first_voice))
        self.assertEqual(first_voice.read_bytes(), first_bytes)
        self.assertEqual(done["artifacts"]["translation"], str(translation))
        self.assertEqual(translation.read_bytes(), translation_bytes)
        message = str(raised.exception)
        self.assertRegex(message, r"(?i)(?:đoạn|segment)\s+1\b")
        self.assertRegex(message, r"0[.,]50*")
        self.assertRegex(message, r"0[.,]90*")
        self.assertIn("Hải Đăng", message)
        self.assertIn("sóng âm trống hoặc không hợp lệ", message)

    def test_manual_punctuation_translation_requests_edit_without_automatic_overwrite(self):
        project = self.create()
        self.engine.dispatch({"action": "run", "job_id": project["id"]})
        job = self.punctuation_checkpoint(project, manual=True)
        translation = Path(job["artifacts"]["translation"])
        translation_bytes = translation.read_bytes()
        first_voice = job["segments"][0]["audio_path"]
        with patch.object(providers, "transcribe", side_effect=AssertionError("ASR reran")), \
                patch.object(providers, "OllamaTranslator", side_effect=AssertionError("Manual translation overwritten")), \
                patch.object(providers, "VieNeuSpeech", side_effect=AssertionError("Invalid translation reached TTS")):
            with self.assertRaises((ValueError, RuntimeError)) as raised:
                self.engine.dispatch({"action": "run", "job_id": project["id"]})
        saved = self.engine.jobs.load(project["id"])
        self.assertEqual(saved["segments"][1]["translation"], "«")
        self.assertTrue(saved["segments"][1]["translation_manual"])
        self.assertEqual(saved["segments"][0]["audio_path"], first_voice)
        self.assertEqual(translation.read_bytes(), translation_bytes)
        message = str(raised.exception)
        self.assertRegex(message, r"(?i)(?:đoạn|segment)\s+1\b")
        self.assertRegex(message.lower(), r"sửa|chỉnh|dịch lại")

    def test_nonspoken_source_is_silent_in_batch_and_regeneration(self):
        project = self.create()
        self.engine.dispatch({'action': 'run', 'job_id': project['id']})
        job = self.engine.jobs.load(project['id'])
        item = job['segments'][1]
        item.update(text='...', translation='...', audio_path=None, audio_key=None, audio_manual=False)
        job['translation_key'] = self.engine.stage_key(job, 'translate')
        job['stages']['translate'].update(key=job['translation_key'])
        for stage in ('synthesize', 'align', 'mux'):
            job['stages'][stage]['status'] = 'stale'
        self.engine.persist_translation(job)
        self.engine.jobs.save(job)
        with patch.object(providers.VieNeuSpeech, 'synthesize', side_effect=AssertionError('Nonspoken input reached TTS')):
            done = self.engine.dispatch({'action': 'run', 'job_id': project['id']})
            regenerated = self.engine.dispatch({'action': 'regenerate_segment', 'job_id': project['id'], 'segment_id': '1'})
        for result in (done, regenerated):
            with wave.open(result['segments'][1]['audio_path']) as audio:
                self.assertEqual(audio.getframerate(), 48000)
                self.assertGreater(audio.getnframes(), 0)
                self.assertEqual(audio.readframes(audio.getnframes()), bytes(round(.4 * 48000) * 2))

    def test_repair_preserves_selected_manual_recording(self):
        project = self.create()
        self.engine.dispatch({'action': 'run', 'job_id': project['id']})
        job = self.punctuation_checkpoint(project)
        imported = Path(self.engine.jobs.directory(project['id'])) / '05-voice' / 'my-take.wav'
        tone(imported, .2)
        job['segments'][1].update(audio_path=str(imported), audio_key='manual-take', audio_manual=True)
        self.engine.jobs.save(job)
        done = self.engine.dispatch({'action': 'run', 'job_id': project['id']})
        self.assertEqual(done['segments'][1]['audio_path'], str(imported))
        self.assertTrue(done['segments'][1]['audio_manual'])
        self.assertEqual(self.fixture.calls['tts'], 2)

    def test_changed_valid_translation_invalidates_old_manual_take(self):
        project = self.create()
        self.engine.dispatch({'action': 'run', 'job_id': project['id']})
        imported = self.fixture.root / 'recorded.wav'
        tone(imported, .2)
        self.engine.dispatch({'action': 'import_artifact', 'job_id': project['id'],
                              'stage': 'synthesize', 'segment_id': '1', 'path': str(imported)})
        class ChangedTranslator:
            def __init__(self, *_):
                pass
            def translate(self, segments, options, emit, *, existing=None, on_batch=None):
                result = {'0': 'Việt 0', '1': 'Lời mới'}
                if on_batch:
                    on_batch(result)
                return result
        with patch.object(providers, 'OllamaTranslator', ChangedTranslator):
            done = self.engine.dispatch({'action': 'run_stage', 'job_id': project['id'], 'stage': 'translate', 'force': True})
        self.assertEqual(done['segments'][1]['translation'], 'Lời mới')
        self.assertFalse(done['segments'][1]['audio_manual'])
        self.assertIsNone(done['segments'][1]['audio_path'])


if __name__ == "__main__":
    unittest.main()
