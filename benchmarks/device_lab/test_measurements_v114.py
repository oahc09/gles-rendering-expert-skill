"""Check measurement scope, counter math and conservative paired decisions."""
from copy import deepcopy
import unittest

from measurements_v114 import compare, energy, performance


def rail():
    return {
        'schema': 'gles.energy-observation/v1', 'hardware_kind': 'physical',
        'sampling_method': 'cumulative_event', 'source': 'Perfetto PowerStats',
        'source_kind': 'hardware_rail', 'scope': 'GPU', 'unit': 'uWs',
        'counter_id': 'rail-fixture', 'attribution_ref': 'fixture-power-rail-map',
        'conditions': {'charging': False, 'screen_brightness': 0.5, 'refresh_rate_hz': 60,
                       'thermal_state': 'nominal', 'power_boundary': 'battery-only'},
        'start_timestamp_ns': 0, 'end_timestamp_ns': 10, 'counter_modulus': 100,
        'samples': [{'timestamp_ns': 0, 'value': 90}, {'timestamp_ns': 10, 'value': 10, 'wrap': True}],
    }


class MeasurementTest(unittest.TestCase):
    def test_grades_and_power_boundaries(self):
        observation = rail()
        self.assertEqual(energy(observation)['grade'], 'E3')
        self.assertAlmostEqual(energy(observation)['energy_joules'], 0.00002)
        basic = {'schema': observation['schema'], 'source': 'fixture'}
        self.assertEqual(energy(dict(basic, sampling_method='unavailable', reason='no counters'))['grade'], 'E0')
        activity = energy(dict(basic, sampling_method='activity', activity={'gpu_frequency_hz': 450_000_000}))
        self.assertIsNone(activity['energy_joules'])
        self.assertEqual(activity['grade'], 'E1')
        self.assertEqual(energy(dict(observation, source_kind='battery_energy', scope='Battery'))['grade'], 'E2')
        self.assertEqual(energy(dict(observation, source_kind='calibrated_meter',
                                    scope='External Meter', calibration_ref='instrument-2026'))['grade'], 'E4')
        self.assertIsNone(energy(dict(observation, hardware_kind='emulator'))['energy_joules'])
        for changes in ({'scope': 'Device'}, {'counter_modulus': None}, {'end_timestamp_ns': 11}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                energy(dict(observation, **changes))

    def test_gpu_execution_cannot_be_cpu_or_disjoint(self):
        field = dict(source='EXT_disjoint_timer_query', asynchronous=True, disjoint=False,
                     samples=[4, 1, 7], thermal_state='nominal', sampling_period_ns=None)
        capture = dict(schema='gles.performance-observation/v1', profiler='test', profiler_version='1',
                       metrics={'gpu_execution_ns': field})
        self.assertEqual(performance(capture)['metrics']['gpu_execution_ns']['p50'], 4)
        for change in ({'disjoint': True}, {'source': 'cpu_submit'}, {'asynchronous': False}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                performance(dict(capture, metrics={'gpu_execution_ns': dict(field, **change)}))

    def test_faster_but_more_energy_keeps_baseline(self):
        profile = dict(workload_id='fixed', source_tree='fixture', device_id='fixture',
                       environment_sha256='fixture', quality_profile='fixed', phase='steady')

        def run(identifier, arm, frame, last):
            measure = rail()
            measure['samples'][1]['value'] = last
            return dict(run_id=str(identifier), arm=arm, frame_p95_ns=frame, memory_bytes=1024,
                        frames=1, duration_ns=10, measurement_profile=profile, energy=measure)

        trial = dict(schema='gles.energy-comparison/v1', legal=True, quality_pass=True,
                     measurement_profile=profile, limits=dict(frame_p95_ns=25, memory_bytes=2048),
                     aa=[run(1, 'A', 20, 10), run(2, 'A', 21, 11)],
                     paired=[run(3, 'A', 20, 10), run(4, 'B', 15, 20), run(5, 'B', 15, 20), run(6, 'A', 21, 11)])
        self.assertEqual(compare(trial)['decision_outcome'], 'INCONCLUSIVE')
        self.assertEqual(compare(trial)['selection'], 'baseline')
        improved = deepcopy(trial)
        for index in (1, 2):
            improved['paired'][index]['energy']['samples'][1]['value'] = 5
        self.assertEqual(compare(improved)['decision_outcome'], 'BALANCED_GAIN')
        self.assertEqual(compare(dict(improved, quality_pass=False))['decision_outcome'], 'QUALITY_FAIL')
