"""Offline controls only. No device or provider credit."""
from copy import deepcopy
import json
import unittest

from check_v112_baseline import ROOT
from check_v115_acceptance import GATE_REGISTRY
from check_v116_baseline import pending_inputs, readiness
from test_advisor_evidence import control
from v116_observations import gpu_trial, integrate_power, paired_scores, provider_trial


def trial():
    fixture = control()['comparison']
    profile = dict(fixture['measurement_profile'], hardware_kind='physical', backend='native-gles',
                   gpu_class='test', driver='test', os='test', egl_version='1.5', gl_version='ES 3.1',
                   thermal_state='nominal', clock_domain='SYNTHETIC_CLOCK', profiler='test',
                   profiler_version='1', resolution='1x1', extensions=[], assets_sha256='a'*64,
                   environment_sha256='b'*64, package_sha256='c'*64)
    runs = []
    for i, arm in enumerate('AAABBAABBA'):
        start = i * 1000
        step = 20 if arm == 'A' else 10
        energy = deepcopy(fixture['aa'][0]['energy'])
        energy.update(start_timestamp_ns=start, end_timestamp_ns=start+100,
                      samples=[dict(timestamp_ns=start, value=0), dict(timestamp_ns=start+100, value=10)])
        frames = [dict(index=j, timestamp_ns=start+(j+1)*step, dropped=False, thermal_state='nominal',
                       memory_bytes=32, temperature_c=30, gpu_frequency_hz=500000000)
                  for j in range(100//step)]
        runs.append(dict(measurement_profile=profile, run_id=str(i), arm=arm, frames=frames,
                         start_timestamp_ns=start, end_timestamp_ns=start+100, energy=energy, roi_rgba=[1,2,3,255]))
    return dict(schema='gles.gpu-trial/v1', measurement_profile=profile, runs=runs,
                strategy='compute-to-fragment', reference_rgba=[1,2,3,255], limits=fixture['limits'])


class ObservationTests(unittest.TestCase):
    def test_all_five_gates_must_be_present_and_closed(self):
        gates = dict.fromkeys(GATE_REGISTRY, 'CLOSED')
        self.assertEqual(len(gates), 5)
        self.assertTrue(readiness(gates))
        for gate in gates:
            self.assertFalse(readiness({k: v for k, v in gates.items() if k != gate}))
            self.assertFalse(readiness({**gates, gate: 'RETRACTED'}))

    def test_gate_hints_distinguish_scoped_and_formal_commands(self):
        formal = {'historical_closures': '--historical-bundle', 'final_main_ci': '--gate-bundle'}
        for gate in GATE_REGISTRY:
            hint = pending_inputs(gate)
            self.assertIn(formal.get(gate, '--bundle') + ' ', hint['command_template'])
            self.assertEqual(hint['input_scope'], 'FORMAL' if gate in formal else 'SCOPED_REPLAY')
            self.assertIn('executor.sig', hint['required_inputs'])

    def test_irregular_power_integration_and_missing_samples(self):
        power = dict(sampling_method='sampled_power', unit='W', max_sample_gap_ns=2_000_000_000,
                     samples=[dict(timestamp_ns=t*1_000_000_000, value=w) for t,w in [(0,1),(1,3),(3,2)]])
        self.assertEqual(integrate_power(power)['samples'][-1]['value'], 7_000_000)
        power['samples'].pop(1)
        with self.assertRaisesRegex(ValueError, 'gap'):
            integrate_power(power)

    def test_recompute_per_frame_and_quality_veto(self):
        data = trial()
        result = gpu_trial(data, data['measurement_profile'], 'synthetic')
        self.assertEqual(result['decision_outcome'], 'BALANCED_GAIN')
        self.assertEqual(result['production_selection'], 'baseline')
        self.assertAlmostEqual(result['runs'][3]['joules_per_frame'], 1e-6)
        data['runs'][3]['roi_rgba'] = [0,0,0,255]
        failed = gpu_trial(data, data['measurement_profile'], 'synthetic')
        self.assertEqual(failed['decision_outcome'], 'QUALITY_FAIL')
        self.assertEqual(failed['advisor']['status'], 'REJECTED_BY_QUALITY')

    def test_mixed_observations_are_rejected(self):
        data = trial()
        data['measurement_profile']['gl_version'] = 'OpenGL ES 3.0'
        with self.assertRaisesRegex(ValueError, 'compute requires'):
            gpu_trial(data, data['measurement_profile'], 'synthetic')
        for key in ('device', 'software', 'power', 'duplicate', 'temperature', 'clock'):
            data = trial()
            run = data['runs'][3]
            if key == 'device':
                run['measurement_profile'] = dict(run['measurement_profile'], device_id='other')
            elif key == 'software':
                run['energy']['hardware_kind'] = 'software'
            elif key == 'power':
                run['energy']['samples'] = []
            elif key == 'duplicate':
                run['run_id'] = '0'
            elif key == 'temperature':
                run['frames'][0]['thermal_state'] = 'critical'
            else:
                run['energy']['clock_domain'] = 'unrelated'
            with self.subTest(key=key), self.assertRaises(ValueError):
                gpu_trial(data, data['measurement_profile'], 'synthetic')

    def test_paired_denominators_and_cost(self):
        tasks = [dict(id='a', executable=True, negative=False), dict(id='b', executable=False, negative=True)]
        arms = ('off', 'on')
        rows = [dict(task=t['id'], arm=arm, request_id=t['id']+arm, response=t['id']+arm,
                     input_tokens=100 if arm == 'off' else 75, illegal_api=False, correct=True,
                     first_pass=True, false_alarm=False, reason='fixture') for t in tasks for arm in arms]
        self.assertEqual(paired_scores(tasks, rows, arms)['state'], 'THRESHOLDS_MET')
        self.assertEqual(paired_scores(tasks, rows[:-1], arms)['missing'], [('b', 'on')])
        with self.assertRaises(ValueError):
            paired_scores(tasks, rows + rows[:1], arms)
        rows[-1]['illegal_api'] = True
        self.assertEqual(paired_scores(tasks, rows, arms)['state'], 'BELOW_THRESHOLD')
        tasks[-1]['negative'] = False
        self.assertEqual(paired_scores(tasks, rows, arms)['state'], 'UNVERIFIED_DENOMINATOR')

    def test_frozen_and_additional_sets_have_separate_denominators(self):
        frozen = json.loads((ROOT / 'benchmarks/agent/final-eval/cases.json').read_bytes())['cases']
        tasks = [dict(id=row['case_id'], prompt=row['prompt'], group='frozen', project=False)
                 for row in frozen]
        tasks.extend(dict(id=str(i), prompt=f'control {i}', group='flagship', project=i < 25)
                     for i in range(40))
        env = dict(provider='fixture', model='fixture', source_tree='test', sampling='fixed',
                   permissions='none', budget='offline', rubric_sha256='0'*64)
        data = dict(schema='gles.paired-eval/v1', environment=env, tasks=tasks, responses=[])
        groups = provider_trial(data, env, 'test')['groups']
        self.assertEqual(groups['frozen']['expected'], 200)
        self.assertEqual(groups['flagship']['expected'], 160)
        self.assertEqual(groups['flagship']['state'], 'INCOMPLETE')
        tasks[-1]['id'] = tasks[0]['id']
        with self.assertRaisesRegex(ValueError, 'duplicate evaluation task'):
            provider_trial(data, env, 'test')
