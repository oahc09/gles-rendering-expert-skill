"""Negative/positive controls for the G04 evidence verifier (F01).

All fixtures are SYNTHETIC, generated programmatically in temp directories:
a throwaway git repo with the G04 source layout, a hand-written binary
AndroidManifest.xml inside a zip APK, hand-encoded PNG screenshots, and a
hand-written emulator log.  Nothing here is device evidence; the point is
that verify-g04.py must recompute pixels, APK identity, generations and
provenance bindings instead of trusting recorded hashes.

Run: python3 -m unittest discover -s tools -p 'test_g04_verifier.py' -v
"""
import binascii
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import zipfile
import zlib

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    'verify_g04', REPO / 'examples/android_cases/resource-switch/verify-g04.py')
oracle = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(oracle)

COLD = (227, 52, 75)
BLUE = (36, 120, 230)
WIDTH, HEIGHT = 108, 240  # portrait, GL colour on top 3/4, buttons below


# ---------------------------------------------------------------------------
# Synthetic PNG writer
# ---------------------------------------------------------------------------

def _chunk(kind, body):
    return (struct.pack('>I', len(body)) + kind + body
            + struct.pack('>I', binascii.crc32(kind + body) & 0xFFFFFFFF))


def _pack_samples(samples, bit_depth):
    if bit_depth == 8:
        return bytes(samples)
    if bit_depth == 16:
        return b''.join(struct.pack('>H', sample) for sample in samples)
    out = bytearray()
    acc = bits = 0
    for sample in samples:
        acc = (acc << bit_depth) | sample
        bits += bit_depth
        if bits == 8:
            out.append(acc)
            acc = bits = 0
    if bits:
        out.append(acc << (8 - bits))
    return bytes(out)


def _filter_row(kind, raw, prior, bpp):
    out = bytearray()
    for i, value in enumerate(raw):
        left = raw[i - bpp] if i >= bpp else 0
        up = prior[i]
        upper_left = prior[i - bpp] if i >= bpp else 0
        predictor = (0, left, up, (left + up) >> 1,
                     oracle._paeth(left, up, upper_left))[kind]
        out.append((value - predictor) & 0xFF)
    return bytes([kind]) + bytes(out)


def encode_png(width, height, color_type, bit_depth, pixels, palette=None,
               trns=None, interlace=0, filter_kind=0):
    """pixels: row-major list of sample tuples.  Synthetic encoder for tests."""
    channels = oracle._PNG_CHANNELS[color_type]
    bpp = max(1, (channels * bit_depth + 7) // 8)
    passes = oracle._ADAM7 if interlace else ((0, 0, 1, 1),)
    stream = bytearray()
    for x0, y0, dx, dy in passes:
        prior = None
        for y in range(y0, height, dy):
            samples = []
            for x in range(x0, width, dx):
                samples.extend(pixels[y * width + x])
            raw = _pack_samples(samples, bit_depth)
            if prior is None:
                prior = bytes(len(raw))
            stream.extend(_filter_row(filter_kind, raw, prior, bpp))
            prior = raw
    body = _chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, bit_depth,
                                       color_type, 0, 0, interlace))
    if palette is not None:
        body += _chunk(b'PLTE', b''.join(bytes(rgb) for rgb in palette))
    if trns is not None:
        body += _chunk(b'tRNS', trns)
    body += _chunk(b'IDAT', zlib.compress(bytes(stream)))
    body += _chunk(b'IEND', b'')
    return oracle._PNG_SIGNATURE + body


_SCREENSHOT_CACHE = {}


