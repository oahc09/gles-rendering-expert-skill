"""Check engine evidence governance without claiming fixture data as an observed run."""
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

from experience_cases import open_store, persist_candidate, transition, validate_history


class EngineGovernanceTest(unittest.TestCase):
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
