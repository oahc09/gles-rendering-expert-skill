"""Check the development baseline and replay scoped evidence independently of release approval."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import BadZipFile

from check_v112_baseline import MINIMUM, ROOT
from check_v113_acceptance import git
from check_v114_acceptance import obligations
from check_v115_acceptance import GATE_REGISTRY, compute_gates, json_object, read_gate_bundle
from engine_evidence import record as engine_record
from v116_observations import gpu_trial, provider_trial
from validate_closure_receipt import digest, require, safe_path

LEDGER = ROOT / 'docs/v1.1.6/obligations.json'
PIN = 'f037d1de0c8d68b843c97b4f57e63d7ad7889bf9f0741eef53a476f46f00b771'
G04 = 'g04-emulator-raw/v1'
G04_VERIFIER = ROOT / 'examples/android_cases/resource-switch/verify-g04.py'


def baseline():
    data = json_object(LEDGER.read_bytes())
    require(digest(json.dumps(data, sort_keys=True).encode()) == PIN, 'obligation contract changed')
    require(git('rev-parse', data['base_commit'] + '^{tree}') == data['base_tree'], 'wrong planning tree')
    skill = (ROOT / 'SKILL.md').read_text(encoding='utf-8').split('---', 2)[1]
    require(re.findall(r'^  version: (\S+)$', skill, re.M) == ['1.1.6'], 'wrong development version')
    _, history, groups = obligations()
    inherited = {key for group in groups.values() for key in group}
    inherited.update(f'V115-W{i:02}' for i in range(10))
    current = {f'V116-PR{i:02}' for i in range(1, 10)}
    rows = data['obligations']
    ids = {row['id'] for row in rows}
    require(ids == inherited | current and len(ids) == len(rows), 'missing or duplicate obligation')
    for row in rows:
        require(row['gate'] in GATE_REGISTRY and set(row['dependencies'] or []) <= ids,
                f"invalid mapping: {row['id']}")
    return {'version': '1.1.6', 'scope': 'DEVELOPMENT_PREVIEW', 'base_commit': data['base_commit'],
            'base_tree': data['base_tree'], 'historical_sources': history['files'],
            'inherited': len(inherited), 'new': len(current), 'minimum': MINIMUM,
            'registered_obligation_oracles': [row['id'] for row in rows if row['oracle']],
            'missing_oracles': [row['id'] for row in rows if not row['oracle']]}


def raw_inventory(root, row):
    require(set(row) == {'schema', 'kind', 'gate', 'environment', 'source_commit', 'source_tree',
                         'artifacts'}, 'unexpected raw descriptor fields')
    folder = root / 'raw'
    require(folder.resolve(strict=True) == folder, 'raw directory must be local to the bundle')
    files = row['artifacts']
    require(type(files) is dict and files, 'missing raw artifact hashes')
    require(set(files) == {file.name for file in folder.iterdir()}, 'incomplete signed raw inventory')
    for name, fingerprint in files.items():
        require(Path(name).name == name and safe_path(root, 'raw/' + name) == folder / name
                and digest((folder / name).read_bytes()) == fingerprint,
                f'raw artifact changed: {name}')
    return folder


def replay_g04(folder, row, commit, tree):
    require(row['environment'] == {'platform': 'android-emulator-api37'}, 'wrong G04 platform')
    proc = subprocess.run([sys.executable, '-B', str(G04_VERIFIER), '--strict', str(ROOT), str(folder)],
                          capture_output=True, encoding='utf-8', timeout=120)
    require(proc.returncode == 0, proc.stderr.strip())
    result = json_object(proc.stdout)
    require(result['artifacts'] == row['artifacts'] and result['verification_level'] == 'FULL',
            'incomplete signed raw inventory')
    require((result['source_head'], result['source_tree']) == (commit, tree), 'wrong G04 source')
    return {key: result[key] for key in ('scope', 'event_locations', 'fallbacks', 'apk_sha256')}


def replay_engine(folder, row, commit, tree):
    kind = row['kind'].split('-raw/')[0]
    platform = 'linux' if kind == 'g03-linux' else 'android-emulator-api37'
    require(row['environment'] == {'platform': platform}, 'wrong engine platform')
    facts = engine_record(kind, folder, commit, strict=kind == 'g06-emulator')
    require(facts['source_tree'] == tree and facts['artifacts'] == row['artifacts'],
            'engine inputs differ from the signed inventory')
    return dict(facts, scope='FIXED_ENGINE_OBSERVATION', business_orders_closed=[])


def replay_trial(folder, row, commit, tree):
    require(set(row['artifacts']) == {'trial.json'}, 'expected exactly trial.json')
    raw = (folder / 'trial.json').read_bytes()
    require(digest(raw) == row['artifacts']['trial.json'], 'trial changed during replay')
    data = json_object(raw)
    require(data['source_commit'] == commit, 'wrong trial commit')
    evaluate = gpu_trial if row['gate'] == 'physical_gpu_matrix' else provider_trial
    return evaluate(data, row['environment'], tree)


RAW_ORACLES = {
    G04: ('engine_business_matrix', replay_g04),
    'g03-linux-raw/v1': ('engine_business_matrix', replay_engine),
    'g03-android-raw/v1': ('engine_business_matrix', replay_engine),
    'g06-emulator-raw/v1': ('engine_business_matrix', replay_engine),
    'gpu-trial-raw/v1': ('physical_gpu_matrix', replay_trial),
    'paired-eval-raw/v1': ('provider_evaluation', replay_trial),
}


def readiness(gates):
    return set(gates) == set(GATE_REGISTRY) and all(state == 'CLOSED' for state in gates.values())


def pending_inputs(gate):
    option = '--bundle'
    files = ['gate.json', 'executor.sig', 'review.json', 'review.sig']
    if gate == 'historical_closures':
        option = '--historical-bundle'
        files[0] = 'receipt.json'
        files[2] = 'review file named by receipt.json independent_review_ref'
        files.append('V114-W01 fence receipts and checkpoints')
    elif gate == 'final_main_ci':
        option = '--gate-bundle'
        files.extend(['CI descriptor listed in gate.json', 'report ZIP named by descriptor.reports.path'])
    elif gate == 'engine_business_matrix':
        files.extend(['engine descriptor listed in gate.json', 'raw/ (files listed in the signed engine descriptor)'])
    else:
        files.extend(['trial descriptor listed in gate.json', 'raw/trial.json'])
    return {'required_inputs': files, 'input_scope': 'FORMAL' if option != '--bundle' else 'SCOPED_REPLAY',
            'command_template': f'python tools/check_v116_baseline.py {option} /path/to/{gate} --trust /path/to/trust.json'}


def inspect_bundle(path, trust_path, commit, tree, now):
    root = path.resolve(strict=True)
    require(not trust_path.resolve(strict=True).is_relative_to(root), 'external trust required')
    trust = json_object(trust_path.read_bytes())
    keys = [actor['public_key'] for actor in trust['actors'].values()]
    require(len(set(keys)) == len(keys), 'duplicate trust keys')
    gates = {kind: gate for kind, (gate, _) in RAW_ORACLES.items()}
    record = read_gate_bundle(root, trust, commit=commit, tree=tree, now=now, raw_gates=gates)
    require(len(record['artifacts']) == 1, 'one execution required per bundle')
    row = record['artifacts'][0]
    replay = RAW_ORACLES[row['kind']][1]
    facts = replay(raw_inventory(root, row), row, commit, tree)
    return {'review_state': 'REVIEWED' if record['state'] == 'REVIEWED_SUMMARY' else record['state'],
            'receipt_id': record['receipt_id'], 'gate': record['gate'], 'kind': row['kind'],
            'execution_id': digest(json.dumps(row['artifacts'], sort_keys=True).encode()), 'facts': facts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', action='append', type=Path, default=[])
    parser.add_argument('--gate-bundle', action='append', type=Path, default=[])
    parser.add_argument('--historical-bundle', action='append', type=Path, default=[])
    parser.add_argument('--trust', type=Path)
    args = parser.parse_args()
    paths = args.bundle + args.gate_bundle + args.historical_bundle
    if paths and not args.trust:
        parser.error('evidence requires --trust')
    try:
        report = baseline()
        commit, tree = git('rev-parse', 'HEAD', 'HEAD^{tree}').splitlines()
        now = datetime.now(timezone.utc)
        require(all(not args.trust.resolve().is_relative_to(path.resolve()) for path in paths),
                'trust file inside evidence')
        required = set(report['missing_oracles'] + report['registered_obligation_oracles'])
        gates, details = compute_gates(args.gate_bundle, args.trust, commit=commit, tree=tree,
                                       required_ids=required, historical_paths=args.historical_bundle, now=now)
        for gate, detail in details.items():
            if detail['state'] != 'CLOSED':
                detail.update(pending_inputs(gate))
        observations = [inspect_bundle(path, args.trust, commit, tree, now) for path in args.bundle]
        for field in ('receipt_id', 'execution_id'):
            require(len({r[field] for r in observations}) == len(observations), 'duplicate ' + field)
        matrix = []
        run_keys = set()
        for record in observations:
            if record['review_state'] != 'REVIEWED':
                continue
            facts = record['facts']
            if record['gate'] == 'physical_gpu_matrix':
                for trial in facts['runs']:
                    key = (facts['device_id'], trial['run_id'])
                    require(key not in run_keys, 'reused device run')
                    run_keys.add(key)
                matrix.append({key: facts[key] for key in
                               ('device_id', 'gpu_class', 'driver', 'strategy', 'decision_outcome')})
            details[record['gate']].setdefault('scoped_observations', []).append(record['receipt_id'])
        if len(observations) == 1:
            report['observation'] = observations[0]
        report.update(source_commit=commit, source_tree=tree, observations=observations, gpu_observations=matrix,
                      release_gates=gates, gate_details=details,
                      technical_ready=readiness(gates),
                      release_authorized=False)
        print(json.dumps(report, indent=2))
    except (ValueError, KeyError, TypeError, OSError, BadZipFile, ImportError, IndexError,
            OverflowError, subprocess.SubprocessError) as error:
        parser.exit(2, json.dumps({'error': str(error), 'scope': 'PREFLIGHT'}) + '\n')


if __name__ == '__main__':
    main()
