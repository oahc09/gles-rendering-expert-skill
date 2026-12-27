"""Recompute the bounded G04 replay result from raw host and emulator evidence.

Verification levels
-------------------
FULL   ``provenance.json`` (schema ``g04-provenance/1``) is present and every
       declared binding is recomputed: source head/tree, build-config hashes,
       APK package/ABI/structure, install identity (package + installed APK
       hash + device ABI), process identity (package + pid), screenshot
       dimensions/expected colours, and SHA-256 of the runtime artifacts
       (emulator log, host log, screenshots, APK, build/device records).
LEGACY No ``provenance.json``.  The log generation/fence checks, source/APK
       hashes, real PNG decoding of the screenshots and real APK structure
       checks below still run, but process/install/build-config binding
       beyond ``apk_sha256`` and the source hashes is absent.  A legacy
       result is labelled ``verification_level='LEGACY'`` with
       ``full_provenance=False`` and explicit ``limitations``; it must not be
       presented as full provenance.  Pass ``strict=True`` (CLI ``--strict``)
       to reject legacy evidence outright.

Fields that exist in the evidence are always verified; a declared provenance
field that does not match the recomputed value is a rejection, never ignored.
Unknown keys in ``build.json``/``provenance.json`` are rejected so bindings
cannot be smuggled past the oracle unexamined.

Screenshots are decoded with a stdlib-only PNG decoder (zlib/struct):
colour types 0/2/3/4/6, bit depths 1/2/4/8/16 where the PNG spec allows
them, all five row filters, Adam7 interlace, PLTE/tRNS, per-chunk CRC.
The GLSurfaceView fills the upper part of the portrait screen above the
button rows, so key pixels in the upper half and the sampled coverage of
the expected colour must match the scene (cold RGB 227,52,75; switched /
cancelled-retained RGB 36,120,230).  A black, corrupt, or wrong-scene
screenshot is rejected even if its hash is recorded correctly.

The APK is opened as a zip and checked structurally: binary
``AndroidManifest.xml`` (AXML string-pool + start-element attribute parse)
package name, ``classes*.dex`` header, ``META-INF/`` entries or an APK
signing block, bundled fixture assets, and ``lib/<abi>/`` native libraries
when present (this app is pure Java, so no ``lib/`` is expected; if native
libraries exist, at least one ABI must be installable on the recorded
device ABI).
"""
import binascii
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import zipfile
import zlib


PACKAGE = 'org.example.gleslab.resourceswitch'
EXPECTED_SCREENSHOTS = {
    'cold.png': (227, 52, 75),
    'race.png': (36, 120, 230),
    'retained.png': (36, 120, 230),
}
COLOR_TOLERANCE = 10
MIN_COLOR_COVERAGE = 0.20
MAX_COLOR_COVERAGE = 0.99
# Key pixels inside the GLSurfaceView (upper portrait region, above buttons).
KEY_PIXEL_FRACTIONS = ((0.50, 0.18), (0.25, 0.30), (0.75, 0.30), (0.50, 0.45))
PROVENANCE_FILE = 'provenance.json'
PROVENANCE_SCHEMA = 'g04-provenance/1'
BUILD_CONFIG_PATHS = (
    'examples/android_cases/settings.gradle',
    'examples/android_cases/build.gradle',
    'examples/android_cases/resource-switch/build.gradle',
)
APK_NAME = 'g04-resource-switch-debug.apk'
REQUIRED_ARTIFACTS = (APK_NAME, 'cold.png', 'race.png', 'retained.png',
                      'g04-emulator.log', 'g04-host-test.log', 'build.json', 'device.json')
OPTIONAL_ARTIFACTS = ('g04-build.log', 'install.log', 'ui-dump.log')
FULL_ARTIFACTS = REQUIRED_ARTIFACTS + ('g04-build.log', 'install.log')
# ABIs whose native libraries Android can install on a device of the key ABI
# (primary plus secondary ABI).  Approximation of PackageManager matching.
INSTALLABLE_ABIS = {
    'x86_64': {'x86_64', 'x86'},
    'x86': {'x86'},
    'arm64-v8a': {'arm64-v8a', 'armeabi-v7a', 'armeabi'},
    'armeabi-v7a': {'armeabi-v7a', 'armeabi'},
    'armeabi': {'armeabi'},
}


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
    # One cat-file --batch process for all blobs instead of a git show each.
    specs = ''.join(f'{head}:{path}\n' for path in sources)
    output = subprocess.check_output(['git', 'cat-file', '--batch'], cwd=repo,
                                     input=specs.encode())
    offset = 0
    for path, digest in sources.items():
        end = output.index(b'\n', offset)
        header = output[offset:end].decode().split(' ')
        need(len(header) == 3 and header[1] == 'blob', f'missing G04 input at {head}: {path}')
        size = int(header[2])
        blob = output[end + 1:end + 1 + size]
        need(len(blob) == size and hashlib.sha256(blob).hexdigest() == digest,
             f'changed G04 input: {path}')
        offset = end + 1 + size + 1  # blob plus trailing newline
    return {'source_head': head, 'source_tree': tree, 'source_sha256': sources}


def build_identity(repo, apk, commit='HEAD'):
    return {**source_identity(repo, commit), 'apk_sha256': sha(apk)}


# --------------------------------------------------------------------------
# Stdlib PNG decoder
# --------------------------------------------------------------------------

_PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
_PNG_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_PNG_BIT_DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
_ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
          (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))
_MAX_PIXELS = 64 * 1024 * 1024


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


