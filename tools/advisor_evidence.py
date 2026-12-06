"""Bind registered software experimental receipts to the Advisor and experience store."""
import argparse
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

from experience_cases import (ROOT, apply_to_request, import_receipt, open_store, read_receipt,
                              validate_history, verify_execution_failure, verify_receipt)
from optimization_advisor import advise, evidence_recommendation


sys.path.insert(0, str(ROOT / 'benchmarks/device_lab'))
from measurements_v114 import compare, energy, require


SCHEMA = 'gles.advisor-evidence-binding/v1'
VALIDITY = timedelta(days=7)


def source_base():
    return subprocess.check_output(['git', 'rev-parse', 'HEAD', 'HEAD^{tree}'],
                                   cwd=ROOT, text=True, timeout=15).splitlines()


def context(receipt):
    commit, tree = source_base()
    sources = ('tools/advisor_evidence.py', 'tools/experience_cases.py', 'tools/optimization_advisor.py',
               'benchmarks/device_lab/measurements_v114.py', 'benchmarks/device_lab/evidence_v112.py')
    return {'source_commit': commit, 'source_tree': tree, 'source_scope': 'HEAD_AND_RECEIPT_INPUT_HASHES',
            'scope': 'SOFTWARE_FIXED_FIXTURE', 'workload_id': receipt['workload'],
            'experiment_id': receipt['advisor_input']['candidates'][0]['experiment'],
            'environment_sha256': receipt['environment_sha256'],
            'decision_id': receipt['decision']['decision_id'],
            'started_at': receipt['started_at'], 'finished_at': receipt['finished_at'],
            'evaluators_sha256': {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in sources}}


def record(root, relative):
    receipt, digest = read_receipt(root, relative)
    verify_receipt(receipt)
    return {'schema': SCHEMA, 'context': context(receipt),
            'receipt': {'path': Path(relative).as_posix(), 'sha256': digest},
            'energy': {'schema': 'gles.energy-observation/v1', 'hardware_kind': 'software',
                       'sampling_method': 'unavailable', 'reason': 'registered software run has no physical energy samples'}}


def evaluate(bundle, root, db=None, *, now=None):
    require(bundle.get('schema') == SCHEMA, 'invalid Advisor evidence binding')
    ref = bundle['receipt']
    require(isinstance(ref['sha256'], str) and len(ref['sha256']) == 64, 'missing receipt SHA-256')
    receipt, digest = read_receipt(root, ref['path'], ref['sha256'])
    effect = verify_receipt(receipt)
    require(bundle['context'] == context(receipt), 'experiment binding differs from receipt or current Git baseline')
    finished = datetime.fromisoformat(receipt['finished_at'])
    now = now or datetime.now(timezone.utc)
    require(finished <= now < finished + VALIDITY, 'experiment receipt expired or from the future')
    raw_energy = bundle['energy']
    require(raw_energy['hardware_kind'] == 'software' and raw_energy['sampling_method'] == 'unavailable',
            'software experiment cannot carry physical energy or activity samples')
    observed = energy(raw_energy)
    advisor_input = deepcopy(receipt['advisor_input'])
    guards, experience = [], []
    if db is not None:
        validate_history(db)
        request, guards, experience = apply_to_request(db, root, advisor_input['decision_request'],
                                                       receipt['workload'], receipt['environment_sha256'])
        advisor_input['decision_request'] = request
    advice = advise(advisor_input)
    candidate, = advice['candidates']
    alignment = candidate['decision_alignment']['status']
    fallback = None
    if 'execution_failure' in receipt['guards']:
        fallback = verify_execution_failure(receipt)
    result = evidence_recommendation(effect=effect, alignment=alignment, fallback=fallback, guards=guards)
    return {'schema': 'gles.advisor-evidence-decision/v1', 'context': bundle['context'], 'receipt_sha256': digest,
            'experiment_status': receipt['status'], 'quality_effect': effect,
            'energy_evidence': observed, 'gpu_execution_ns': None, 'advisor': advice,
            'feedback': [{'case_id': row['case_id'], 'state': row['effective_state'],
                          'match': row['match']} for row in experience if row['strategy'] == receipt['strategy']],
            **result}


def evaluate_control(control):
    require(control['schema'] == 'gles.advisor-synthetic-control/v1', 'explicit synthetic control required')
    objective = control['objective']
    require(objective in {'frame_time', 'energy', 'balanced'}, 'invalid objective')
    scope = control.get('energy_scope')
    if objective != 'frame_time':
        require(scope in {'GPU', 'SoC', 'Battery', 'Device', 'External Meter'}, 'explicit energy scope required')
    observed = compare(control['comparison'])
    return {'scope': 'SYNTHETIC_CONTROL_ONLY', 'comparison': observed,
            **evidence_recommendation(effect='supports', alignment='EXPERIMENT_REQUIRED',
                                      measurement=observed, objective=objective, energy_scope=scope)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    capture = commands.add_parser('bind')
    capture.add_argument('receipt', help='path relative to the evidence root')
    capture.add_argument('output', type=Path)
    capture.add_argument('--root', type=Path, required=True)
    for action in ('evaluate', 'feedback'):
        command = commands.add_parser(action)
        command.add_argument('binding', type=Path)
        command.add_argument('--root', type=Path, required=True)
        command.add_argument('--store', type=Path, required=action == 'feedback')
        if action == 'feedback':
            command.add_argument('--actor', required=True)
    commands.add_parser('control').add_argument('input', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'bind':
            result = record(args.root, args.receipt)
            with args.output.open('x', encoding='utf-8') as stream:
                json.dump(result, stream, indent=2, allow_nan=False)
                stream.write('\n')
        elif args.command == 'control':
            result = evaluate_control(json.loads(args.input.read_bytes()))
        else:
            bundle = json.loads(args.binding.read_bytes())
            if args.command == 'feedback':
                result = evaluate(bundle, args.root)
                with closing(open_store(args.store)) as db:
                    validate_history(db)
                    result['import'] = import_receipt(db, args.root, bundle['receipt']['path'],
                                                      args.actor, result['receipt_sha256'])
                    result['after_feedback'] = evaluate(bundle, args.root, db)
            elif args.store:
                uri = args.store.resolve(strict=True).as_uri() + '?mode=ro'
                with closing(sqlite3.connect(uri, uri=True)) as db:
                    db.row_factory = sqlite3.Row
                    result = evaluate(bundle, args.root, db)
            else:
                result = evaluate(bundle, args.root)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error, subprocess.SubprocessError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
