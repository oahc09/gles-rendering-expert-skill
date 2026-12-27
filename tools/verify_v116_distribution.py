"""Offline replay of a pinned CI report and three local distribution archives."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from check_v113_acceptance import git
from check_v115_acceptance import verify_report_archive
from package_skill import INDEX, committed_payloads, doctor, install
from validate_closure_receipt import digest, require, safe_path


def verify(directory, commit, reports_sha256):
    require(re.fullmatch('[0-9a-f]{40}', commit), 'full commit SHA required')
    require(git('cat-file', '-t', commit) == 'commit', 'expected a commit object')
    directory = directory.resolve(strict=True)
    payload = safe_path(directory, 'reports.zip').read_bytes()
    require(digest(payload) == reports_sha256, 'CI report digest mismatch')
    tree, sources = committed_payloads(commit)
    facts = verify_report_archive(payload, commit, tree)
    profiles = {}
    with TemporaryDirectory() as temp:
        for profile, build in facts['profiles'].items():
            require(build['candidate'] == '1.1.6', 'v1.1.6 archives required')
            archive = safe_path(directory, profile + '.zip')
            target = Path(temp) / profile
            install(archive, target, expected_sha256=build['sha256'])
            checked = doctor(target)
            files = json.loads((target / INDEX).read_bytes())['files']
            if profile == 'lab':
                require(files.keys() == sources.keys(), 'lab inventory differs from committed tree')
            for name, entry in files.items():
                require(name in sources and digest(sources[name]) == entry['sha256'],
                        f'{profile}: file differs from Git source: {name}')
            for key in ('source_commit', 'source_tree', 'profile', 'candidate', 'skill_version',
                        'files', 'source_bytes', 'source_bytes_budget'):
                require(checked[key] == build[key], f'{profile}: differing {key}')
            size = archive.stat().st_size
            budget = checked['source_bytes_budget']
            require(budget is None or size <= budget, f'{profile}: ZIP exceeds budget')
            profiles[profile] = dict(sha256=build['sha256'], files=checked['files'], zip_bytes=size,
                                     source_bytes=checked['source_bytes'], doctor=checked['status'])
    return dict(scope='OFFLINE_DISTRIBUTION_REPLAY', source_commit=commit, source_tree=tree,
                reports_sha256=reports_sha256, profiles=profiles, tests_passed=facts['tests_passed'],
                online_origin='NOT_CHECKED', independent_review='NOT_CHECKED')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--reports-sha256', required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.directory, args.commit, args.reports_sha256), indent=2))
    except (OSError, ValueError, TypeError, KeyError, BadZipFile, subprocess.SubprocessError) as error:
        parser.exit(2, str(error) + '\n')
