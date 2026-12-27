"""Rerun registered G03/G06 raw-evidence oracles before storing an engine observation."""
import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import subprocess
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parents[1]
ENGINES = ROOT / 'examples/engine_cases'
SCHEMA = 'gles.engine-observation/v1'
FRAMES = (0, 24, 48, 72)
GODOT = 'f62fdbde15035c5576dad93e586201f4d41ef0cb'
KINDS = ('g03-linux', 'g03-android', 'g06-emulator')


def need(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return sha256(data).hexdigest()


def source_identity(kind, commit, project=ROOT):
    need(commit == 'HEAD' or re.fullmatch(r'[0-9a-f]{40}', commit), 'invalid source commit')
    head, tree = subprocess.check_output(['git', 'rev-parse', commit + '^{commit}', commit + '^{tree}'],
                                         cwd=project, text=True).splitlines()
    if kind.startswith('g03'):
        path = ENGINES / 'godot-g03'
        sources = [path / name for name in ('project.godot', 'battle.gd', 'battle.tscn', 'export_presets.cfg')]
    else:
        path = ENGINES / 'filament-g06'
        sources = [path / name for name in ('build.gradle', 'settings.gradle', 'gradle.properties', 'gradle.lockfile',
                                           'check_readbacks.py')]
        sources.extend(path / name for name in sorted(p.relative_to(path) for p in (path / 'src').rglob('*')
                                                     if p.is_file()))
    hashes = {}
    for file in sources:
        name = file.relative_to(ROOT).as_posix()
        blob = subprocess.check_output(['git', 'show', f'{head}:{name}'], cwd=project)
        need(file.read_bytes() == blob == (project / name).read_bytes(), f'engine source changed: {name}')
        hashes[name] = sha(blob)
    return {'source_commit': head, 'source_tree': tree, 'source_sha256': hashes}


class Evidence:
    def __init__(self, directory):
        self.directory = directory.resolve(strict=True)
        self.artifacts = {}

    def file(self, name):
        path = self.directory / name
        need(path.resolve(strict=True) == path and path.is_file(), f'invalid engine artifact: {name}')
        self.artifacts[name] = sha(path.read_bytes())
        return path

    def json(self, name):
        return json.loads(self.file(name).read_bytes())

    def log(self, name):
        raw = self.file(name).read_bytes()
        text = raw.decode('utf-8-sig')
        need('FATAL EXCEPTION' not in text, 'Android process crashed')
        return text


def emulator(data, apk):
    need((data['api'], data['qemu'], data['abi']) == ('37', '1', 'x86_64'), 'expected API 37 x86_64 emulator')
    need(data['installed_apk_sha256'] == sha(apk.read_bytes()) and bool(data['fingerprint']), 'installed APK mismatch')
    return data['fingerprint']


def g03(evidence, android):
    from PIL import Image

    platform = 'Android' if android else 'Linux'
    required = 'opengl3' if android else 'opengl3_es'
    actual = {}
    for label, status in (('positive', 'PASS'), ('negative', 'FAIL')):
        report = evidence.json(f'{label}.json')
        log = evidence.log(f'{label}.log')
        expected_driver = 'opengl3' if android or status == 'FAIL' else required
        expected_required = 'opengl3_es' if android and status == 'FAIL' else required
        identity = (report['platform'], report['renderer'], report['seed'], report['engine']['hash'])
        need(identity == (platform, 'gl_compatibility', 1337, GODOT), 'wrong Godot environment or fixture')
        need((report['driver'], report['required_driver'], report['status']) ==
             (expected_driver, expected_required, status), 'wrong-driver control or positive run differs')
        need(report['gpu_time_usec'] is None and report['upload_time_usec'] is None, 'unregistered timing claims')
        need(report['inputs']['battle.gd'] == sha((ENGINES / 'godot-g03/battle.gd').read_bytes()),
             'archived replay script differs')
        if android:
            apk = evidence.file(f'{label}.apk')
            environment = emulator(evidence.json(f'{label}-device.json'), apk)
            with ZipFile(apk) as archive:
                need('lib/x86_64/libgodot_android.so' in archive.namelist(), 'Godot emulator ABI mismatch')
                need(set(report['inputs']) == {'battle.gd', 'project.binary'}
                     and all(sha(archive.read('assets/' + name)) == digest
                             for name, digest in report['inputs'].items()), 'Godot packaged source mismatch')
            need(re.search(r'OpenGL API OpenGL ES 3\.[0-2]', log), 'Android GLES driver not observed')
        else:
            environment = 'Linux llvmpipe'
            need('llvmpipe' in report['adapter'].lower() and 'llvmpipe' in log.lower(),
                 'Linux software renderer missing')
            need(all(report['inputs'][name] == sha((ENGINES / 'godot-g03' / name).read_bytes())
                     for name in ('project.godot', 'battle.gd', 'battle.tscn')), 'Linux source mismatch')
            need(int(evidence.file(f'{label}.exit').read_text()) == (0 if status == 'PASS' else 1),
                 'Godot process exit differs from expected control')
        if status == 'PASS':
            api = re.search(r'OpenGL API (OpenGL ES 3\.[0-2][^\r\n]*)', log)
            need(api is not None, 'Godot positive run did not report GLES')
            actual = {'adapter': report['adapter'], 'api': api[1].split(' - Compatibility')[0],
                      'environment': environment}
        stages = report['stages']
        need(len(stages) == 4, 'incomplete Godot replay')
        for i, (frame, count, capacity, row) in enumerate(zip(FRAMES, (0, 12, 48, 12), (12, 12, 48, 48), stages)):
            need((row['frame'], row['visible_units'], row['capacity'], row['picked_sentinel']) ==
                 (frame, count, capacity, bool(i)) and row['snapshot_written'] is True,
                 'Godot frame or picking oracle failed')
            with Image.open(evidence.file(f'{label}.frame-{frame:03}.png')) as image:
                need(image.size == (640, 360), 'unexpected viewport size')
                pixels = image.convert('RGB').get_flattened_data()
                yellow = sum(r > 204 and g >= 128 and b <= 89 for r, g, b in pixels)
                cyan = sum(r <= 114 and g >= 192 and b > 204 for r, g, b in pixels)
                hud = sum(min(r, g, b) >= 217 for p, (r, g, b) in enumerate(pixels)
                          if p % 640 < 430 and 8 < p // 640 < 44)
                need((yellow > 200 if i else yellow == 0) and cyan > 10 and hud > 40,
                     'Godot archived pixel oracle failed')
    return {'case_id': 'g03.fixed-battle-and-driver-guard', 'workload': 'g03-fixed-1337',
            'grade': 'ENGINE_EMULATOR_OBSERVATION' if android else 'ENGINE_HOST_SOFTWARE_OBSERVATION',
            **actual, 'backend': 'godot-compatibility', 'version': '4.5.1',
            'effect': 'supports', 'root_cause': 'fixed-multimesh-visibility-and-driver-guard'}


def g06(evidence):
    apk = evidence.file('g06.apk')
    fingerprint = emulator(evidence.json('device.json'), apk)
    build = evidence.log('build.log')
    need('BUILD SUCCESSFUL' in build and ':compileDebugJavaWithJavac' in build, 'Filament build evidence missing')
    with ZipFile(apk) as archive:
        need({'lib/x86_64/libfilament-jni.so', 'lib/x86_64/libgltfio-jni.so'} <= set(archive.namelist()),
             'Filament AARs missing in APK')
        for name in ('amber.gltf', 'blue.gltf'):
            need(archive.read('assets/' + name) == (ENGINES / 'filament-g06/src/main/assets' / name).read_bytes(),
                 'Filament packaged fixture differs')
    lock = (ENGINES / 'filament-g06/gradle.lockfile').read_text()
    for module in ('filament', 'gltfio'):
        need(f'com.google.android.filament:{module}-android:1.81.0' in lock, 'Filament dependencies changed')
    log = evidence.log('g06.log')
    adapter = re.search(r'Filament:\s*\[[^\r\n]+?\], \[([^\r\n]+?)\], \[(OpenGL ES 3\.[0-2][^\r\n]*?)\]', log)
    need(adapter is not None, 'actual Filament GLES renderer and API missing')
    ordered = ('Loaded amber | backend=OPENGL', 'Loaded blue | backend=OPENGL',
               'Rejected required extension, retained blue', 'IBL level low', 'Pick hit blue', 'Pick miss')
    offset = -1
    for marker in ordered:
        index = log.find(marker, offset + 1)
        need(index > offset, f'missing ordered Filament event: {marker}')
        offset = index
    need(not re.search(r'Model load failed|Thumbnail (?:write|readback) failed', log),
         'Filament asset or thumbnail error')
    samples = evidence.json('lifecycle.json')
    fd_counts = [row['fd_after_destroy'] for row in samples]
    need([row['round'] for row in samples] == list(range(1, 11))
         and all(type(value) is int and value > 0 for value in fd_counts) and len(set(fd_counts)) == 1
         and log.count('SwapChain destroyed') >= 10 and log.count('SwapChain created') >= 11
         and log.count('First frame') >= 12, 'missing Filament lifecycle evidence')
    for name in ('amber', 'blue', 'blue-after-fallback', 'blue-low-light'):
        evidence.file(name + '.png')
    spec = importlib.util.spec_from_file_location('g06_readbacks', ENGINES / 'filament-g06/check_readbacks.py')
    oracle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oracle)
    need(oracle.check(evidence.directory)['status'] == 'PASS', 'Filament readback oracle failed')
    return {'case_id': 'g06.asset-fallback-and-swapchain', 'workload': 'g06-fixed-procedural-boxes',
            'grade': 'ENGINE_EMULATOR_OBSERVATION', 'adapter': adapter[1],
            'api': adapter[2], 'environment': fingerprint, 'fd_after_destroy': fd_counts,
            'backend': 'filament-opengl', 'version': '1.81.0', 'effect': 'supports',
            'root_cause': 'required-extension-rejection-and-independent-drawable-recovery'}


def check_thumbnail_events(log):
    expected = [
        'Loaded amber | backend=OPENGL | modelGeneration=1 surfaceGeneration=0',
        'First frame | surfaceGeneration=2',
        'Saved thumbnail amber | modelGeneration=1 surfaceGeneration=2',
        'Loaded blue | backend=OPENGL | modelGeneration=2 surfaceGeneration=2',
        'First frame | surfaceGeneration=2',
        'Saved thumbnail blue | modelGeneration=2 surfaceGeneration=2',
        'Rejected required extension, retained blue | modelGeneration=2 surfaceGeneration=2',
        'Saved thumbnail blue | modelGeneration=2 surfaceGeneration=2',
        'IBL level low | modelGeneration=2 surfaceGeneration=2',
        'Saved thumbnail blue | modelGeneration=2 surfaceGeneration=2',
        'Pick hit blue | modelGeneration=2 surfaceGeneration=2',
        'Pick miss | modelGeneration=2 surfaceGeneration=2',
    ]
    before_background = log.partition('GLESFilamentG06: SwapChain destroyed')[0]
    messages = [line.split('GLESFilamentG06: ', 1)[1].strip() for line in before_background.splitlines()
                if 'GLESFilamentG06: ' in line and 'SwapChain created' not in line]
    need(messages == expected, 'G06 thumbnail sequence or model generation mismatch')


def lifecycle_replay(evidence):
    """Bind the new collector's process, warm-up and ten recoveries to raw FD inventories."""
    pid = evidence.json('device.json')['pid']
    need(isinstance(pid, str) and pid.isdecimal(), 'missing G06 process identity')
    events = []
    for line, text in enumerate(evidence.log('g06.log').splitlines(), 1):
        if 'GLESFilamentG06:' not in text and 'Filament:' not in text:
            continue
        prefix = re.match(r'^\d\d-\d\d\s+\d\d:\d\d:\d\d\.\d+\s+(\d+)\s+\d+\s+[VDIWEF]\s+(GLESFilamentG06|Filament):', text)
        need(prefix and prefix[1] == pid, f'wrong G06 PID on line {line}')
        if prefix[2] != 'GLESFilamentG06':
            continue
        match = re.search(r'(SwapChain created|SwapChain destroyed|First frame) \| surfaceGeneration=(\d+)', text)
        if match:
            events.append((match[1], int(match[2]), line))
    need(len(events) == 36 and [event[:2] for event in events[:3]] ==
         [('SwapChain created', 1), ('First frame', 2), ('First frame', 2)], 'wrong initial G06 frames')
    samples = [evidence.json('warmup.json'), *evidence.json('lifecycle.json')]
    recoveries = []
    for index, sample in enumerate(samples):
        offset = 3 + 3 * index
        group = events[offset:offset+3]
        need([event[:2] for event in group] == [('SwapChain destroyed', offset),
             ('SwapChain created', offset+1), ('First frame', offset+2)], 'G06 generation or event order mismatch')
        descriptors = evidence.log(f'fd-{index}.txt').splitlines()
        need(all(fd.isdecimal() for fd in descriptors) and
             len(set(descriptors)) == len(descriptors) == sample['fd_after_destroy'], 'G06 FD inventory mismatch')
        recoveries.append(dict(round=index, first_frame_line=group[2][2], generation=group[2][1],
                               fd_after_destroy=len(descriptors)))
    return recoveries


def record(kind, directory, commit='HEAD', *, project=ROOT, strict=False):
    need(kind in KINDS, 'unknown engine evidence kind')
    need(not strict or kind == 'g06-emulator', 'strict lifecycle requires G06')
    inputs = source_identity(kind, commit, project)
    evidence = Evidence(directory)
    facts = g06(evidence) if kind == 'g06-emulator' else g03(evidence, kind == 'g03-android')
    if strict:
        check_thumbnail_events(evidence.log('g06.log'))
        facts['recoveries'] = lifecycle_replay(evidence)
    return {'schema': SCHEMA, 'kind': kind, **inputs, **facts, 'artifacts': evidence.artifacts}


def verify(directory, bundle):
    need(bundle['schema'] == SCHEMA and bundle == record(bundle['kind'], directory, bundle['source_commit'],
                                                        strict='recoveries' in bundle),
         'engine evidence descriptor does not match raw artifacts')
    return bundle


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=KINDS)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--commit', default='HEAD')
    parser.add_argument('--project-root', type=Path, default=ROOT)
    parser.add_argument('--strict', action='store_true')
    args = parser.parse_args()
    try:
        descriptor = args.directory / 'observation.json'
        archived = json.loads(descriptor.read_bytes()) if args.strict and descriptor.is_file() else None
        commit = archived['source_commit'] if archived is not None and args.commit == 'HEAD' else args.commit
        result = record(args.kind, args.directory, commit, project=args.project_root.resolve(), strict=args.strict)
        need(archived is None or archived == result, 'archived observation differs from recomputed evidence')
        print(json.dumps(result, indent=2))
    except (OSError, TypeError, KeyError, ValueError, ImportError, BadZipFile, subprocess.SubprocessError) as error:
        parser.exit(2, f'{error}\n')
