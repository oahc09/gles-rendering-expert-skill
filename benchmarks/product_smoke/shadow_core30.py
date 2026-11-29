#!/usr/bin/env python3
"""Compile the exact guide snippets and exercise PCF border semantics on software GLES."""
import argparse
import ctypes as c
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from audit_formats_culling import ROOT, checked, program, snippet
from odd_video import e, g, I, U, P, F, S, display, ints

RULE = 'references/rules/shadow-mapping-mobile.md'
CARD = 'references/cards/21-shadow-mapping.md'
VERTEX = """#version 300 es
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""
FIXTURE = """
out vec4 outputColor;
void main() {
    float visibility = ShadowFactor();
    outputColor = vec4(vec3(visibility), 1.0);
}
"""
# Light clip-space positions: interior, left edge, two-axis corner,
# right edge, XY outside, far, near, and behind the light.
POSITIONS = """uniform highp vec4 u_TestPoints[8];
#define v_LightSpacePos u_TestPoints[int(gl_FragCoord.x)]"""
EXPECTED = [0, 85, 142, 85, 255, 255, 255, 255]


def compile_snippets(headers, directory, guide):
    document = (ROOT / guide).read_text(encoding='utf-8')
    cpp = re.findall(r'```cpp\n(.*?)\n```', document, re.S)
    if guide == RULE:
        setup, optional = cpp
    else:
        setup, = cpp
        optional = 'bool TryConfigureShadowBorder(GLint, GLint) { return false; }'
    shader, = re.findall(r'```glsl\n(.*?)\n```', document, re.S)
    snippets = [
        {'id': 'shadow-depth-fbo', 'source': setup, 'gles': '3.0', 'stage': 'host', 'expected': 'complete depth-only FBO'},
        {'id': 'shadow-receiver-pcf', 'source': shader, 'gles': '3.0', 'glsl_es': '300',
         'stage': 'fragment', 'expected': 'lit out-of-range PCF taps and clip coordinates'},
    ]
    if guide == RULE:
        snippets.append({'id': 'shadow-core-border', 'source': optional, 'gles': '3.2',
                         'stage': 'host', 'expected': 'EDGE on 3.0, BORDER on 3.2'})
    for entry in snippets:
        entry.update(path=guide, sha256=hashlib.sha256(entry.pop('source').encode()).hexdigest(),
                     classification='teaching-snippet', extensions=[],
                     platform='Mesa llvmpipe',
                     harness='benchmarks/product_smoke/shadow_core30.py',
                     basis='https://registry.khronos.org/OpenGL/specs/es/3.2/es_spec_3.2.pdf')
    assert 'GL_CLAMP_TO_BORDER' not in setup
    source = directory / 'shadow.cpp'
    commands = []
    for name in ['gl3.h', 'gl31.h', 'gl32.h']:
        source.write_text(f'#include <GLES3/{name}>\n{optional}\n'
                          'extern "C" void Setup(GLuint& shadowDepthTex, GLuint shadowFbo) {\n'
                          f'{setup}\n}}\n'
                          'extern "C" bool ConfigureBorder(GLint major, GLint minor) {\n'
                          '    return TryConfigureShadowBorder(major, minor);\n}\n')
        argv = ['c++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-fsyntax-only',
                '-I', str(headers), str(source)]
        subprocess.run(argv, check=True)
        commands.append({'header': name, 'sha256': hashlib.sha256((headers / 'GLES3' / name).read_bytes()).hexdigest()})
    native = directory / 'shadow.so'
    subprocess.run(['c++', '-std=c++17', '-shared', '-fPIC', '-I', str(headers),
                    str(source), '-Wl,-l:libGLESv2.so.2', '-o', str(native)], check=True)
    return c.CDLL(str(native)), commands, snippets


