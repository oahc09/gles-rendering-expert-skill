"""Read-only GLES task routing and registered evidence replay."""
import argparse
import gzip
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / 'references/skill-index.json'


def load_index():
    index = json.loads(INDEX.read_text(encoding='utf-8'))
    refs = [path for paths in index['modes'].values() for path in paths]
    for rule in index['rules'].values():
        refs.extend([rule['reference'], *rule['checks']])
    for scenario in index['scenarios'].values():
        refs.extend(scenario['required_refs'])
        refs.extend(scenario[key] for key in ('verifier', 'replayer') if key in scenario)
    for ref in refs:
        path = (ROOT / ref).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file():
            raise ValueError(f'unresolved skill reference: {ref}')
    return index


def route(index, mode, task='', *, api='unknown', backend='unknown'):
    task = task.casefold().replace('-', ' ')
    orders = {key: value for key, value in index.get('work_orders', {}).items() if re.search(rf'\b{key}\b', task)}
    explicit = [key for key in index['scenarios'] if re.search(rf'\b{key}\b', task)]
    cases = list(dict.fromkeys([*explicit, *(key for order in orders.values() for key in order['scenarios'])]))
    if not cases:
        cases = [key for key, row in index['scenarios'].items() if any(
            alias.casefold() in task for alias in row['aliases'])]
    case = cases[0] if len(cases) == 1 else None
    scenario = index['scenarios'].get(case, {})
    required = [ref for key in cases for ref in index['scenarios'][key]['required_refs']]
    required.extend(index['modes'][mode])
    strategies = [key for key in index.get('strategy_ids', ())
                  if re.search(rf'\b{re.escape(key.replace("-", " "))}\b', task)]
    if strategies:
        required.append('docs/v1.1.5/advisor-evidence.md')
    evidence = [note for key in cases for note in index['scenarios'][key]['evidence_needed']]
    rule_ids = ['GLES-BACKEND-SCOPE']
    if mode == 'check':
        rule_ids.insert(0, 'GLES-API-VERTEX-INPUT')
    if 'windows' in task or 'woa' in task:
        rule_ids.append('GLES-WINDOWS-CONTEXT')
    if 'transform feedback' in task or '变换反馈' in task:
        rule_ids.append('GLES-TF-COMPUTE-CHOICE')
    required.extend(index['rules'][key]['reference'] for key in rule_ids)
    return {'mode': mode, 'scenario': case, 'scenarios': cases, 'strategies': strategies,
            'work_orders': orders, 'target': {'api': api, 'backend': backend},
            'required_refs': list(dict.fromkeys(required)), 'rule_ids': rule_ids,
            'evidence_needed': list(dict.fromkeys(evidence)),
            'registered_verifier': scenario.get('verifier'),
            'registered_replayer': scenario.get('replayer'),
            'blocked_reason': ('Use the linked manual for verification' if mode == 'verify'
                               and not scenario.get('verifier') else None),
            'fallback': 'Read required references and report dynamic checks as NOT_RUN when evidence is missing.'}


def check_symbol(symbol, api):
    if not re.fullmatch(r'(?:gl[A-Z]\w*|GL_[A-Z0-9_]+)', symbol):
        raise ValueError('provide one exact GLES command or enum')
    with gzip.open(ROOT / 'references/coverage/gles-api-catalog.json.gz', 'rt', encoding='utf-8') as stream:
        catalog = json.load(stream)
    group = 'commands' if symbol.startswith('gl') else 'enums'
    row = next((entry for entry in catalog[group] if entry['name'] == symbol), None)
    if api == 'unknown':
        status = 'TARGET_REQUIRED'
    elif symbol in catalog['core_snapshots'][api][group]:
        status = 'CORE'
    elif row and row['extension']:
        status = 'EXTENSION_CHECK_REQUIRED'
    else:
        status = 'NOT_AVAILABLE_IN_CORE'
    return {'symbol': symbol, 'target_api': api, 'status': status,
            'core_since': row['core_since'] if row else None, 'runtime_validation': 'NOT_RUN'}


def main():
    index = load_index()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=index['modes'])
    parser.add_argument('task', nargs='?', default='')
    parser.add_argument('--api', choices=['unknown', '3.0', '3.1', '3.2'], default='unknown')
    parser.add_argument('--backend', choices=['unknown', 'native', 'angle', 'software', 'emulator'], default='unknown')
    parser.add_argument('--evidence', type=Path)
    parser.add_argument('--symbol')
    parser.add_argument('--replay-out', type=Path)
    parser.add_argument('--serial')
    parser.add_argument('--gradle', default='gradle')
    args = parser.parse_args()
    result = route(index, args.mode, args.task, api=args.api, backend=args.backend)
    if args.replay_out:
        if args.mode != 'verify' or not result['registered_replayer'] or args.evidence or not args.serial:
            parser.error('--replay-out requires a registered verify scenario and --serial, separately from --evidence')
        gradle = shutil.which(args.gradle)
        if not gradle:
            parser.error('Gradle not found; pass --gradle with an installed executable')
        return subprocess.run([sys.executable, str(ROOT / result['registered_replayer']), str(ROOT),
                               str(args.replay_out.resolve()), args.serial, gradle], check=False).returncode
    if args.evidence:
        if args.mode != 'verify' or not result['registered_verifier']:
            parser.error('--evidence requires a registered verify scenario')
        return subprocess.run([sys.executable, str(ROOT / result['registered_verifier']),
                               str(ROOT), str(args.evidence.resolve())], check=False).returncode
    if args.mode == 'doctor':
        result['tools_on_path'] = {name: shutil.which(name) is not None for name in ('adb', 'java', 'gradle', 'git')}
    if args.symbol is not None:
        if args.mode != 'check':
            parser.error('--symbol is only supported by check')
        try:
            result['symbol_check'] = check_symbol(args.symbol, args.api)
        except ValueError as error:
            parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
