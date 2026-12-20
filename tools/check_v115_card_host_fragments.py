"""Syntax-check original card host fragments against their declared GLES headers."""

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
# Only surrounding declarations are supplied. The fenced statements remain intact.
CONTEXTS = {
    '01': (30, 'GLuint vao; GLsizei indexCount;'),
    '02': (30, 'int w,h; GLuint tex; const void *data,*astcData; GLsizei dataSize;'),
    '03': (30, 'GLuint vao,vbo; GLsizeiptr size; const void *data; GLsizei stride; intptr_t offset;'),
    '04': (30, 'GLuint fbo; int w,h; void DrawScene();'),
    '06': (31, 'GLuint groups; GLsizei count;'),
    '07': (30, 'GLuint texId; int w,h; const void *px; EGLDisplay display; EGLSurface surface; void HandleContextLost(); struct { void Notify(GLuint,GLsync); } renderThread;'),
    '08': (30, 'GLuint pbos[2]; GLsync fences[2]; int current,w,h; GLuint64 timeoutNs;'),
    '10': (30, 'GLuint colorTex,fbo,depthRb; int w,h; void DrawScene();'),
    '11': (31, 'GLuint gx,vbo; GLsizei count; GLsizeiptr size; const void *newData;'),
    '12': (31, 'GLuint vao,instanceVbo,numGroups,cmdBuf; GLsizei idxCount; struct vec3 { float x,y,z; };'),
    '14': (30, 'GLuint fbo; void DrawScene(); void drawSkybox(); void drawHero();'),
    '15': (30, 'EGLint major,minor; EGLConfig cfg;'),
    '16': (30, 'GLuint fbo,prog; void drawOpaqueGeometry(); void drawAlphaBlended();'),
    '20': (30, 'EGLDisplay dpy; EGLConfig cfg; EGLNativeWindowType win; EGLSurface hdr10Surface;'),
    '21': (30, 'GLuint shadowDepthTex,shadowFbo;'),
    '25': (30, 'GLuint simProgram,bufA,bufB,vaoA,vaoB; GLsizei particleCount;'),
    '27': (30, 'GLuint pbo[2],tex; int slot,level,w,h; GLsizeiptr size; const void *cpuPixels;'),
}


def check(compiler, android_compiler=None, android_only=False):
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        for card in sorted((ROOT / 'references/cards').glob('*.md')):
            key = card.name[:2]
            fragments = re.findall(r'^```cpp\n(.*?)^```', card.read_text(encoding='utf-8'), re.M | re.S)
            for fragment in fragments:
                if android_only and key not in ('17', '19'):
                    continue
                row = {'card': card.name, 'source_sha256': hashlib.sha256(fragment.encode()).hexdigest()}
                if key == '09':
                    row['status'] = 'COMMENT_ONLY'
                elif key in ('17', '19'):
                    if not android_compiler:
                        row['status'] = 'BLOCKED_ANDROID_NDK_CONTEXT'
                    else:
                        target = 'aarch64-linux-android26' if key == '17' else 'aarch64-linux-android29'
                        if key == '17':
                            unit = ('#define EGL_EGLEXT_PROTOTYPES 1\n#define GL_GLEXT_PROTOTYPES 1\n'
                                    '#include <EGL/egl.h>\n#include <EGL/eglext.h>\n'
                                    '#include <GLES3/gl3.h>\n#include <GLES2/gl2ext.h>\n'
                                    '#include <android/hardware_buffer.h>\n'
                                    'AHardwareBuffer *ahb; EGLDisplay dpy; GLuint tex;\n'
                                    'void check_fragment(){\n' + fragment + '\n}\n')
                        else:
                            unit = ('#include <android/choreographer.h>\n#include <cstdint>\n'
                                    'struct App { void Update(int64_t); void Render(); };\n' + fragment)
                        path = Path(folder) / 'android.cpp'
                        path.write_text(unit, encoding='utf-8')
                        result = subprocess.run([android_compiler, f'--target={target}', '-std=c++17', '-fsyntax-only', str(path)],
                                                capture_output=True, text=True, timeout=30)
                        row.update({'target': target, 'status': 'PASS' if result.returncode == 0 else 'FAIL',
                                    'log': result.stdout + result.stderr})
                else:
                    version, context = CONTEXTS[key]
                    header = 'gl3.h' if version == 30 else 'gl31.h'
                    statements = fragment
                    if key == '03':
                        statements = fragment.split('// ✅ UBO', 1)[0]
                        row['scope'] = 'Host section only; embedded GLSL declarations require separate shader context'
                    unit = (f'#define GL_GLEXT_PROTOTYPES 1\n#define EGL_EGLEXT_PROTOTYPES 1\n'
                            f'#include <GLES3/{header}>\n#include <GLES2/gl2ext.h>\n'
                            '#include <EGL/egl.h>\n#include <EGL/eglext.h>\n#include <algorithm>\n'
                            '#include <cmath>\n#include <cstdint>\n#include <cstring>\n#include <vector>\n'
                            + context + '\nvoid check_fragment(){\n' + statements + '\n}\n')
                    path = Path(folder) / 'card.cpp'
                    path.write_text(unit, encoding='utf-8')
                    result = subprocess.run([compiler, '-std=c++17', '-fsyntax-only', str(path)],
                                            capture_output=True, text=True, timeout=30)
                    row.update({'gles_header': header, 'status': 'PASS' if result.returncode == 0 else 'FAIL',
                                'log': result.stdout + result.stderr})
                rows.append(row)
    active_compiler = android_compiler if android_only else compiler
    statuses = {r['status'] for r in rows}
    status = 'FAIL' if 'FAIL' in statuses else 'PASS'
    if status == 'PASS' and 'BLOCKED_ANDROID_NDK_CONTEXT' in statuses:
        status = 'PASS_WITH_SCOPED_BLOCKERS'
    return {'compiler': subprocess.check_output([active_compiler, '--version'], text=True).splitlines()[0],
            'rows': rows, 'status': status}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', default='g++')
    parser.add_argument('--android-compiler', help='Optional NDK clang++ path')
    parser.add_argument('--android-only', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.android_only and not args.android_compiler:
        parser.error('--android-only requires --android-compiler')
    result = check(args.compiler, args.android_compiler, args.android_only)
    args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(result['status'])
    raise SystemExit(result['status'] == 'FAIL')
