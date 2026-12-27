"""Check engine evidence governance without claiming fixture data as an observed run."""
from contextlib import closing
import json
import tempfile
import unittest
from pathlib import Path

from experience_cases import open_store, persist_candidate, transition, validate_history
from engine_evidence import Evidence, check_thumbnail_events, lifecycle_replay


class EngineGovernanceTest(unittest.TestCase):
    def test_thumbnail_generation_is_bound_to_the_selected_model(self):
        amber = ' | modelGeneration=1 surfaceGeneration=2'
        blue = ' | modelGeneration=2 surfaceGeneration=2'
        events = ['Loaded amber | backend=OPENGL | modelGeneration=1 surfaceGeneration=0',
                  'SwapChain created | surfaceGeneration=1', 'First frame | surfaceGeneration=2',
                  'Saved thumbnail amber' + amber, 'Loaded blue | backend=OPENGL' + blue,
                  'First frame | surfaceGeneration=2', 'Saved thumbnail blue' + blue,
                  'Rejected required extension, retained blue' + blue, 'Saved thumbnail blue' + blue,
                  'IBL level low' + blue, 'Saved thumbnail blue' + blue, 'Pick hit blue' + blue,
                  'Pick miss' + blue, 'SwapChain destroyed | surfaceGeneration=3']
        log = '\n'.join('GLESFilamentG06: ' + event for event in events)
        check_thumbnail_events(log)
        with self.assertRaisesRegex(ValueError, 'model generation'):
            check_thumbnail_events(log.replace('Saved thumbnail blue' + blue, 'Saved thumbnail blue' + amber, 1))

    def test_lifecycle_requires_same_process_and_ordered_generations(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'device.json').write_text('{"pid":"123"}')
            (root / 'warmup.json').write_text('{"fd_after_destroy":2}')
            (root / 'lifecycle.json').write_text(json.dumps(
                [dict(round=i, fd_after_destroy=2) for i in range(1, 11)]))
            events = [('SwapChain created', 1), ('First frame', 2), ('First frame', 2)]
            for i in range(11):
                (root / f'fd-{i}.txt').write_text('1\n2')
                generation = 3 + 3*i
                events.extend([('SwapChain destroyed', generation), ('SwapChain created', generation+1),
                               ('First frame', generation+2)])
            log = '\n'.join(f'12-27 00:00:00.000 123 123 I GLESFilamentG06: {event} | surfaceGeneration={gen}'
                            for event, gen in events)
            path = root / 'g06.log'
            path.write_text(log)
            self.assertEqual(len(lifecycle_replay(Evidence(root))), 11)
            path.write_text(log.replace('surfaceGeneration=35', 'surfaceGeneration=32'))
            with self.assertRaisesRegex(ValueError, 'generation'):
                lifecycle_replay(Evidence(root))
            path.write_text(log.replace('123 123', '321 123', 1))
            with self.assertRaisesRegex(ValueError, 'PID'):
                lifecycle_replay(Evidence(root))

    def test_engine_observation_cannot_be_promoted_as_software_strategy(self):
        with tempfile.TemporaryDirectory() as folder, closing(open_store(Path(folder) / 'cases.sqlite')) as db:
            entry = persist_candidate(db, {'case_id': 'g03.fixture', 'scope': '1' * 64,
                                          'evidence': 'ENGINE_EMULATOR_OBSERVATION', 'strategy': None,
                                          'receipt_sha256': '2' * 64, 'importer': 'test-executor'})
            self.assertEqual(entry['state'], 'CANDIDATE')
            validate_history(db)
            with self.assertRaisesRegex(ValueError, 'separate review contract'):
                transition(db, Path(folder), entry['case_id'], entry['scope'], state='REPRODUCED_SOFTWARE',
                           actor='test-reviewer', reason='contract negative control')
            self.assertEqual(transition(db, Path(folder), entry['case_id'], entry['scope'], state='RETRACTED',
                                        actor='test-executor', reason='fixture withdrawn')['state'], 'RETRACTED')
            validate_history(db)
