"""Recompute scoped observations from signed raw files. No release decisions."""
from hashlib import sha256
import math
import re
from statistics import median

from advisor_evidence import compare
from optimization_advisor import evidence_recommendation
from measurements_v114 import energy, performance, token
from check_v112_baseline import ROOT
from check_v115_acceptance import STRATEGIES, json_object
from validate_closure_receipt import require


def integrate_power(raw):
    """Convert timestamped watts to cumulative microjoules for the existing energy oracle."""
    if raw['sampling_method'] != 'sampled_power':
        return raw
    require(raw['unit'] == 'W' and 'counter_modulus' not in raw, 'expected unwrapped power in watts')
    period = raw['max_sample_gap_ns']
    require(type(period) is int and period > 0, 'power sampling gap limit required')
    samples = raw['samples']
    require(isinstance(samples, list) and len(samples) >= 2, 'missing power timeline')
    total = 0.0
    cumulative = []
    for point in samples:
        stamp, watts = point['timestamp_ns'], point['value']
        require(type(stamp) is int and type(watts) in (float, int) and math.isfinite(watts)
                and watts >= 0, 'invalid power sample')
        if cumulative:
            elapsed = stamp - previous_stamp
            require(0 < elapsed <= period, 'invalid power sampling gap')
            total += (previous_watts + watts) * elapsed / 2000
        cumulative.append({'timestamp_ns': stamp, 'value': round(total)})
        previous_stamp, previous_watts = stamp, watts
    return dict(raw, sampling_method='cumulative_periodic', unit='uJ', samples=cumulative)


def summarize_run(run, profile):
    require(run['measurement_profile'] == profile, 'mixed workload, driver or device')
    start, end = run['start_timestamp_ns'], run['end_timestamp_ns']
    require(type(start) is int and type(end) is int and 0 <= start < end, 'invalid measurement window')
    frames = run['frames']
    require(isinstance(frames, list) and frames, 'missing frame samples')
    intervals, temperatures, memory, frequencies = [], [], [], []
    previous = start
    dropped = 0
    previous_stamp = start
    for i, frame in enumerate(frames):
        require(frame['index'] == i and type(frame['index']) is int, 'duplicate or missing frame')
        stamp = frame['timestamp_ns']
        require(type(stamp) is int and previous_stamp < stamp <= end, 'frame outside window or out of order')
        previous_stamp = stamp
        require(type(frame['dropped']) is bool, 'missing drop classification')
        require(frame['thermal_state'] == profile['thermal_state'], 'thermal mismatch')
        if frame['dropped']:
            dropped += 1
        else:
            intervals.append(stamp - previous)
            previous = stamp
        temp = frame['temperature_c']
        require(type(temp) in (int, float) and math.isfinite(temp), 'invalid temperature')
        temperatures.append(temp)
        memory.append(frame['memory_bytes'])
        frequencies.append(frame['gpu_frequency_hz'])
    require(intervals and frames[-1]['timestamp_ns'] == end, 'incomplete frame window')
    metrics = {name: dict(source='capture', thermal_state=profile['thermal_state'], samples=values)
               for name, values in [('frame_interval_ns', intervals), ('memory_bytes', memory),
                                    ('gpu_frequency_hz', frequencies)]}
    stats = performance(dict(schema='gles.performance-observation/v1', profiler=profile['profiler'],
                             profiler_version=profile['profiler_version'], metrics=metrics))['metrics']
    counter = integrate_power(run['energy'])
    observed = energy(counter)
    require(observed['hardware_kind'] == 'physical' and observed['energy_joules']
            and observed['conditions']['thermal_state'] == profile['thermal_state'],
            'physical counter timeline and matching thermal state required')
    require((observed['start_timestamp_ns'], observed['end_timestamp_ns'], observed['clock_domain'])
            == (start, end, profile['clock_domain']), 'energy window mismatch')
    timing = stats['frame_interval_ns']
    normalized = dict(run_id=token(run, 'run_id'), arm=run['arm'], measurement_profile=profile,
                      start_timestamp_ns=start, end_timestamp_ns=end, duration_ns=end-start,
                      clock_domain=profile['clock_domain'], frames=len(intervals),
                      frame_p95_ns=timing['p95'], memory_bytes=max(memory), energy=counter)
    summary = dict(run_id=run['run_id'], arm=run['arm'], valid_frames=len(intervals), dropped=dropped,
                   frame_ns={p: timing[p] for p in ('p50', 'p95', 'p99')},
                   temperature_c=[min(temperatures), max(temperatures)], max_memory_bytes=max(memory),
                   gpu_frequency_hz=[min(frequencies), max(frequencies)], energy_scope=observed['scope'],
                   source=observed['source'], sampling_method=run['energy']['sampling_method'],
                   sample_count=observed['sample_count'], joules_per_frame=observed['energy_joules']/len(intervals))
    return normalized, summary