_SWAR_MASKS = {}


def _byte_add(a, b, row_bytes):
    """Byte-wise (mod 256) addition of two little-endian packed rows (SWAR).

    Keeps 1080x2400 screencap decoding fast in pure Python: filters 1 and 2
    (the ones flat-colour screenshots mostly use) become a few big-int ops
    per row instead of a per-byte loop.
    """
    mask7, mask8, _full = _swar_masks(row_bytes)
    return ((a & mask7) + (b & mask7)) ^ ((a ^ b) & mask8)


def _swar_masks(row_bytes):
    masks = _SWAR_MASKS.get(row_bytes)
    if masks is None:
        masks = (int.from_bytes(b'\x7f' * row_bytes, 'little'),
                 int.from_bytes(b'\x80' * row_bytes, 'little'),
                 (1 << (8 * row_bytes)) - 1)
        _SWAR_MASKS[row_bytes] = masks
    return masks


def _unfilter(raw, offset, width_px, height_px, row_bytes, bpp, name):
    rows = []
    prior = bytes(row_bytes)
    for _ in range(height_px):
        need(offset + 1 + row_bytes <= len(raw), f'{name}: truncated PNG image data')
        kind = raw[offset]
        filtered = raw[offset + 1:offset + 1 + row_bytes]
        offset += 1 + row_bytes
        if kind == 0:
            line = bytes(filtered)
        elif kind == 1:
            value = int.from_bytes(filtered, 'little')
            full = _swar_masks(row_bytes)[2]
            step = bpp
            while step < row_bytes:
                value = _byte_add(value, (value << (8 * step)) & full, row_bytes)
                step *= 2
            line = value.to_bytes(row_bytes, 'little')
        elif kind == 2:
            line = _byte_add(int.from_bytes(filtered, 'little'),
                             int.from_bytes(prior, 'little'),
                             row_bytes).to_bytes(row_bytes, 'little')
        elif kind in (3, 4) and not any(filtered) and prior[bpp:] == prior[:-bpp]:
            # Zero-filtered row over a constant-pixel prior row reconstructs
            # to the prior row under both Average and Paeth (induction on
            # the left predictor); keeps flat GL regions fast.
            line = prior
        elif kind in (3, 4):
            line = bytearray(filtered)
            for i in range(row_bytes):
                left = line[i - bpp] if i >= bpp else 0
                if kind == 3:
                    predictor = (left + prior[i]) >> 1
                else:
                    upper_left = prior[i - bpp] if i >= bpp else 0
                    predictor = _paeth(left, prior[i], upper_left)
                line[i] = (line[i] + predictor) & 0xFF
            line = bytes(line)
        else:
            raise ValueError(f'{name}: invalid PNG row filter {kind}')
        rows.append(line)
        prior = line
    return rows, offset


