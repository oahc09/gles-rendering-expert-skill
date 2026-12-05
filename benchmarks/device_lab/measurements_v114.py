"""Normalize versioned GPU timing and energy observations without substituting proxies."""
import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
from statistics import median

from evidence_v112 import json_object


ENERGY_UNITS = {'J': Fraction(1), 'uJ': Fraction(1, 1_000_000),
                'uWs': Fraction(1, 1_000_000), 'uWh': Fraction(36, 10_000)}
PRESENT_SOURCES = {'egl_display_present', 'surfaceflinger_actual_present'}
FIELDS = ('cpu_submit_ns', 'gpu_execution_ns', 'present_latency_ns', 'frame_interval_ns',
          'gpu_frequency_hz', 'gpu_busy_percent', 'memory_bytes')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def token(row, field):
    value = row.get(field)
    require(isinstance(value, str) and value.strip(), f'missing {field}')
    return value


def energy(raw):
    require(raw['schema'] == 'gles.energy-observation/v1', 'unknown energy schema')
    method = raw['sampling_method']
    hardware = raw.get('hardware_kind', 'unknown')
    require(hardware in {'physical', 'emulator', 'software', 'unknown'}, 'invalid hardware provenance')
    result = {'schema': 'gles.energy-evidence/v1', 'grade': 'E0', 'energy_joules': None,
              'scope': None, 'source': raw.get('source'), 'unit': None, 'sampling_method': method,
              'sample_count': 0, 'attribution': 'NONE', 'hardware_kind': hardware, 'limitations': []}
    if method == 'unavailable':
        result['limitations'].append(token(raw, 'reason'))
        return result
    if method == 'activity':
        token(raw, 'source')
        values = raw['activity']
        require(isinstance(values, dict) and values and set(values) <= {
            'gpu_frequency_hz', 'gpu_busy_percent', 'thermal_state', 'hardware_counters'}, 'unknown activity data')
        for key in ('gpu_frequency_hz', 'gpu_busy_percent'):
            if key in values:
                require(number(values[key]) and (key != 'gpu_busy_percent' or values[key] <= 100),
                        f'invalid {key}')
        if 'thermal_state' in values:
            token(values, 'thermal_state')
        if 'hardware_counters' in values:
            counters = values['hardware_counters']
            require(isinstance(counters, dict) and counters and all(number(value) for value in counters.values()),
                    'invalid activity counters')
        result.update(grade='E1', activity=values, limitations=['ACTIVITY_IS_NOT_ENERGY'])
        return result
    require(method in {'cumulative_periodic', 'cumulative_event'}, 'unsupported energy sampling method')
    if hardware != 'physical':
        result['limitations'].append('PHYSICAL_ENERGY_UNAVAILABLE')
        return result
    source = token(raw, 'source')
    clock_domain = token(raw, 'clock_domain')
    source_kind = raw['source_kind']
    scope = raw['scope']
    unit = raw['unit']
    require(unit in ENERGY_UNITS, 'energy counter unit required')
    token(raw, 'counter_id')
    conditions = raw['conditions']
    require(type(conditions.get('charging')) is bool, 'charging state unknown')
    require(number(conditions.get('screen_brightness')) and
            number(conditions.get('refresh_rate_hz')) and conditions['refresh_rate_hz'] > 0,
            'brightness or refresh rate unknown')
    for key in ('thermal_state', 'power_boundary'):
        token(conditions, key)
    method_grade, attribution = {
        'battery_energy': ('E2', 'BATTERY_WINDOW'), 'device_energy': ('E2', 'WHOLE_DEVICE_WINDOW'),
        'hardware_rail': ('E3', 'MEASURED_SUBSYSTEM'), 'calibrated_meter': ('E4', 'METER_BOUNDARY'),
    }.get(source_kind, (None, None))
    require(method_grade is not None, 'unsupported energy source')
    if source_kind in {'battery_energy', 'device_energy'}:
        required = 'Battery' if source_kind == 'battery_energy' else 'Device'
        require(scope == required and not conditions['charging'], 'invalid battery/device attribution or charging')
    elif source_kind == 'hardware_rail':
        require(scope in {'GPU', 'SoC'} and bool(token(raw, 'attribution_ref')), 'rail attribution missing')
    else:
        require(scope in {'GPU', 'SoC', 'Device', 'Battery', 'External Meter'}, 'unknown meter scope')
        token(raw, 'calibration_ref')
        token(raw, 'attribution_ref')
    samples = raw['samples']
    require(isinstance(samples, list) and len(samples) >= 2, 'two counter samples required')
    modulus = raw.get('counter_modulus')
    require(modulus is None or type(modulus) is int and modulus > 1, 'invalid counter modulus')
    delta = 0
    previous = None
    for sample in samples:
        stamp, count = sample['timestamp_ns'], sample['value']
        require(type(stamp) is int and stamp >= 0 and type(count) is int and count >= 0
                and (modulus is None or count < modulus), 'invalid counter sample')
        wrap = sample.get('wrap', False)
        require(type(wrap) is bool, 'invalid wrap marker')
        if previous is None:
            require(not wrap, 'wrap without previous sample')
        else:
            require(stamp > previous['timestamp_ns'], 'counter timestamps must increase')
            increment = count - previous['value']
            if wrap:
                require(modulus is not None and increment < 0, 'wrap differs from counter definition')
                increment += modulus
            require(increment >= 0, 'counter decreased without documented wrap')
            delta += increment
        previous = sample
    start, finish = samples[0]['timestamp_ns'], samples[-1]['timestamp_ns']
    require((raw['start_timestamp_ns'], raw['end_timestamp_ns']) == (start, finish),
            'counter samples do not bound the workload window')
    limits = ['CUMULATIVE_WINDOW_ONLY']
    if method_grade == 'E2':
        limits.append('NO_GPU_ATTRIBUTION')
    result.update(grade=method_grade, scope=scope, source=source, source_kind=source_kind, unit=unit,
                  energy_joules=float(delta * ENERGY_UNITS[unit]), sample_count=len(samples),
                  counter_id=raw['counter_id'], start_timestamp_ns=start, end_timestamp_ns=finish,
                  clock_domain=clock_domain, attribution=attribution, conditions=conditions, limitations=limits,
                  calibration_ref=raw.get('calibration_ref'), attribution_ref=raw.get('attribution_ref'))
    return result


