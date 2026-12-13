"""Evidence-based v1.1.5 gate computation: synthetic signed bundles only.

These tests use throwaway keys in a temp directory. A synthetic bundle that
closes a gate here proves the computation flips; it is not release evidence.
"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from check_v115_acceptance import ARTIFACT_SCHEMA, GATE_SCHEMA, compute_gates

COMMIT = 'a' * 40
TREE = 'b' * 40
NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)


def sign(key, data, target):
    source = target.with_suffix('.tosign')
    source.write_bytes(data)
    subprocess.run(['ssh-keygen', '-Y', 'sign', '-f', str(key), '-n', 'gles-v114-closure',
                    str(source)], check=True, capture_output=True, timeout=10)
    Path(str(source) + '.sig').replace(target)
    source.unlink()


class GateEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root = Path(self.work.name)
        self.keys = {}
        actors = {}
        for name, role in (('executor-a', 'executor'), ('reviewer-b', 'reviewer')):
            key = self.root / name
            subprocess.run(['ssh-keygen', '-t', 'ed25519', '-N', '', '-C', name, '-f', str(key)],
                           check=True, capture_output=True, timeout=10)
            self.keys[name] = key
            actors[name] = {'role': role,
                            'public_key': ' '.join(key.with_suffix('.pub').read_text().split()[:2])}
        self.trust = self.root / 'trust.json'
        self.trust.write_text(json.dumps({'actors': actors, 'revoked_receipt_sha256': []}))

    def bundle(self, name='bundle', *, gate='final_main_ci', review='APPROVED',
               expires_days=30, extra_receipt=None, artifact_extra=None, tamper=False):
        folder = self.root / name
        folder.mkdir()
        environment = {'ci_provider': 'synthetic-ci'}
        artifact = {'schema': ARTIFACT_SCHEMA, 'gate': gate, 'kind': 'ci-run',
                    'source_commit': COMMIT, 'source_tree': TREE, 'environment': environment,
                    'ci_provider': 'synthetic-ci', 'run_id': 'synthetic-1',
                    'conclusion': 'success', 'profiles': ['core', 'engineering', 'lab'],
                    'tests_passed': 10, 'tests_skipped': 0, **(artifact_extra or {})}
        data = json.dumps(artifact, sort_keys=True).encode()
        (folder / 'ci.json').write_bytes(data + b' ' if tamper else data)
        receipt = {'schema': GATE_SCHEMA, 'receipt_id': f'receipt-{name}',
                   'executor': 'executor-a', 'gate': gate, 'source_commit': COMMIT,
                   'source_tree': TREE,
                   'created_at': (NOW - timedelta(days=max(1, 1 - expires_days))).isoformat(),
                   'expires_at': (NOW + timedelta(days=expires_days)).isoformat(),
                   'environment': environment,
                   'artifacts': [{'path': 'ci.json', 'size': len(data),
                                  'sha256': sha256(data).hexdigest()}],
                   **(extra_receipt or {})}
        raw = json.dumps(receipt, sort_keys=True).encode()
        (folder / 'gate.json').write_bytes(raw)
        sign(self.keys['executor-a'], raw, folder / 'executor.sig')
        if review:
            reviewed = json.dumps(
                {'reviewer': 'reviewer-b', 'receipt_sha256': sha256(raw).hexdigest(),
                 'reviewed_at': NOW.isoformat(), 'verdict': review}, sort_keys=True).encode()
            (folder / 'review.json').write_bytes(reviewed)
            sign(self.keys['reviewer-b'], reviewed, folder / 'review.sig')
        return folder, raw

    def compute(self, paths, trust=None):
        return compute_gates(paths, trust or self.trust, commit=COMMIT, tree=TREE,
                             required_ids={'V114-W01'}, now=NOW)

    def test_missing_evidence_is_not_ready_with_reasons(self):
        gates, details = self.compute([])
        self.assertNotIn('CLOSED', gates.values())
        self.assertEqual(gates['provider_evaluation'], 'BLOCKED')
        for gate, detail in details.items():
            self.assertTrue(detail['reasons'], gate)
            self.assertIn('no registered evidence bundle present', detail['reasons'][0])

    def test_synthetic_complete_evidence_flips_only_that_gate(self):
        folder, _ = self.bundle()
        gates, details = self.compute([folder])
        self.assertEqual(gates['final_main_ci'], 'CLOSED')
        self.assertEqual({gate for gate, state in gates.items() if state == 'CLOSED'},
                         {'final_main_ci'})
        self.assertEqual(details['final_main_ci']['facts']['ci_runs'], ['synthetic-1'])

    def test_unreviewed_evidence_cannot_close(self):
        folder, _ = self.bundle(review=None)
        gates, details = self.compute([folder])
        self.assertEqual(gates['final_main_ci'], 'EVIDENCE_READY')
        self.assertIn('no independent review', details['final_main_ci']['reasons'][0])

    def test_tampered_artifact_is_rejected(self):
        folder, _ = self.bundle(tamper=True)
        with self.assertRaisesRegex(ValueError, 'artifact changed'):
            self.compute([folder])

    def test_expired_evidence_does_not_close(self):
        folder, _ = self.bundle(expires_days=-1)
        gates, _ = self.compute([folder])
        self.assertEqual(gates['final_main_ci'], 'EXPIRED')

    def test_revoked_evidence_does_not_close(self):
        folder, raw = self.bundle()
        trust = json.loads(self.trust.read_text())
        trust['revoked_receipt_sha256'] = [sha256(raw).hexdigest()]
        revoked = self.root / 'trust-revoked.json'
        revoked.write_text(json.dumps(trust))
        gates, _ = self.compute([folder], trust=revoked)
        self.assertEqual(gates['final_main_ci'], 'RETRACTED')

    def test_manual_status_field_is_rejected(self):
        folder, _ = self.bundle(extra_receipt={'status': 'CLOSED'})
        with self.assertRaisesRegex(ValueError, 'manual status'):
            self.compute([folder])
        folder, _ = self.bundle('bundle-artifact', artifact_extra={'status': 'CLOSED'})
        with self.assertRaisesRegex(ValueError, 'manual status'):
            self.compute([folder])

    def test_wrong_commit_binding_is_rejected(self):
        folder, _ = self.bundle()
        with self.assertRaisesRegex(ValueError, 'commit/tree mismatch'):
            compute_gates([folder], self.trust, commit='c' * 40, tree=TREE,
                          required_ids=set(), now=NOW)

    def test_duplicate_bundle_is_rejected(self):
        folder, _ = self.bundle()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.compute([folder, folder])


if __name__ == '__main__':
    unittest.main()
