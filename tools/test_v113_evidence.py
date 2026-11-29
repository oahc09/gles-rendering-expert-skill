from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import check_v113_acceptance as acceptance
from experience_cases import COMPUTE, SCHEDULE, verified_quality
from strategies import golden


class EvidenceValidation(unittest.TestCase):
    def test_compute_pixels_cannot_override_execution_metadata(self):
        expected = golden(COMPUTE, 'equivalent')
        observations = []
        for index, variant in enumerate(('baseline', *SCHEDULE)):
            negative = variant == 'negative'
            row = {'variant': variant, 'warmup': index == 0, 'status': 'EXECUTED',
                   'harness_gl_error': 0, 'compile': True, 'link': True,
                   'quality_pass': not negative, 'pixels': [0] * len(expected) if negative else expected}
            if variant != 'baseline':
                row.update(compute={'compile': True, 'link': True}, barrier='GL_SHADER_STORAGE_BARRIER_BIT')
            observations.append(row)
        receipt = {'expected_rgba8': expected, 'order': list(SCHEDULE), 'status': 'HOST_PASS',
                   'blocker': None, 'observations': observations,
                   'guards': {'consumer_barrier_guard': {'status': 'REJECTED_UNSAFE', 'reason': 'consumer barrier'}},
                   'advisor_input': {'candidates': [{'quality': {'pass': True}}]},
                   'advisor': {'candidates': [{'status': 'INSUFFICIENT_EVIDENCE'}]}}
        self.assertEqual(verified_quality(receipt, COMPUTE, 'equivalent'), 'supports')
        for mutation in ('unsafe', 'missing', 'error', 'skipped'):
            with self.subTest(mutation=mutation):
                altered = deepcopy(receipt)
                candidate = next(row for row in altered['observations'] if row['variant'] == 'candidate')
                if mutation == 'unsafe':
                    altered['guards']['consumer_barrier_guard']['status'] = 'EXECUTED_UNSAFE'
                elif mutation == 'missing':
                    del altered['guards']
                elif mutation == 'error':
                    candidate['harness_gl_error'] = 1282
                else:
                    candidate['status'] = 'SKIP_UNSUPPORTED'
                with self.assertRaises(ValueError):
                    verified_quality(altered, COMPUTE, 'equivalent')

    def test_obligation_mapping_cannot_change_with_ids_preserved(self):
        ledger = acceptance.load_ledger()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'obligations.json'
            with patch.object(acceptance, 'STATUS', path):
                for field, value in (('required_evidence', 'weaker evidence'),
                                     ('source_anchor', 'R2-02'),
                                     ('work_packages', ['V113-W10'])):
                    with self.subTest(field=field):
                        altered = deepcopy(ledger)
                        altered['obligations'][0][field] = value
                        path.write_text(json.dumps(altered), encoding='utf-8')
                        with self.assertRaisesRegex(ValueError, 'approved mapping'):
                            acceptance.load_ledger()