def gpu_trial(data, expected_environment, tree):
    require(data['schema'] == 'gles.gpu-trial/v1' and data['strategy'] in STRATEGIES, 'unknown trial')
    profile = data['measurement_profile']
    require(profile == expected_environment and profile['hardware_kind'] == 'physical'
            and profile['backend'] == 'native-gles' and profile['source_tree'] == tree,
            'wrong GPU environment or source')
    for field in ('device_id', 'gpu_class', 'driver', 'os', 'egl_version', 'gl_version', 'workload_id',
                  'quality_profile', 'thermal_state', 'clock_domain', 'profiler', 'profiler_version',
                  'resolution', 'phase', 'environment_sha256', 'assets_sha256', 'package_sha256'):
        token(profile, field)
    require(isinstance(profile['extensions'], list), 'extension list missing')
    api = re.fullmatch(r'(?:OpenGL )?ES (3\.[012])(?:\s.*)?', profile['gl_version'])
    require(api and not re.search(r'ANGLE|SwiftShader|llvmpipe|Emulator', profile['gl_version'], re.I),
            'expected native GLES 3.x version')
    if data['strategy'] == 'compute-to-fragment':
        require(api[1] in ('3.1', '3.2'), 'compute requires GLES 3.1 or later')
    for key in ('assets_sha256', 'package_sha256', 'environment_sha256'):
        require(re.fullmatch('[0-9a-f]{64}', profile[key]), 'invalid ' + key)
    if data['strategy'] == 'coherent-framebuffer-fetch':
        require('GL_EXT_shader_framebuffer_fetch' in profile['extensions'], 'coherent fetch unsupported')
    runs = data['runs']
    require([r['arm'] for r in runs] == list('AAABBAABBA'), 'need A/A then two AB/BA blocks')
    require(len({r['run_id'] for r in runs}) == len(runs), 'duplicate run')
    require(len({(r['energy']['sampling_method'], r['energy'].get('max_sample_gap_ns')) for r in runs}) == 1,
            'energy sampling protocol changed')
    require(all(a['end_timestamp_ns'] <= b['start_timestamp_ns'] for a, b in zip(runs, runs[1:])),
            'overlapping or reordered measurements')
    normalized, summaries = zip(*(summarize_run(run, profile) for run in runs))
    reference = data['reference_rgba']
    require(type(reference) is list and reference and len(reference) % 4 == 0 and
            all(type(v) is int and 0 <= v <= 255 for v in reference), 'invalid reference ROI')
    for run in runs:
        require(type(run['roi_rgba']) is list and len(run['roi_rgba']) == len(reference)
                and all(type(v) is int and 0 <= v <= 255 for v in run['roi_rgba']), 'invalid ROI')
    require(all(r['roi_rgba'] == reference for r in runs if r['arm'] == 'A'), 'invalid baseline ROI')
    quality = all(r['roi_rgba'] == reference for r in runs)
    blocks = []
    for offset in (2, 6):
        comparison = compare(dict(schema='gles.energy-comparison/v1', legal=True, quality_pass=quality,
                                  measurement_profile=profile, limits=data['limits'], aa=normalized[:2],
                                  paired=normalized[offset:offset+4]))
        blocks.append(comparison)
    outcomes = {block['decision_outcome'] for block in blocks}
    outcome = next(iter(outcomes)) if len(outcomes) == 1 else 'INCONCLUSIVE'
    if 'REGRESSION' in outcomes:
        outcome = 'REGRESSION'
    if quality and any(r['dropped'] for r in summaries) and outcome != 'REGRESSION':
        outcome = 'INCONCLUSIVE'
    advice = evidence_recommendation(effect='supports' if quality else 'counterexample',
                                     alignment='EXPERIMENT_REQUIRED')
    return dict(strategy=data['strategy'], device_id=profile['device_id'], gpu_class=profile['gpu_class'],
                driver=profile['driver'], runs=summaries, blocks=blocks, decision_outcome=outcome,
                production_selection=advice['production_selection'], advisor=advice, scope='PAIRED_OBSERVATION_ONLY',
                missing=['independent physical provenance', 'sustained load and HDR', 'fallback replay'])


