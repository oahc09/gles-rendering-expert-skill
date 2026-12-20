"""Compile the fenced GLSL from knowledge cards with explicit fragment harnesses."""
import argparse
import json
import re
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path

from test_knowledge_audit import card_snippets


STAGES = {
    '05-shader-precision-layout.md#0': 'vert',
    '05-shader-precision-layout.md#1': 'frag',
    '06-compute-shader.md#0': 'comp',
    '09-overdraw-fillrate.md#0': 'frag',
    '13-mali-pls-multiview.md#0': 'frag',
    '13-mali-pls-multiview.md#1': 'vert',
    '21-shadow-mapping.md#0': 'frag',
    '22-gpu-skinning.md#0': 'vert',
    '23-post-processing-chain.md#0': 'frag',
    '26-geometry-shader.md#0': 'geom',
    '28-gpu-culling.md#0': 'comp',
    '29-text-rendering-sdf.md#0': 'frag',
    '30-clustered-lighting.md#0': 'comp',
    '31-screen-space-effects.md#0': 'frag',
}


def units(name, source):
    stage = STAGES[name]
    if name.startswith('09-'):
        yield name, stage, ('#version 300 es\nprecision mediump float;\n'
                            'uniform sampler2D u_Mask;\nin vec2 v_UV;\n'
                            'out vec4 color;\nvoid main(){\n' + source + '\ncolor=vec4(1);\n}')
    elif name.startswith('21-'):
        yield name, stage, source + '\nout vec4 color;\nvoid main(){color=vec4(ShadowFactor());}\n'
    elif name.startswith('23-'):
        yield name, stage, source + '\nout vec4 color;\nvoid main(){color=vec4(Grade(vec3(.5)),1);}\n'
    elif name == '13-mali-pls-multiview.md#0':
        yield name, stage, source + '\nvoid main(){gbuf.lighting=vec4(1);}\n'
    elif name.startswith('31-'):
        opaque, particle = source.split('// particle.frag', 1)
        declaration, body = opaque.split('highp float viewZ', 1)
        yield name + ':opaque', stage, (
            '#version 300 es\nprecision mediump float;\nuniform highp mat4 u_View;\n'
            'uniform highp float u_DepthScale;\nin highp vec3 v_WorldPos;\n'
            + declaration + '\nvoid main(){\nhighp float viewZ' + body + '\n}')
        yield name + ':particle', stage, (
            '#version 300 es\nprecision mediump float;\nuniform sampler2D u_LinearDepth;\n'
            'uniform highp float u_DepthInvScale,v_ViewDist,u_Softness;\nin vec2 uv;\n'
            'out vec4 color;\nvoid main(){\n// particle.frag' + particle + '\ncolor=vec4(fade);\n}')
    else:
        yield name, stage, source


def check(compiler):
    rows = []
    snippets = dict(card_snippets())
    if set(snippets) != set(STAGES):
        raise ValueError('card shader inventory changed; classify the added or removed snippets')
    # Card 03 contains GLSL declarations inside a mixed host-code fence.
    card03 = (Path(__file__).resolve().parents[1] / 'references/cards/03-buffer-objects.md').read_text(encoding='utf-8')
    ubo = re.search(r'layout\(std140\).*?\n};', card03, re.S).group()
    ssbo = re.search(r'layout\(std430, binding = 1\).*?\n};', card03, re.S).group()
    declarations = [
        ('03-buffer-objects.md:ubo', 'vert', ubo,
         '#version 300 es\n' + ubo + '\nvoid main(){gl_Position=u_Model * vec4(0.0);}\n'),
        ('03-buffer-objects.md:ssbo', 'comp', ssbo,
         '#version 310 es\nlayout(local_size_x=1) in;\nstruct Particle { vec4 position; };\n'
         + ssbo + '\nvoid main(){if(data.length()>0) data[0].position=vec4(0.0);}\n'),
    ]
    with tempfile.TemporaryDirectory() as folder:
        for name, snippet in snippets.items():
            for unit, stage, source in units(name, snippet):
                path = Path(folder) / f'card.{stage}'
                path.write_text(source, encoding='utf-8')
                result = subprocess.run([compiler, '-S', stage, str(path)],
                                        capture_output=True, text=True, timeout=20)
                log = result.stdout + result.stderr
                status = 'PASS' if result.returncode == 0 else 'FAIL'
                if (status == 'FAIL' and name == '13-mali-pls-multiview.md#0'
                        and 'extension not supported' in log.lower()
                        and 'GL_EXT_shader_pixel_local_storage' in log):
                    status = 'BLOCKED_EXTENSION_COMPILER'
                rows.append({'name': unit, 'stage': stage, 'source_sha256': sha256(snippet.encode()).hexdigest(),
                             'compiled_sha256': sha256(source.encode()).hexdigest(), 'status': status, 'log': log})
        for unit, stage, snippet, source in declarations:
            path = Path(folder) / f'card.{stage}'
            path.write_text(source, encoding='utf-8')
            result = subprocess.run([compiler, '-S', stage, str(path)], capture_output=True, text=True, timeout=20)
            rows.append({'name': unit, 'stage': stage, 'source_sha256': sha256(snippet.encode()).hexdigest(),
                         'compiled_sha256': sha256(source.encode()).hexdigest(),
                         'status': 'PASS' if result.returncode == 0 else 'FAIL', 'log': result.stdout + result.stderr})
        negative = snippets['28-gpu-culling.md#0'].replace('#version 310 es', '#version 300 es', 1)
        path = Path(folder) / 'negative.comp'
        path.write_text(negative, encoding='utf-8')
        result = subprocess.run([compiler, '-S', 'comp', str(path)], capture_output=True, text=True, timeout=20)
        rows.append({'name': 'card-28-version-negative', 'stage': 'comp',
                     'status': 'PASS' if result.returncode else 'FAIL', 'log': result.stdout + result.stderr})
    statuses = {row['status'] for row in rows}
    status = 'FAIL' if 'FAIL' in statuses else 'PASS'
    if status == 'PASS' and 'BLOCKED_EXTENSION_COMPILER' in statuses:
        status = 'PASS_WITH_SCOPED_BLOCKERS'
    return {'compiler': subprocess.check_output([compiler, '--version'], text=True).strip(),
            'rows': rows, 'status': status}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', default='glslangValidator')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = check(args.compiler)
    args.output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))
    raise SystemExit(report['status'] == 'FAIL')
