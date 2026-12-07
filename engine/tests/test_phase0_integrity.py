"""Phase 0 safety contracts for automatic repair and project recovery."""

import copy
import unittest
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import providers
from dubbing.manual_audio import manual_take_status, select_manual_take
from dubbing.pipeline import Cancelled
from dubbing.source_repair import repair_source_warnings
from dubbing.spoken import spoken_input
from test_source_repair import recognized


class Phase0IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_projects.ProjectTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine
        identity = self.fixture.create(new_project=True)["id"]
        self.engine.dispatch({"action": "run", "job_id": identity})
        self.job = self.engine.jobs.load(identity)
        self.identity = identity

    def enable_automatic(self):
        self.job["options"].update(auto_resolve_warnings=True, fit_speech_to_cues=True)

    def resolve(self):
        return self.engine.dispatch({"action": "resolve_warnings", "job_id": self.identity})

    def test_translate_preserves_manual_generation_warning(self):
        row = self.job["segments"][0]
        warning = "Phản hồi trước chưa hoàn tất."
        row.update(translation="Đã sửa nội dung.", translation_manual=True, translation_generation_issue=warning)
        self.engine.jobs.save(self.job)
        result = self.engine.dispatch({"action": "run_stage", "job_id": self.identity,
                                       "stage": "translate", "force": True})
        saved = result["segments"][0]
        self.assertEqual(saved["translation"], "Đã sửa nội dung.")
        self.assertIs(saved["translation_manual"], True)
        self.assertEqual(saved["translation_generation_issue"], warning)

    def test_automatic_warning_resolution_must_keep_manual_generation_text(self):
        self.enable_automatic()
        row = self.job["segments"][0]
        row.update(translation="Đã sửa nội dung.", translation_manual=True,
                   translation_generation_issue="Phản hồi trước chưa hoàn tất.")
        self.engine.jobs.save(self.job)
        saved = self.resolve()
        self.assertEqual((saved["segments"][0]["translation"], saved["segments"][0]["translation_manual"]),
                         ("Đã sửa nội dung.", True))
        self.assertTrue(any(issue["segment_id"] == row["id"] and issue["status"] == "unresolved"
                            for issue in saved["warning_resolution"]["items"]))

    def test_source_repair_must_not_replace_manually_edited_source(self):
        row = self.job["segments"][0]
        row.update(text="Edited source.", source_manual=True, asr_warning="Uncertain source")
        self.engine.jobs.save(self.job)
        response = recognized("Different words.", [("Different", .05, .2), (" words.", .21, .35)])
        with patch.object(providers, "transcribe", return_value=response):
            outcomes = repair_source_warnings(self.engine, self.job, [{"segment_id": row["id"], "code": "source_asr"}])
        self.assertEqual(self.engine.jobs.load(self.identity)["segments"][0]["text"], "Edited source.")
        self.assertEqual(outcomes[0]["status"], "unresolved")

    def test_unmapped_resegment_preserves_manual_draft_and_ids(self):
        first, second = self.job["segments"]
        first.update(text="Add sugar", start=.05, end=.6, source_manual=True)
        second.update(text="Add sugar and stir", start=.1, end=.85, translation_manual=True)
        for row, other in [(first, second), (second, first)]:
            row["asr_metadata"] = {"boundary_alternatives": [
                {key: other[key] for key in ("text", "start", "end")},
            ]}
        before = copy.deepcopy(self.job["segments"])
        response = recognized("Add sugar and stir", [("Add sugar and stir", .13, .7)])
        with patch.object(providers, "transcribe", return_value=response):
            outcomes = repair_source_warnings(self.engine, self.job, [{"segment_id": first["id"],
                                                                      "code": "source_overlap"}])
        self.assertEqual(outcomes[0]["status"], "unresolved")
        self.assertEqual(self.job["segments"], before)

    def test_resolve_keeps_selected_confirmed_manual_take(self):
        self.enable_automatic()
        row = self.job["segments"][0]
        path = Path(row["audio_path"])
        original = path.read_bytes()
        select_manual_take(row, self.job["options"], path, spoken_input(row, self.job["options"]))
        self.engine.measure_segment_audio(row)
        row.update(translation_manual=True, translation_generation_issue='Cần rà soát bản dịch.')
        before = copy.deepcopy(row['manual_takes'])
        self.assertEqual(manual_take_status(row, self.job["options"]), "confirmed")
        self.engine.jobs.save(self.job)
        saved = self.resolve()
        selected = saved["segments"][0]
        self.assertEqual(manual_take_status(selected, saved["options"]), "confirmed")
        self.assertEqual(Path(selected["audio_path"]), path)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(selected['manual_takes'], before)
        self.assertTrue(selected['translation_manual'])

    def test_mixed_bulk_repair_requires_explicit_replacement_of_manual_translation(self):
        manual, automatic = self.job['segments']
        manual.update(translation='Bản dịch đã chỉnh.', translation_manual=True)
        automatic['translation_generation_issue'] = 'Kết quả model bị cắt.'
        self.engine.jobs.save(self.job)
        before = self.fixture.calls['translate']
        with self.assertRaisesRegex(ValueError, 'thay thế từng đoạn'):
            self.engine.dispatch({'action': 'repair_translations', 'job_id': self.identity,
                                  'segment_ids': [manual['id'], automatic['id']]})
        self.assertEqual(self.fixture.calls['translate'], before)
        done = self.engine.dispatch({'action': 'retranslate_segment', 'job_id': self.identity,
                                     'segment_id': manual['id']})
        self.assertEqual(done['segments'][0]['translation'], 'Việt 0')
        self.assertFalse(done['segments'][0]['translation_manual'])
        self.assertEqual(done['segments'][0]['edits'][-1]['kind'], 'retranslate_segment')
        self.assertEqual(done['segments'][1]['translation_generation_issue'], 'Kết quả model bị cắt.')

    def test_late_translation_is_rejected_in_single_and_selected_repair(self):
        cue_id = self.job['segments'][0]['id']
        for bulk in (False, True):
            with self.subTest(bulk=bulk):
                job = copy.deepcopy(self.job)

                def late(*args, on_batch, **kwargs):
                    job['revision'] += 1
                    job['segments'][0].update(translation='Bản dịch vừa chỉnh.', translation_manual=True)
                    on_batch({cue_id: 'Phản hồi đến muộn.'})

                with patch.object(providers.OllamaTranslator, 'translate', side_effect=late):
                    with self.assertRaisesRegex(ValueError, 'đầu vào đã thay đổi'):
                        if bulk:
                            self.engine.repair_translations(job, {'segment_ids': [cue_id]})
                        else:
                            self.engine.segment_action(job, {'action': 'retranslate_segment',
                                                             'segment_id': cue_id}, automatic=True)
                self.assertEqual(job['segments'][0]['translation'], 'Bản dịch vừa chỉnh.')
                self.assertTrue(job['segments'][0]['translation_manual'])

    def test_manual_source_does_not_prevent_automatic_translation_repair(self):
        self.enable_automatic()
        row = self.job['segments'][0]
        row.update(text='Edited source.', source_manual=True, asr_warning='Uncertain source',
                   translation_generation_issue='Kết quả model bị cắt.')
        self.engine.jobs.save(self.job)
        done = self.resolve()
        saved = done['segments'][0]
        self.assertEqual((saved['text'], saved['translation']), ('Edited source.', 'Việt 0'))
        self.assertTrue(saved['source_manual'])
        self.assertFalse(saved['translation_manual'])

    def test_protected_warning_survives_reopen_and_does_not_consume_attempts(self):
        self.enable_automatic()
        row = self.job['segments'][0]
        row.update(source_manual=True, translation_manual=True, asr_warning='Uncertain source',
                   translation_generation_issue='Kết quả model bị cắt.')
        self.engine.jobs.save(self.job)
        before = self.fixture.calls['translate']
        for _ in range(2):
            self.resolve()
            reopened = self.engine.dispatch({'action': 'get_job', 'job_id': self.identity})
            state = reopened['warning_resolution']
            self.assertEqual(state['state'], 'needs_review')
            self.assertEqual(state['attempts'], {})
            self.assertEqual({item['code'] for item in state['items'] if item['status'] == 'unresolved'},
                             {'source_asr', 'translation_generation'})
            self.assertTrue(reopened['segments'][0]['source_manual'])
            self.assertTrue(reopened['segments'][0]['translation_manual'])
        self.assertEqual(self.fixture.calls['translate'], before)

    def test_pause_after_automatic_cue_preserves_manual_cue_and_review_on_resume(self):
        self.enable_automatic()
        manual, automatic = self.job['segments']
        manual.update(translation='Bản dịch đã chỉnh.', translation_manual=True,
                      translation_generation_issue='Kết quả cần rà soát.')
        automatic.update(translation='Bản dịch cần sửa.', translation_generation_issue='Kết quả model bị cắt.')
        self.engine.jobs.save(self.job)
        marker = self.fixture.root / 'pause-manual-mixed'
        original_send = self.engine.send

        def capture(event):
            original_send(event)
            if event['type'] == 'project' and event['data']['segments'][1]['translation'] == 'Việt 1':
                marker.touch()

        self.engine.pause_path = marker
        self.engine.send = capture
        self.assertEqual(self.resolve()['status'], 'paused')
        self.engine.send = original_send
        marker.unlink()
        saved = self.engine.dispatch({'action': 'get_job', 'job_id': self.identity})
        self.assertEqual(saved['segments'][0]['translation'], 'Bản dịch đã chỉnh.')
        self.assertEqual(saved['segments'][1]['translation'], 'Việt 1')
        calls = self.fixture.calls['translate']
        resumed = self.engine.dispatch({'action': 'run_stage', 'job_id': self.identity, 'stage': 'synthesize'})
        self.assertEqual(self.fixture.calls['translate'], calls)
        self.assertTrue(resumed['segments'][0]['translation_manual'])
        self.assertTrue(any(item['segment_id'] == manual['id'] and item['status'] == 'unresolved'
                            for item in resumed['warning_resolution']['items']))

    def interrupt_after_first_repair(self, cancel):
        self.enable_automatic()
        for row in self.job["segments"]:
            row.update(translation="Câu cần rà soát.", translation_generation_issue="Kết quả model bị cắt.")
        self.engine.jobs.save(self.job)
        first_id, second_id = [row["id"] for row in self.job["segments"]]
        marker = self.fixture.root / ("cancel" if cancel else "pause")
        old_send = self.engine.send

        def receive(event):
            old_send(event)
            if event["type"] == "project" and event["data"]["segments"][0]["translation"] == "Việt 0":
                marker.touch()

        self.engine.send = receive
        if cancel:
            self.engine.cancel_path = marker
            with self.assertRaises(Cancelled):
                self.resolve()
        else:
            self.engine.pause_path = marker
            self.assertEqual(self.resolve()["status"], "paused")
        stopped = self.engine.jobs.load(self.identity)
        self.assertEqual([row["translation"] for row in stopped["segments"]], ["Việt 0", "Câu cần rà soát."])
        attempts = stopped["warning_resolution"]["attempts"]
        self.assertEqual(attempts[f"translation:{first_id}"]["count"], 1)
        self.assertNotIn(f"translation:{second_id}", attempts)
        self.engine.send = old_send
        marker.unlink()
        before = self.fixture.calls["translate"]
        resumed = self.engine.dispatch({"action": "run_stage", "job_id": self.identity, "stage": "synthesize"})
        self.assertEqual([row["translation"] for row in resumed["segments"]], ["Việt 0", "Việt 1"])
        self.assertEqual(self.fixture.calls["translate"] - before, 1)

    def test_pause_resume_reuses_committed_repair(self):
        self.interrupt_after_first_repair(cancel=False)

    def test_cancel_resume_reuses_committed_repair(self):
        self.interrupt_after_first_repair(cancel=True)
