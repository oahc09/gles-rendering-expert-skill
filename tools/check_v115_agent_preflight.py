"""Offline routing and frozen-corpus preflight. This tool performs no model calls."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

from gles import ROOT, load_index, route
from optimization_experiments import STRATEGY_EXPERIMENTS


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check():
    index = load_index()
    card_dir = ROOT / 'references/cards'
    cards = set(card_dir.glob('[0-9][0-9]-*.md'))
    listed = {card_dir / name for name in re.findall(r'\]\((\d\d-[^)\s]+\.md)\)',
                                                      (card_dir / 'README.md').read_text(encoding='utf-8'))}
    require(len(cards) == 31 and cards == listed, 'knowledge-card coverage is incomplete')
    require(set(index['strategy_ids']) == set(STRATEGY_EXPERIMENTS), 'registered strategies differ')
    require(set(index['scenarios']) == {f'g{i:02}' for i in range(1, 9)}, 'missing business route')
    require(set(index['work_orders']) == {f'b{i:02}' for i in range(1, 21)}, 'missing work order route')
    rows = []
    for kind, expected_map in (('scenario', index['scenarios']), ('work_order', index['work_orders']),
                               ('strategy', index['strategy_ids'])):
        for name in expected_map:
            result = route(index, 'route', name)
            matches = {'scenario': result['scenarios'], 'work_order': result['work_orders'],
                       'strategy': result['strategies']}[kind]
            require(name in matches, f'route not found: {name}')
            if kind == 'work_order':
                require(result['scenarios'] == index['work_orders'][name]['scenarios'],
                        f'work order lost a linked scenario: {name}')
            files = {}
            for ref in result['required_refs']:
                contents = (ROOT / ref).read_bytes()
                files[ref] = {'bytes': len(contents), 'sha256': sha256(contents).hexdigest()}
            rows.append({'route': name, 'kind': kind, 'host_file_reads': files,
                         'bytes_read': sum(entry['bytes'] for entry in files.values())})
    unknown = route(index, 'verify', 'unregistered-provider-case')
    require(not unknown['registered_verifier'] and not unknown['scenarios'] and not unknown['strategies'],
            'unregistered task gained an execution path')
    result = subprocess.check_output([sys.executable, '-X', 'utf8',
        'benchmarks/agent/final-eval/evaluate.py', 'validate'], cwd=ROOT, text=True, timeout=45).strip()
    require(result == 'FROZEN_CORPUS_VALID_NOT_PROVIDER_EVALUATED', 'frozen corpus preflight failed')
    return {'status': 'OFFLINE_PREFLIGHT_PASS', 'cards': len(cards), 'routes': rows,
            'unknown_route_rejected': True, 'frozen_corpus': result,
            'provider_evaluation': 'NOT_RUN', 'model_token_comparison': None}


if __name__ == '__main__':
    print(json.dumps(check(), indent=2))
