"""Compute v1.1.5 release gates from signed evidence; no gate state is hardcoded.

Each gate in GATE_REGISTRY closes only when signed, unexpired, unrevoked,
independently reviewed evidence bundles bound to the evaluated commit/tree
satisfy the gate predicate recomputed from the raw artifacts. A bundle is a
directory with gate.json (schema gles.v115-gate-evidence/v1), executor.sig,
the manifest-listed artifact files, and optionally review.json + review.sig.
Manual status fields are rejected: unknown fields fail validation and the
gate state is derived, never read from the evidence.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
from zipfile import BadZipFile

from check_v113_acceptance import git
from check_v114_acceptance import obligations
from closure_criteria import Criterion, VerifiedEvidence, compose
from engine_evidence import verify as verify_engine
from validate_closure_receipt import digest, require, safe_path, utc, verify_signature


SCHEMA = 'gles.v115-g03-signed-replay/v1'
SCOPE = {'g03-linux': 'ENGINE_HOST_SOFTWARE_OBSERVATION', 'g03-android': 'ENGINE_EMULATOR_OBSERVATION'}
CRITERIA = {key: Criterion(value) for key, value in SCOPE.items()}


def json_object(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'duplicate JSON field')
            result[key] = value
        return result
    value = json.loads(raw, object_pairs_hook=pairs)
    require(type(value) is dict, 'JSON object required')
    return value


def read_bundle(path, trust, *, commit, tree, now):
    path = path.resolve(strict=True)
    raw = safe_path(path, 'closure.json').read_bytes()
    receipt = json_object(raw)
    require(set(receipt) == {'schema', 'receipt_id', 'executor', 'source_commit', 'source_tree',
                             'created_at', 'expires_at', 'observation_sha256'},
            'unknown G03 closure fields')
    require(receipt['schema'] == SCHEMA and
            (receipt['source_commit'], receipt['source_tree']) == (commit, tree),
            'G03 closure source commit/tree mismatch')
    for key in ('receipt_id', 'executor'):
        require(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}', receipt[key]), f'invalid identity: {key}')
    verify_signature(path, 'executor.sig', raw, receipt['executor'], 'executor', trust)
    start, expires = utc(receipt['created_at']), utc(receipt['expires_at'])
    require(start <= now and start < expires, 'invalid G03 closure timeline')
    observed = safe_path(path, 'observation.json').read_bytes()
    require(digest(observed) == receipt['observation_sha256'], 'G03 observation hash mismatch')
    observation = verify_engine(path, json_object(observed))
    kind = observation['kind']
    require(kind in SCOPE and observation['grade'] == SCOPE[kind] and
            (observation['source_commit'], observation['source_tree']) == (commit, tree),
            'G03 observation does not match the registered criteria')
    # Derive an execution ID from the actual run logs, so a new label cannot count it twice.
    logs = [observation['artifacts'][name] for name in ('positive.log', 'negative.log')]
    execution = digest(''.join(logs).encode())
    manifest = digest(json.dumps(observation['artifacts'], sort_keys=True).encode())
    if digest(raw) in trust.get('revoked_receipt_sha256', []):
        status = 'RETRACTED'
    elif now >= expires:
        status = 'EXPIRED'
    elif not (path / 'review.json').exists():
        status = 'EVIDENCE_READY'
    else:
        reviewed = safe_path(path, 'review.json').read_bytes()
        review = json_object(reviewed)
        require(set(review) == {'reviewer', 'receipt_sha256', 'reviewed_at', 'verdict'}
                and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}', review['reviewer'])
                and review['reviewer'] != receipt['executor'] and review['receipt_sha256'] == digest(raw),
                'G03 review does not bind an independent reviewer to the receipt')
        verify_signature(path, 'review.sig', reviewed, review['reviewer'], 'reviewer', trust)
        require(start <= utc(review['reviewed_at']) <= now and utc(review['reviewed_at']) < expires,
                'G03 review outside evidence lifetime')
        status = {'APPROVED': 'CLOSED', 'REJECTED': 'FAILED', 'PENDING': 'INDEPENDENT_REVIEW_PENDING'}[review['verdict']]
    return VerifiedEvidence(receipt['receipt_id'], execution, manifest, commit, tree, SCOPE[kind], (kind,), status)


def evaluate(paths, trust_file, *, commit, tree, was_closed=False, now=None):
    now = now or datetime.now(timezone.utc)
    trust_path = trust_file.resolve(strict=True)
    require(not any(trust_path.is_relative_to(path.resolve()) for path in paths), 'trust must be maintained separately')
    trust = json_object(trust_path.read_bytes())
    keys = [actor['public_key'] for actor in trust['actors'].values()]
    require(len(keys) == len(set(keys)), 'duplicate trust keys')
    evidence = [read_bundle(path, trust, commit=commit, tree=tree, now=now) for path in paths]
    result = compose(CRITERIA, [tuple(CRITERIA)], evidence, commit=commit, tree=tree, was_closed=was_closed)
    return {**result, 'scope': 'G03_FIXED_REPLAY_ONLY',
            'receipts': {row.receipt_id: row.closure for row in evidence}}



GATE_SCHEMA = 'gles.v115-gate-evidence/v1'
ARTIFACT_SCHEMA = 'gles.v115-gate-artifact/v1'
IDENTITY = r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}'
# A manual verdict inside evidence must never be able to close a gate.
FORBIDDEN_ARTIFACT_FIELDS = {'status', 'verdict', 'closure', 'technical_ready', 'release_authorized'}
STRATEGIES = {'discard-dead-attachment', 'fence-ring-reuse', 'texture-mip-selection',
              'resolve-msaa-once', 'compute-to-fragment', 'coherent-framebuffer-fetch'}
ENGINES = {'cocos', 'unity', 'godot', 'filament'}
LINES = {f'g{index:02}' for index in range(1, 9)}
ORDERS = {f'b{index:02}' for index in range(1, 21)}


def _strings(value):
    require(type(value) is list and all(type(item) is str and item for item in value),
            'expected a list of non-empty strings')
    return set(value)


def _number(value):
    require(type(value) in (int, float) and value == value, 'expected a finite number')
    return value


def _historical(artifacts, required_ids):
    covered = set()
    for row in artifacts:
        ids = _strings(row['obligation_ids'])
        require(ids <= required_ids, 'historical evidence claims an unregistered obligation')
        covered |= ids
    missing = sorted(required_ids - covered)
    return not missing, {'covered_obligations': len(covered),
                         'required_obligations': len(required_ids),
                         'missing_obligations': missing[:16],
                         'missing_count': len(missing)}


def _physical_gpu(artifacts, _required_ids):
    by_class = {}
    for row in artifacts:
        require(row['hardware_kind'] == 'physical', 'software or emulator run cannot close the physical GPU gate')
        require(type(row['gpu_class']) is str and row['gpu_class'], 'gpu_class required')
        require(type(row['backend']) is str and row['backend'], 'backend required')
        require(type(row['thermal_state']) is str and row['thermal_state'], 'thermal_state required')
        require(_number(row['power_w']) > 0, 'measured power_w required')
        entry = by_class.setdefault(row['gpu_class'], {'max_duration_s': 0, 'strategies': set(), 'hdr': False})
        entry['max_duration_s'] = max(entry['max_duration_s'], _number(row['duration_s']))
        entry['strategies'] |= _strings(row['strategies'])
        entry['hdr'] = entry['hdr'] or row['hdr_display'] is True
    qualified = sorted(name for name, entry in by_class.items()
                       if entry['max_duration_s'] >= 1800 and STRATEGIES <= entry['strategies'])
    satisfied = len(qualified) >= 2 and any(entry['hdr'] for entry in by_class.values())
    return satisfied, {'gpu_classes': sorted(by_class), 'qualified_classes': qualified,
                       'required_classes': 2, 'hdr_display_observed': any(
                           entry['hdr'] for entry in by_class.values())}


def _engine_business(artifacts, _required_ids):
    engines, lines, orders, fallbacks = set(), set(), set(), set()
    for row in artifacts:
        require(row['backend'] == 'native-gles', 'engine evidence must use the native GLES backend')
        require(type(row['engine']) is str and row['engine'], 'engine required')
        require(type(row['engine_version']) is str and row['engine_version'], 'engine_version required')
        engines.add(row['engine'])
        lines |= _strings(row['lines'])
        orders |= _strings(row['orders'])
        fallbacks |= _strings(row['failure_fallbacks'])
    satisfied = ENGINES <= engines and LINES <= lines and ORDERS <= orders and len(fallbacks) >= 2
    return satisfied, {'engines': sorted(engines), 'missing_engines': sorted(ENGINES - engines),
                       'lines': sorted(lines), 'missing_lines': sorted(LINES - lines),
                       'orders': len(orders & ORDERS), 'missing_orders': sorted(ORDERS - orders),
                       'failure_fallbacks': len(fallbacks), 'required_failure_fallbacks': 2}


def _provider(artifacts, _required_ids):
    best = None
    for row in artifacts:
        require(type(row['provider']) is str and row['provider'], 'provider required')
        require(type(row['model']) is str and row['model'], 'model required')
        counts = {key: _number(row[key]) for key in
                  ('frozen_cases', 'flagship_cases', 'project_loop_cases', 'responses', 'p0_illegal')}
        rates = {key: _number(row[key]) for key in ('first_run_rate', 'false_positive_rate')}
        ok = (counts['frozen_cases'] >= 100 and counts['flagship_cases'] >= 40
              and counts['project_loop_cases'] >= 25 and counts['responses'] >= 100
              and counts['p0_illegal'] == 0 and rates['first_run_rate'] >= 0.90
              and rates['false_positive_rate'] <= 0.05)
        best = ok or bool(best)
    return bool(best), {'evaluations': len(artifacts),
                        'required': {'frozen_cases': 100, 'flagship_cases': 40,
                                     'project_loop_cases': 25, 'p0_illegal': 0,
                                     'first_run_rate_min': 0.90, 'false_positive_rate_max': 0.05}}


def _final_ci(artifacts, _required_ids):
    satisfied = False
    runs = []
    for row in artifacts:
        require(type(row['ci_provider']) is str and row['ci_provider'], 'ci_provider required')
        require(type(row['run_id']) is str and row['run_id'], 'run_id required')
        profiles = _strings(row['profiles'])
        runs.append(row['run_id'])
        satisfied = satisfied or (
            row['conclusion'] == 'success' and {'core', 'engineering', 'lab'} <= profiles
            and _number(row['tests_passed']) > 0 and _number(row['tests_skipped']) == 0)
    return satisfied, {'ci_runs': runs, 'required_profiles': ['core', 'engineering', 'lab']}


# Registry: predicate + artifact kind + environment binding keys per gate.
# blocked_without names the external resource that makes a missing-evidence
# gate BLOCKED rather than merely OPEN; it is data, not a fixed state.
GATE_REGISTRY = {
    'historical_closures': {
        'kind': 'obligation-coverage', 'predicate': _historical,
        'environment_keys': ('validator_version',), 'blocked_without': None,
        'needs': 'signed coverage evidence for every retained obligation id '
                 '(historical + v1.1.3 + v1.1.4) with independent review'},
    'physical_gpu_matrix': {
        'kind': 'physical-gpu-run', 'predicate': _physical_gpu,
        'environment_keys': ('hardware_kind', 'backend'), 'blocked_without': None,
        'needs': '>=2 physical GPU classes, six strategies each, >=1800s run, '
                 'thermal state, measured power and an HDR display observation'},
    'engine_business_matrix': {
        'kind': 'engine-run', 'predicate': _engine_business,
        'environment_keys': ('platform',), 'blocked_without': None,
        'needs': 'Cocos/Unity/Godot/Filament native-GLES runs covering G01-G08, '
                 'B01-B20 and >=2 complete failure/fallback paths'},
    'provider_evaluation': {
        'kind': 'provider-eval', 'predicate': _provider,
        'environment_keys': ('provider', 'model'),
        'blocked_without': 'a real model provider with budget, project inputs and '
                           'an independent scorer; no provider is configured in-repo',
        'needs': 'frozen 100 + flagship >=40 + project-loop >=25 real responses '
                 'meeting P0=0, first-run >=90%, false-positive <=5%'},
    'final_main_ci': {
        'kind': 'ci-run', 'predicate': _final_ci,
        'environment_keys': ('ci_provider',), 'blocked_without': None,
        'needs': 'a successful full CI run on the evaluated commit/tree building '
                 'core, engineering and lab with zero skipped tests'},
}


def read_gate_bundle(path, trust, *, commit, tree, now):
    """Verify one signed gate-evidence bundle; return its derived record."""
    path = path.resolve(strict=True)
    raw = safe_path(path, 'gate.json').read_bytes()
    receipt = json_object(raw)
    require(set(receipt) == {'schema', 'receipt_id', 'executor', 'gate', 'source_commit',
                             'source_tree', 'created_at', 'expires_at', 'environment', 'artifacts'},
            'unknown gate evidence fields (manual status is not accepted)')
    require(receipt['schema'] == GATE_SCHEMA, 'unknown gate evidence schema')
    gate = receipt['gate']
    require(gate in GATE_REGISTRY, f'no oracle registered for gate: {gate}')
    spec = GATE_REGISTRY[gate]
    require((receipt['source_commit'], receipt['source_tree']) == (commit, tree),
            'gate evidence source commit/tree mismatch')
    for key in ('receipt_id', 'executor'):
        require(type(receipt[key]) is str and re.fullmatch(IDENTITY, receipt[key]),
                f'invalid identity: {key}')
    environment = receipt['environment']
    require(type(environment) is dict and set(spec['environment_keys']) <= set(environment)
            and all(type(environment[key]) is str and environment[key]
                    for key in spec['environment_keys']),
            f'gate environment must bind {spec["environment_keys"]}')
    verify_signature(path, 'executor.sig', raw, receipt['executor'], 'executor', trust)
    start, expires = utc(receipt['created_at']), utc(receipt['expires_at'])
    require(start <= now and start < expires, 'invalid gate evidence timeline')
    manifest = receipt['artifacts']
    require(type(manifest) is list and manifest, 'gate evidence needs at least one artifact')
    artifacts, seen_names = [], set()
    for entry in manifest:
        require(type(entry) is dict and set(entry) == {'path', 'size', 'sha256'},
                'invalid artifact manifest entry')
        require(entry['path'] not in seen_names, 'duplicate artifact in manifest')
        seen_names.add(entry['path'])
        data = safe_path(path, entry['path']).read_bytes()
        require(len(data) == entry['size'] and digest(data) == entry['sha256'],
                f'gate artifact changed: {entry["path"]}')
        artifact = json_object(data)
        require(not FORBIDDEN_ARTIFACT_FIELDS & set(artifact),
                'manual status field in gate artifact is rejected')
        require(artifact.get('schema') == ARTIFACT_SCHEMA and artifact.get('gate') == gate
                and artifact.get('kind') == spec['kind']
                and (artifact.get('source_commit'), artifact.get('source_tree')) == (commit, tree),
                'gate artifact does not match the registered oracle binding')
        bound = artifact.get('environment')
        require(type(bound) is dict
                and all(bound.get(key) == environment[key] for key in spec['environment_keys']),
                'gate artifact environment does not match the receipt environment')
        artifacts.append(artifact)
    execution = digest(json.dumps(manifest, sort_keys=True).encode())
    if digest(raw) in trust.get('revoked_receipt_sha256', []):
        state = 'RETRACTED'
    elif now >= expires:
        state = 'EXPIRED'
    elif not (path / 'review.json').exists():
        state = 'EVIDENCE_READY'
    else:
        reviewed = safe_path(path, 'review.json').read_bytes()
        review = json_object(reviewed)
        require(set(review) == {'reviewer', 'receipt_sha256', 'reviewed_at', 'verdict'}
                and type(review['reviewer']) is str
                and re.fullmatch(IDENTITY, review['reviewer'])
                and review['reviewer'] != receipt['executor']
                and review['receipt_sha256'] == digest(raw),
                'gate review does not bind an independent reviewer to the receipt')
        verify_signature(path, 'review.sig', reviewed, review['reviewer'], 'reviewer', trust)
        require(start <= utc(review['reviewed_at']) <= now and utc(review['reviewed_at']) < expires,
                'gate review outside evidence lifetime')
        require(review['verdict'] in {'APPROVED', 'REJECTED', 'PENDING'}, 'invalid review verdict')
        state = {'APPROVED': 'CLOSED', 'REJECTED': 'FAILED',
                 'PENDING': 'INDEPENDENT_REVIEW_PENDING'}[review['verdict']]
    return {'gate': gate, 'receipt_id': receipt['receipt_id'], 'execution_id': execution,
            'state': state, 'artifacts': artifacts}


def compute_gates(gate_paths, trust_file, *, commit, tree, required_ids, scoped=None, now=None):
    """Derive every gate state from evidence present; missing evidence stays open."""
    now = now or datetime.now(timezone.utc)
    records = []
    if gate_paths:
        trust_path = trust_file.resolve(strict=True)
        require(not any(trust_path.is_relative_to(path.resolve()) for path in gate_paths),
                'trust must be maintained separately')
        trust = json_object(trust_path.read_bytes())
        keys = [actor['public_key'] for actor in trust['actors'].values()]
        require(len(keys) == len(set(keys)), 'duplicate trust keys')
        records = [read_gate_bundle(path, trust, commit=commit, tree=tree, now=now)
                   for path in gate_paths]
        seen = set()
        for record in records:
            keys = {('receipt', record['receipt_id']), ('execution', record['execution_id'])}
            require(not seen & keys, 'duplicate gate receipt or execution')
            seen |= keys
    gates, details = {}, {}
    for gate, spec in GATE_REGISTRY.items():
        rows = [row for row in records if row['gate'] == gate]
        closed = [row for row in rows if row['state'] == 'CLOSED']
        artifacts = [artifact for row in closed for artifact in row['artifacts']]
        satisfied, facts = (spec['predicate'](artifacts, required_ids) if artifacts
                            else (False, {}))
        reasons = []
        if satisfied:
            state = 'CLOSED'
            reasons.append(f'predicate satisfied by {len(closed)} independently reviewed '
                           f'evidence bundle(s) bound to {commit[:12]}')
        elif not rows:
            state = 'BLOCKED' if spec['blocked_without'] else 'OPEN'
            reasons.append(f'no registered evidence bundle present; needs {spec["needs"]}')
            if spec['blocked_without']:
                reasons.append(f'blocked on {spec["blocked_without"]}')
        elif closed:
            state = 'OPEN'
            reasons.append(f'{len(closed)} reviewed bundle(s) present but the gate '
                           f'predicate is not yet satisfied; needs {spec["needs"]}')
        elif all(row['state'] == 'EXPIRED' for row in rows):
            state = 'EXPIRED'
            reasons.append('all evidence bundles for this gate have expired')
        elif all(row['state'] == 'RETRACTED' for row in rows):
            state = 'RETRACTED'
            reasons.append('all evidence bundles for this gate are revoked in the trust file')
        elif any(row['state'] == 'FAILED' for row in rows):
            state = 'FAILED'
            reasons.append('independent review rejected the evidence for this gate')
        elif any(row['state'] == 'INDEPENDENT_REVIEW_PENDING' for row in rows):
            state = 'INDEPENDENT_REVIEW_PENDING'
            reasons.append('evidence present; independent review is still pending')
        else:
            state = 'EVIDENCE_READY'
            reasons.append('evidence present but no independent review; '
                           'unreviewed evidence cannot close a gate')
        if gate == 'engine_business_matrix' and scoped:
            reasons.append(f'G03 fixed-replay scoped review: {scoped.get("closure", "OPEN")} '
                           '(subset only; does not close the engine matrix)')
        gates[gate] = state
        details[gate] = {'state': state, 'reasons': reasons, 'facts': facts,
                         'receipts': {row['receipt_id']: row['state'] for row in rows}}
    return gates, details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', action='append', type=Path, default=[],
                        help='G03 signed fixed-replay bundle (repeatable)')
    parser.add_argument('--gate-bundle', action='append', type=Path, default=[],
                        help='signed gate-evidence bundle (repeatable)')
    parser.add_argument('--trust', type=Path)
    parser.add_argument('--commit', default='HEAD')
    parser.add_argument('--was-closed', action='store_true')
    args = parser.parse_args()
    if (args.bundle or args.gate_bundle) and not args.trust:
        parser.error('--bundle/--gate-bundle require --trust separate from the evidence')
    try:
        require(args.commit == 'HEAD' or re.fullmatch(r'[0-9a-f]{40}', args.commit), 'invalid commit')
        commit, tree = git('rev-parse', args.commit + '^{commit}', args.commit + '^{tree}').splitlines()
        _, history, groups = obligations()
        scoped = (evaluate(args.bundle, args.trust, commit=commit, tree=tree, was_closed=args.was_closed)
                  if args.bundle else {'scope': 'G03_FIXED_REPLAY_ONLY', 'closure': 'OPEN'})
        required_ids = {identifier for ids in groups.values() for identifier in ids}
        gates, details = compute_gates(args.gate_bundle, args.trust, commit=commit, tree=tree,
                                       required_ids=required_ids, scoped=scoped)
        report = {'source_commit': commit, 'source_tree': tree,
                  'retained_contract': {key: len(ids) for key, ids in groups.items()},
                  'historical_sources': history['files'], 'scoped_review': scoped,
                  'release_gates': gates, 'gate_details': details,
                  'technical_ready': all(state == 'CLOSED' for state in gates.values()),
                  'release_authorized': False}
    except (OSError, KeyError, TypeError, ValueError, ImportError, BadZipFile, subprocess.SubprocessError) as error:
        parser.exit(2, f'{error}\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
