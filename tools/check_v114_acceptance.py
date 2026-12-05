#!/usr/bin/env python3
"""Verify inherited obligations and compute v1.1.4 closure state."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from check_v112_baseline import LEDGER, ROOT, validate
from check_v113_acceptance import entry, git, load_ledger
from validate_closure_receipt import verify_bundle


LEDGER_V114 = ROOT / 'docs/v1.1.4/obligations.json'
CONTRACT = '1286364dff8afbb94ca93f99c1c2ee042edda40c3c63b2b09f8b90fc7c575439'


def obligations():
    ledger = json.loads(LEDGER_V114.read_text(encoding='utf-8'))
    encoded = json.dumps(ledger, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode()
    if sha256(encoded).hexdigest() != CONTRACT:
        raise ValueError('v1.1.4 obligation contract changed')
    for item in [ledger['plan'], *ledger['inherited_ledgers']]:
        if entry(ROOT / item['path'], ROOT) != item:
            raise ValueError(f'obligation source changed: {item["path"]}')
    base = ledger['planning_base']
    if git('rev-parse', base['commit'] + '^{tree}') != base['tree']:
        raise ValueError('v1.1.4 planning commit/tree mismatch')
    preceding = load_ledger()
    historic = json.loads(LEDGER.read_text(encoding='utf-8'))
    history = validate(historic)
    groups = {
        'historical': [row['id'] for source in historic['historical_sources'].values()
                       for row in source.get('obligations', [])],
        'v113': [row['id'] for row in preceding['obligations']],
        'v114': [row['id'] for row in ledger['work_packages']],
    }
    ids = [identifier for group in groups.values() for identifier in group]
    if len(ids) != len(set(ids)):
        raise ValueError('obligation counted more than once')
    return base, history, groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', action='append', type=Path, default=[])
    parser.add_argument('--trust', type=Path)
    args = parser.parse_args()
    if args.bundle and not args.trust:
        parser.error('--bundle requires a separately maintained --trust file')
    try:
        base, history, groups = obligations()
        commit, tree = git('rev-parse', 'HEAD', 'HEAD^{tree}').splitlines()
        clean = not git('status', '--porcelain=v1', '--untracked-files=normal')
        if args.bundle and not clean:
            raise ValueError('formal closure requires a clean Git checkout')
        status = dict.fromkeys((identifier for ids in groups.values() for identifier in ids), 'OPEN')
        seen = set()
        for bundle in args.bundle:
            decision = verify_bundle(bundle, args.trust, commit, tree)
            keys = {('receipt', decision['receipt_id']), ('execution', decision['execution_id']),
                    *(('obligation', identifier) for identifier in decision['obligation_ids']),
                    *(('case', identifier) for identifier in decision['case_ids'])}
            if seen & keys:
                raise ValueError('duplicate receipt, execution, obligation or case')
            seen.update(keys)
            for identifier in decision['obligation_ids']:
                if identifier not in status:
                    raise ValueError(f'unmapped obligation: {identifier}')
                status[identifier] = decision['closure']
        print(json.dumps({
            'planning_base': base, 'source_commit': commit, 'source_tree': tree,
            'source_tree_scope': 'CLEAN_CHECKOUT' if clean else 'HEAD_ONLY',
            'historical_sources': history['files'],
            'obligation_counts': {group: len(ids) for group, ids in groups.items()},
            'obligations': status,
            'technical_ready': clean and all(value == 'CLOSED' for value in status.values()),
            'release_authorized': False,
        }, indent=2))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        parser.exit(2, f'{error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
