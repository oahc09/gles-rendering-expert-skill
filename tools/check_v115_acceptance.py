"""Evaluate the scoped G03 signed review and report the inherited release gates."""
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', action='append', type=Path, default=[])
    parser.add_argument('--trust', type=Path)
    parser.add_argument('--commit', default='HEAD')
    parser.add_argument('--was-closed', action='store_true')
    args = parser.parse_args()
    if args.bundle and not args.trust:
        parser.error('--bundle requires --trust separate from the evidence')
    try:
        require(args.commit == 'HEAD' or re.fullmatch(r'[0-9a-f]{40}', args.commit), 'invalid commit')
        commit, tree = git('rev-parse', args.commit + '^{commit}', args.commit + '^{tree}').splitlines()
        _, history, groups = obligations()
        scoped = (evaluate(args.bundle, args.trust, commit=commit, tree=tree, was_closed=args.was_closed)
                  if args.bundle else {'scope': 'G03_FIXED_REPLAY_ONLY', 'closure': 'OPEN'})
        gates = {'historical_closures': 'OPEN', 'physical_gpu_matrix': 'OPEN',
                 'engine_business_matrix': 'OPEN', 'provider_evaluation': 'BLOCKED', 'final_main_ci': 'OPEN'}
        report = {'source_commit': commit, 'source_tree': tree,
                  'retained_contract': {key: len(ids) for key, ids in groups.items()},
                  'historical_sources': history['files'], 'scoped_review': scoped,
                  'release_gates': gates,
                  'technical_ready': all(state == 'CLOSED' for state in gates.values()),
                  'release_authorized': False}
    except (OSError, KeyError, TypeError, ValueError, ImportError, BadZipFile, subprocess.SubprocessError) as error:
        parser.exit(2, f'{error}\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
