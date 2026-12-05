"""Integration checks of signed closure decisions against real Mesa fence fault receipts."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from check_v113_acceptance import ROOT, git
from check_v114_acceptance import obligations
from validate_closure_receipt import DIGESTED, FENCE, NAMESPACE, digest, git_inputs, utc, verify_bundle


ARTIFACTS = os.environ.get('GLES_FENCE_TEST_ARTIFACTS')


def entry(path, root):
    data = path.read_bytes()
    return {'path': path.relative_to(root).as_posix(), 'size': len(data), 'sha256': digest(data)}


class ClosureTest(unittest.TestCase):
    def test_inheritance_and_real_git_blob(self):
        base, history, groups = obligations()
        self.assertEqual(history['files'], 25)
        self.assertEqual([len(ids) for ids in groups.values()], [146, 60, 11])
        record = entry(ROOT / 'docs/v1.1.3/obligations.json', ROOT)
        self.assertEqual(git_inputs(base['commit'], [record]), {record['path']: record['sha256']})
        with self.assertRaisesRegex(ValueError, 'wrong Git input'):
            git_inputs(base['commit'], [dict(record, sha256='0' * 64)])

    @unittest.skipUnless(ARTIFACTS and shutil.which('ssh-keygen'), 'requires real fence artifacts and ssh-keygen')
    def test_signed_closure_and_negative_controls(self):
        commit, tree = git('rev-parse', 'HEAD', 'HEAD^{tree}').splitlines()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / 'bundle'
            shutil.copytree(ARTIFACTS, bundle)
            trust_path = root / 'trust.json'
            trust = {'actors': {}, 'revoked_receipt_sha256': []}
            for actor in ('executor', 'reviewer'):
                key = root / actor
                subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(key)],
                               check=True, timeout=10)
                public = ' '.join(key.with_suffix('.pub').read_text().split()[:2])
                trust['actors'][actor] = {'role': actor, 'public_key': public}
            trust_path.write_text(json.dumps(trust))

            def sign(filename, signature, actor, content):
                target = bundle / filename
                target.write_text(json.dumps(content))
                subprocess.run(['ssh-keygen', '-Y', 'sign', '-f', str(root / actor),
                                '-n', NAMESPACE, str(target)], check=True, capture_output=True, timeout=10)
                target.with_suffix('.json.sig').replace(bundle / signature)
                return digest(target.read_bytes())

            reports = [json.loads((bundle / f'{name}.json').read_text()) for name in FENCE]
            finish = max(utc(report['finished_at']) for report in reports)
            end = finish + timedelta(minutes=5)
            environment = reports[0]['environment']
            file_names = [*DIGESTED, 'benchmarks/workflow/check_fence_receipt.py', 'tools/validate_closure_receipt.py']
            receipt = {
                'receipt_id': 'test-fence', 'execution_id': 'test-execution', 'executor': 'executor',
                'obligation_ids': ['V114-W01'], 'case_ids': [f'fence:{name}' for name in FENCE],
                'source_commit': commit, 'source_tree': tree, 'validator_version': 'gles-v114-fence/v1',
                'critical_inputs_manifest': [entry(ROOT / name, ROOT) for name in file_names],
                'environment_manifest': {'hardware_kind': 'software', 'backend': 'mesa', **{
                    key: environment[key] for key in ('renderer', 'api', 'abi', 'os_build', 'libraries')}},
                'timestamps': {'started_at': min(report['started_at'] for report in reports),
                               'finished_at': finish.isoformat(), 'expires_at': end.isoformat()},
                'raw_artifact_manifest': [entry(path, bundle) for path in sorted(bundle.glob('*.json'))],
                'computed_result': 'PASS', 'failure_reason': None, 'independent_review_ref': None,
            }
            # The fixture runs on a working tree. The test above exercises real committed Git blob matching.
            manifest = {row['path']: row['sha256'] for row in receipt['critical_inputs_manifest']}
            verify = lambda now=finish: verify_bundle(bundle, trust_path, commit, tree, now=now)
            with patch('validate_closure_receipt.git_inputs', return_value=manifest):
                sign('receipt.json', 'executor.sig', 'executor', receipt)
                self.assertEqual(verify()['closure'], 'EVIDENCE_READY')
                receipt['independent_review_ref'] = 'review.json'
                fingerprint = sign('receipt.json', 'executor.sig', 'executor', receipt)
                review = {'reviewer': 'reviewer', 'receipt_sha256': fingerprint,
                          'verdict': 'APPROVED', 'reviewed_at': finish.isoformat()}
                sign('review.json', 'review.sig', 'reviewer', review)
                self.assertEqual(verify()['closure'], 'CLOSED')
                self.assertEqual(verify(now=end)['closure'], 'EXPIRED')
                trust['revoked_receipt_sha256'] = [fingerprint]
                trust_path.write_text(json.dumps(trust))
                self.assertEqual(verify()['closure'], 'RETRACTED')
                trust['revoked_receipt_sha256'] = []
                trust_path.write_text(json.dumps(trust))
                with self.assertRaisesRegex(ValueError, 'wrong closure source'):
                    verify_bundle(bundle, trust_path, '0' * 40, tree, now=finish)
                sign('review.json', 'review.sig', 'executor', dict(review, reviewer='executor'))
                with self.assertRaisesRegex(ValueError, 'self-review'):
                    verify()
                sign('review.json', 'review.sig', 'executor', review)
                with self.assertRaisesRegex(ValueError, 'invalid reviewer signature'):
                    verify()
                sign('review.json', 'review.sig', 'reviewer', review)
                null = bundle / 'null.json'
                mutated = json.loads(null.read_text())
                mutated['observations'] = []
                null.write_text(json.dumps(mutated))
                with self.assertRaisesRegex(ValueError, 'artifact changed'):
                    verify()
                receipt['raw_artifact_manifest'] = [entry(null, bundle) if row['path'] == null.name else row
                                                    for row in receipt['raw_artifact_manifest']]
                sign('receipt.json', 'executor.sig', 'executor', receipt)
                with self.assertRaisesRegex(ValueError, 'incomplete observations'):
                    verify()