def check_present_samples(metric, source, values):
    require(source in PRESENT_SOURCES, 'present latency requires an actual display present source')
    target = token(metric, 'target')
    clock = token(metric, 'clock_domain')
    token(metric, 'evidence_ref')
    samples = metric.get('present_events')
    require(isinstance(samples, list) and len(samples) == len(values),
            'one matched present event per latency sample required')
    frames = set()
    for event, value in zip(samples, values):
        require(isinstance(event, dict), 'invalid present event')
        submit_id = token(event, 'submitted_frame_id')
        present_id = token(event, 'presented_frame_id')
        require(submit_id == present_id and submit_id not in frames and
                event.get('target') == target and event.get('clock_domain') == clock,
                'present event does not match the target frame and clock')
        frames.add(submit_id)
        start, presented = event.get('submitted_timestamp_ns'), event.get('actual_present_timestamp_ns')
        require(type(start) is int and type(presented) is int and 0 <= start <= presented
                and type(value) is int and presented - start == value,
                'present latency does not match the submitted and actual present timestamps')


def performance(raw):
    require(raw['schema'] == 'gles.performance-observation/v1', 'unknown performance schema')
    result = {'schema': 'gles.performance-evidence/v1', 'metrics': {}}
    token(raw, 'profiler')
    token(raw, 'profiler_version')
    samples = raw['metrics']
    require(set(samples) <= set(FIELDS), 'unknown metric')
    for field in FIELDS:
        metric = samples.get(field)
        if metric is None:
            result['metrics'][field] = None
            continue
        source = token(metric, 'source')
        token(metric, 'thermal_state')
        period = metric.get('sampling_period_ns')
        require(period is None or type(period) is int and period > 0, 'invalid sampling period')
        if field == 'gpu_execution_ns':
            require(source in {'EXT_disjoint_timer_query', 'gpu_render_stages', 'verified_vendor_gpu_timer'},
                    'GPU time requires a real GPU timing source')
            if source == 'EXT_disjoint_timer_query':
                require(metric.get('asynchronous') is True and metric.get('disjoint') is False,
                        'timer result may be disjoint or blocking')
        values = metric['samples']
        require(isinstance(values, list) and values and all(number(value) for value in values), 'invalid samples')
        require(field != 'gpu_busy_percent' or max(values) <= 100, 'invalid busy percentage')
        if field == 'present_latency_ns':
            check_present_samples(metric, source, values)
        ordered = sorted(values)
        percentiles = {f'p{p}': ordered[(p * len(ordered) + 99) // 100 - 1] for p in (50, 95, 99)}
        result['metrics'][field] = {**metric, **percentiles, 'valid_samples': len(values)}
    result.update(profiler=raw['profiler'], profiler_version=raw['profiler_version'])
    return result


def compare(raw):
    """Classify paired observations for one workload and one declared measurement boundary."""
    require(raw['schema'] == 'gles.energy-comparison/v1', 'unknown comparison schema')
    if raw['legal'] is not True:
        return {'decision_outcome': 'BLOCKED', 'selection': 'baseline'}
    if raw['quality_pass'] is not True:
        return {'decision_outcome': 'QUALITY_FAIL', 'selection': 'baseline'}
    profile = raw['measurement_profile']
    for key in ('workload_id', 'source_tree', 'device_id', 'environment_sha256', 'quality_profile', 'phase'):
        token(profile, key)
    limits = raw['limits']
    for field in ('frame_p95_ns', 'memory_bytes'):
        require(number(limits[field]) and limits[field] > 0, f'invalid {field} limit')
    aa, ab = raw['aa'], raw['paired']
    require(len(aa) >= 2 and all(row['arm'] == 'A' for row in aa), 'A/A noise requires two baseline runs')
    arms = [row['arm'] for row in ab]
    require(arms in (['A', 'B', 'B', 'A'], ['B', 'A', 'A', 'B']), 'AB/BA requires two opposite-order pairs')
    measurements = {}
    energy_identity = set()
    for run in [*aa, *ab]:
        require(run['measurement_profile'] == profile, 'workload or environment changed between runs')
        require(type(run['frames']) is int and run['frames'] > 0
                and type(run['duration_ns']) is int and run['duration_ns'] > 0, 'invalid run window')
        require(run['run_id'] not in measurements, 'duplicate run')
        for field in ('frame_p95_ns', 'memory_bytes'):
            require(number(run[field]), f'missing {field}')
        observation = energy(run['energy'])
        if observation['energy_joules'] is not None:
            start, finish = run.get('start_timestamp_ns'), run.get('end_timestamp_ns')
            clock = token(run, 'clock_domain')
            require(type(start) is int and type(finish) is int and start >= 0
                    and finish - start == run['duration_ns'], 'invalid workload window endpoints')
            require((observation['start_timestamp_ns'], observation['end_timestamp_ns'], observation['clock_domain'])
                    == (start, finish, clock), 'energy window or clock differs from the workload window')
            energy_identity.add((observation['grade'], observation['scope'], observation['source'],
                                 observation['counter_id'], observation['sampling_method'], observation['unit'],
                                 observation['calibration_ref'], observation['attribution_ref'],
                                 json.dumps(observation['conditions'], sort_keys=True)))
        measurements[run['run_id']] = {'frame': run['frame_p95_ns'],
                                      'energy': None if observation['energy_joules'] is None else
                                      observation['energy_joules'] / run['frames']}
    if any(row['arm'] == 'B' and any(row[key] > limits[key] for key in ('frame_p95_ns', 'memory_bytes'))
           for row in ab):
        return {'decision_outcome': 'REGRESSION', 'selection': 'baseline', 'reason': 'HARD_LIMIT'}
    require(len(energy_identity) <= 1, 'energy comparison boundaries differ')
    require(len({row['duration_ns'] for row in [*aa, *ab]}) == 1, 'comparison windows differ')

    def paired_delta(metric):
        values = [measurements[row['run_id']][metric] for row in [*aa, *ab]]
        if any(value is None for value in values):
            return None
        baseline = values[:len(aa)]
        noise = max(baseline) - min(baseline)
        pair_values = values[len(aa):]
        deltas = [pair_values[i + 1] - pair_values[i] if arms[i] == 'A'
                  else pair_values[i] - pair_values[i + 1] for i in (0, 2)]
        sign = -1 if all(delta < -noise for delta in deltas) else 1 if all(delta > noise for delta in deltas) else 0
        return {'noise_range': noise, 'paired_deltas': deltas, 'median_delta': median(deltas), 'direction': sign}

    frame, joules = paired_delta('frame'), paired_delta('energy')
    directions = (frame['direction'], 0 if joules is None else joules['direction'])
    if directions in {(-1, 1), (1, -1)}:
        outcome = 'INCONCLUSIVE'
    elif 1 in directions:
        outcome = 'REGRESSION'
    elif directions == (-1, -1):
        outcome = 'BALANCED_GAIN'
    elif directions[0] == -1:
        outcome = 'PERFORMANCE_GAIN'
    elif directions[1] == -1:
        outcome = 'ENERGY_GAIN'
    elif any(delta != 0 for measure in (frame, joules) if measure for delta in measure['paired_deltas']):
        outcome = 'INCONCLUSIVE'
    else:
        outcome = 'NO_GAIN'
    return {'decision_outcome': outcome, 'selection': 'baseline', 'frame_p95_ns': frame, 'energy_j_per_frame': joules,
            'energy_scope': next(iter(energy_identity))[1] if joules is not None else None,
            'measurement_profile': profile}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=['energy', 'performance', 'compare'])
    parser.add_argument('input', type=Path)
    args = parser.parse_args()
    try:
        normalizer = {'energy': energy, 'performance': performance, 'compare': compare}[args.kind]
        print(json.dumps(normalizer(json_object(args.input.read_bytes())), indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        parser.exit(2, f'{error}\n')
