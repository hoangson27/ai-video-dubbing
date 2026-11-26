import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dubbing.jobs import Jobs, read_json


class VoiceJournalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        source = self.root / 'source.mp4'
        source.write_bytes(b'fixture')
        self.jobs = Jobs(self.root)
        self.job = self.jobs.create(source, {})
        self.folder = self.jobs.directory(self.job['id'])
        self.manifest = self.folder / 'project.json'
        self.journal = self.folder / '05-voice' / 'segment-progress.jsonl'
        self.job['segments'] = [{'id': '1', 'text': 'Raw', 'translation': 'Raw translation', 'start': 0, 'end': 1}]
        self.jobs.save(self.job)
        self.segment = self.job['segments'][0]
        self.segment.update(audio_path=str(self.folder / '05-voice' / 'take.wav'), audio_key='key',
                            audio_manual=False, voice_used='Voice', spoken_text='Spoken', spoken_text_version='v1')

    def test_small_checkpoint_replays_all_speech_fields_without_writing_manifest(self):
        before = self.manifest.read_bytes()
        self.jobs.save_segment_progress(self.job, self.segment)
        self.assertEqual(self.manifest.read_bytes(), before)
        encoded = self.journal.read_text(encoding='utf-8')
        self.assertNotIn(str(self.folder), encoded)
        loaded = self.jobs.load(self.job['id'])
        self.assertEqual(loaded['segments'], self.job['segments'])
        self.assertEqual(self.manifest.read_bytes(), before)
        self.assertEqual(self.journal.read_text(encoding='utf-8'), encoded)

    def test_partial_tail_is_ignored_on_read_and_repaired_before_next_append(self):
        self.jobs.save_segment_progress(self.job, self.segment)
        with self.journal.open('ab') as stream:
            stream.write(b'{"version":1,"partial":"\xe1')
        before = self.journal.read_bytes()
        self.assertEqual(self.jobs.load(self.job['id'])['segments'][0]['audio_key'], 'key')
        self.assertEqual(self.journal.read_bytes(), before)
        self.segment['audio_key'] = 'second'
        self.segment.pop('voice_used')
        self.jobs.save_segment_progress(self.job, self.segment)
        loaded = self.jobs.load(self.job['id'])['segments'][0]
        self.assertEqual(loaded['audio_key'], 'second')
        self.assertNotIn('voice_used', loaded)

    def test_locked_old_journal_cannot_override_new_snapshot_or_revision(self):
        self.jobs.save_segment_progress(self.job, self.segment)
        old = self.journal.read_bytes()
        self.segment['audio_key'] = 'snapshot'
        with patch.object(Path, 'unlink', side_effect=PermissionError('locked')):
            self.jobs.save(self.job)
        self.assertEqual(self.jobs.load(self.job['id'])['segments'][0]['audio_key'], 'snapshot')
        self.journal.write_bytes(old)
        self.job['revision'] += 1
        self.jobs.save(self.job)
        self.journal.write_bytes(old)
        self.assertEqual(self.jobs.load(self.job['id'])['segments'][0]['audio_key'], 'snapshot')

    def test_failed_snapshot_preserves_replay_and_periodic_snapshot_consolidates(self):
        self.jobs.save_segment_progress(self.job, self.segment)
        with patch('dubbing.jobs.write_json', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.jobs.save(self.job)
        self.assertEqual(self.jobs.load(self.job['id'])['segments'][0]['audio_key'], 'key')
        for index in range(49):
            self.segment['audio_key'] = f'key-{index}'
            self.jobs.save_segment_progress(self.job, self.segment)
        self.assertEqual(read_json(self.manifest)['segments'][0]['audio_key'], 'key-48')
        self.assertFalse(self.journal.exists())

    def test_rejects_path_escape_malformed_and_foreign_journal(self):
        for audio_path in (str(self.root / 'outside.wav'), '../outside.wav'):
            with self.subTest(path=audio_path):
                self.segment['audio_path'] = audio_path
                with self.assertRaises(ValueError):
                    self.jobs.save_segment_progress(self.job, self.segment)
        self.segment['audio_path'] = str(self.folder / '05-voice' / 'take.wav')
        self.jobs.save_segment_progress(self.job, self.segment)
        valid = self.journal.read_text(encoding='utf-8')
        for change in ({'job_id': 'f' * 32}, {'fields': {'audio_path': '../../escape.wav'}},
                       {'fields': {'text': 'forbidden source replacement'}}):
            with self.subTest(change=change):
                record = json.loads(valid)
                record.update(change)
                self.journal.write_text(json.dumps(record) + '\n', encoding='utf-8')
                with self.assertRaises(ValueError):
                    self.jobs.load(self.job['id'])

    def test_failed_append_keeps_previous_recoverable_record(self):
        self.jobs.save_segment_progress(self.job, self.segment)
        self.segment['audio_key'] = 'not saved'
        original = Path.open
        def fail_append(path, mode='r', *args, **kwargs):
            if path == self.journal and mode == 'a+b':
                raise OSError('append failed')
            return original(path, mode, *args, **kwargs)
        with patch.object(Path, 'open', fail_append):
            with self.assertRaises(OSError):
                self.jobs.save_segment_progress(self.job, self.segment)
        self.assertEqual(self.jobs.load(self.job['id'])['segments'][0]['audio_key'], 'key')

    def test_folder_picker_reopen_replays_unmerged_progress_before_snapshot(self):
        self.jobs.save_segment_progress(self.job, self.segment)
        reopened = self.jobs.open_project(self.folder)
        self.assertEqual(reopened['segments'][0].get('spoken_text'), 'Spoken')
        self.assertEqual(reopened['segments'][0].get('audio_key'), 'key')
        self.jobs.save(reopened)
        self.assertEqual(self.jobs.load(self.job['id'])['segments'][0]['audio_key'], 'key')


if __name__ == '__main__':
    unittest.main()
