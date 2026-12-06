"""Audit two adjacent scheduled radar artifact sets using trusted ZIP hashes."""
import argparse
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile


def need(ok, message):
    if not ok:
        raise ValueError(message)


def load_zip(path, expected):
    need(sha256(path.read_bytes()).hexdigest() == expected, f'artifact SHA-256 differs: {path.name}')
    return ZipFile(path)


def identities(rows):
    result = {(row['source'], row['id']): date.fromisoformat(row['event_day']) for row in rows}
    need(len(rows) == len(result), 'duplicate radar history identity')
    return result


def audit(root, pins):
    with (load_zip(root / '15383752360.zip', pins['previous_state']) as first,
          load_zip(root / '15545235916.zip', pins['next_state']) as second,
          load_zip(root / '15543942019.zip', pins['next_candidates']) as candidates):
        previous = json.loads(first.read('history.json'))
        current = json.loads(second.read('history.json'))
        window = json.loads(candidates.read('window.json'))
        prior_run = candidates.read('prior-run-id.txt').decode().strip()
        report = json.loads(candidates.read(f"radar/{window['end']}/radar.json"))
    need(prior_run == pins['previous_run'], 'the later run did not restore the specified prior run')
    need(previous['schema_version'] == current['schema_version'] == 1
         and current['through'] == window['end'] == report['end']
         and previous['through'] == report['history']['prior_through'],
         'radar artifact date or schema mismatch')
    through = date.fromisoformat(current['through'])
    start = through - timedelta(days=89)
    old = identities(previous['items'])
    new = identities(current['items'])
    retained = {key: day for key, day in old.items() if start <= day <= through}
    need(all(new.get(key) == day for key, day in retained.items())
         and all(start <= day <= through for day in new.values()),
         'radar lost retained history or included out-of-window identities')
    advertised = {(row['source'], row['id']): date.fromisoformat(row['event_at'][:10])
                  for row in report['new_items']}
    need(len(advertised) == len(report['new_items']) and not (retained.keys() & advertised.keys()),
         'previous radar identity was announced as new')
    need(retained | advertised == new and report['history']['retained_identities'] == len(retained)
         and report['history']['write_admitted'] is True and report['retrieval_complete'] is True,
         'radar carry-forward state does not match the new candidate and health report')
    return {'status': 'HISTORICAL_LINEAGE_VERIFIED', 'previous_run': prior_run, 'later_run': pins['later_run'],
            'source_commit': pins['source_commit'], 'retained': len(retained), 'expired': len(old) - len(retained),
            'new': len(advertised), 'records': len(new), 'sources': report['sources'],
            'review_decisions': len(report['review_decisions'])}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('pins', type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.root, json.loads(args.pins.read_bytes())), indent=2))