def render(lib, expected_api, guide):
    dpy = display()
    major, minor, count, config = I(), I(), I(), P()
    assert dpy and e('Initialize', U, P, P, P)(dpy, c.byref(major), c.byref(minor))
    assert e('BindAPI', U, U)(0x30A0)
    attrs = ints(0x3033, 1, 0x3040, 0x40, 0x3024, 8, 0x3023, 8, 0x3022, 8, 0x3021, 8, 0x3038)
    assert e('ChooseConfig', U, P, P, P, I, P)(dpy, attrs, c.byref(config), 1, c.byref(count)) and count.value
    surface = e('CreatePbufferSurface', P, P, P, P)(dpy, config, ints(0x3057, 8, 0x3056, 1, 0x3038))
    context = e('CreateContext', P, P, P, P, P)(dpy, config, None, ints(0x3098, 3, 0x3038))
    current = e('MakeCurrent', U, P, P, P, P)
    assert surface and context and current(dpy, surface, surface, context)
    fbo, depth = U(), U()
    programs = []
    try:
        api = g('GetString', S, U)(0x1F02).decode()
        renderer = g('GetString', S, U)(0x1F01).decode()
        assert api.startswith(f'OpenGL ES {expected_api} ') and 'llvmpipe' in renderer.lower(), (api, renderer)
        g('GenFramebuffers', None, I, P)(1, c.byref(fbo))
        lib.Setup.argtypes = [P, U]
        lib.Setup.restype = None
        lib.Setup(c.byref(depth), fbo)
        checked()
        assert g('CheckFramebufferStatus', U, U)(0x8D40) == 0x8CD5
        g('ClearDepthf', None, F)(0.25)
        g('Clear', None, U)(0x0100)
        g('BindFramebuffer', None, U, U)(0x8D40, 0)
        g('Viewport', None, I, I, I, I)(0, 0, 8, 1)
        shader = snippet(guide, 'glsl').replace('in highp vec4 v_LightSpacePos;', POSITIONS)
        points = (F * 32)(
            0, 0, 0, 1, -0.999, 0, 0, 1, -0.999, -0.999, 0, 1,
            0.999, 0, 0, 1, -1.25, 0, 0, 1, 0, 0, 1.25, 1,
            0, 0, -1.25, 1, 0, 0, 0, -1,
        )

        def sample(source):
            p = program(vert=VERTEX, frag=source + FIXTURE)
            programs.append(p)
            g('UseProgram', None, U)(p)
            location = g('GetUniformLocation', I, U, S)(p, b'u_TestPoints[0]')
            assert location >= 0
            g('Uniform4fv', None, I, I, P)(location, 8, points)
            g('DrawArrays', None, U, I, I)(0x0004, 0, 3)
            pixels = (c.c_ubyte * 32)()
            g('ReadPixels', None, I, I, I, I, U, U, P)(0, 0, 8, 1, 0x1908, 0x1401, pixels)
            checked()
            return list(pixels)[::4]

        actual = sample(shader)
        assert all(abs(a - b) <= 1 for a, b in zip(actual, EXPECTED)), (actual, EXPECTED)
        lib.ConfigureBorder.argtypes = [I, I]
        lib.ConfigureBorder.restype = c.c_bool
        configured = lib.ConfigureBorder(3, int(expected_api[-1]))
        assert configured == (guide == RULE and expected_api == '3.2')
        expected_wrap = 0x812D if configured else 0x812F  # BORDER or EDGE
        for parameter in (0x2802, 0x2803):  # WRAP_S, WRAP_T
            wrap = I()
            g('GetTexParameteriv', None, U, U, P)(0x0DE1, parameter, c.byref(wrap))
            assert wrap.value == expected_wrap
        border_pixels = None
        if configured:
            border = (F * 4)()
            g('GetTexParameterfv', None, U, U, P)(0x0DE1, 0x1004, border)
            assert list(border) == [1.0] * 4
            # Use the configured hardware border for out-of-map PCF taps.
            hardware_shader = re.sub(
                r'if \(any\(lessThan\(tap,.*?\} else \{(.*?)\n\s*\}',
                r'\1', shader, count=1, flags=re.S)
            assert hardware_shader != shader
            border_pixels = sample(hardware_shader)
            assert all(abs(a - b) <= 1 for a, b in zip(border_pixels, EXPECTED)), border_pixels
        checked()
        dark_border = sample(shader.replace('visibility += 1.0;', 'visibility += 0.0;'))
        assert dark_border == [0, 0, 0, 0, 255, 255, 255, 255], dark_border
        return {'api': api, 'renderer': renderer, 'expected': EXPECTED, 'actual': actual,
                'core_border_configured': configured, 'core_border_pixels': border_pixels,
                'dark_border_negative': dark_border}
    finally:
        g('UseProgram', None, U)(0)
        for p in programs:
            g('DeleteProgram', None, U)(p)
        g('DeleteTextures', None, I, P)(1, c.byref(depth))
        g('DeleteFramebuffers', None, I, P)(1, c.byref(fbo))
        assert current(dpy, None, None, None)
        assert e('DestroyContext', U, P, P)(dpy, context)
        assert e('DestroySurface', U, P, P)(dpy, surface)
        assert e('Terminate', U, P)(dpy)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--headers', required=True, type=Path)
    parser.add_argument('--api', choices=['3.0', '3.2'], default='3.0')
    parser.add_argument('--guide', choices=['rule', 'card'], default='rule')
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    guide = CARD if args.guide == 'card' else RULE
    with tempfile.TemporaryDirectory() as name:
        lib, compiled, snippets = compile_snippets(args.headers.resolve(), Path(name), guide)
        result = render(lib, args.api, guide)
    report = {'status': 'PASS_SOFTWARE_SHADOW_BOUNDARY', 'compiled': compiled,
              'snippets': snippets, **result,
              'physical_hardware_verified': False, 'performance_measured': False}
    with args.out.open('x') as handle:
        json.dump(report, handle, indent=2)
        handle.write('\n')
    print(report['status'])
