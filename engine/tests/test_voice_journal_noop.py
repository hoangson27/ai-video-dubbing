"""Voice checkpoint optimization covered through the synthesize and replay paths."""

import errno
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import test_projects
from dubbing import perf_trace, providers
from dubbing.jobs import Jobs, read_json
from dubbing.pipeline import Cancelled, job_options
from dubbing.spoken import SPOKEN_TEXT_VERSION, spoken_input
from test_workflow import tone


class VoiceJournalNoopTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_projects.ProjectTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine
        self.jobs = self.engine.jobs
        selector = patch.dict(os.environ, {'AIVD_VOICE_JOURNAL_NOOP_SKIP': '1'})
        selector.start()
        self.addCleanup(selector.stop)
        options = job_options({'source_language': 'vi', 'voice': 'Hải Đăng', 'auto_resolve_warnings': False})
        self.job = self.jobs.create(self.fixture.source, options, new_project=True)
        self.job['metadata'] = {'duration': 8.0}
        self.folder = self.jobs.directory(self.job['id'])
        self.journal = self.folder / '05-voice' / 'segment-progress.jsonl'
        self.manifest = self.folder / 'project.json'
        signature = self.engine.tts_key()
        for number in range(4):
            text = f'Mời bạn vào phòng {number}.'
            path = self.folder / '05-voice' / f'take-{number}.wav'
            tone(path, .2)
            row = dict(id=str(number), text=text, translation=text, start=number*2., end=number*2.+1.,
                       audio_path=str(path), audio_manual=False, voice_used=options['voice'], warning=None,
                       spoken_text=text, spoken_text_version=SPOKEN_TEXT_VERSION)
            row['audio_key'] = self.engine.segment_audio_key(row, options, signature)
            self.engine.measure_segment_audio(row)
            self.job['segments'].append(row)
        self.job['stages']['synthesize'].update(status='ready', completed=4, total=4)
        self.engine.preflight_speech(self.job)
        self.jobs.save(self.job)

    def run_pass(self):
        trace = perf_trace.Trace()
        with perf_trace.capture(trace):
            self.engine.stage_synthesize(self.job)
        return trace

    def test_full_warm_pass_keeps_validation_events_and_read_only_reopen(self):
        before = self.manifest.read_bytes()
        with patch.object(providers, 'VieNeuSpeech', side_effect=AssertionError('Warm path initialized TTS')):
            first = self.run_pass()
            self.job = self.jobs.load(self.job['id'])
            second = self.run_pass()
        for trace in (first, second):
            self.assertEqual(trace.counters['tts.reused_selected_wav'], 4)
            self.assertEqual(trace.spans['audio.measurement']['count'], 8)
            self.assertEqual(trace.counters['store.voice_journal_noop'], 4)
            self.assertEqual(trace.counters['store.voice_journal_committed'], 0)
        self.assertFalse(self.journal.exists())
        self.assertEqual(self.manifest.read_bytes(), before)
        progress = [event for event in self.fixture.events if event['type']=='progress']
        self.assertEqual([event['segment_id'] for event in progress], ['0','1','2','3']*2)
        with patch.dict(os.environ, {'AIVD_VOICE_JOURNAL_NOOP_SKIP': '0'}):
            rollback = self.run_pass()
        self.assertEqual(rollback.counters['store.voice_journal_committed'], 4)
        self.assertEqual(self.jobs.load(self.job['id'])['segments'], self.job['segments'])

    def test_missing_measurement_and_selected_take_must_be_durable_before_events(self):
        for change in ('measurement', 'selected-take'):
            with self.subTest(change=change):
                row = self.job['segments'][1]
                previous_wav = Path(row['audio_path'])
                if change == 'measurement':
                    row.pop('audio_measurement')
                    self.jobs.save(self.job)
                else:
                    selected = previous_wav.with_name('replacement.wav')
                    selected.write_bytes(previous_wav.read_bytes())
                    row['audio_path'] = str(selected)
                observed = []

                def emit(event):
                    if event['type']=='progress' and event['segment_id'] != '0':
                        replay = Jobs(self.fixture.root).load(self.job['id'])
                        observed.append((replay['segments'][1]['audio_path'], replay['segments'][1]['audio_measurement'],
                                         replay['stages']['synthesize']['completed']))

                with patch.object(self.engine, 'send', side_effect=emit):
                    trace = self.run_pass()
                self.assertEqual(trace.counters['store.voice_journal_noop'], 1)
                self.assertEqual(trace.counters['store.voice_journal_committed'], 3)
                self.assertEqual(observed, [(row['audio_path'], row['audio_measurement'], number) for number in (2,3,4)])
                self.jobs.save(self.job)

    def test_mismatched_revision_or_incomplete_saved_progress_disallows_skip(self):
        self.job['revision'] += 1
        self.assertIsNone(self.jobs.voice_validation_snapshot(self.job))
        trace = self.run_pass()
        self.assertEqual(trace.counters['store.voice_journal_committed'], 4)
        self.job['stages']['synthesize']['completed'] = 3
        self.jobs.save(self.job)
        self.assertIsNone(self.jobs.voice_validation_snapshot(self.job))
        trace = self.run_pass()
        self.assertEqual(trace.counters['store.voice_journal_committed'], 4)

    def test_one_missing_or_invalid_selected_wav_cannot_skip_required_write(self):
        for damage in ('missing', 'header', 'tampered'):
            with self.subTest(damage=damage):
                row = self.job['segments'][2]
                original = Path(row['audio_path'])
                if damage == 'missing':
                    original.unlink()
                elif damage == 'header':
                    original.write_bytes(b'RIFF truncated data')
                else:
                    tone(original, .4)
                # A valid shared entry from the previous pass may supply the
                # replacement. Remove that entry so this case exercises one inference.
                cache = self.engine.speech_cache / f'tts-{row["audio_key"]}.wav'
                cache.unlink(missing_ok=True)
                trace = self.run_pass()
                self.assertEqual(trace.counters['store.voice_journal_noop'], 2)
                self.assertEqual(trace.counters['store.voice_journal_committed'], 2)
                self.assertTrue(Path(row['audio_path']).is_file())
                self.assertEqual(self.jobs.load(self.job['id'])['segments'][2], row)
                self.jobs.save(self.job)
        self.assertEqual(self.fixture.calls['tts'], 3)

    def test_confirmed_manual_take_keeps_audio_and_flags_without_journal(self):
        from dubbing.manual_audio import select_manual_take

        row = self.job['segments'][2]
        audio = Path(row['audio_path'])
        row.update(source_manual=True, translation_manual=True)
        select_manual_take(row, self.job['options'], audio, spoken_input(row, self.job['options']))
        self.engine.measure_segment_audio(row)
        self.engine.preflight_speech(self.job)
        self.jobs.save(self.job)
        before = audio.read_bytes(), self.manifest.read_bytes()
        trace = self.run_pass()
        self.assertEqual(trace.counters['store.voice_journal_noop'], 4)
        self.assertFalse(self.journal.exists())
        self.assertEqual((audio.read_bytes(), self.manifest.read_bytes()), before)

    def test_voice_speed_and_spoken_change_rebuild_even_with_wrong_shared_receipt(self):
        self.job['options'].update(voice='Mai Anh', speed=1.1)
        self.job['segments'][1]['translation'] = 'Xin hãy đóng cửa.'
        row = self.job['segments'][1]
        key = self.engine.segment_audio_key(row, self.job['options'], self.engine.tts_key())
        self.engine.speech_cache.mkdir(parents=True)
        cache = self.engine.speech_cache / f'tts-{key}.wav'
        tone(cache, .5)
        self.engine.record_audio_cache(cache, 'wrong-key')
        self.jobs.save(self.job)
        trace = self.run_pass()
        self.assertEqual(trace.counters['store.voice_journal_noop'], 0)
        self.assertEqual(trace.counters['store.voice_journal_committed'], 4)
        self.assertEqual(self.fixture.calls['tts'], 4)
        saved = self.jobs.load(self.job['id'])['segments'][1]
        self.assertEqual((saved['voice_used'], saved['spoken_text'], saved['audio_key']),
                         ('Mai Anh', 'Xin hãy đóng cửa.', key))
        self.assertNotEqual(saved['audio_duration_frames'], round(.5*48000))

    def test_partial_write_and_windows_lock_leave_prior_record_recoverable(self):
        self.jobs.save_segment_progress(self.job, self.job['segments'][0])
        before = self.journal.read_bytes()
        original_open = Path.open

        class TornWrite:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *_):
                self.stream.close()

            def __getattr__(self, name):
                return getattr(self.stream, name)

            def write(self, data):
                self.stream.write(data[:len(data)//2])
                raise OSError(errno.ENOSPC, 'torn append')

        def fail_open(path, mode='r', *args, **kwargs):
            if path == self.journal and mode == 'a+b':
                return TornWrite(original_open(path, mode, *args, **kwargs))
            return original_open(path, mode, *args, **kwargs)

        self.job['segments'][1]['warning'] = 'test unwritten warning'
        with patch.object(Path, 'open', fail_open), self.assertRaisesRegex(OSError, 'torn append'):
            self.jobs.save_segment_progress(self.job, self.job['segments'][1])
        torn = self.journal.read_bytes()
        self.assertTrue(torn.startswith(before))
        self.assertFalse(torn.endswith(b'\n'))
        self.assertIsNone(self.jobs.load(self.job['id'])['segments'][1]['warning'])
        self.assertIsNone(self.jobs.voice_validation_snapshot(self.job))

        deny = PermissionError(errno.EACCES, 'sharing violation')
        deny.winerror = 32

        def locked(path, mode='r', *args, **kwargs):
            if path == self.journal and mode == 'a+b':
                raise deny
            return original_open(path, mode, *args, **kwargs)

        with patch.object(Path, 'open', locked), self.assertRaises(PermissionError) as rejected:
            self.jobs.save_segment_progress(self.job, self.job['segments'][1])
        self.assertIs(rejected.exception, deny)
        self.assertEqual(self.journal.read_bytes(), torn)
        self.jobs.save_segment_progress(self.job, self.job['segments'][1])
        self.assertEqual(self.jobs.load(self.job['id'])['segments'][1]['warning'], 'test unwritten warning')

    def test_fsync_failure_never_confirms_commit_and_existing_journal_blocks_skip(self):
        self.jobs.save_segment_progress(self.job, self.job['segments'][0])
        trace = perf_trace.Trace()
        error = OSError(errno.ENOSPC, 'disk full during sync')
        with perf_trace.capture(trace), patch('dubbing.jobs.os.fsync', side_effect=error):
            with self.assertRaises(OSError) as raised:
                self.jobs.save_segment_progress(self.job, self.job['segments'][1])
        self.assertIs(raised.exception, error)
        self.assertEqual(trace.counters['store.voice_journal_committed'], 0)
        self.assertEqual(trace.spans['store.voice_journal_fsync']['count'], 1)
        self.assertIsNone(self.jobs.voice_validation_snapshot(self.job))
        retry = self.run_pass()
        self.assertEqual(retry.counters['store.voice_journal_committed'], 4)
        self.assertEqual(self.jobs.load(self.job['id'])['segments'], self.job['segments'])

    def test_cancel_after_skipped_cue_saves_checkpoint_and_retries_normally(self):
        cancel = self.fixture.root / 'cancel'
        previous = self.jobs.load(self.job['id'])['segments']
        self.engine.cancel_path = cancel

        def emit(event):
            if event['type'] == 'progress' and event['stage'] == 'synthesize':
                self.assertEqual(event['segment_id'], '0')
                cancel.touch()

        trace = perf_trace.Trace()
        with perf_trace.capture(trace), patch.object(self.engine, 'send', side_effect=emit):
            with self.assertRaises(Cancelled), self.engine.working(self.job, timed=True):
                self.engine.stage_synthesize(self.job)
        self.assertEqual(trace.counters['store.voice_journal_noop'], 1)
        self.assertEqual(trace.counters['store.voice_journal_committed'], 0)
        cancel.unlink()
        self.job = self.jobs.load(self.job['id'])
        self.assertEqual(self.job['status'], 'cancelled')
        self.assertEqual(self.job['stages']['synthesize']['completed'], 1)
        self.assertEqual(self.job['segments'], previous)
        resumed = self.run_pass()
        self.assertEqual(resumed.counters['store.voice_journal_committed'], 4)
        self.assertEqual(self.jobs.load(self.job['id'])['stages']['synthesize']['completed'], 4)

    def test_actual_worker_exit_after_sync_replays_and_partial_tail_never_proves_noop(self):
        child = """
import os, sys
from pathlib import Path
from unittest.mock import patch
from dubbing import perf_trace
from dubbing.jobs import Jobs, exclusive
root, identity, kill_at = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
with exclusive(root):
    jobs = Jobs(root)
    job = jobs.load(identity)
    if kill_at == 'before':
        os._exit(61)
    job['segments'][1]['voice_used'] = 'Committed test voice'
    if kill_at == 'before-flush':
        real_span = perf_trace.span
        def span(name):
            if name == 'store.voice_journal_flush':
                os._exit(63)
            return real_span(name)
        with patch('dubbing.jobs.perf_trace.span', side_effect=span):
            jobs.save_segment_progress(job, job['segments'][1])
    real_sync = os.fsync
    def sync(fd):
        real_sync(fd)
        os._exit(62)
    with patch('dubbing.jobs.os.fsync', side_effect=sync):
        jobs.save_segment_progress(job, job['segments'][1])
"""
        for kill_at, code in (('before',61), ('before-flush',63), ('after',62)):
            result = subprocess.run([sys.executable,'-X','utf8','-B','-c',child,str(self.fixture.root),self.job['id'],kill_at],
                                    cwd=Path(__file__).resolve().parents[1], capture_output=True, check=False, timeout=30)
            self.assertEqual(result.returncode, code, result.stderr)
            if kill_at != 'after':
                self.assertEqual(self.jobs.load(self.job['id'])['segments'][1]['voice_used'], self.job['options']['voice'])
        self.assertEqual(self.jobs.load(self.job['id'])['segments'][1]['voice_used'], 'Committed test voice')
        with self.journal.open('ab') as stream:
            stream.write(b'{"voice_used":"\xe1')
        tail = self.journal.read_bytes()
        self.assertIsNone(self.jobs.voice_validation_snapshot(self.job))
        self.assertEqual(self.journal.read_bytes(), tail)
        self.assertEqual(self.jobs.load(self.job['id'])['segments'][1]['voice_used'], 'Committed test voice')
        self.job = self.jobs.load(self.job['id'])
        trace = self.run_pass()
        self.assertEqual(trace.counters['store.voice_journal_committed'], 4)
        self.assertEqual(self.jobs.load(self.job['id'])['segments'][1]['voice_used'], self.job['options']['voice'])
        self.assertEqual(read_json(self.manifest)['stages']['synthesize']['completed'], 4)

    def test_snapshot_process_exit_keeps_duplicate_records_and_generation_safe(self):
        self.job['segments'][0]['warning'] = 'Committed warning'
        self.jobs.save_segment_progress(self.job, self.job['segments'][0])
        with self.journal.open('ab') as stream:
            stream.write(self.journal.read_bytes())
        old_generation = read_json(self.manifest)['_segment_snapshot']
        child = """
import os, sys
from pathlib import Path
from unittest.mock import patch
from dubbing.jobs import Jobs, exclusive
root, identity, kill_at = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
with exclusive(root):
    jobs = Jobs(root)
    job = jobs.load(identity)
    job['segments'][0]['warning'] = 'Snapshot warning'
    replace = Path.replace
    def stop(path, target):
        if kill_at == 'before':
            os._exit(64)
        replace(path, target)
        os._exit(65)
    with patch.object(Path, 'replace', stop):
        jobs.save(job)
"""
        for kill_at, code, warning in (('before', 64, 'Committed warning'), ('after', 65, 'Snapshot warning')):
            result = subprocess.run([sys.executable, '-X', 'utf8', '-B', '-c', child, str(self.fixture.root),
                                     self.job['id'], kill_at], cwd=Path(__file__).resolve().parents[1],
                                    capture_output=True, check=False, timeout=30)
            self.assertEqual(result.returncode, code, result.stderr)
            saved = self.jobs.load(self.job['id'])
            self.assertEqual(saved['segments'][0]['warning'], warning)
            self.assertEqual(saved['_segment_snapshot'] == old_generation, kill_at == 'before')
            self.assertTrue(self.journal.exists())
            self.assertIsNone(self.jobs.voice_validation_snapshot(saved))
