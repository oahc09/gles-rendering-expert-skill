"""Recompute the bounded G04 replay result from raw host and emulator evidence."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def need(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_identity(repo, commit='HEAD'):
    module = repo / 'examples/android_cases'
    included = [module / name for name in ('settings.gradle', 'build.gradle',
                'host-tests/ResourceAssetTest.java', 'test_resource_asset.py', 'resource-switch/build.gradle')]
    included.extend(path for path in (module / 'resource-switch/src').rglob('*') if path.is_file())
    need(commit == 'HEAD' or re.fullmatch(r'[0-9a-f]{40}', commit), 'invalid G04 commit identity')
    head, tree = subprocess.check_output(['git', 'rev-parse', commit + '^{commit}', commit + '^{tree}'],
                                         cwd=repo, text=True).splitlines()
    sources = {path.relative_to(repo).as_posix(): sha(path) for path in sorted(included)}
    for path, digest in sources.items():
        blob = subprocess.check_output(['git', 'show', f'{head}:{path}'], cwd=repo)
        need(hashlib.sha256(blob).hexdigest() == digest, f'changed G04 input: {path}')
    return {'source_head': head, 'source_tree': tree, 'source_sha256': sources}


def build_identity(repo, apk, commit='HEAD'):
    return {**source_identity(repo, commit), 'apk_sha256': sha(apk)}


def verify(repo, evidence):
    log = (evidence / 'g04-emulator.log').read_text(encoding='utf-8')
    need(not re.search(r'FATAL EXCEPTION|event=retire_wait_failed|event=visible[^\n]*pass=false', log),
         'runtime error or failed visible frame')
    events = []
    for match in re.finditer(r't_ns=(\d+) event=(\w+) ([^\n]*)', log):
        at, name, details = match.groups()
        events.append(dict(re.findall(r'(\w+)=([^ ]+)', details))
                      | dict(ns=int(at), event=name, details=details))

    def exact(name, scene=None, **fields):
        found = [row for row in events if row['event'] == name and
                 (scene is None or row.get('scene') == scene) and
                 all(row.get(key) == value for key, value in fields.items())]
        need(len(found) == 1, f'expected one event: {name} {scene} {fields}')
        return found[0]

    def ordered(*rows):
        need(all(a['ns'] < b['ns'] for a, b in zip(rows, rows[1:])),
             f'event order: {[row["event"] for row in rows]}')

    def same_epoch(*rows):
        need(len({(row['session'], row['context'], row['drawable']) for row in rows}) == 1,
             'observations belong to different G04 generations')

    cold = exact('visible', 'cold-A', rgba='227,52,75,255', error='0', **{'pass': 'true'})
    ordered(*(exact(event, 'cold-A') for event in
              ('read', 'parse', 'decode', 'upload', 'compile', 'link', 'visible', 'interactive')))
    stale = exact('discard_stale', 'A-race')
    blue = exact('visible', 'B', req=stale['current_req'], rgba='36,120,230,255', error='0', **{'pass': 'true'})
    held = exact('held', 'A-race', req=stale['req'])
    same_epoch(held, blue, stale)
    need(held['req'] != blue['req'] and (stale['current_context'], stale['current_drawable'])
         == (blue['context'], blue['drawable']), 'late request or current epoch was not identified')
    ordered(held, blue, stale)
    retired = exact('retired', 'cold-A', texture=cold['texture'], error='0')
    queued = exact('retire_queued', 'cold-A', texture=cold['texture'])
    same_epoch(cold, queued, retired, blue)
    ordered(queued, retired)
    need(retired['wait'] in ('37146', '37148') and blue['texture'] != cold['texture'], 'unsafe texture retirement')

    warm = exact('decoded_cache_hit', 'B')
    ordered(warm, exact('shader_cache_hit', 'B', req=warm['req']),
            exact('visible', 'B', req=warm['req'], texture=blue['texture']))
    ordered(exact('shared_texture_reused', 'shared-B', texture=blue['texture']),
            exact('visible', 'shared-B', texture=blue['texture']))
    reject_shader = exact('shader_cache_rejected', 'stale-shader')
    linked = exact('link', 'stale-shader', req=reject_shader['req'], source_fallback='true', **{'pass': 'true'})
    retained = exact('visible', 'stale-shader', req=linked['req'], texture=blue['texture'], rgba='36,120,230,255')
    bad, budget = exact('reject', 'bad'), exact('reject', 'large')
    need('reason=invalid RGBA run retained=stale-shader' in bad['details'], 'bad asset fallback')
    need('reason=decoded byte budget retained=stale-shader' in budget['details'], 'budget fallback')
    same_epoch(blue, reject_shader, linked, retained, bad, budget)
    ordered(reject_shader, linked, retained, bad, budget)
    canceled = exact('discard_stale', 'A-cancel')
    cancel = exact('cancel', reason='user-cancel', new_req=canceled['current_req'])
    held_cancel = exact('held', 'A-cancel', req=canceled['req'])
    need(canceled['req'] != canceled['current_req'], 'cancel did not advance request')
    ordered(budget, held_cancel, cancel, canceled)
    exited = exact('discard_session', 'A-exit')
    invalidated = exact('invalidate_session', session=exited['current_session'])
    need(exited['session'] != exited['current_session'], 'exit did not invalidate session')
    ordered(canceled, exact('held', 'A-exit', req=exited['req']), invalidated, exited)
    need(not any(row['event'] in ('upload', 'visible') and row.get('scene') in
                 {'A-race', 'A-cancel', 'A-exit', 'bad', 'large'} for row in events),
         'stale or rejected input reached GLES')

    device = json.loads((evidence / 'device.json').read_bytes())
    need(device['qemu'] == '1' and device['api'] == '37', 'unexpected emulator profile')
    need(sha(evidence / 'g04-resource-switch-debug.apk') == device['apk_sha256'], 'installed APK hash mismatch')
    host = (evidence / 'g04-host-test.log').read_text(encoding='utf-8-sig')
    need(re.search(r'^Ran [1-9]\d* tests? ', host, re.M) and re.search(r'^OK$', host, re.M),
         'host tests missing or unsuccessful')
    build = json.loads((evidence / 'build.json').read_bytes())
    need(build == build_identity(repo, evidence / 'g04-resource-switch-debug.apk', build['source_head']),
         'build identity does not match checked-out G04 sources and archived APK')
    archived = ['g04-host-test.log', 'g04-emulator.log', 'g04-resource-switch-debug.apk', 'build.json',
                'device.json', 'cold.png', 'race.png', 'retained.png']
    archived.extend(name for name in ('g04-build.log', 'install.log', 'ui-dump.log') if (evidence / name).is_file())
    return {
        'status': 'PASS', 'scope': 'G04_HOST_AND_API37_EMULATOR_FIXED_ASSETS',
        **build,
        'artifacts': {name: sha(evidence / name) for name in archived},
        'device': device, 'renderer': exact('context_created')['details'], 'fence_wait': retired['wait'],
        'cases': ['cold', 'race', 'retirement', 'warm', 'shared', 'stale-shader', 'bad', 'budget', 'cancel', 'exit'],
        'fallbacks': {'late_request': 'DISCARDED', 'shader_cache': 'RECOMPILED',
                      'bad_asset': 'PREVIOUS_FRAME_RETAINED', 'decoded_budget': 'PREVIOUS_FRAME_RETAINED',
                      'cancel': 'DISCARDED', 'exit': 'SESSION_INVALIDATED'},
        'physical_device_claim': False,
    }


if __name__ == '__main__':
    try:
        if len(sys.argv) == 4 and sys.argv[1] == '--record-build':
            result = build_identity(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
        else:
            result = verify(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
        print(json.dumps(result, indent=2))
    except (IndexError, KeyError, ValueError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error)) from error
