import copy
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dubbing.jobs import Jobs, read_json, write_json
from dubbing.pipeline import Engine
from dubbing.review_summary import review_count

REPOSITORY = Path(__file__).resolve().parents[2]
CASES = json.loads((REPOSITORY / 'tests/fixtures/review-summary-cases.json').read_text(encoding='utf-8'))


class ProjectSummaryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        source = self.root / 'source.mp4'
        source.write_bytes(b'fixture')
        self.jobs = Jobs(self.root)
        self.job = self.jobs.create(source, {}, new_project=True)
        self.folder = self.jobs.directory(self.job['id'])
        self.manifest = self.folder / 'project.json'

    def save_cues(self, segments):
        self.job['segments'] = [dict(id=str(index), start=index, end=index + 1, **item)
                                for index, item in enumerate(segments)]
        self.jobs.save(self.job)

    def test_counts_match_shared_frontend_warning_cases(self):
        for case in CASES:
            with self.subTest(case=case['name']):
                job = dict(self.job, options=case.get('options', {}), segments=[case['segment']])
                # The fixture describes the legacy UI fallback. Current views
                # include additional authoritative Python quality assessments.
                self.assertEqual(review_count(job['segments'], job['options']), int(case['review']))
                result = self.jobs.view(job, False)
                opened = self.jobs.view(job)
                self.assertEqual(result.get('segment_count'), 1)
                self.assertEqual(result.get('review_count'), opened['review_count'])
                self.assertEqual(result['text_quality_summary'], opened['text_quality_summary'])
                self.assertEqual(result['segments'], [])

    def test_list_replays_latest_journal_warning_and_never_writes(self):
        self.save_cues([{'text': 'Source', 'translation': 'Bản dịch', 'warning': 'Old warning'},
                        {'text': 'Source', 'translation': 'Bản dịch'}])
        self.job['segments'][0].pop('warning')
        self.jobs.save_segment_progress(self.job, self.job['segments'][0])
        self.job['segments'][1]['warning'] = 'Journal warning'
        self.jobs.save_segment_progress(self.job, self.job['segments'][1])
        journal = self.folder / '05-voice/segment-progress.jsonl'
        with journal.open('ab') as stream:
            stream.write(b'{"partial":')
        before = {path: path.read_bytes() for path in (self.manifest, journal, self.jobs.index_path)}
        with patch('dubbing.jobs.write_json', side_effect=AssertionError('Listing must not write')):
            result = self.jobs.list()[0]
        self.assertEqual(result.get('segment_count'), 2)
        self.assertEqual(result.get('review_count'), 1)
        self.assertEqual(result['segments'], [])
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)

    def test_summary_omits_cue_copy_and_path_expansion_but_validates_returned_paths(self):
        self.save_cues([{'text': 'Source', 'translation': 'Bản dịch',
                         'audio_path': str(self.folder / '05-voice/take.wav')} for _ in range(20)])
        copied_cue_lists = []
        original = copy.deepcopy

        def track_copy(value, *args, **kwargs):
            if isinstance(value, dict) and value.get('segments'):
                copied_cue_lists.append(len(value['segments']))
            return original(value, *args, **kwargs)

        with patch('dubbing.jobs.copy.deepcopy', side_effect=track_copy), patch.object(self.jobs, '_paths', wraps=self.jobs._paths) as paths:
            result = self.jobs.list()[0]
        self.assertEqual(result.get('segment_count'), 20)
        self.assertEqual(copied_cue_lists, [], 'Summary must drop cue bodies before deepcopy')
        self.assertTrue(all(not call.args[0].get('segments') for call in paths.call_args_list),
                        'Omitted cue paths must not be expanded')
        stored = read_json(self.manifest)
        stored['output'] = '../escape.mp4'
        write_json(self.manifest, stored)
        self.assertEqual(self.jobs.list(), [], 'Returned project paths still require validation')

    def test_legacy_missing_options_or_stage_receipts_still_has_counts_and_defaults(self):
        identity = 'f' * 32
        folder = self.jobs.root / identity
        folder.mkdir(parents=True)
        manifest = folder / 'job.json'
        stored = {'id': identity, 'source': str(self.root / 'missing.mp4'), 'status': 'paused',
                  'stage': 'translate', 'updated': self.job['updated'] + 1,
                  'segments': [{'text': 'Source', 'translation': '', 'translation_error': 'Review'}]}
        write_json(manifest, stored)
        before = manifest.read_bytes()
        result = self.jobs.list()[0]
        self.assertEqual(result.get('segment_count'), 1)
        self.assertEqual(result.get('review_count'), 1)
        self.assertEqual(result['options']['target_language'], 'vi')
        self.assertIsNone(result['metadata'])
        self.assertEqual(manifest.read_bytes(), before)

    def test_real_list_wire_payload_renders_review_badge_and_ui_semantics_match(self):
        node = REPOSITORY / '.dev/tools/node/node.exe'
        executable = str(node) if node.is_file() else shutil.which('node')
        if not executable or not (REPOSITORY / 'node_modules/@vue/compiler-sfc').is_dir():
            self.skipTest('Node and frontend dependencies are required for the cross-runtime contract')
        self.save_cues([{'text': 'Source', 'translation': 'Bản dịch', 'translation_stale': True}])
        engine = Engine(self.root, {}, None, lambda event: None)
        payload = {'jobs': engine.dispatch({'action': 'list_jobs'}), 'cases': CASES}
        response = subprocess.run([executable, str(REPOSITORY / 'tests/helpers/project-summary-ui.mjs')],
                                  input=json.dumps(payload), text=True, encoding='utf-8',
                                  capture_output=True, cwd=REPOSITORY, check=True)
        rendered = json.loads(response.stdout)
        self.assertEqual(rendered['review'], [case['review'] for case in CASES])
        self.assertIn('1 đoạn cần kiểm tra', rendered['html'])
        self.assertIn('1 đoạn thoại', rendered['html'])


if __name__ == '__main__':
    unittest.main()
