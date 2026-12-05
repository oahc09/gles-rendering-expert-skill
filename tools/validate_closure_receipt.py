"""Verify a signed closure bundle and recompute its allowlisted obligation oracle."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
from tempfile import TemporaryDirectory

from check_v113_acceptance import ROOT
from experience_cases import DIGESTED


SCHEMA = ROOT / 'docs/v1.1.4/closure-receipt.schema.json'
NAMESPACE = 'gles-v114-closure'
FENCE = {
    'none': ('HOST_PASS', None, None, None),
    'null': ('FAIL', 'FENCE_CREATE_FAILED', 'FALLBACK_APPLIED', (0, 0)),
    'timeout': ('BLOCKED', 'FENCE_TIMEOUT', 'FALLBACK_APPLIED', (2, 0)),
    'wait_failed': ('FAIL', 'FENCE_WAIT_FAILED', 'FALLBACK_APPLIED', (2, 0)),
    'cleanup': ('FAIL', 'FENCE_CREATE_FAILED', 'FALLBACK_UNSAFE', (0, 0)),
    'retire': ('FAIL', 'RING_CLEANUP_FAILED', 'FALLBACK_UNSAFE', (2, 0)),
    'fallback': ('FAIL', 'FENCE_CREATE_FAILED', 'FALLBACK_FAILED', (0, 0)),
    'draw': ('FAIL', 'RING_RENDER_FAILED', 'FALLBACK_APPLIED', (0, 0)),
}


def digest(data):
    return sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def utc(value):
    time = datetime.fromisoformat(value)
    require(time.utcoffset() is not None, 'timezone missing')
    return time.astimezone(timezone.utc)


def safe_path(root, name):
    path = PurePosixPath(name)
    require(path.parts and not path.is_absolute() and '..' not in path.parts
            and ':' not in name and '\\' not in name and path.as_posix() == name,
            f'unsafe evidence path: {name}')
    resolved = (root / name).resolve(strict=True)
    require(resolved.is_relative_to(root) and resolved.is_file(), f'unsafe evidence file: {name}')
    return resolved


def read_manifest(root, entries):
    result = {}
    for entry in entries:
        name = entry['path']
        require(name not in result, f'duplicate artifact: {name}')
        data = safe_path(root, name).read_bytes()
        require(len(data) == entry['size'] and digest(data) == entry['sha256'], f'artifact changed: {name}')
        result[name] = data
    return result


def verify_signature(bundle, signature, data, actor, role, trust):
    identity = trust['actors'].get(actor)
    require(isinstance(identity, dict) and identity['role'] == role, f'untrusted {role}')
    key = identity['public_key']
    require(re.fullmatch(r'ssh-ed25519 [A-Za-z0-9+/=]+', key), 'invalid signing key')
    with TemporaryDirectory() as directory:
        allowed = Path(directory) / 'allowed-signers'
        allowed.write_text(actor + ' ' + key + '\n', encoding='ascii')
        result = subprocess.run(
            ['ssh-keygen', '-Y', 'verify', '-f', str(allowed), '-I', actor, '-n', NAMESPACE,
             '-s', str(safe_path(bundle, signature))], input=data, capture_output=True, timeout=10)
        require(result.returncode == 0, f'invalid {role} signature')


def git_inputs(commit, manifest):
    result = {}
    for item in manifest:
        path = item['path']
        require(path not in result and bool(re.fullmatch(r'[\w./-]+', path))
                and not path.startswith('/') and '..' not in PurePosixPath(path).parts,
                f'invalid input path: {path}')
        data = subprocess.check_output(['git', 'show', f'{commit}:{path}'], cwd=ROOT, timeout=10)
        require(len(data) == item['size'] and digest(data) == item['sha256'], f'wrong Git input: {path}')
        result[path] = item['sha256']
    return result


def fence_result(receipt, artifacts, inputs):
    required_test = 'benchmarks/workflow/check_fence_receipt.py'
    require(set(inputs) == {*DIGESTED, required_test, 'tools/validate_closure_receipt.py'},
            'fence runner and closure oracle must be pinned')
    env = receipt['environment_manifest']
    require(env['hardware_kind'] == 'software' and env['backend'] == 'mesa',
            'fence closure oracle requires a software Mesa run')
    require(set(receipt['case_ids']) == {'fence:' + name for name in FENCE}, 'fence case coverage missing')
    require(set(artifacts) == ({f'{name}.json' for name in FENCE}
                               | {f'{name}.json.checkpoint.json' for name in FENCE if name != 'none'}),
            'fence artifacts missing or unexpected')
    for name, (status, kind, recovery, position) in FENCE.items():
        report = json.loads(artifacts[f'{name}.json'])
        require(report['schema'] == 'gles.strategy-receipt/v1' and report['strategy'] == 'fence-ring-reuse'
                and report['case'] == 'equivalent' and report['status'] == status
                and report['physical_performance'] == 'NOT_MEASURED', f'wrong fence execution: {name}')
        require(report['inputs'] == {path: value for path, value in inputs.items()
                                     if path not in {required_test, 'tools/validate_closure_receipt.py'}},
                f'fence inputs differ: {name}')
        observed = report['environment']
        require(all(observed[key] == env[key] for key in ('renderer', 'api', 'abi', 'os_build', 'libraries'))
                and observed['implementation'] == env['backend'], f'wrong runtime environment: {name}')
        start, finish = utc(report['started_at']), utc(report['finished_at'])
        require(receipt['start'] <= start <= finish <= receipt['finish'], f'wrong execution time: {name}')
        rows = report['observations']
        require(len(rows) == (9 if name == 'none' else 4), f'incomplete observations: {name}')
        golden = [channel for _ in range(4)
                  for color in ([255, 0, 0, 255], [0, 255, 0, 255], [0, 0, 255, 255], [255, 255, 255, 255])
                  for channel in color]
        for index, row in enumerate(rows):
            expected_variant = ('baseline', 'baseline', 'baseline', 'baseline',
                                'candidate', 'candidate', 'baseline', 'baseline', 'negative')[index]
            pixels = row['pixels']
            valid_pixels = (len(pixels) == len(golden) and
                            all(type(value) is int and 0 <= value <= 255 for value in pixels))
            match = valid_pixels and all(abs(a - b) <= 1 for a, b in zip(pixels, golden))
            require(row['variant'] == expected_variant and row['status'] == 'EXECUTED'
                    and row['harness_gl_error'] == 0 and row['warmup'] == (index == 0)
                    and valid_pixels and match == (expected_variant != 'negative')
                    and row['quality_pass'] is match, f'wrong fence pixels or execution state: {name}')
        guards = report['guards']
        require(guards['timeout_rejected'] is True and guards['stale_generation_rejected'] is True,
                f'missing safety guards: {name}')
        if name == 'none':
            require('execution_failure' not in guards and report['blocker'] is None, 'normal run reported failure')
            continue
        failure = guards['execution_failure']
        require((failure['kind'], failure['frame'], failure['slot']) == (kind, *position)
                and failure['variant'] == 'candidate' and failure['completed_observations'] == 4
                and failure['recovery']['outcome'] == recovery, f'wrong fence recovery: {name}')
        fallback = failure['recovery']
        if recovery == 'FALLBACK_APPLIED':
            require(fallback['status'] == 'EXECUTED' and fallback['harness_gl_error'] == 0
                    and fallback['pixels'] == golden, f'wrong fallback execution: {name}')
        else:
            require(fallback['status'] == ('FAILED' if name == 'fallback' else 'UNSAFE_TO_RETRY'),
                    f'wrong fallback failure: {name}')
        require(failure['result'] == {'timeout': 0x911B, 'wait_failed': 0x911D}.get(name)
                and (name != 'draw' or failure['gl_error'] == 0x0501)
                and (name not in {'cleanup', 'retire'} or bool(failure['cleanup_errors'])),
                f'fault was not observed: {name}')
        checkpoint = json.loads(artifacts[f'{name}.json.checkpoint.json'])
        require(checkpoint['schema'] == 'gles.strategy-failure-checkpoint/v1'
                and checkpoint['inputs'] == report['inputs'] and checkpoint['environment'] == observed
                and checkpoint['started_at'] == report['started_at']
                and checkpoint['observations'] == [{k: v for k, v in row.items() if k != 'quality_pass'}
                                                   for row in rows]
                and checkpoint['guards']['execution_failure']['recovery']['status'] == 'NOT_ATTEMPTED',
                f'invalid before-fallback checkpoint: {name}')
    return 'PASS'


def verify_bundle(bundle, trust_file, commit, tree, now=None):
    import jsonschema

    bundle = bundle.resolve(strict=True)
    require(not trust_file.resolve().is_relative_to(bundle), 'trust must be maintained outside the bundle')
    trust = json.loads(trust_file.read_text(encoding='utf-8'))
    keys = [record['public_key'] for record in trust['actors'].values()]
    require(len(set(keys)) == len(keys), 'duplicate signing keys across trust identities')
    data = safe_path(bundle, 'receipt.json').read_bytes()
    receipt = json.loads(data)
    try:
        jsonschema.validate(receipt, json.loads(SCHEMA.read_text(encoding='utf-8')))
    except jsonschema.ValidationError as error:
        raise ValueError(f'invalid closure schema: {error.message}') from error
    require((receipt['source_commit'], receipt['source_tree']) == (commit, tree), 'wrong closure source commit/tree')
    require(receipt['obligation_ids'] == ['V114-W01'], 'no closure oracle registered for this scope')
    require(receipt['validator_version'] == 'gles-v114-fence/v1', 'wrong closure validator version')
    verify_signature(bundle, 'executor.sig', data, receipt['executor'], 'executor', trust)
    receipt['start'] = utc(receipt['timestamps']['started_at'])
    receipt['finish'] = utc(receipt['timestamps']['finished_at'])
    expires = utc(receipt['timestamps']['expires_at'])
    now = now or datetime.now(timezone.utc)
    require(receipt['start'] <= receipt['finish'] <= now and receipt['finish'] < expires,
            'invalid closure timestamps')
    result = {key: receipt[key] for key in ('receipt_id', 'execution_id', 'obligation_ids', 'case_ids')}
    if digest(data) in trust.get('revoked_receipt_sha256', []):
        return dict(result, closure='RETRACTED')
    if now >= expires:
        return dict(result, closure='EXPIRED')
    inputs = git_inputs(commit, receipt['critical_inputs_manifest'])
    artifacts = read_manifest(bundle, receipt['raw_artifact_manifest'])
    computed = fence_result(receipt, artifacts, inputs)
    require(receipt['computed_result'] == computed and receipt['failure_reason'] is None,
            'closure result does not match the execution oracle')
    if receipt['independent_review_ref'] is None:
        return dict(result, closure='EVIDENCE_READY')
    review_bytes = safe_path(bundle, receipt['independent_review_ref']).read_bytes()
    review = json.loads(review_bytes)
    require(review['reviewer'] != receipt['executor'] and review['receipt_sha256'] == digest(data),
            'self-review or review of another receipt')
    verify_signature(bundle, 'review.sig', review_bytes, review['reviewer'], 'reviewer', trust)
    require(receipt['finish'] <= utc(review['reviewed_at']) <= now, 'review outside execution timeline')
    require(review['verdict'] in {'APPROVED', 'REJECTED', 'PENDING'}, 'invalid review verdict')
    return dict(result, closure={'APPROVED': 'CLOSED', 'REJECTED': 'FAILED',
                                'PENDING': 'INDEPENDENT_REVIEW_PENDING'}[review['verdict']],
                independent_review_ref=receipt['independent_review_ref'], review_verdict=review['verdict'])
