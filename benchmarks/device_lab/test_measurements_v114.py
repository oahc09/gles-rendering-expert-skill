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
        'clock_domain': 'trace-boot-clock',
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

    def test_present_latency_requires_matched_actual_present(self):
        target, clock = 'target-surface-1', 'trace-boot-clock'
        event = dict(submitted_frame_id='frame-42', presented_frame_id='frame-42',
                     submitted_timestamp_ns=100, actual_present_timestamp_ns=120,
                     target=target, clock_domain=clock)
        field = dict(source='egl_display_present', target=target, clock_domain=clock,
                     evidence_ref='trace-1#frame-42', samples=[20], thermal_state='nominal',
                     present_events=[event])
        capture = dict(schema='gles.performance-observation/v1', profiler='test', profiler_version='1')
        present = lambda item: performance(dict(capture, metrics={'present_latency_ns': item}))['metrics']['present_latency_ns']
        self.assertEqual(present(field)['p95'], 20)
        self.assertEqual(present(dict(field, source='surfaceflinger_actual_present'))['p50'], 20)
        self.assertIsNone(present(None))
        for changes in ({'source': 'cpu_submit_timer'}, {'target': 'other-surface'}, {'evidence_ref': ''},
                        {'clock_domain': 'another-clock'}, {'samples': [19]}, {'present_events': []},
                        {'present_events': [dict(event, presented_frame_id='frame-41')]},
                        {'present_events': [dict(event, actual_present_timestamp_ns=-1)]},
                        {'present_events': [event, event], 'samples': [20, 20]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                present(dict(field, **changes))

    def test_faster_but_more_energy_keeps_baseline(self):
        profile = dict(workload_id='fixed', source_tree='fixture', device_id='fixture',
                       environment_sha256='fixture', quality_profile='fixed', phase='steady')

        def run(identifier, arm, frame, last):
            measure = rail()
            measure['samples'][1]['value'] = last
            start = identifier * 100
            measure.update(start_timestamp_ns=start, end_timestamp_ns=start + 10)
            for sample in measure['samples']:
                sample['timestamp_ns'] += start
            return dict(run_id=str(identifier), arm=arm, frame_p95_ns=frame, memory_bytes=1024,
                        frames=1, duration_ns=10, measurement_profile=profile, energy=measure,
                        start_timestamp_ns=start, end_timestamp_ns=start + 10, clock_domain='trace-boot-clock')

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

        for mutation in ('shifted-counter', 'different-clock', 'missing-run-start', 'missing-counter-clock'):
            shifted = deepcopy(improved)
            affected = shifted['paired'][1]
            counter = affected['energy']
            if mutation == 'shifted-counter':
                for key in ('start_timestamp_ns', 'end_timestamp_ns'):
                    counter[key] += 1_000_000_000
                for sample in counter['samples']:
                    sample['timestamp_ns'] += 1_000_000_000
            elif mutation == 'different-clock':
                counter['clock_domain'] = 'unrelated-clock'
            elif mutation == 'missing-run-start':
                del affected['start_timestamp_ns']
            else:
                del counter['clock_domain']
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                compare(shifted)

        omitted = deepcopy(improved)
        for row in omitted['aa'] + omitted['paired']:
            row['energy'] = dict(schema='gles.energy-observation/v1', sampling_method='unavailable',
                                 reason='no aligned counter samples')
            for key in ('start_timestamp_ns', 'end_timestamp_ns', 'clock_domain'):
                del row[key]
        self.assertIsNone(compare(omitted)['energy_j_per_frame'])
        self.assertEqual(compare(omitted)['decision_outcome'], 'PERFORMANCE_GAIN')