def _row_samples(row, count, bit_depth):
    """Raw (unscaled) sample values for one unfiltered row."""
    if bit_depth == 8:
        return list(row[:count])
    if bit_depth == 16:
        return [struct.unpack_from('>H', row, 2 * i)[0] for i in range(count)]
    samples = []
    mask = (1 << bit_depth) - 1
    for i in range(count):
        bit = i * bit_depth
        shift = 8 - bit_depth - (bit % 8)
        samples.append((row[bit // 8] >> shift) & mask)
    return samples


def decode_png(data, name='screenshot'):
    """Decode PNG bytes to RGBA8.  Returns a summary dict with ``pixels``.

    Raises ValueError for anything that is not a well-formed PNG within the
    supported colour types / bit depths / interlace modes above.
    """
    need(isinstance(data, (bytes, bytearray)) and data[:8] == _PNG_SIGNATURE,
         f'{name}: not a PNG file')
    offset = 8
    header = None
    palette = None
    transparency = None
    idat = bytearray()
    seen_iend = False
    seen_idat = False
    while offset < len(data):
        need(offset + 8 <= len(data), f'{name}: truncated PNG chunk header')
        length, kind = struct.unpack_from('>I4s', data, offset)
        need(offset + 12 + length <= len(data), f'{name}: truncated PNG chunk {kind!r}')
        body = bytes(data[offset + 8:offset + 8 + length])
        crc = struct.unpack_from('>I', data, offset + 8 + length)[0]
        need(binascii.crc32(kind + body) & 0xFFFFFFFF == crc,
             f'{name}: PNG chunk {kind.decode("latin1")} CRC mismatch')
        offset += 12 + length
        if kind == b'IHDR':
            need(header is None and length == 13, f'{name}: duplicate or malformed IHDR')
            header = struct.unpack('>IIBBBBB', body)
        elif kind == b'PLTE':
            need(palette is None and length % 3 == 0 and 0 < length <= 768,
                 f'{name}: malformed PLTE')
            palette = [tuple(body[i:i + 3]) for i in range(0, length, 3)]
        elif kind == b'tRNS':
            need(transparency is None, f'{name}: duplicate tRNS')
            transparency = body
        elif kind == b'IDAT':
            need(header is not None, f'{name}: IDAT before IHDR')
            seen_idat = True
            idat.extend(body)
        elif kind == b'IEND':
            seen_iend = True
            break
        elif kind[0:1].isupper():
            raise ValueError(f'{name}: unsupported critical PNG chunk {kind.decode("latin1")}')
        # Ancillary chunks (gAMA, sRGB, tEXt, ...) do not change pixel values
        # for this oracle; screencap output is treated as sRGB bytes as-is.
    need(header is not None, f'{name}: missing IHDR')
    need(seen_idat, f'{name}: missing IDAT')
    need(seen_iend, f'{name}: missing IEND')
    width, height, bit_depth, color_type, compression, filter_method, interlace = header
    need(width > 0 and height > 0 and width * height <= _MAX_PIXELS,
         f'{name}: implausible PNG dimensions {width}x{height}')
    need(color_type in _PNG_CHANNELS, f'{name}: unsupported PNG colour type {color_type}')
    need(bit_depth in _PNG_BIT_DEPTHS[color_type],
         f'{name}: unsupported PNG bit depth {bit_depth} for colour type {color_type}')
    need(compression == 0 and filter_method == 0, f'{name}: unsupported PNG compression/filter method')
    need(interlace in (0, 1), f'{name}: unsupported PNG interlace method {interlace}')
    if color_type == 3:
        need(palette is not None, f'{name}: palette PNG without PLTE')
    channels = _PNG_CHANNELS[color_type]
    bits_per_pixel = channels * bit_depth
    bpp = max(1, (bits_per_pixel + 7) // 8)
    passes = _ADAM7 if interlace == 1 else ((0, 0, 1, 1),)
    pass_dims = []
    expected = 0
    for x0, y0, dx, dy in passes:
        pw = (width - x0 + dx - 1) // dx if width > x0 else 0
        ph = (height - y0 + dy - 1) // dy if height > y0 else 0
        row_bytes = (pw * bits_per_pixel + 7) // 8
        pass_dims.append((x0, y0, dx, dy, pw, ph, row_bytes))
        expected += ph * (1 + row_bytes)
    inflater = zlib.decompressobj()
    try:
        raw = inflater.decompress(bytes(idat), expected + 1)
        raw += inflater.flush(expected + 1 - len(raw))
    except zlib.error as error:
        raise ValueError(f'{name}: corrupt PNG image data: {error}') from error
    need(len(raw) == expected and inflater.eof and not inflater.unused_data,
         f'{name}: PNG image data size mismatch (got {len(raw)}, expected {expected})')

    transparent_gray = transparent_rgb = None
    if transparency is not None and color_type == 0 and len(transparency) == 2:
        transparent_gray = struct.unpack('>H', transparency)[0]
    if transparency is not None and color_type == 2 and len(transparency) == 6:
        transparent_rgb = struct.unpack('>HHH', transparency)

    if interlace == 0 and bit_depth in (8, 16) and transparency is None:
        # Fast path (the screencap shape): deinterleave channels with slice
        # assignment instead of a per-pixel Python loop.  16-bit samples keep
        # their high byte, matching the generic path below.
        _x0, _y0, _dx, _dy, pw, ph, row_bytes = pass_dims[0]
        rows, _offset = _unfilter(raw, 0, pw, ph, row_bytes, bpp, name)
        samples = b''.join(rows)
        if bit_depth == 16:
            samples = samples[0::2]
        count = width * height
        pixels = bytearray(count * 4)
        if color_type == 3:
            need(max(samples) < len(palette), f'{name}: palette index out of range')
            for channel in range(3):
                table = bytes(palette[i][channel] if i < len(palette) else 0
                              for i in range(256))
                pixels[channel::4] = samples.translate(table)
            pixels[3::4] = b'\xff' * count
        elif color_type == 0:
            pixels[0::4] = pixels[1::4] = pixels[2::4] = samples
            pixels[3::4] = b'\xff' * count
        elif color_type == 2:
            pixels[0::4] = samples[0::3]
            pixels[1::4] = samples[1::3]
            pixels[2::4] = samples[2::3]
            pixels[3::4] = b'\xff' * count
        elif color_type == 4:
            pixels[0::4] = pixels[1::4] = pixels[2::4] = samples[0::2]
            pixels[3::4] = samples[1::2]
        else:  # color_type == 6
            pixels[:] = samples
        return {'width': width, 'height': height, 'bit_depth': bit_depth,
                'color_type': color_type, 'interlace': interlace, 'pixels': bytes(pixels)}

    def to_rgba(samples):
        if color_type == 0:
            gray = samples[0]
            value = gray * 255 // ((1 << bit_depth) - 1) if bit_depth < 8 else (
                gray >> 8 if bit_depth == 16 else gray)
            alpha = 0 if transparent_gray is not None and gray == transparent_gray else 255
            return value, value, value, alpha
        if color_type == 3:
            index = samples[0]
            need(index < len(palette), f'{name}: palette index {index} out of range')
            alpha = transparency[index] if transparency is not None and index < len(transparency) else 255
            return (*palette[index], alpha)
        raw_samples = samples
        if bit_depth == 16:
            samples = [sample >> 8 for sample in samples]
        if color_type == 2:
            alpha = 0 if transparent_rgb is not None and tuple(raw_samples) == transparent_rgb else 255
            return samples[0], samples[1], samples[2], alpha
        if color_type == 4:
            return samples[0], samples[0], samples[0], samples[1]
        return samples[0], samples[1], samples[2], samples[3]

    pixels = bytearray(width * height * 4)
    offset = 0
    for x0, y0, dx, dy, pw, ph, row_bytes in pass_dims:
        if pw == 0 or ph == 0:
            continue
        rows, offset = _unfilter(raw, offset, pw, ph, row_bytes, bpp, name)
        for py, row in enumerate(rows):
            samples = _row_samples(row, pw * channels, bit_depth)
            y = y0 + py * dy
            for px in range(pw):
                chunk = samples[px * channels:(px + 1) * channels]
                at = ((y * width) + x0 + px * dx) * 4
                pixels[at:at + 4] = bytes(to_rgba(chunk))
    return {'width': width, 'height': height, 'bit_depth': bit_depth,
            'color_type': color_type, 'interlace': interlace, 'pixels': bytes(pixels)}


def _matches(pixel, rgb):
    return (abs(pixel[0] - rgb[0]) <= COLOR_TOLERANCE
            and abs(pixel[1] - rgb[1]) <= COLOR_TOLERANCE
            and abs(pixel[2] - rgb[2]) <= COLOR_TOLERANCE
            and pixel[3] >= 250)


def check_screenshot(path, expected_rgb, forbidden_rgb=None):
    """Decode one screenshot and bind it to the expected scene colour."""
    name = path.name
    image = decode_png(path.read_bytes(), name)
    width, height, pixels = image['width'], image['height'], image['pixels']
    need(width >= 32 and height >= 32, f'{name}: screenshot too small: {width}x{height}')
    need(height >= width, f'{name}: expected portrait screenshot, got {width}x{height}')

    def pixel_at(fx, fy):
        x = min(width - 1, int(fx * width))
        y = min(height - 1, int(fy * height))
        at = (y * width + x) * 4
        return tuple(pixels[at:at + 4])

    key_pixels = [pixel_at(fx, fy) for fx, fy in KEY_PIXEL_FRACTIONS]
    for pixel in key_pixels:
        need(_matches(pixel, expected_rgb),
             f'{name}: key-region pixel {pixel} does not match expected scene '
             f'RGB {expected_rgb} (black, wrong scene, or UI not showing the frame)')
    stride = max(1, min(width, height) // 270)
    sampled = matched = forbidden = 0
    for y in range(0, height, stride):
        base = y * width * 4
        for x in range(0, width, stride):
            at = base + x * 4
            pixel = pixels[at:at + 4]
            sampled += 1
            if _matches(pixel, expected_rgb):
                matched += 1
            elif forbidden_rgb is not None and _matches(pixel, forbidden_rgb):
                forbidden += 1
    coverage = matched / sampled if sampled else 0.0
    need(MIN_COLOR_COVERAGE <= coverage <= MAX_COLOR_COVERAGE,
         f'{name}: expected-colour coverage {coverage:.3f} outside '
         f'[{MIN_COLOR_COVERAGE}, {MAX_COLOR_COVERAGE}] for RGB {expected_rgb}')
    if forbidden_rgb is not None:
        need(forbidden / sampled <= MIN_COLOR_COVERAGE,
             f'{name}: wrong-scene colour RGB {forbidden_rgb} covers '
             f'{forbidden / sampled:.3f} of the screenshot')
    return {'width': width, 'height': height, 'bit_depth': image['bit_depth'],
            'color_type': image['color_type'], 'interlace': image['interlace'],
            'expected_rgb': list(expected_rgb), 'key_pixels': [list(p) for p in key_pixels],
            'coverage_sampled': round(coverage, 4)}


# --------------------------------------------------------------------------
# Binary AndroidManifest.xml (AXML) parser
# --------------------------------------------------------------------------

def _axml_string_pool(data, offset, header_size, chunk_size, name):
    need(header_size >= 28 and offset + header_size <= offset + chunk_size <= len(data),
         f'{name}: malformed AXML string pool')
    count, _styles, flags, strings_start, _styles_start = struct.unpack_from('<IIIII', data, offset + 8)
    need(offset + header_size + 4 * count <= offset + chunk_size,
         f'{name}: AXML string pool offsets out of bounds')
    offsets = struct.unpack_from(f'<{count}I', data, offset + header_size) if count else ()
    utf8 = bool(flags & 0x100)
    strings = []
    for relative in offsets:
        at = offset + strings_start + relative
        need(offset <= at < offset + chunk_size, f'{name}: AXML string offset out of bounds')
        if utf8:
            for _ in range(2):  # UTF-16 length, then UTF-8 length; 1-2 bytes each
                need(at < offset + chunk_size, f'{name}: truncated AXML UTF-8 string')
                first = data[at]
                at += 2 if first & 0x80 else 1
            end = data.find(b'\x00', at, offset + chunk_size)
            need(end >= 0, f'{name}: unterminated AXML UTF-8 string')
            try:
                strings.append(data[at:end].decode('utf-8'))
            except UnicodeDecodeError as error:
                raise ValueError(f'{name}: invalid AXML UTF-8 string') from error
        else:
            need(at + 2 <= offset + chunk_size, f'{name}: truncated AXML UTF-16 string')
            length = struct.unpack_from('<H', data, at)[0]
            at += 2
            if length & 0x8000:
                need(at + 2 <= offset + chunk_size, f'{name}: truncated AXML UTF-16 string')
                length = ((length & 0x7FFF) << 16) | struct.unpack_from('<H', data, at)[0]
                at += 2
            need(at + 2 * length <= offset + chunk_size, f'{name}: AXML UTF-16 string out of bounds')
            try:
                strings.append(data[at:at + 2 * length].decode('utf-16-le'))
            except UnicodeDecodeError as error:
                raise ValueError(f'{name}: invalid AXML UTF-16 string') from error
    return strings


def parse_binary_manifest(data, name='AndroidManifest.xml'):
    """Parse the package identity out of a binary AXML manifest.

    Returns package, version_code, version_name, min_sdk, target_sdk and the
    declared activity names.  Raises ValueError on malformed input.
    """
    need(len(data) >= 8, f'{name}: truncated binary manifest')
    kind, header_size, total = struct.unpack_from('<HHI', data, 0)
    need(kind == 0x0003 and header_size >= 8 and 8 <= total <= len(data),
         f'{name}: not a binary AndroidManifest.xml (AXML)')
    strings = None
    manifest_attrs = None
    sdk_attrs = {}
    activities = []
    offset = header_size
    while offset + 8 <= total:
        chunk_kind, chunk_header, chunk_size = struct.unpack_from('<HHI', data, offset)
        need(chunk_size >= 8 and offset + chunk_size <= total,
             f'{name}: malformed AXML chunk at offset {offset}')
        if chunk_kind == 0x0001:  # RES_STRING_POOL_TYPE
            need(strings is None, f'{name}: duplicate AXML string pool')
            strings = _axml_string_pool(data, offset, chunk_header, chunk_size, name)
        elif chunk_kind == 0x0102:  # RES_XML_START_ELEMENT_TYPE
            need(strings is not None, f'{name}: AXML element before string pool')
            need(chunk_header >= 16 and offset + chunk_header + 20 <= offset + chunk_size,
                 f'{name}: malformed AXML start element')
            _line, _comment, _ns, element_name = struct.unpack_from('<IIiI', data, offset + 8)
            attr_start, attr_size, attr_count = struct.unpack_from(
                '<HHH', data, offset + chunk_header + 8)
            need(0 <= element_name < len(strings), f'{name}: AXML element name out of range')
            element = strings[element_name]
            attrs = {}
            base = offset + chunk_header + attr_start
            need(attr_size >= 20 and base + attr_count * attr_size <= offset + chunk_size,
                 f'{name}: AXML attributes out of bounds')
            for index in range(attr_count):
                at = base + index * attr_size
                _attr_ns, attr_name, raw_value = struct.unpack_from('<IiI', data, at)
                value_size, _res0, data_type, value = struct.unpack_from('<HBBI', data, at + 12)
                need(0 <= attr_name < len(strings) and value_size >= 8,
                     f'{name}: malformed AXML attribute')
                if raw_value != 0xFFFFFFFF:
                    need(raw_value < len(strings), f'{name}: AXML attribute value out of range')
                    attrs[strings[attr_name]] = strings[raw_value]
                elif data_type == 0x03:  # TYPE_STRING
                    need(value < len(strings), f'{name}: AXML attribute string out of range')
                    attrs[strings[attr_name]] = strings[value]
                elif data_type in (0x10, 0x11):  # TYPE_INT_DEC / TYPE_INT_HEX
                    attrs[strings[attr_name]] = struct.unpack('<i', struct.pack('<I', value))[0]
                elif data_type == 0x12:  # TYPE_INT_BOOLEAN
                    attrs[strings[attr_name]] = bool(value)
                else:
                    attrs[strings[attr_name]] = value
            if element == 'manifest':
                need(manifest_attrs is None, f'{name}: duplicate <manifest> element')
                manifest_attrs = attrs
            elif element == 'uses-sdk':
                sdk_attrs = attrs
            elif element == 'activity' and isinstance(attrs.get('name'), str):
                activities.append(attrs['name'])
        # Namespace, resource-map, end-element and text chunks carry no
        # identity this oracle binds; their sizes were bounds-checked above.
        offset += chunk_size
    need(strings is not None, f'{name}: AXML without string pool')
    need(manifest_attrs is not None, f'{name}: AXML without <manifest> element')
    package = manifest_attrs.get('package')
    need(isinstance(package, str) and package, f'{name}: AXML manifest without package name')

    def sdk_value(key):
        value = sdk_attrs.get(key)
        if isinstance(value, str) and value.isdigit():
            return int(value)
        return value

    return {'package': package,
            'version_code': manifest_attrs.get('versionCode'),
            'version_name': manifest_attrs.get('versionName'),
            'min_sdk': sdk_value('minSdkVersion'),
            'target_sdk': sdk_value('targetSdkVersion'),
            'activities': activities}


# --------------------------------------------------------------------------
# APK structure
# --------------------------------------------------------------------------

def _has_signing_block(data):
    eocd = data.rfind(b'PK\x05\x06')
    if eocd < 0 or eocd + 22 > len(data):
        return False
    central_offset = struct.unpack_from('<I', data, eocd + 16)[0]
    return central_offset >= 24 and data[central_offset - 16:central_offset] == b'APK Sig Block 42'


def inspect_apk(path, device_abi=None, expected_package=PACKAGE):
    """Validate APK zip structure and bind package/ABI identity."""
    name = path.name
    data = path.read_bytes()
    need(zipfile.is_zipfile(path), f'{name}: not a valid APK (zip) file')
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            need(len(names) == len(set(names)), f'{name}: duplicate entries in APK')
            for entry in names:
                need(not entry.startswith('/') and '..' not in entry.split('/'),
                     f'{name}: unsafe APK entry path {entry!r}')
            bad = archive.testzip()
            need(bad is None, f'{name}: corrupt APK entry {bad}')
            entries = set(names)
            need('AndroidManifest.xml' in entries, f'{name}: APK without AndroidManifest.xml')
            manifest = parse_binary_manifest(archive.read('AndroidManifest.xml'))
            dex_entries = sorted(entry for entry in entries
                                 if re.fullmatch(r'classes\d*\.dex', entry))
            need(dex_entries, f'{name}: APK without classes.dex')
            for entry in dex_entries:
                dex = archive.read(entry)
                need(len(dex) >= 112 and re.fullmatch(rb'dex\n\d{3}\x00', dex[:8]),
                     f'{name}: {entry} is not a DEX file')
                file_size, header_size, endian = struct.unpack_from('<III', dex, 32)
                need(file_size == len(dex) and header_size == 112 and endian == 0x12345678,
                     f'{name}: {entry} header does not match its contents')
            meta_inf = sorted(entry for entry in entries
                              if entry.startswith('META-INF/') and not entry.endswith('/'))
            signing_block = _has_signing_block(data)
            need(meta_inf or signing_block,
                 f'{name}: APK without META-INF entries or signing block (unsigned?)')
            for asset in ('amber', 'blue', 'bad', 'large'):
                need(f'assets/{asset}.rgba' in entries,
                     f'{name}: APK without bundled fixture asset assets/{asset}.rgba')
            native_abis = sorted({match.group(1) for entry in entries
                                  for match in [re.fullmatch(r'lib/([^/]+)/[^/]+\.so', entry)]
                                  if match})
    except zipfile.BadZipFile as error:
        raise ValueError(f'{name}: invalid APK zip: {error}') from error
    need(manifest['package'] == expected_package,
         f'{name}: APK package {manifest["package"]!r} != expected {expected_package!r}')
    if native_abis and device_abi:
        installable = INSTALLABLE_ABIS.get(device_abi, {device_abi})
        need(bool(installable & set(native_abis)),
             f'{name}: native ABIs {native_abis} not installable on device ABI {device_abi!r}')
    return {**manifest, 'dex_entries': dex_entries, 'native_abis': native_abis,
            'meta_inf_entries': len(meta_inf), 'signing_block': signing_block,
            'entry_count': len(names)}


# --------------------------------------------------------------------------
# Provenance manifest (FULL verification)
# --------------------------------------------------------------------------

def record_provenance(evidence, build, device, pid):
    """Build the provenance manifest binding one replay's evidence together.

    Called by replay-g04.py after the run; every value is recomputed from
    the archived artifacts so verify() can recompute and compare them.
    """
    need(isinstance(pid, int) and pid > 0, 'provenance requires the replay process pid')
    apk = evidence / APK_NAME
    apk_summary = inspect_apk(apk, device.get('abi'))
    screenshots = {}
    for shot, rgb in EXPECTED_SCREENSHOTS.items():
        forbidden = next(other for other in EXPECTED_SCREENSHOTS.values() if other != rgb)
        summary = check_screenshot(evidence / shot, rgb, forbidden)
        screenshots[shot] = {'width': summary['width'], 'height': summary['height'],
                             'expected_rgb': list(rgb)}
    artifacts = {name: sha(evidence / name) for name in FULL_ARTIFACTS}
    artifacts.update({name: sha(evidence / name) for name in OPTIONAL_ARTIFACTS
                      if (evidence / name).is_file()})
    return {
        'schema': PROVENANCE_SCHEMA,
        'package': PACKAGE,
        'version_code': apk_summary['version_code'],
        'version_name': apk_summary['version_name'],
        'apk_sha256': sha(apk),
        'source_head': build['source_head'],
        'source_tree': build['source_tree'],
        'build_config_sha256': {path: build['source_sha256'][path] for path in BUILD_CONFIG_PATHS},
        'device': {key: device[key] for key in ('qemu', 'api', 'abi', 'fingerprint')
                   if key in device},
        'process': {'package': PACKAGE, 'pid': pid},
        'install': {'package': PACKAGE, 'apk_sha256': device['apk_sha256'],
                    'abi': device.get('abi')},
        'native_abis': apk_summary['native_abis'],
        'screenshots': screenshots,
        'artifacts_sha256': artifacts,
    }


def verify_provenance(evidence, build, device, apk_summary, screenshots):
    """Verify provenance.json if present; return its summary or None (legacy)."""
    path = evidence / PROVENANCE_FILE
    if not path.is_file():
        return None
    provenance = json.loads(path.read_bytes())
    need(isinstance(provenance, dict), 'provenance.json is not an object')
    allowed = {'schema', 'package', 'version_code', 'version_name', 'apk_sha256',
               'source_head', 'source_tree', 'build_config_sha256', 'device',
               'process', 'install', 'native_abis', 'screenshots', 'artifacts_sha256'}
    need(set(provenance) <= allowed,
         f'provenance.json has unrecognised keys: {sorted(set(provenance) - allowed)}')
    required = allowed - {'version_code', 'version_name'}
    need(required <= set(provenance),
         f'provenance.json missing required keys: {sorted(required - set(provenance))}')
    need(provenance['schema'] == PROVENANCE_SCHEMA,
         f'unsupported provenance schema {provenance["schema"]!r}')
    need(provenance['package'] == PACKAGE == apk_summary['package'],
         'provenance package does not match APK package')
    for key in ('version_code', 'version_name'):
        if key in provenance:
            need(provenance[key] == apk_summary[key],
                 f'provenance {key} does not match APK manifest')
    apk_digest = sha(evidence / APK_NAME)
    need(provenance['apk_sha256'] == apk_digest == build['apk_sha256'] == device['apk_sha256'],
         'provenance APK hash does not match built/installed APK')
    need(provenance['source_head'] == build['source_head']
         and provenance['source_tree'] == build['source_tree'],
         'provenance source head/tree does not match build identity')
    config = provenance['build_config_sha256']
    need(isinstance(config, dict) and set(config) == set(BUILD_CONFIG_PATHS),
         'provenance build_config_sha256 must cover exactly the G04 Gradle files')
    for config_path, digest in config.items():
        need(build['source_sha256'].get(config_path) == digest,
             f'provenance build config hash mismatch: {config_path}')
    declared_device = provenance['device']
    need(isinstance(declared_device, dict) and set(declared_device) == {'qemu', 'api', 'abi', 'fingerprint'}
         and all(isinstance(value, str) and value for value in declared_device.values()),
         'provenance device identity missing')
    for key, value in declared_device.items():
        need(device.get(key) == value, f'provenance device {key} does not match device.json')
    process = provenance['process']
    need(isinstance(process, dict) and process.get('package') == PACKAGE
         and type(process.get('pid')) is int and process['pid'] > 0,
         'provenance process identity is not the G04 package with a pid')
    log = (evidence / 'g04-emulator.log').read_text(encoding='utf-8')
    event_lines = [line for line in log.splitlines() if re.search(r't_ns=\d+ event=\w+', line)]
    # Android logcat threadtime: MM-DD hh:mm:ss.mmm PID TID level tag: message.
    prefix = re.compile(r'^\d\d-\d\d\s+\d\d:\d\d:\d\d\.\d+\s+(\d+)\s+\d+\s+[VDIWEF]\s+G04Resource\s*:')
    need(event_lines and all((match := prefix.match(line)) is not None
                             and int(match.group(1)) == process['pid'] for line in event_lines),
         'provenance process PID differs from threadtime runtime observations')
    install = provenance['install']
    need(isinstance(install, dict) and install.get('package') == PACKAGE
         and install.get('apk_sha256') == apk_digest
         and install.get('abi') == device.get('abi'),
         'provenance install identity does not match installed APK/device ABI')
    need(provenance['native_abis'] == apk_summary['native_abis'],
         'provenance native ABIs do not match APK contents')
    declared_shots = provenance['screenshots']
    need(isinstance(declared_shots, dict) and set(declared_shots) == set(EXPECTED_SCREENSHOTS),
         'provenance screenshots must cover cold/race/retained')
    for shot, rgb in EXPECTED_SCREENSHOTS.items():
        declared = declared_shots[shot]
        need(isinstance(declared, dict)
             and declared.get('width') == screenshots[shot]['width']
             and declared.get('height') == screenshots[shot]['height']
             and declared.get('expected_rgb') == list(rgb),
             f'provenance screenshot binding mismatch: {shot}')
    artifacts = provenance['artifacts_sha256']
    need(isinstance(artifacts, dict) and set(FULL_ARTIFACTS) <= set(artifacts),
         'provenance artifacts_sha256 does not cover the required runtime artifacts')
    for artifact, digest in artifacts.items():
        need(Path(artifact).name == artifact and artifact != PROVENANCE_FILE,
             f'provenance artifact name is not a plain evidence file: {artifact!r}')
        need((evidence / artifact).is_file() and sha(evidence / artifact) == digest,
             f'provenance artifact hash mismatch: {artifact}')
    build_log = (evidence / 'g04-build.log').read_text(encoding='utf-8-sig', errors='replace')
    install_log = (evidence / 'install.log').read_text(encoding='utf-8-sig', errors='replace')
    need(re.search(r'^BUILD SUCCESSFUL\b', build_log, re.M)
         and re.search(r'^> Task :resource-switch:assembleDebug\s*$', build_log, re.M),
         'provenance missing successful G04 Gradle build task')
    need(re.search(r'^Success\s*$', install_log, re.M),
         'provenance missing successful APK installation')
    return {'schema': PROVENANCE_SCHEMA, 'process_pid': process['pid'],
            'artifacts_bound': sorted(artifacts)}


# --------------------------------------------------------------------------
# Evidence verification
# --------------------------------------------------------------------------

def verify(repo, evidence, strict=False):
    if strict:
        missing = [name for name in (*FULL_ARTIFACTS, PROVENANCE_FILE) if not (evidence / name).is_file()]
        if missing:
            ui = evidence / 'ui-dump.log'
            if ui.is_file():
                text = ui.read_text(encoding='utf-8', errors='replace')
                if re.search(r"isn.t responding|not responding|无响应", text, re.I):
                    raise ValueError(f'ANR overlay in ui-dump.log; incomplete replay: {missing}')
            raise ValueError(f'strict verification requires {", ".join(missing)}')
    log = (evidence / 'g04-emulator.log').read_text(encoding='utf-8')
    need(not re.search(r'FATAL EXCEPTION|event=retire_wait_failed|event=visible[^\n]*pass=false', log),
         'runtime error or failed visible frame')
    events = []
    for line_number, line in enumerate(log.splitlines(), 1):
        match = re.search(r't_ns=(\d+) event=(\w+) (.*)', line)
        if not match:
            continue
        at, name, details = match.groups()
        events.append(dict(re.findall(r'(\w+)=([^ ]+)', details))
                      | dict(ns=int(at), event=name, details=details, line=line_number))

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
    # The context that produced the cold frame must be the recorded one.
    context_created = exact('context_created')
    need(context_created.get('context') == cold['context']
         and context_created.get('session') == cold['session'],
         'context_created does not match the cold frame session/context generation')

    device = json.loads((evidence / 'device.json').read_bytes())
    need(device['qemu'] == '1' and device['api'] == '37', 'unexpected emulator profile')
    if 'package' in device:
        need(device['package'] == PACKAGE, 'device.json package does not match G04 package')
    if 'abi' in device:
        need(isinstance(device['abi'], str) and device['abi'], 'device.json ABI is empty')
    need(sha(evidence / APK_NAME) == device['apk_sha256'], 'installed APK hash mismatch')
    host = (evidence / 'g04-host-test.log').read_text(encoding='utf-8-sig')
    need(re.search(r'^Ran [1-9]\d* tests? ', host, re.M) and re.search(r'^OK$', host, re.M),
         'host tests missing or unsuccessful')
    build = json.loads((evidence / 'build.json').read_bytes())
    need(isinstance(build, dict), 'build.json is not an object')
    identity_keys = {'source_head', 'source_tree', 'source_sha256', 'apk_sha256'}
    need(set(build) == identity_keys,
         'build.json must contain exactly the build identity; '
         'declare extra bindings in provenance.json instead')
    need(build == build_identity(repo, evidence / APK_NAME, build['source_head']),
         'build identity does not match checked-out G04 sources and archived APK')

    # Screenshots: real decode + scene-colour binding, not hash-only.
    screenshots = {}
    for shot, rgb in EXPECTED_SCREENSHOTS.items():
        forbidden = next(other for other in EXPECTED_SCREENSHOTS.values() if other != rgb)
        screenshots[shot] = check_screenshot(evidence / shot, rgb, forbidden)
    dimensions = {(summary['width'], summary['height']) for summary in screenshots.values()}
    need(len(dimensions) == 1, f'screenshots disagree on dimensions: {sorted(dimensions)}')
    drawable_rows = [row for row in events if row['event'] == 'drawable_changed'
                     and row.get('context') == cold['context']
                     and row.get('drawable') == cold['drawable']]
    if drawable_rows:
        size = re.fullmatch(r'(\d+)x(\d+)', drawable_rows[-1].get('size', ''))
        need(size is not None and int(size.group(1)) == screenshots['cold.png']['width']
             and int(size.group(2)) <= screenshots['cold.png']['height'],
             'drawable size does not fit the cold screenshot dimensions')

    # APK: real structure + package/ABI identity, not hash-only.
    apk_summary = inspect_apk(evidence / APK_NAME, device.get('abi'))
    # The packaged fixture bytes must match the source blobs, independently of
    # the APK and manifest hashes supplied by the collector.
    with zipfile.ZipFile(evidence / APK_NAME) as archive:
        for asset in ('amber', 'blue', 'bad', 'large'):
            name = f'assets/{asset}.rgba'
            source = 'examples/android_cases/resource-switch/src/main/' + name
            need(hashlib.sha256(archive.read(name)).hexdigest() == build['source_sha256'].get(source),
                 f'APK fixture asset differs from bound source: {name}')

    provenance = verify_provenance(evidence, build, device, apk_summary, screenshots)
    if strict:
        need(provenance is not None,
             'strict verification requires provenance.json (full provenance); '
             'legacy hash-only evidence is insufficient')
    archived = ['g04-host-test.log', 'g04-emulator.log', APK_NAME, 'build.json',
                'device.json', 'cold.png', 'race.png', 'retained.png']
    archived.extend(name for name in OPTIONAL_ARTIFACTS if (evidence / name).is_file())
    if provenance is not None:
        archived.append(PROVENANCE_FILE)
    pointers = {}
    for key, row in [('cold.png', cold), ('race.png', blue), ('retained.png', retained),
                     ('discard_stale', stale), ('retirement', retired), ('cancel', canceled)]:
        pointers[key] = {field: row[field] for field in
                         ('line', 'ns', 'event', 'scene', 'req', 'session', 'context', 'drawable')}
    result = {
        'event_locations': pointers,
        'status': 'PASS', 'scope': 'G04_HOST_AND_API37_EMULATOR_FIXED_ASSETS',
        'verification_level': 'FULL' if provenance is not None else 'LEGACY',
        'full_provenance': provenance is not None,
        **build,
        'artifacts': {name: sha(evidence / name) for name in archived},
        'device': device, 'renderer': context_created['details'], 'fence_wait': retired['wait'],
        'screenshots': screenshots, 'apk': apk_summary, 'provenance': provenance,
        'cases': ['cold', 'race', 'retirement', 'warm', 'shared', 'stale-shader', 'bad', 'budget', 'cancel', 'exit'],
        'fallbacks': {'late_request': 'DISCARDED', 'shader_cache': 'RECOMPILED',
                      'bad_asset': 'PREVIOUS_FRAME_RETAINED', 'decoded_budget': 'PREVIOUS_FRAME_RETAINED',
                      'cancel': 'DISCARDED', 'exit': 'SESSION_INVALIDATED'},
        'physical_device_claim': False,
    }
    if provenance is None:
        result['limitations'] = [
            'no provenance.json: process identity, install identity beyond '
            'apk_sha256, build-config binding and runtime-artifact hash '
            'binding are unverified; this is legacy evidence, not full '
            'provenance (rerun replay-g04.py or verify with --strict to '
            'require full provenance)',
        ]
    return result


if __name__ == '__main__':
    try:
        args = sys.argv[1:]
        if len(args) == 3 and args[0] == '--record-build':
            result = build_identity(Path(args[1]).resolve(), Path(args[2]).resolve())
        elif len(args) == 3 and args[0] == '--strict':
            result = verify(Path(args[1]).resolve(), Path(args[2]).resolve(), strict=True)
        elif len(args) == 2:
            result = verify(Path(args[0]).resolve(), Path(args[1]).resolve())
        else:
            raise ValueError('usage: verify-g04.py [--strict] <repo> <evidence> | '
                             '--record-build <repo> <apk>')
        print(json.dumps(result, indent=2))
    except (IndexError, KeyError, ValueError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error)) from error