def screenshot_png(rgb):
    if rgb in _SCREENSHOT_CACHE:
        return _SCREENSHOT_CACHE[rgb]
    pixels = []
    for y in range(HEIGHT):
        for x in range(WIDTH):
            if y < HEIGHT * 3 // 4:
                pixels.append(rgb)
            else:  # button strip below the GL view
                pixels.append((200, 200, 200) if (x // 27 + y // 15) % 2 else (240, 240, 240))
    _SCREENSHOT_CACHE[rgb] = encode_png(WIDTH, HEIGHT, 2, 8, pixels)
    return _SCREENSHOT_CACHE[rgb]


# ---------------------------------------------------------------------------
# Synthetic binary AndroidManifest.xml (AXML) + APK writers
# ---------------------------------------------------------------------------

def _string_pool(strings, utf8=True):
    offsets, data = [], bytearray()
    for string in strings:
        offsets.append(len(data))
        if utf8:
            encoded = string.encode('utf-8')
            for length in (len(string), len(encoded)):
                if length >= 0x80:
                    data += bytes([0x80 | (length >> 8), length & 0xFF])
                else:
                    data.append(length)
            data += encoded + b'\x00'
        else:
            data += struct.pack('<H', len(string)) + string.encode('utf-16-le') + b'\x00\x00'
    while len(data) % 4:
        data.append(0)
    header_size = 28
    size = header_size + 4 * len(strings) + len(data)
    header = struct.pack('<HHIIIII', 0x0001, header_size, size, len(strings), 0,
                         0x100 if utf8 else 0, header_size + 4 * len(strings))
    header += struct.pack('<I', 0)
    return header + b''.join(struct.pack('<I', offset) for offset in offsets) + bytes(data)


def _element(strings, name, attrs):
    """attrs: list of (name, raw_string_or_None, data_type, value)."""
    body = struct.pack('<IIiI', 0, 0xFFFFFFFF, -1, strings.index(name))
    body += struct.pack('<HHHHHH', 20, 20, len(attrs), 0, 0, 0)
    for attr_name, raw, data_type, value in attrs:
        body += struct.pack('<IiI', 0xFFFFFFFF, strings.index(attr_name),
                            strings.index(raw) if raw is not None else 0xFFFFFFFF)
        body += struct.pack('<HBBI', 8, 0, data_type, value)
    return struct.pack('<HHI', 0x0102, 16, 8 + len(body)) + body


def binary_manifest(package=oracle.PACKAGE, utf8=True, resource_map=False):
    strings = [package, 'manifest', 'package', 'versionCode', 'versionName',
               '0.0.1-candidate', 'uses-sdk', 'minSdkVersion', 'targetSdkVersion',
               'application', 'label', 'GLES G04 Resource Switch', 'activity',
               'name', '.ResourceSwitchActivity']
    chunks = [_string_pool(strings, utf8)]
    if resource_map:
        chunks.append(struct.pack('<HHI', 0x0180, 8, 8 + 4) + struct.pack('<I', 0x01010000))
    chunks.append(_element(strings, 'manifest', [
        ('package', package, 0x03, strings.index(package)),
        ('versionCode', None, 0x10, 1),
        ('versionName', '0.0.1-candidate', 0x03, strings.index('0.0.1-candidate')),
    ]))
    chunks.append(_element(strings, 'uses-sdk', [
        ('minSdkVersion', None, 0x10, 26),
        ('targetSdkVersion', None, 0x10, 35),
    ]))
    chunks.append(_element(strings, 'application', [
        ('label', 'GLES G04 Resource Switch', 0x03, strings.index('GLES G04 Resource Switch')),
    ]))
    chunks.append(_element(strings, 'activity', [
        ('name', '.ResourceSwitchActivity', 0x03, strings.index('.ResourceSwitchActivity')),
    ]))
    payload = b''.join(chunks)
    return struct.pack('<HHI', 0x0003, 8, 8 + len(payload)) + payload


def minimal_dex():
    dex = bytearray(112)
    dex[:8] = b'dex\n035\x00'
    struct.pack_into('<III', dex, 32, 112, 112, 0x12345678)
    return bytes(dex)


def make_apk(package=oracle.PACKAGE, native_abis=(), include_dex=True,
             include_meta_inf=True, manifest=None, asset_bytes=b'synthetic'):
    import io
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('AndroidManifest.xml',
                         manifest if manifest is not None else binary_manifest(package))
        if include_dex:
            archive.writestr('classes.dex', minimal_dex())
        if include_meta_inf:
            archive.writestr('META-INF/MANIFEST.MF', 'Manifest-Version: 1.0\n')
        for asset in ('amber', 'blue', 'bad', 'large'):
            archive.writestr(f'assets/{asset}.rgba', asset_bytes)
        for abi in native_abis:
            archive.writestr(f'lib/{abi}/libsynthetic.so', b'\x7fELF synthetic')
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Synthetic evidence
# ---------------------------------------------------------------------------

def emulator_log(mutate=None):
    lines = []
    ns = [0]

    def add(event, req=None, scene=None, details='', session=1, context=1, drawable=1):
        ns[0] += 1_000_000
        key = '' if req is None else (f' req={req} scene={scene} session={session}'
                                      f' context={context} drawable={drawable}')
        lines.append(f'12-06 12:00:00.000  4242  4243 I G04Resource: t_ns={ns[0]} event={event}{key} {details}'.rstrip())

    add('context_created', details='context=1 session=1 renderer=SwiftShader version=GLES-3.0')
    add('drawable_changed', details=f'context=1 drawable=1 size={WIDTH}x{HEIGHT * 3 // 4}')
    for event, details in (('read', 'bytes=16 ns=1'), ('parse', 'width=2 height=2 ns=1'),
                           ('decode', 'bytes=16 ns=1'),
                           ('upload', 'texture=11 bytes=16 error=0 ns=1'),
                           ('compile', 'pass=true ns=1'),
                           ('link', 'source_fallback=false pass=true ns=1'),
                           ('visible', 'rgba=227,52,75,255 error=0 pass=true texture=11'),
                           ('interactive', '')):
        add(event, 1, 'cold-A', details)
    add('held', 2, 'A-race')
    add('visible', 3, 'B', 'rgba=36,120,230,255 error=0 pass=true texture=12')
    add('discard_stale', 2, 'A-race', 'current_req=3 current_context=1 current_drawable=1')
    add('retire_queued', 1, 'cold-A', 'texture=11 fence=99')
    add('retired', 1, 'cold-A', 'texture=11 wait=37146 error=0')
    add('decoded_cache_hit', 4, 'B', 'asset=blue')
    add('shader_cache_hit', 4, 'B', 'program=7')
    add('visible', 4, 'B', 'rgba=36,120,230,255 error=0 pass=true texture=12')
    add('shared_texture_reused', 5, 'shared-B', 'texture=12')
    add('visible', 5, 'shared-B', 'rgba=36,120,230,255 error=0 pass=true texture=12')
    add('shader_cache_rejected', 6, 'stale-shader', 'reason=driver_or_source_key')
    add('link', 6, 'stale-shader', 'source_fallback=true pass=true ns=1')
    add('visible', 6, 'stale-shader', 'rgba=36,120,230,255 error=0 pass=true texture=12')
    add('reject', 7, 'bad', 'reason=invalid RGBA run retained=stale-shader')
    add('reject', 8, 'large', 'reason=decoded byte budget retained=stale-shader')
    add('held', 9, 'A-cancel')
    add('cancel', details='new_req=10 reason=user-cancel')
    add('discard_stale', 9, 'A-cancel', 'current_req=10 current_context=1 current_drawable=1')
    add('held', 11, 'A-exit')
    add('invalidate_session', details='session=2')
    add('discard_session', 11, 'A-exit', 'current_session=2')
    text = '\n'.join(lines) + '\n'
    return mutate(text) if mutate else text


class G04VerifierTest(unittest.TestCase):
    """The 8 F01 controls plus legacy/PNG/AXML unit coverage."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        root = Path(cls._tmp.name)
        cls.repo = root / 'synthetic-repo'
        module = cls.repo / 'examples/android_cases'
        files = {
            'settings.gradle': "include ':resource-switch'\n",
            'build.gradle': '// synthetic\n',
            'host-tests/ResourceAssetTest.java': '// synthetic\n',
            'test_resource_asset.py': '# synthetic\n',
            'resource-switch/build.gradle': "applicationId 'org.example.gleslab.resourceswitch'\n",
            'resource-switch/src/main/AndroidManifest.xml': '<manifest/>\n',
            'resource-switch/src/main/java/Synthetic.java': '// synthetic\n',
        }
        for asset in ('amber', 'blue', 'bad', 'large'):
            files[f'resource-switch/src/main/assets/{asset}.rgba'] = 'synthetic'
        for relative, content in files.items():
            path = module / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding='utf-8')
        git = ['git', '-C', str(cls.repo), '-c', 'user.name=synthetic',
               '-c', 'user.email=synthetic@example.invalid']
        subprocess.check_call(['git', 'init', '-q', str(cls.repo)])
        subprocess.check_call([*git, 'add', '-A'])
        subprocess.check_call([*git, 'commit', '-q', '-m', 'synthetic G04 sources'])
        # Cached once; verify() still recomputes the full identity itself.
        cls.source = oracle.source_identity(cls.repo)
        cls.counter = 0

    def build_evidence(self, apk=None, screenshots=None, log=None, device_abi='x86_64',
                       provenance='record', tamper_provenance=None, native_abis=()):
        """Assemble one synthetic evidence dir.

        provenance='record' uses the real oracle.record_provenance path;
        'manual' writes the same schema by hand (for negative controls whose
        artifacts record_provenance would refuse before verify() runs);
        'none' produces legacy evidence.
        """
        type(self).counter += 1
        evidence = Path(self._tmp.name) / f'evidence-{self.counter}'
        evidence.mkdir()
        apk_bytes = apk if apk is not None else make_apk(native_abis=native_abis)
        (evidence / oracle.APK_NAME).write_bytes(apk_bytes)
        shots = {'cold.png': screenshot_png(COLD), 'race.png': screenshot_png(BLUE),
                 'retained.png': screenshot_png(BLUE)}
        shots.update(screenshots or {})
        for name, data in shots.items():
            (evidence / name).write_bytes(data)
        (evidence / 'g04-emulator.log').write_text(log or emulator_log(), encoding='utf-8')
        (evidence / 'g04-host-test.log').write_text(
            'Ran 3 tests in 0.001s\n\nOK\n', encoding='utf-8')
        (evidence / 'g04-build.log').write_text(
            '> Task :resource-switch:assembleDebug\nBUILD SUCCESSFUL in 1s\n', encoding='utf-8')
        (evidence / 'install.log').write_text('Success\n', encoding='utf-8')
        build = {**self.source,
                 'apk_sha256': hashlib.sha256(apk_bytes).hexdigest()}
        (evidence / 'build.json').write_text(json.dumps(build, indent=2), encoding='utf-8')
        device = {'qemu': '1', 'api': '37', 'abi': device_abi,
                  'fingerprint': 'synthetic-fixture-not-device-evidence',
                  'serial': 'synthetic',
                  'apk_sha256': hashlib.sha256(apk_bytes).hexdigest()}
        (evidence / 'device.json').write_text(json.dumps(device, indent=2), encoding='utf-8')
        if provenance == 'record':
            manifest = oracle.record_provenance(evidence, build, device, pid=4242)
        elif provenance == 'manual':
            manifest = {
                'schema': oracle.PROVENANCE_SCHEMA, 'package': oracle.PACKAGE,
                'version_code': 1, 'version_name': '0.0.1-candidate',
                'apk_sha256': device['apk_sha256'],
                'source_head': build['source_head'], 'source_tree': build['source_tree'],
                'build_config_sha256': {path: build['source_sha256'][path]
                                        for path in oracle.BUILD_CONFIG_PATHS},
                'device': {key: device[key] for key in ('qemu', 'api', 'abi', 'fingerprint')},
                'process': {'package': oracle.PACKAGE, 'pid': 4242},
                'install': {'package': oracle.PACKAGE, 'apk_sha256': device['apk_sha256'],
                            'abi': device_abi},
                'native_abis': sorted(native_abis),
                'screenshots': {name: {'width': WIDTH, 'height': HEIGHT,
                                       'expected_rgb': list(rgb)}
                                for name, rgb in oracle.EXPECTED_SCREENSHOTS.items()},
                'artifacts_sha256': {name: oracle.sha(evidence / name)
                                     for name in oracle.FULL_ARTIFACTS},
            }
        else:
            manifest = None
        if manifest is not None:
            if tamper_provenance:
                tamper_provenance(manifest)
            (evidence / oracle.PROVENANCE_FILE).write_text(
                json.dumps(manifest, indent=2), encoding='utf-8')
        return evidence

    def verify(self, evidence, strict=False):
        return oracle.verify(self.repo, evidence, strict=strict)

    # -- Control 8: legitimate original replay passes (full provenance) ----
    def test_08_legitimate_replay_passes_full(self):
        result = self.verify(self.build_evidence(), strict=True)
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(result['verification_level'], 'FULL')
        self.assertTrue(result['full_provenance'])
        self.assertEqual(result['apk']['package'], oracle.PACKAGE)
        self.assertEqual(result['apk']['version_code'], 1)
        self.assertEqual(result['screenshots']['cold.png']['expected_rgb'], list(COLD))
        self.assertEqual(result['screenshots']['race.png']['width'], WIDTH)
        self.assertFalse(result['physical_device_claim'])
        locations = result['event_locations']
        self.assertLess(locations['race.png']['line'], locations['discard_stale']['line'])
        self.assertNotEqual(locations['race.png']['req'], locations['discard_stale']['req'])

    def test_partial_anr_replay_points_to_ui_dump(self):
        evidence = self.build_evidence(provenance='none')
        (evidence / 'ui-dump.log').write_text("Process system isn't responding", encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'ANR overlay in ui-dump.log'):
            self.verify(evidence, strict=True)

    def test_signed_replay_is_scoped_and_retraction_is_visible(self):
        from unittest.mock import patch
        import test_v115_acceptance as signed
        import check_v116_baseline as baseline
        fixture = signed.GateEvidenceTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        evidence = self.build_evidence()
        report = self.verify(evidence, strict=True)
        commit, tree = report['source_head'], report['source_tree']
        environment = {'platform': 'android-emulator-api37'}
        with patch.object(signed, 'COMMIT', commit), patch.object(signed, 'TREE', tree):
            folder, receipt = fixture.bundle(gate='engine_business_matrix', raw=True,
                extra_receipt={'environment': environment},
                artifact_extra={'kind': baseline.G04, 'environment': environment,
                                'artifacts': report['artifacts']})
        evidence.rename(folder / 'raw')
        with patch.object(baseline, 'ROOT', self.repo):
            result = baseline.inspect_bundle(folder, fixture.trust, commit, tree, signed.NOW)
            self.assertEqual(result['review_state'], 'REVIEWED')
            self.assertEqual(result['facts']['event_locations'], report['event_locations'])
            trust = json.loads(fixture.trust.read_bytes())
            trust['revoked_receipt_sha256'].append(hashlib.sha256(receipt).hexdigest())
            fixture.trust.write_text(json.dumps(trust))
            revoked = baseline.inspect_bundle(folder, fixture.trust, commit, tree, signed.NOW)
            self.assertEqual(revoked['review_state'], 'RETRACTED')

    def test_legacy_evidence_is_labelled_not_full(self):
        evidence = self.build_evidence(provenance='none')
        result = self.verify(evidence)
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(result['verification_level'], 'LEGACY')
        self.assertFalse(result['full_provenance'])
        self.assertIn('limitations', result)
        with self.assertRaisesRegex(ValueError, 'strict verification requires provenance'):
            self.verify(evidence, strict=True)

    # -- Control 1: all-black screenshot rejected ---------------------------
    def test_01_all_black_screenshot_rejected(self):
        black = screenshot_png((0, 0, 0))
        # button strip is still grey; make the whole frame black instead
        black = encode_png(WIDTH, HEIGHT, 2, 8, [(0, 0, 0)] * (WIDTH * HEIGHT))
        evidence = self.build_evidence(screenshots={'cold.png': black},
                                       provenance='manual')
        with self.assertRaisesRegex(ValueError, 'cold.png.*does not match expected scene'):
            self.verify(evidence)

    # -- Control 2: corrupt / non-PNG screenshot rejected -------------------
    def test_02_corrupt_or_non_png_rejected(self):
        good = screenshot_png(BLUE)
        variants = {
            'not a png': b'this is not a png at all',
            'truncated': good[:len(good) // 2],
            'crc': good[:-20] + bytes([good[-20] ^ 0xFF]) + good[-19:],
            'empty': b'',
        }
        for label, data in variants.items():
            with self.subTest(label=label):
                evidence = self.build_evidence(screenshots={'race.png': data},
                                               provenance='manual')
                with self.assertRaisesRegex(ValueError, 'race.png'):
                    self.verify(evidence)

    # -- Control 3: wrong-scene screenshot rejected -------------------------
    def test_03_wrong_scene_screenshot_rejected(self):
        for shot, wrong in (('race.png', COLD), ('retained.png', COLD),
                            ('cold.png', BLUE)):
            with self.subTest(shot=shot):
                evidence = self.build_evidence(
                    screenshots={shot: screenshot_png(wrong)}, provenance='manual')
                with self.assertRaisesRegex(ValueError, 'does not match expected scene'):
                    self.verify(evidence)

    # -- Control 4: invalid APK rejected ------------------------------------
    def test_04_invalid_apk_rejected(self):
        variants = {
            'not a zip': b'PK\x03\x04 garbage',
            'no dex': make_apk(include_dex=False),
            'no meta-inf': make_apk(include_meta_inf=False),
            'bad manifest': make_apk(manifest=b'<manifest package="x"/>'),
            'truncated manifest': make_apk(manifest=binary_manifest()[:20]),
        }
        for label, apk in variants.items():
            with self.subTest(label=label):
                evidence = self.build_evidence(apk=apk, provenance='manual')
                with self.assertRaisesRegex(ValueError, 'APK|Manifest|DEX|zip|AXML'):
                    self.verify(evidence)

    # -- Control 5: wrong package or ABI rejected ---------------------------
    def test_05_wrong_package_or_abi_rejected(self):
        evidence = self.build_evidence(apk=make_apk(package='org.example.other'),
                                       provenance='manual')
        with self.assertRaisesRegex(ValueError, 'APK package'):
            self.verify(evidence)
        evidence = self.build_evidence(apk=make_apk(native_abis=('arm64-v8a',)),
                                       native_abis=('arm64-v8a',), provenance='manual')
        with self.assertRaisesRegex(ValueError, 'native ABIs.*not installable'):
            self.verify(evidence)
        # Matching native ABI is accepted.
        evidence = self.build_evidence(apk=make_apk(native_abis=('x86_64',)),
                                       native_abis=('x86_64',))
        self.assertEqual(self.verify(evidence, strict=True)['apk']['native_abis'], ['x86_64'])

    # -- Control 6: build provenance mismatch rejected ----------------------
    def test_06_provenance_mismatch_rejected(self):
        tampers = {
            'artifact hash': lambda m: m['artifacts_sha256'].__setitem__(
                'g04-emulator.log', '0' * 64),
            'source head': lambda m: m.__setitem__('source_head', '0' * 40),
            'build config': lambda m: m['build_config_sha256'].__setitem__(
                oracle.BUILD_CONFIG_PATHS[2], '0' * 64),
            'apk hash': lambda m: m.__setitem__('apk_sha256', '0' * 64),
            'process package': lambda m: m['process'].__setitem__(
                'package', 'org.example.other'),
            'process pid': lambda m: m['process'].__setitem__('pid', 4244),
            'missing build log binding': lambda m: m['artifacts_sha256'].pop('g04-build.log'),
            'install abi': lambda m: m['install'].__setitem__('abi', 'arm64-v8a'),
            'screenshot dims': lambda m: m['screenshots']['cold.png'].__setitem__(
                'width', WIDTH + 1),
            'unknown key': lambda m: m.__setitem__('trusted', True),
        }
        for label, tamper in tampers.items():
            with self.subTest(label=label):
                evidence = self.build_evidence(tamper_provenance=tamper)
                with self.assertRaisesRegex(ValueError, 'provenance'):
                    self.verify(evidence)
        evidence = self.build_evidence(apk=make_apk(asset_bytes=b'changed fixture'))
        with self.assertRaisesRegex(ValueError, 'APK fixture asset differs'):
            self.verify(evidence, strict=True)

    # -- Control 7: wrong resource generation rejected ----------------------
    def test_07_wrong_resource_generation_rejected(self):
        variants = {
            'stale drawable generation': emulator_log(lambda text: text.replace(
                'current_req=3 current_context=1 current_drawable=1',
                'current_req=3 current_context=1 current_drawable=2')),
            'blue frame other drawable': emulator_log(lambda text: text.replace(
                'event=visible req=3 scene=B session=1 context=1 drawable=1',
                'event=visible req=3 scene=B session=1 context=1 drawable=2')),
            'cold frame other context': emulator_log(lambda text: text.replace(
                'event=visible req=1 scene=cold-A session=1 context=1',
                'event=visible req=1 scene=cold-A session=1 context=2')),
            'retirement other session': emulator_log(lambda text: text.replace(
                'event=retired req=1 scene=cold-A session=1',
                'event=retired req=1 scene=cold-A session=9')),
        }
        for label, log in variants.items():
            with self.subTest(label=label):
                evidence = self.build_evidence(log=log)
                with self.assertRaisesRegex(
                        ValueError, 'generation|epoch|context_created|identified'):
                    self.verify(evidence)


class PngDecoderTest(unittest.TestCase):
    """Stdlib PNG decoder: colour types, bit depths, filters, Adam7."""

    def decode(self, *args, **kwargs):
        return oracle.decode_png(encode_png(*args, **kwargs), 'synthetic.png')

    def test_colour_types_and_bit_depths(self):
        cases = [
            # (color_type, bit_depth, pixels, palette, trns, expected RGBA)
            (0, 8, [(10,), (200,)], None, None, [(10, 10, 10, 255), (200, 200, 200, 255)]),
            (0, 16, [(0x1234,), (0xFF00,)], None, None,
             [(0x12, 0x12, 0x12, 255), (0xFF, 0xFF, 0xFF, 255)]),
            (0, 1, [(0,), (1,)], None, None, [(0, 0, 0, 255), (255, 255, 255, 255)]),
            (2, 8, [(1, 2, 3)], None, None, [(1, 2, 3, 255)]),
            (2, 16, [(0xAB00, 0x1200, 0x3400)], None, None, [(0xAB, 0x12, 0x34, 255)]),
            (3, 8, [(0,), (1,)], [(9, 8, 7), (6, 5, 4)], bytes([128]),
             [(9, 8, 7, 128), (6, 5, 4, 255)]),
            (3, 2, [(0,), (1,), (2,), (3,)], [(1, 1, 1), (2, 2, 2), (3, 3, 3), (4, 4, 4)],
             None, [(1, 1, 1, 255), (2, 2, 2, 255), (3, 3, 3, 255), (4, 4, 4, 255)]),
            (4, 8, [(50, 60)], None, None, [(50, 50, 50, 60)]),
            (6, 8, [(1, 2, 3, 4)], None, None, [(1, 2, 3, 4)]),
            (6, 16, [(0x1000, 0x2000, 0x3000, 0x4000)], None, None, [(16, 32, 48, 64)]),
        ]
        for color_type, bit_depth, pixels, palette, trns, expected in cases:
            with self.subTest(color_type=color_type, bit_depth=bit_depth):
                image = self.decode(len(pixels), 1, color_type, bit_depth, pixels,
                                    palette=palette, trns=trns)
                got = [tuple(image['pixels'][i:i + 4])
                       for i in range(0, len(image['pixels']), 4)]
                self.assertEqual(got, expected)

    def test_all_filters_and_adam7(self):
        width, height = 13, 11
        pixels = [((x * 17) % 256, (y * 23) % 256, (x + y) % 256)
                  for y in range(height) for x in range(width)]
        expected = b''.join(bytes([*rgb, 255]) for rgb in pixels)
        for filter_kind in range(5):
            with self.subTest(filter=filter_kind):
                image = self.decode(width, height, 2, 8, pixels, filter_kind=filter_kind)
                self.assertEqual(image['pixels'], expected)
        for filter_kind in (0, 4):
            with self.subTest(interlace=1, filter=filter_kind):
                image = self.decode(width, height, 2, 8, pixels, interlace=1,
                                    filter_kind=filter_kind)
                self.assertEqual(image['pixels'], expected)

    def test_solid_rows_average_and_paeth(self):
        pixels = [(227, 52, 75, 255)] * (32 * 32)
        for filter_kind in (3, 4):
            with self.subTest(filter=filter_kind):
                image = self.decode(32, 32, 6, 8, pixels, filter_kind=filter_kind)
                self.assertEqual(image['pixels'], bytes([227, 52, 75, 255]) * 32 * 32)

    def test_rejects_garbage(self):
        for data in (b'', b'\x89PNG', b'not png', screenshot_png(COLD)[:40]):
            with self.subTest(data=data[:8]):
                with self.assertRaises(ValueError):
                    oracle.decode_png(data, 'synthetic.png')


class AxmlParserTest(unittest.TestCase):
    def test_utf8_and_utf16_pools(self):
        for utf8 in (True, False):
            with self.subTest(utf8=utf8):
                manifest = oracle.parse_binary_manifest(
                    binary_manifest(utf8=utf8, resource_map=True))
                self.assertEqual(manifest['package'], oracle.PACKAGE)
                self.assertEqual(manifest['version_code'], 1)
                self.assertEqual(manifest['version_name'], '0.0.1-candidate')
                self.assertEqual(manifest['min_sdk'], 26)
                self.assertEqual(manifest['target_sdk'], 35)
                self.assertEqual(manifest['activities'], ['.ResourceSwitchActivity'])

    def test_rejects_non_axml(self):
        for data in (b'', b'<manifest/>', binary_manifest()[:16]):
            with self.assertRaises(ValueError):
                oracle.parse_binary_manifest(data)


if __name__ == '__main__':
    unittest.main()
