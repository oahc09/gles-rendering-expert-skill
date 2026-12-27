"""Collect one G06 run from an already installed debug APK on a dedicated API 37 AVD."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import time
from xml.etree import ElementTree

PACKAGE = 'org.example.gleslab.filament'
ACTIVITY = PACKAGE + '/.ViewerActivity'


def collect(serial, folder):
    def adb(*args):
        return subprocess.check_output(['adb', '-s', serial, *args], timeout=45)

    def shell(*args):
        return adb('shell', *args).decode().strip()

    def write(name, value):
        (folder / name).write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')

    if any((folder / name).exists() for name in ('device.json', 'g06.log', 'lifecycle.json')):
        raise ValueError('use a new directory containing only g06.apk and build.log')
    device = {key: shell('getprop', prop) for key, prop in {
        'api': 'ro.build.version.sdk', 'abi': 'ro.product.cpu.abi', 'qemu': 'ro.kernel.qemu',
        'fingerprint': 'ro.build.fingerprint'}.items()}
    if device['qemu'] != '1' or device['api'] != '37' or device['abi'] != 'x86_64':
        raise ValueError('expected an API 37 x86_64 emulator')
    path = shell('pm', 'path', PACKAGE).removeprefix('package:')
    device['installed_apk_sha256'] = shell('sha256sum', path).split()[0]
    if device['installed_apk_sha256'] != sha256((folder / 'g06.apk').read_bytes()).hexdigest():
        raise ValueError('installed APK differs from archived build')
    shell('am', 'force-stop', PACKAGE)
    stamp = shell('date', '+%m-%dT%H:%M:%S').replace('T', ' ') + '.000'
    shell('am', 'start', '-W', '-n', ACTIVITY)
    pid = shell('pidof', '-s', PACKAGE)
    write('device.json', dict(device, pid=pid, serial=serial))

    def logs():
        return adb('logcat', '-v', 'threadtime', '-d', '-T', stamp, '--pid', pid,
                   '-s', 'GLESFilamentG06:I', 'Filament:I', 'AndroidRuntime:E').decode(errors='replace')

    def wait(marker, count=1):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            events = logs()
            if 'FATAL EXCEPTION' in events or 'Thumbnail readback failed' in events:
                raise ValueError('runtime failure, see g06.log')
            if events.count(marker) >= count:
                return
            time.sleep(.2)
        raise ValueError(f'missing {marker} #{count}')

    def tap(name, fraction=.5):
        x, y, right, bottom = controls[name]
        shell('input', 'tap', str(int(x + fraction * (right-x))), str(int(y + fraction * (bottom-y))))

    def thumbnail(name, asset, count):
        time.sleep(.6)
        tap('thumbnail')
        wait('Saved thumbnail ' + asset, count)
        raw = adb('exec-out', 'run-as', PACKAGE, 'cat', f'files/{asset}-thumbnail.png')
        (folder / (name + '.png')).write_bytes(raw)

    samples = []
    try:
        wait('First frame')
        dump = adb('exec-out', 'uiautomator', 'dump', '/dev/tty')
        (folder / 'ui.xml').write_bytes(dump)
        xml = re.search(rb'<hierarchy\b.*</hierarchy>', dump, re.S)
        if not xml:
            raise ValueError('missing UI tree')
        controls = {}
        for node in ElementTree.fromstring(xml[0]).iter('node'):
            if node.get('package') == PACKAGE:
                key = node.get('text') or node.get('content-desc')
                if key:
                    controls[key.lower()] = list(map(int, re.findall(r'\d+', node.get('bounds'))))
        thumbnail('amber', 'amber', 1)
        tap('switch model')
        wait('First frame', 2)
        thumbnail('blue', 'blue', 1)
        tap('test fallback')
        wait('Rejected required extension')
        thumbnail('blue-after-fallback', 'blue', 2)
        tap('lighting')
        wait('IBL level low')
        thumbnail('blue-low-light', 'blue', 3)
        tap('product model, tap to pick')
        wait('Pick hit blue')
        tap('product model, tap to pick', .04)
        wait('Pick miss')
        # Keep the first background transition as a separate, archived warm-up.
        for index in range(11):
            shell('input', 'keyevent', 'KEYCODE_HOME')
            wait('SwapChain destroyed', index + 1)
            time.sleep(2)
            fds = shell('run-as', PACKAGE, 'ls', f'/proc/{pid}/fd').split()
            if not fds or not all(fd.isdecimal() for fd in fds):
                raise ValueError('missing FD inventory')
            (folder / f'fd-{index}.txt').write_text('\n'.join(fds), encoding='utf-8')
            shell('am', 'start', '-W', '-n', ACTIVITY)
            wait('First frame', 3 + index)
            if index == 0:
                write('warmup.json', {'fd_after_destroy': len(fds)})
                continue
            samples.append({'round': index, 'fd_after_destroy': len(fds)})
            write('lifecycle.json', samples)
    finally:
        (folder / 'g06.log').write_text(logs(), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', required=True)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    collect(args.serial, args.directory)
