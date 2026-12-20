"""Run the registered fixed-asset G04 experiment against one explicit API 37 AVD."""
import importlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from xml.etree import ElementTree


oracle = importlib.import_module('verify-g04')
PACKAGE = 'org.example.gleslab.resourceswitch'
APP = PACKAGE + '/.ResourceSwitchActivity'
STEPS = (
    ('RACE A / B', (270, 1895), r'event=discard_stale .*scene=A-race', 'race.png'),
    ('WARM B', (810, 1895), r'event=decoded_cache_hit .*scene=B', None),
    ('SHARED B', (270, 2021), r'event=visible .*scene=shared-B', None),
    ('STALE SHADER', (810, 2021), r'event=visible .*scene=stale-shader', None),
    ('BAD ASSET', (270, 2147), r'event=reject .*scene=bad', None),
    ('OVER BUDGET', (810, 2147), r'event=reject .*scene=large', None),
    ('CANCEL A', (270, 2273), r'event=discard_stale .*scene=A-cancel', 'retained.png'),
    ('EXIT LOADING', (810, 2273), r'event=discard_session .*scene=A-exit', None),
)


def run(repo, output, serial, gradle):
    adb = ['adb', '-s', serial]

    def command(*args, timeout=30):
        return subprocess.check_output(args, cwd=repo, timeout=timeout)

    def shell(*args, timeout=30):
        return command(*adb, 'shell', *args, timeout=timeout).decode().strip()

    device = {key: shell('getprop', prop) for key, prop in {
        'qemu': 'ro.kernel.qemu', 'api': 'ro.build.version.sdk', 'abi': 'ro.product.cpu.abi',
        'fingerprint': 'ro.build.fingerprint',
    }.items()}
    oracle.need(device['qemu'] == '1' and device['api'] == '37', 'select an API 37 emulator')
    output.mkdir(parents=True, exist_ok=False)

    module = repo / 'examples/android_cases'
    apk = module / 'resource-switch/build/outputs/apk/debug/resource-switch-debug.apk'
    source = oracle.source_identity(repo)
    with (output / 'g04-build.log').open('wb') as log:
        subprocess.run([gradle, '-p', str(module), ':resource-switch:assembleDebug',
                        '--offline', '--rerun-tasks', '--console=plain'],
                       cwd=repo, stdout=log, stderr=subprocess.STDOUT, timeout=240, check=True)
    (output / 'g04-resource-switch-debug.apk').write_bytes(apk.read_bytes())
    built_apk = output / 'g04-resource-switch-debug.apk'
    build = oracle.build_identity(repo, built_apk)
    oracle.need(source == {key: build[key] for key in source}, 'G04 inputs changed during the build')
    (output / 'build.json').write_text(json.dumps(build, indent=2), encoding='utf-8')

    with (output / 'g04-host-test.log').open('wb') as log:
        subprocess.run([sys.executable, '-X', 'utf8', '-m', 'unittest', 'discover',
                        '-s', str(module), '-p', 'test_resource_asset.py'],
                       cwd=repo, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=60)

    (output / 'install.log').write_bytes(command(*adb, 'install', '-r', str(built_apk), timeout=90))
    install_path = shell('pm', 'path', PACKAGE).removeprefix('package:')
    device.update(serial=serial, apk_sha256=shell('sha256sum', install_path).split()[0])
    oracle.need(device['apk_sha256'] == build['apk_sha256'], 'installed APK differs from build')
    (output / 'device.json').write_text(json.dumps(device, indent=2), encoding='utf-8')

    shell('am', 'force-stop', PACKAGE)
    stamp = shell('date', '+%m-%dT%H:%M:%S').replace('T', ' ') + '.000'
    pid = None

    def trace():
        args = ['--pid', pid] if pid else []
        return command(*adb, 'logcat', '-v', 'threadtime', '-d', '-T', stamp, *args,
                       '-s', 'G04Resource:V', 'AndroidRuntime:E').decode(errors='replace')

    def wait(pattern):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            log = trace()
            if 'FATAL EXCEPTION' in log:
                raise ValueError('Android runtime failure')
            if re.search(pattern, log):
                return
            time.sleep(.1)
        raise ValueError(f'expected G04 observation not found: {pattern}')

    def screenshot(name):
        (output / name).write_bytes(command(*adb, 'exec-out', 'screencap', '-p'))

    def controls():
        # UIAutomator can be unavailable when another accessibility client owns the session.
        dump = subprocess.run([*adb, 'exec-out', 'uiautomator', 'dump', '/dev/tty'],
                              capture_output=True, timeout=12, check=False)
        (output / 'ui-dump.log').write_bytes(dump.stdout + dump.stderr)
        xml = re.search(rb'<hierarchy\b.*</hierarchy>', dump.stdout, re.S)
        if not xml:
            return {}
        tree = ElementTree.fromstring(xml[0])
        buttons = {node.get('text'): node.get('bounds') for node in tree.iter('node')
                   if node.get('package') == PACKAGE and node.get('clickable') == 'true'}
        oracle.need(buttons, 'G04 controls absent from UI tree; see ui-dump.log for a blocking overlay')
        return buttons

    try:
        shell('am', 'start', '-W', '-n', APP, timeout=120)
        pid = shell('pidof', '-s', PACKAGE)
        wait(r'event=interactive .*scene=cold-A')
        screenshot('cold.png')
        try:
            buttons = controls()
        except (ElementTree.ParseError, subprocess.TimeoutExpired):
            buttons = {}
        for label, fallback, expected, shot in STEPS:
            match = re.fullmatch(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', buttons.get(label) or '')
            if match:
                left, top, right, bottom = map(int, match.groups())
                point = ((left + right) // 2, (top + bottom) // 2)
            else:
                oracle.need('cur=1080x2400' in shell('dumpsys', 'window', 'displays'),
                            'UI tree unavailable and display differs from observed portrait layout')
                activity = shell('dumpsys', 'activity', 'activities')
                oracle.need(any(PACKAGE in line for line in activity.splitlines() if 'topResumedActivity' in line),
                            'G04 is not the foreground app')
                point = fallback
            shell('input', 'tap', *map(str, point))
            wait(expected)
            if shot:
                screenshot(shot)
    finally:
        (output / 'g04-emulator.log').write_text(trace(), encoding='utf-8')
    # Bind source/build-config/process/install/runtime artifacts together so
    # the offline oracle can recompute full provenance, not hashes alone.
    provenance = oracle.record_provenance(output, build, device, int(pid) if pid else None)
    (output / oracle.PROVENANCE_FILE).write_text(json.dumps(provenance, indent=2) + '\n',
                                                 encoding='utf-8')
    report = oracle.verify(repo, output, strict=True)
    (output / 'g04-acceptance.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    try:
        repo_path, evidence_path, device_serial, gradle_path = sys.argv[1:]
        print(json.dumps(run(Path(repo_path), Path(evidence_path), device_serial, gradle_path), indent=2))
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error)) from error
