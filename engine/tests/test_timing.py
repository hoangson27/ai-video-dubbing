import copy
import json
import unittest
from unittest.mock import patch

import test_projects
from dubbing.pipeline import Cancelled, Paused


class Clock:
    def __init__(self):
        self.wall = 1000.0
        self.mono = 10.0

    def advance(self, seconds, *, wall=None):
        self.mono += seconds
        self.wall += seconds if wall is None else wall


class ProcessingTimingTests(unittest.TestCase):
    def setUp(self):
        fixture = test_projects.ProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.engine = fixture.engine
        self.clock = Clock()

    def create(self):
        return self.fixture.create(new_project=True)

    def timing_clock(self):
        return patch.multiple('dubbing.timing', monotonic=lambda: self.clock.mono, wall_time=lambda: self.clock.wall)

    def stage_clock(self):
        original = self.engine.run_one

        def run_one(*args, **kwargs):
            self.clock.advance(1)
            return original(*args, **kwargs)

        return patch.object(self.engine, 'run_one', side_effect=run_one)

    def lifecycle_clock(self):
        original_initialize = self.engine.initialize_workflow
        original_clean = self.engine.jobs.clean

        def initialize(*args, **kwargs):
            self.clock.advance(.25)
            return original_initialize(*args, **kwargs)

        def clean(*args, **kwargs):
            self.clock.advance(.5)
            return original_clean(*args, **kwargs)

        return (patch.object(self.engine, 'initialize_workflow', side_effect=initialize),
                patch.object(self.engine.jobs, 'clean', side_effect=clean))

    def test_completed_run_has_persisted_whole_video_timing(self):
        project = self.create()
        self.assertNotIn('timing', project, 'Creating a project is not processing it.')
        done = self.engine.dispatch({'action': 'run', 'job_id': project['id']})
        self.assertIn('timing', done, 'An entire processing run must carry its recorded duration.')
        self.assertEqual(done['timing']['status'], 'completed')
        self.assertEqual(done['timing'], self.engine.jobs.load(project['id'])['timing'])
        self.assertIsNone(done['timing']['active_since'])

    def test_all_stages_initialization_and_cleanup_are_included_once(self):
        project = self.create()
        initialize, clean = self.lifecycle_clock()
        with self.timing_clock(), initialize, clean, self.stage_clock():
            done = self.engine.dispatch({'action': 'run', 'job_id': project['id']})
        timer = done['timing']
        self.assertEqual(timer['elapsed_ms'], 7750)
        self.assertEqual(timer['run_elapsed_ms'], 7750)
        self.assertEqual(timer['started_at'], 1000)
        self.assertEqual(timer['run_started_at'], 1000)
        self.assertEqual(timer['finished_at'], 1007.75)
        self.assertEqual(timer['run_count'], 1)
        events = [event['data'] for event in self.fixture.events if event['type'] == 'project' and event['data'].get('timing')]
        self.assertEqual(events[0]['timing']['status'], 'running')
        self.assertEqual(events[0]['timing']['elapsed_ms'], 0)
        self.assertEqual(events[0]['timing']['active_since'], 1000)
        self.assertEqual(events[-1]['timing'], timer)

    def test_pausing_and_resuming_excludes_idle_time_and_preserves_first_start(self):
        project = self.create()
        initialize, clean = self.lifecycle_clock()

        def pause(*_args, **_kwargs):
            self.clock.advance(2)
            raise Paused('paused')

        with self.timing_clock(), initialize, clean:
            with patch.object(self.engine, 'run', side_effect=pause):
                paused = self.engine.dispatch({'action': 'run', 'job_id': project['id']})
            self.assertEqual(paused['timing']['elapsed_ms'], 2750)
            self.assertEqual(paused['timing']['status'], 'paused')
            self.clock.advance(120)
            with self.stage_clock():
                done = self.engine.dispatch({'action': 'run', 'job_id': project['id']})
        timer = done['timing']
        self.assertEqual(timer['elapsed_ms'], 10500)
        self.assertEqual(timer['run_elapsed_ms'], 7750)
        self.assertEqual(timer['run_started_at'], 1122.75)
        self.assertEqual(timer['started_at'], 1000)
        self.assertEqual(timer['run_count'], 2)

    def test_failure_and_cancellation_finalize_the_run_and_keep_the_error(self):
        for error, status in ((RuntimeError('original inference failure'), 'failed'), (Cancelled('cancelled'), 'cancelled')):
            with self.subTest(status=status):
                project = self.create()

                def fail(*_args, **_kwargs):
                    self.clock.advance(3)
                    raise error

                initialize, clean = self.lifecycle_clock()
                with self.timing_clock(), initialize, clean, patch.object(self.engine, 'run', side_effect=fail):
                    with self.assertRaisesRegex(type(error), str(error)):
                        self.engine.dispatch({'action': 'run', 'job_id': project['id']})
                timer = self.engine.jobs.load(project['id'])['timing']
                self.assertEqual(timer['status'], status)
                self.assertEqual(timer['elapsed_ms'], 3750)
                self.assertIsNone(timer['active_since'])

    def test_initialization_failure_is_timed_and_does_not_leave_a_live_clock(self):
        project = self.create()

        def fail(*_args, **_kwargs):
            self.clock.advance(1.25)
            raise ValueError('legacy source could not be prepared')

        with self.timing_clock(), patch.object(self.engine, 'initialize_workflow', side_effect=fail):
            with self.assertRaisesRegex(ValueError, 'legacy source'):
                self.engine.dispatch({'action': 'run', 'job_id': project['id']})
        saved = self.engine.jobs.load(project['id'])
        self.assertEqual(saved['timing']['run_elapsed_ms'], 1250)
        self.assertEqual(saved['timing']['status'], 'failed')
        self.assertIsNone(saved['timing']['active_since'])
        self.assertIsNone(self.engine.job)

    def test_reads_edits_imports_and_single_sentence_regeneration_do_not_add_time(self):
        project = self.create()
        with self.timing_clock(), self.stage_clock():
            done = self.engine.dispatch({'action': 'run', 'job_id': project['id']})
        before = copy.deepcopy(done['timing'])
        self.clock.advance(300)
        with self.timing_clock():
            read = self.engine.dispatch({'action': 'get_job', 'job_id': project['id']})
            listed = self.engine.dispatch({'action': 'list_jobs'})
            edited = self.engine.dispatch({'action': 'update_project', 'job_id': project['id'], 'mode': 'manual'})
            sentence = self.engine.dispatch({'action': 'regenerate_segment', 'job_id': project['id'], 'segment_id': '0'})
            translation = self.fixture.root / 'replacement-translation.json'
            translation.write_text(json.dumps([{'id': item['id'], 'translation': item['translation']} for item in sentence['segments']]), encoding='utf-8')
            imported = self.engine.dispatch({'action': 'import_artifact', 'job_id': project['id'], 'stage': 'translate', 'path': str(translation)})
        self.assertEqual(read['timing'], before)
        self.assertEqual(listed[0]['timing'], before)
        self.assertEqual(edited['timing'], before)
        self.assertEqual(sentence['timing'], before)
        self.assertEqual(imported['timing'], before)

    def test_manual_stage_and_export_have_separate_run_durations(self):
        project = self.create()
        with self.timing_clock(), self.stage_clock():
            stage = self.engine.dispatch({'action': 'run_stage', 'job_id': project['id'], 'stage': 'probe'})
            self.assertEqual(stage['timing']['elapsed_ms'], 1000)
            done = self.engine.dispatch({'action': 'run', 'job_id': project['id']})
            self.assertEqual(done['timing']['elapsed_ms'], 8000)
            before = copy.deepcopy(done['timing'])
            self.clock.advance(60)
            with patch.object(self.engine, 'export', side_effect=lambda *_args, **_kwargs: self.clock.advance(2)):
                exported = self.engine.dispatch({'action': 'export', 'job_id': project['id']})
        self.assertEqual(exported['timing']['elapsed_ms'], before['elapsed_ms'] + 2000)
        self.assertEqual(exported['timing']['run_elapsed_ms'], 2000)
        self.assertEqual(exported['timing']['run_count'], 3)

    def test_wall_clock_changes_do_not_change_recorded_duration(self):
        project = self.create()

        def run(job, *_args, **_kwargs):
            self.clock.advance(5, wall=-100)
            job['status'] = 'completed'

        with self.timing_clock(), patch.object(self.engine, 'run', side_effect=run):
            done = self.engine.dispatch({'action': 'run', 'job_id': project['id']})
        self.assertEqual(done['timing']['elapsed_ms'], 5000)
        self.assertEqual(done['timing']['run_elapsed_ms'], 5000)

    def test_recovery_freezes_stale_running_snapshot_and_keeps_a_sticky_warning(self):
        project = self.create()
        job = self.engine.jobs.load(project['id'])
        job.update(status='running', timing={
            'started_at': 800, 'finished_at': None, 'elapsed_ms': 4500, 'active_since': 900,
            'run_started_at': 895, 'run_elapsed_ms': 2500, 'run_count': 2, 'status': 'running', 'interrupted': False,
        })
        self.engine.jobs.save(job)
        self.clock.advance(10000)
        with self.timing_clock():
            read = self.engine.dispatch({'action': 'get_job', 'job_id': project['id']})
            self.assertEqual(read['timing']['status'], 'running', 'Read-only access must not recover or mutate a live worker.')
            edited = self.engine.dispatch({'action': 'update_project', 'job_id': project['id'], 'mode': 'manual'})
            self.assertEqual(edited['timing']['elapsed_ms'], 4500)
            self.assertEqual(edited['timing']['run_elapsed_ms'], 2500)
            self.assertEqual(edited['timing']['status'], 'interrupted')
            self.assertTrue(edited['timing']['interrupted'])
            self.assertIsNone(edited['timing']['active_since'])
            with self.stage_clock():
                resumed = self.engine.dispatch({'action': 'run_stage', 'job_id': project['id'], 'stage': 'probe'})
        self.assertEqual(resumed['timing']['elapsed_ms'], 5500)
        self.assertEqual(resumed['timing']['started_at'], 800)
        self.assertEqual(resumed['timing']['run_count'], 3)
        self.assertTrue(resumed['timing']['interrupted'])

    def test_recovery_also_freezes_a_snapshot_saved_after_last_stage_completed(self):
        project = self.create()
        job = self.engine.jobs.load(project['id'])
        job.update(status='completed', timing={
            'started_at': 800, 'finished_at': None, 'elapsed_ms': 4500, 'active_since': 900,
            'run_started_at': 895, 'run_elapsed_ms': 2500, 'run_count': 1, 'status': 'running', 'interrupted': False,
        })
        self.engine.jobs.recover(job)
        self.assertEqual(job['status'], 'completed')
        self.assertEqual(job['timing']['status'], 'interrupted')
        self.assertEqual(job['timing']['elapsed_ms'], 4500)
        self.assertEqual(job['timing']['finished_at'], 900)

    def test_cleanup_failure_is_timed_without_hiding_the_processing_error(self):
        project = self.create()

        def fail(*_args, **_kwargs):
            self.clock.advance(2)
            raise RuntimeError('first inference failure')

        def cleanup(*_args, **_kwargs):
            self.clock.advance(1)
            raise OSError('secondary cleanup failure')

        with self.timing_clock(), patch.object(self.engine, 'run', side_effect=fail), patch.object(self.engine.jobs, 'clean', side_effect=cleanup):
            with self.assertRaisesRegex(RuntimeError, 'first inference failure'):
                self.engine.dispatch({'action': 'run', 'job_id': project['id']})
        timer = self.engine.jobs.load(project['id'])['timing']
        self.assertEqual(timer['elapsed_ms'], 3000)
        self.assertEqual(timer['status'], 'failed')


if __name__ == '__main__':
    unittest.main()
