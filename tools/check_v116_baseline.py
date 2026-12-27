"""Check the development baseline and independently replay scoped G04 evidence."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys

from check_v112_baseline import MINIMUM, ROOT
from check_v113_acceptance import git
from check_v114_acceptance import obligations
from check_v115_acceptance import GATE_REGISTRY, json_object, read_gate_bundle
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


def replay_g04(root, row, commit, tree):
    require(set(row) == {'schema', 'kind', 'gate', 'environment', 'source_commit', 'source_tree',
                         'artifacts'}, 'unexpected raw descriptor fields')
    require(row['environment'] == {'platform': 'android-emulator-api37'}, 'wrong G04 platform')
    folder = root / 'raw'
    require(folder.resolve(strict=True) == folder, 'raw directory must be local to the bundle')
    files = row['artifacts']
    require(type(files) is dict and files, 'missing raw artifact hashes')
    require(set(files) == {file.name for file in folder.iterdir()}, 'incomplete signed raw inventory')
    for name, fingerprint in files.items():
        require(Path(name).name == name and digest(safe_path(root, 'raw/' + name).read_bytes()) == fingerprint,
                f'raw artifact changed: {name}')
    proc = subprocess.run([sys.executable, '-B', str(G04_VERIFIER), '--strict', str(ROOT), str(folder)],
                          capture_output=True, encoding='utf-8', timeout=120)
    require(proc.returncode == 0, proc.stderr.strip())
    result = json_object(proc.stdout)
    require(result['artifacts'] == files and result['verification_level'] == 'FULL',
            'incomplete signed raw inventory')
    require((result['source_head'], result['source_tree']) == (commit, tree), 'wrong G04 source')
    return {key: result[key] for key in ('scope', 'event_locations', 'fallbacks', 'apk_sha256')}


RAW_ORACLES = {G04: replay_g04}


def inspect_bundle(path, trust_path, commit, tree, now):
    root = path.resolve(strict=True)
    require(not trust_path.resolve(strict=True).is_relative_to(root), 'external trust required')
    trust = json_object(trust_path.read_bytes())
    keys = [actor['public_key'] for actor in trust['actors'].values()]
    require(len(set(keys)) == len(keys), 'duplicate trust keys')
    record = read_gate_bundle(root, trust, commit=commit, tree=tree, now=now, raw_kind=G04)
    require(len(record['artifacts']) == 1, 'one execution required per bundle')
    row = record['artifacts'][0]
    facts = RAW_ORACLES[row['kind']](root, row, commit, tree)
    return {'review_state': 'REVIEWED' if record['state'] == 'REVIEWED_SUMMARY' else record['state'],
            'receipt_id': record['receipt_id'], 'facts': facts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path)
    parser.add_argument('--trust', type=Path)
    args = parser.parse_args()
    if bool(args.bundle) != bool(args.trust):
        parser.error('--bundle and --trust must be supplied together')
    try:
        report = baseline()
        if args.bundle:
            commit, tree = git('rev-parse', 'HEAD', 'HEAD^{tree}').splitlines()
            report['observation'] = inspect_bundle(args.bundle, args.trust, commit, tree,
                                                   datetime.now(timezone.utc))
        print(json.dumps(report, indent=2))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        parser.exit(2, json.dumps({'error': str(error), 'scope': 'PREFLIGHT'}) + '\n')


if __name__ == '__main__':
    main()
