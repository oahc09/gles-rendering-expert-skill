"""PR06 objective and measurement controls. All generated values are synthetic."""
from copy import deepcopy
import unittest

from advisor_evidence import evaluate_control
from optimization_advisor import evidence_recommendation


def control():
    profile = {'workload_id': 'synthetic-fixed-scene', 'source_tree': 'synthetic',
               'device_id': 'synthetic', 'environment_sha256': 'synthetic',
               'quality_profile': 'fixed-rgba8', 'phase': 'steady'}

    def arm(identifier, label, time_ns, joules):
        start = identifier * 1000
        finish = start + 100
        return {'arm': label, 'run_id': f'control-{identifier}', 'measurement_profile': profile,
                'frames': 2, 'duration_ns': 100, 'memory_bytes': 32, 'frame_p95_ns': time_ns,
                'start_timestamp_ns': start, 'end_timestamp_ns': finish, 'clock_domain': 'SYNTHETIC_CLOCK',
                'energy': {'schema': 'gles.energy-observation/v1', 'sampling_method': 'cumulative_event',
                           'hardware_kind': 'physical', 'source': 'synthetic rail fixture',
                           'source_kind': 'hardware_rail', 'scope': 'GPU', 'attribution_ref': 'fixture-rail',
                           'unit': 'uJ', 'counter_id': 'fixture-counter', 'clock_domain': 'SYNTHETIC_CLOCK',
                           'conditions': {'charging': False, 'screen_brightness': 50, 'refresh_rate_hz': 60,
                                          'thermal_state': 'nominal', 'power_boundary': 'fixture'},
                           'start_timestamp_ns': start, 'end_timestamp_ns': finish,
                           'samples': [dict(timestamp_ns=start, value=1000),
                                       dict(timestamp_ns=finish, value=1000 + joules)]}}

    return {'schema': 'gles.advisor-synthetic-control/v1', 'objective': 'balanced', 'energy_scope': 'GPU',
            'comparison': {'schema': 'gles.energy-comparison/v1', 'legal': True, 'quality_pass': True,
                           'measurement_profile': profile, 'limits': {'frame_p95_ns': 30, 'memory_bytes': 64},
                           'aa': [arm(1, 'A', 20, 100), arm(2, 'A', 21, 101)],
                           'paired': [arm(3, 'A', 20, 100), arm(4, 'B', 15, 80),
                                      arm(5, 'B', 15, 78), arm(6, 'A', 21, 102)]}}


class EvidenceAdvisorTest(unittest.TestCase):
    def test_adoption_control_does_not_select_production_candidate(self):
        result = evaluate_control(control())
        self.assertEqual(result['comparison']['decision_outcome'], 'BALANCED_GAIN')
        self.assertEqual(result['control_decision'], 'ADOPT_CANDIDATE')
        self.assertEqual(result['production_selection'], 'baseline')
        self.assertFalse(result['auto_accept'])

    def test_objective_conflict_missing_measurements_and_budget(self):
        data = control()
        comparison = data['comparison']
        for row in comparison['paired']:
            if row['arm'] == 'B':
                row['energy']['samples'][-1]['value'] = 1150
        got = evaluate_control(data)
        self.assertEqual(got['comparison']['decision_outcome'], 'INCONCLUSIVE')
        self.assertEqual(got['control_decision'], 'KEEP_BASELINE')
        for row in comparison['paired']:
            if row['arm'] == 'B':
                row['energy'].update(hardware_kind='emulator')
        got = evaluate_control(data)
        self.assertIsNone(got['comparison']['energy_j_per_frame'])
        self.assertEqual(got['control_decision'], 'KEEP_BASELINE')
        comparison['paired'][1]['memory_bytes'] = 100
        self.assertEqual(evaluate_control(data)['comparison']['decision_outcome'], 'REGRESSION')

    def test_scope_window_and_provenance_controls(self):
        data = control()
        data['energy_scope'] = 'SoC'
        self.assertEqual(evaluate_control(data)['control_decision'], 'KEEP_BASELINE')
        for field, value, message in (
            ('clock_domain', 'other', 'energy window or clock'),
            ('measurement_profile', {}, 'workload or environment changed'),
        ):
            mutated = deepcopy(data)
            mutated['comparison']['paired'][1][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, message):
                evaluate_control(mutated)
        data['schema'] = 'physical'
        with self.assertRaisesRegex(ValueError, 'explicit synthetic'):
            evaluate_control(data)

    def test_observed_outcomes_and_quality_refusal(self):
        data = control()
        comparison = data['comparison']
        for row in [*comparison['aa'], *comparison['paired']]:
            row['frame_p95_ns'] = 20
            row['energy']['samples'][-1]['value'] = 1100
        result = evaluate_control(data)
        self.assertEqual(result['comparison']['decision_outcome'], 'NO_GAIN')
        self.assertEqual(result['control_decision'], 'KEEP_BASELINE')
        comparison['quality_pass'] = False
        self.assertEqual(evaluate_control(data)['comparison']['decision_outcome'], 'QUALITY_FAIL')
        for effect, alignment, fallback, expected in (
            ('supports', 'EXPERIMENT_REQUIRED', None, 'PHYSICAL_EVIDENCE_REQUIRED'),
            ('counterexample', 'EXPERIMENT_REQUIRED', None, 'REJECTED_BY_QUALITY'),
            (None, 'BLOCKED', 'FALLBACK_APPLIED', 'FALLBACK_APPLIED'),
            (None, 'BLOCKED', 'FALLBACK_FAILED', 'FALLBACK_FAILED'),
        ):
            with self.subTest(expected=expected):
                result = evidence_recommendation(effect=effect, alignment=alignment, fallback=fallback)
                self.assertEqual(result['status'], expected)
                if fallback == 'FALLBACK_FAILED':
                    self.assertEqual(result['recommendation'], 'STOP_AND_RECOVER')
