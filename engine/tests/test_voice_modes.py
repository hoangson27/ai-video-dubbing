import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import test_projects
from test_workflow import tone
from dubbing import jobs, providers, stages
from dubbing.pipeline import job_options


class VoiceModeTests(unittest.TestCase):
    def setUp(self):
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.engine = fixture.engine
        self.root = fixture.root
        self.voices = []
        self.classifications = []
        self.classifier_started = 0
        self.failure = None
        owner = self

        class Speech:
            def __init__(self, *_):
                pass

            def synthesize(self, text, voice, destination):
                owner.voices.append(voice)
                tone(destination, .1)

        class Classifier:
            def __init__(self, _):
                owner.classifier_started += 1
                if owner.failure:
                    raise owner.failure

            def classify(self, audio_path, start, end):
                owner.classifications.append((str(audio_path), start, end))
                return {"gender": "male" if start < .5 else "female", "confidence": .95}

        module = types.ModuleType("dubbing.voice_gender")
        module.CLASSIFIER_ID = "fixture-classifier-v1"
        module.VoiceGenderClassifier = Classifier
        self.addCleanup(patch.stopall)
        patch.dict(sys.modules, {"dubbing.voice_gender": module}).start()
        patch.object(providers, "VieNeuSpeech", Speech).start()

    def create(self, **options):
        return self.engine.dispatch({"action": "create_project", "source": str(self.fixture.source), "options": {
            "voice": "fallback", "voice_mode": "gender", "male_voice": "male-one", "female_voice": "female-one", **options,
        }})

    def run_project(self, project):
        return self.engine.dispatch({"action": "run", "job_id": project["id"]})

    def test_legacy_single_mode_never_loads_classifier(self):
        self.failure = AssertionError("Single mode must not load a classifier")
        project = self.create(voice_mode="single")
        done = self.run_project(project)
        self.assertEqual(done["options"]["voice_mode"], "single")
        self.assertEqual(self.voices, ["fallback", "fallback"])
        self.assertEqual(self.classifier_started, 0)
        self.assertEqual(job_options({})["voice_mode"], "single")

    def test_gender_routes_both_voices_and_persists_metadata(self):
        done = self.run_project(self.create())
        self.assertEqual(self.voices, ["male-one", "female-one"])
        self.assertEqual([item["voice_gender"] for item in done["segments"]], ["male", "female"])
        self.assertEqual(len(self.classifications), 2)
        reopened = self.engine.jobs.open_project(done["directory"])
        self.assertEqual(reopened["segments"][0]["voice_gender_confidence"], .95)
        transcript = json.loads(Path(done["artifacts"]["transcript"]).read_text(encoding="utf-8"))
        self.assertEqual(transcript["segments"][0]["voice_gender"], "male")
        self.assertTrue(transcript["segments"][0]["voice_gender_key"])

    def test_changing_male_voice_reuses_female_audio_and_classification(self):
        done = self.run_project(self.create())
        female_audio = done["segments"][1]["audio_path"]
        edited = self.engine.dispatch({"action": "update_project", "job_id": done["id"], "options": {"male_voice": "male-two"}})
        self.assertEqual(edited["stages"]["transcribe"]["status"], "ready")
        self.assertEqual(edited["stages"]["translate"]["status"], "ready")
        self.assertEqual(edited["stages"]["synthesize"]["status"], "stale")
        next_done = self.run_project(edited)
        self.assertEqual(self.voices, ["male-one", "female-one", "male-two"])
        self.assertEqual(next_done["segments"][1]["audio_path"], female_audio)
        self.assertEqual(len(self.classifications), 2)
        self.assertTrue(Path(done["output"]).is_file())

    def test_override_is_saved_and_regeneration_uses_effective_voice(self):
        done = self.run_project(self.create())
        edited = self.engine.dispatch({"action": "update_project", "job_id": done["id"], "voice_overrides": {"0": "female"}})
        self.assertEqual(edited["segments"][0]["voice_gender"], "male")
        self.assertEqual(edited["segments"][0]["voice_gender_override"], "female")
        self.assertEqual(edited["stages"]["translate"]["status"], "ready")
        regenerated = self.engine.dispatch({"action": "regenerate_segment", "job_id": done["id"], "segment_id": "0"})
        self.assertEqual(self.voices[-1], "female-one")
        auto = self.engine.dispatch({"action": "update_project", "job_id": done["id"], "voice_overrides": {"0": "auto"}})
        auto = self.run_project(auto)
        self.assertEqual(auto["segments"][0]["voice_gender_override"], "auto")
        self.assertEqual(len(self.classifications), 2)
        self.assertEqual(regenerated["segments"][0]["translation"], auto["segments"][0]["translation"])
        fallback = self.engine.dispatch({"action": "update_project", "job_id": done["id"], "voice_overrides": {"0": "unknown"}})
        self.run_project(fallback)
        self.assertEqual(self.voices[-1], "fallback")

    def test_invalid_override_map_has_no_partial_mutation(self):
        done = self.run_project(self.create())
        with self.assertRaises(ValueError):
            self.engine.dispatch({"action": "update_project", "job_id": done["id"], "options": {"male_voice": "should-not-save"},
                                  "voice_overrides": {"0": "female", "missing": "male"}})
        saved = self.engine.jobs.load(done["id"])
        self.assertEqual(saved["options"]["male_voice"], "male-one")
        self.assertNotEqual(saved["segments"][0].get("voice_gender_override"), "female")
        with self.assertRaises(ValueError):
            self.engine.dispatch({"action": "update_project", "job_id": done["id"], "voice_overrides": {"0": "invalid"}})

    def test_gender_mode_validates_both_voice_ids(self):
        for options in ({"voice_mode": "invalid"}, {"male_voice": ""}, {"female_voice": 123}, {"male_voice": "x" * 121}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                job_options({"voice_mode": "gender", "voice": "fallback", "male_voice": "m", "female_voice": "f", **options})

    def test_timing_change_reclassifies_without_replacing_manual_source(self):
        done = self.run_project(self.create())
        first_key = done["segments"][0]["voice_gender_key"]
        edited = self.engine.dispatch({"action": "edit_source_segment", "job_id": done["id"], "segment_id": "0", "text": "Line 0", "start": .05, "end": .4})
        next_done = self.run_project(edited)
        self.assertEqual(next_done["segments"][0]["text"], "Line 0")
        self.assertNotEqual(next_done["segments"][0]["voice_gender_key"], first_key)
        self.assertEqual(len(self.classifications), 3)
        self.assertEqual(self.voices, ["male-one", "female-one"])

    def test_missing_model_is_actionable_and_single_mode_still_works(self):
        self.failure = FileNotFoundError("Thiếu model phân loại giọng. Chạy Thiết lập tự động.")
        project = self.create()
        with self.assertRaisesRegex(FileNotFoundError, "Thiết lập tự động"):
            self.run_project(project)
        edited = self.engine.dispatch({"action": "update_project", "job_id": project["id"], "options": {"voice_mode": "single"}})
        self.run_project(edited)
        self.assertEqual(self.voices, ["fallback", "fallback"])

    def test_source_audio_is_prepared_for_an_edited_transcript(self):
        project = self.create()
        transcript = self.engine.dispatch({"action": "run", "job_id": project["id"], "stop_after": "transcribe"})
        edited = self.engine.dispatch({"action": "edit_source_segment", "job_id": project["id"], "segment_id": "0", "text": "Edited source", "start": 0, "end": .4})
        Path(edited["artifacts"]["source_audio"]).unlink()
        with patch.object(providers, "transcribe", side_effect=AssertionError("Never replace edited transcript")):
            done = self.run_project(edited)
        self.assertEqual(done["segments"][0]["text"], "Edited source")
        self.assertTrue(Path(done["artifacts"]["source_audio"]).is_file())
        self.assertEqual(len(self.classifications), 2)

    def test_unknown_prediction_uses_fallback_voice(self):
        module = sys.modules["dubbing.voice_gender"]
        with patch.object(module.VoiceGenderClassifier, "classify", return_value={"gender": "unknown", "confidence": .45}):
            done = self.run_project(self.create())
        self.assertEqual(self.voices, ["fallback", "fallback"])
        self.assertEqual([item["voice_used"] for item in done["segments"]], ["fallback", "fallback"])

    def test_pause_saves_classification_and_resume_only_classifies_remaining_segment(self):
        project = self.create()
        pause = self.root / "pause-classification"
        original_send = self.engine.send

        def send(event):
            original_send(event)
            if event["type"] == "progress" and event["message"].startswith("Phân loại giọng đoạn"):
                pause.touch()

        self.engine.send = send
        paused = self.engine.dispatch({"action": "run", "job_id": project["id"], "pause_path": str(pause)})
        self.assertEqual(paused["status"], "paused")
        self.assertEqual(paused["segments"][0]["voice_gender"], "male")
        self.assertEqual(len(self.classifications), 1)
        self.assertEqual(self.voices, [])
        reopened = self.engine.jobs.load(project['id'])
        for artifact in ('transcript', 'translation'):
            stored = json.loads(Path(reopened['artifacts'][artifact]).read_text(encoding='utf-8'))
            self.assertEqual(stored['segments'][0]['voice_gender'], 'male')
            self.assertNotIn('voice_gender', stored['segments'][1])
        pause.unlink()
        self.engine.send = original_send
        done = self.run_project(project)
        self.assertEqual(done["status"], "completed")
        self.assertEqual(len(self.classifications), 2)
        self.assertEqual(self.voices, ["male-one", "female-one"])

    def test_classification_bounds_full_snapshots_artifact_writes_and_project_events(self):
        project = self.create()
        self.engine.dispatch({'action': 'run', 'job_id': project['id'], 'stop_after': 'translate'})
        job = self.engine.jobs.load(project['id'])
        base = job['segments'][0]
        job['segments'] = [dict(base, id=str(index), start=index * .5, end=index * .5 + .4) for index in range(120)]
        self.engine.jobs.save(job)
        self.fixture.events.clear()
        written = []
        original = jobs.write_json

        def write_json(path, data):
            original(path, data)
            written.append(Path(path))

        with patch.object(jobs, 'write_json', write_json), patch.object(stages, 'write_json', write_json):
            self.engine.ensure_voice_assignments(job)

        directory = self.engine.jobs.directory(job['id'])
        self.assertLessEqual(written.count(directory / 'project.json'), 4)
        for artifact in ('transcript', 'translation'):
            path = Path(job['artifacts'][artifact])
            self.assertEqual(written.count(path), 1)
            stored = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(len(stored['segments']), 120)
            self.assertTrue(all(row.get('voice_gender_key') for row in stored['segments']))
        self.assertLessEqual(sum(event['type'] == 'project' for event in self.fixture.events), 1)
        self.assertEqual(len(self.classifications), 120)
        self.assertEqual(self.engine.jobs.load(job['id'])['segments'], job['segments'])

    def test_classification_failure_saves_completed_metadata_and_resume_skips_it(self):
        project = self.create()
        module = sys.modules['dubbing.voice_gender']
        original = module.VoiceGenderClassifier.classify

        def fail_second(classifier, audio, start, end):
            if start >= .5:
                raise RuntimeError('classification interrupted')
            return original(classifier, audio, start, end)

        with patch.object(module.VoiceGenderClassifier, 'classify', fail_second):
            with self.assertRaisesRegex(RuntimeError, 'classification interrupted'):
                self.run_project(project)

        failed = self.engine.jobs.load(project['id'])
        self.assertEqual(failed['status'], 'failed')
        for artifact in ('transcript', 'translation'):
            stored = json.loads(Path(failed['artifacts'][artifact]).read_text(encoding='utf-8'))
            self.assertEqual(stored['segments'][0]['voice_gender'], 'male')
            self.assertNotIn('voice_gender', stored['segments'][1])
        self.assertEqual(len(self.classifications), 1)
        done = self.run_project(project)
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(len(self.classifications), 2)
        self.assertEqual(self.voices, ['male-one', 'female-one'])

    def test_replayed_classification_refreshes_artifacts_without_model_work(self):
        project = self.create()
        self.engine.dispatch({'action': 'run', 'job_id': project['id'], 'stop_after': 'translate'})
        job = self.engine.jobs.load(project['id'])
        audio = Path(job['artifacts']['source_audio'])
        for row, gender in zip(job['segments'], ('male', 'female')):
            row.update(voice_gender=gender, voice_gender_confidence=.95,
                       voice_gender_key=self.engine.voice_assignment_key(row, audio, 'fixture-classifier-v1'))
            self.engine.jobs.save_segment_progress(job, row)
        # Simulate a stopped process after durable journal appends, before the
        # classification boundary can update the transcript and translation.
        journal = self.engine.jobs.directory(job['id']) / '05-voice' / 'segment-progress.jsonl'
        self.assertTrue(journal.is_file())
        reloaded = self.engine.jobs.load(job['id'])
        self.failure = AssertionError('Replayed classifications must not load a model')
        self.engine.ensure_voice_assignments(reloaded)
        for artifact in ('transcript', 'translation'):
            stored = json.loads(Path(reloaded['artifacts'][artifact]).read_text(encoding='utf-8'))
            self.assertEqual([row.get('voice_gender') for row in stored['segments']], ['male', 'female'])
        self.assertFalse(journal.exists())
        self.assertEqual(self.classifications, [])

    def test_imported_wav_is_preserved_until_its_effective_voice_is_changed(self):
        done = self.run_project(self.create())
        imported = self.root / "manual.wav"
        tone(imported, .2)
        manual = self.engine.dispatch({"action": "import_artifact", "job_id": done["id"], "stage": "synthesize", "segment_id": "0", "path": str(imported)})
        self.assertNotIn("voice_used", manual["segments"][0])
        manual_path = manual["segments"][0]["audio_path"]
        changed = self.engine.dispatch({"action": "update_project", "job_id": done["id"], "options": {"female_voice": "female-two"}})
        changed = self.run_project(changed)
        self.assertTrue(changed["segments"][0]["audio_manual"])
        self.assertEqual(changed["segments"][0]["audio_path"], manual_path)
        changed = self.engine.dispatch({"action": "update_project", "job_id": done["id"], "voice_overrides": {"0": "female"}})
        self.assertFalse(changed["segments"][0]["audio_manual"])
        changed = self.run_project(changed)
        self.assertNotEqual(changed["segments"][0]["audio_path"], manual_path)
        self.assertEqual(changed["segments"][0]["voice_used"], "female-two")

    def test_imported_metadata_rejects_invalid_labels_and_confidences(self):
        base = {"id": "1", "text": "Hello", "start": 0, "end": .5}
        for invalid in ({"voice_gender": "invalid"}, {"voice_gender_override": "invalid"},
                        {"voice_gender_confidence": float("nan")}, {"voice_gender_confidence": 2},
                        {"voice_gender_confidence": True}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.engine.validate_segments([dict(base, **invalid)], 1)


if __name__ == "__main__":
    unittest.main()