def paired_scores(tasks, responses, arms):
    """Retain every preregistered denominator, including missing pairs."""
    require(len(tasks) == len({t['id'] for t in tasks}) and tasks, 'duplicate or empty tasks')
    expected = {(token(task, 'id'), arm) for task in tasks for arm in arms}
    seen, requests, answers = {}, set(), set()
    for row in responses:
        key = (row['task'], row['arm'])
        require(key in expected and key not in seen, 'unexpected or duplicate task arm')
        request = token(row, 'request_id')
        answer = ' '.join(token(row, 'response').split())
        require(request not in requests and answer not in answers, 'reused provider record')
        require(type(row['input_tokens']) is int and row['input_tokens'] > 0, 'missing usage')
        require(all(type(row[k]) is bool for k in ('illegal_api', 'first_pass', 'false_alarm', 'correct')),
                'invalid score')
        token(row, 'reason')
        requests.add(request)
        answers.add(answer)
        seen[key] = row
    missing = sorted(expected - seen.keys())
    if missing:
        return dict(state='INCOMPLETE', missing=missing, expected=len(expected), received=len(seen))
    require(all(type(t[k]) is bool for t in tasks for k in ('executable', 'negative')), 'invalid labels')
    executable = [t['id'] for t in tasks if t['executable']]
    negative = [t['id'] for t in tasks if t['negative']]
    if not executable or not negative:
        return dict(state='UNVERIFIED_DENOMINATOR')
    metrics = {}
    for arm in arms:
        rows = [seen[t['id'], arm] for t in tasks]
        metrics[arm] = dict(p0=sum(r['illegal_api'] for r in rows),
                            correct=sum(r['correct'] for r in rows),
                            first_run=sum(seen[key, arm]['first_pass'] for key in executable)/len(executable),
                            false_positive=sum(seen[key, arm]['false_alarm'] for key in negative)/len(negative))
    on = metrics['on']
    savings = {}
    for arm in arms:
        if arm == 'on':
            continue
        before = [seen[t['id'], arm]['input_tokens'] for t in tasks]
        after = [seen[t['id'], 'on']['input_tokens'] for t in tasks]
        savings[arm] = dict(total=1-sum(after)/sum(before),
                            median=median(1-b/a for a,b in zip(before, after)))
    passed = (on['p0'] == 0 and on['first_run'] >= .90 and on['false_positive'] <= .05
              and all(on['correct'] >= m['correct'] and on['first_run'] >= m['first_run']
                      for m in metrics.values())
              and savings['off']['total'] >= .25 and savings[arms[-2]]['median'] >= .25)
    return dict(state='THRESHOLDS_MET' if passed else 'BELOW_THRESHOLD', metrics=metrics,
                token_savings=savings, executable=len(executable), negative=len(negative), tasks=len(tasks))


def provider_trial(data, environment, tree):
    require(data['schema'] == 'gles.paired-eval/v1' and data['environment'] == environment
            and environment['source_tree'] == tree, 'evaluation environment mismatch')
    for key in ('provider', 'model', 'sampling', 'permissions', 'budget', 'rubric_sha256'):
        token(environment, key)
    corpus = ROOT / 'benchmarks/agent/final-eval'
    frozen = (corpus / 'cases.json').read_bytes()
    require(sha256(frozen).hexdigest() == json_object((corpus / 'freeze.json').read_bytes())['files']['cases.json'],
            'frozen corpus changed')
    prompts = {r['case_id']: r['prompt'] for r in json_object(frozen)['cases']}
    tasks = data['tasks']
    require(isinstance(tasks, list) and type(data['responses']) is list, 'invalid task or response list')
    require(len({t['id'] for t in tasks}) == len(tasks) and len({token(t, 'prompt').strip() for t in tasks})
            == len(tasks), 'duplicate evaluation task')
    require(all(t['group'] in ('frozen', 'flagship') and type(t['project']) is bool for t in tasks),
            'unknown evaluation group')
    original = [t for t in tasks if t['group'] == 'frozen']
    added = [t for t in tasks if t['group'] == 'flagship']
    require({t['id']: t['prompt'] for t in original} == prompts and len(original) == 100
            and len(added) >= 40 and sum(t['project'] for t in added) >= 25, 'incomplete frozen or flagship set')
    records = data['responses']
    require(all(r['environment'] == environment for r in records), 'mixed model or evaluation settings')
    require(not {'metrics', 'summary', 'passed', 'scores'} & data.keys(), 'supply per-task records only')
    result = {}
    for group, subset, arms in [('frozen', original, ('off', 'on')),
                                ('flagship', added, ('off', 'v114', 'v115', 'on'))]:
        ids = {t['id'] for t in subset}
        result[group] = paired_scores(subset, [r for r in records if r['task'] in ids], arms)
    task_ids = {t['id'] for t in tasks}
    require(all(r['task'] in task_ids for r in records), 'unknown evaluation response')
    require(len({r['request_id'] for r in records}) == len(records)
            and len({' '.join(r['response'].split()) for r in records}) == len(records), 'reused response')
    return dict(groups=result, scope='SCORE_RECOMPUTATION_ONLY',
                missing=['provider receipt authentication', 'independent corpus and execution review'])
