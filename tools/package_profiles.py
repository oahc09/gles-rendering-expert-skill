"""File selection and dependency contract for versioned distribution profiles."""
import ast
import json
import posixpath
import re
from urllib.parse import unquote, urlsplit


PROFILES = ('core', 'engineering', 'lab')
BUDGETS = {'core': 2 * 1024**2, 'engineering': 6 * 1024**2, 'lab': None}
DOC_ROOTS = (
    'SKILL.md', 'docs/v1.1.5/execution-status.md', 'docs/v1.1.4/energy-measurement.md',
    'benchmarks/device_lab/README.md', 'benchmarks/traces/README.md',
    'examples/android_cases/resource-switch/README.md',
)
CORE_DATA = (
    'LICENSE', 'references/skill-index.json', 'references/coverage/source-manifest.json',
    'references/coverage/gles-api-catalog.json.gz', 'references/coverage/registry/Apache-2.0.txt',
    'references/coverage/registry/egl.xml.gz', 'references/coverage/packed-artifacts.json',
)
ENGINEERING_FILES = (
    'tools/gles.py', 'tools/closure_criteria.py', 'tools/experience_cases.py',
    'tools/gpu_session.py', 'tools/project_context.py', 'tools/estimate_gpu_cost.py',
    'tools/workload_fingerprint.py', 'tools/rendergraph_replay.py', 'tools/rendergraph_optimizer.py',
    'tools/test_v115_routes.py', 'tools/shader_fuzz.py', 'tools/validate_shaders.py',
    'benchmarks/device_portability/scene_collector.py', 'benchmarks/pipeline/candidate_replay.py',
    'benchmarks/pipeline/rendergraph.py', 'benchmarks/pipeline/runtime.py',
    'benchmarks/reducer/reduce.py', 'benchmarks/state_machine/host.py',
    'benchmarks/visual_quality/compare.py', 'benchmarks/shader_ab/build_cases.py',
    'benchmarks/shader_ab/counterexamples.py', 'benchmarks/shader_ab/variant_trace.py',
    'benchmarks/scenes/run.py', 'benchmarks/pipeline/variants.py', 'benchmarks/traces/analyze.py',
    'docs/v1.1.3/mesa-linux.json', 'docs/v1.1.3/discard-workload.json',
    'examples/android_cases/resource-switch/verify-g04.py',
    'examples/android_cases/settings.gradle', 'examples/android_cases/build.gradle',
    'examples/android_cases/resource-switch/build.gradle',
    'examples/android_cases/host-tests/ResourceAssetTest.java', 'examples/android_cases/test_resource_asset.py',
)
ENTRYPOINTS = {
    'core': {'route': 'references/skill-index.json', 'first_run': 'SKILL.md'},
    'engineering': {'route': 'tools/gles.py', 'doctor': 'tools/gles.py',
                    'first_run': 'benchmarks/workflow/run.py', 'experience': 'tools/experience_cases.py'},
    'lab': {'route': 'tools/gles.py', 'doctor': 'tools/gles.py',
            'first_run': 'benchmarks/workflow/run.py', 'frozen_corpus': 'benchmarks/agent/final-eval/evaluate.py'},
}
EXTERNAL = {
    'engineering': {
        'cli': ['Python 3.10+'],
        'g06': ['Pillow 13', 'original Git checkout and Filament emulator evidence'],
        'software_first_run': ['Linux', 'Mesa EGL and GLES shared libraries'],
        'g04': ['JDK 17', 'Gradle 8.11.1', 'Android SDK 35', 'ADB', 'API 37 AVD',
                'original Git checkout and captured evidence for Git source verification'],
    },
    'lab': {
        'cli': ['Python 3.10+'],
        'g06': ['Pillow 13', 'original Git checkout and Filament emulator evidence'],
        'software_first_run': ['Linux', 'Mesa EGL and GLES shared libraries'],
        'full_validation': ['Git checkout', 'pinned Khronos gl.xml', 'platform SDKs',
                            'physical devices', 'provider configuration and independent review'],
    },
}
LINK = re.compile(r'\]\((?:<([^>]+)>|([^\s)]+))')
STRATEGIES = 'benchmarks/workflow/strategies.py'


def document_targets(name, data):
    for match in LINK.finditer(data.decode('utf-8-sig')):
        ref = urlsplit(match[1] or match[2])
        if ref.scheme or ref.netloc or not ref.path:
            continue
        path = posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(ref.path)))
        if path == '..' or path.startswith(('../', '/')) or '\\' in path:
            raise ValueError(f'doc reference leaves the source tree: {name} -> {path}')
        yield path


def index_targets(data):
    index = json.loads(data)
    for paths in index['modes'].values():
        yield from paths
    for rule in index['rules'].values():
        yield rule['reference']
        yield from rule['checks']
    for scenario in index['scenarios'].values():
        yield from scenario['required_refs']
        yield from (scenario[key] for key in ('verifier', 'replayer') if key in scenario)


def dependency_contract(profile, payloads):
    """Compute the required documentation closure and declared runtime dependencies."""
    names = payloads.keys()
    route_refs = set(index_targets(payloads['references/skill-index.json']))
    if missing := route_refs - names:
        raise ValueError(f'invalid index reference: {sorted(missing)}')
    documents = set()
    pending = list(DOC_ROOTS)
    pending.extend(ref for ref in route_refs if ref.endswith('.md'))
    pending.extend(name for name in names if name.startswith(('references/cards/', 'references/rules/'))
                   and name.endswith('.md'))
    linked = set()
    while pending:
        name = pending.pop()
        if name in documents:
            continue
        documents.add(name)
        for ref in document_targets(name, payloads[name]):
            if ref in names and ref.endswith('.md'):
                pending.append(ref)
            elif ref + '/README.md' in names:
                pending.append(ref + '/README.md')
            elif ref == 'references/matrices':
                linked.update(path for path in names if path.startswith(ref + '/'))
            elif ref == 'docs/v1.0.7/evidence' and any(path.startswith(ref + '/') for path in names):
                linked.add(ref)
            elif ref in names:
                linked.add(ref)
            else:
                raise ValueError(f'missing source reference: {name} -> {ref}')

    linked.update(route_refs)
    unknown = linked - names - {'docs/v1.0.7/evidence'}
    if unknown:
        raise ValueError(f'invalid index reference: {sorted(unknown)}')
    selected = documents | set(CORE_DATA) | {path for path in linked if path.endswith(('.md', '.json', '.yaml'))}
    if profile == 'engineering':
        selected.update(route_refs)
        if 'tools/advisor_evidence.py' in route_refs:
            selected.update(f'benchmarks/device_lab/{name}.py' for name in
                            ('measurements_v114', 'evidence_v112', 'lab'))
        tree = ast.parse(payloads[STRATEGIES])
        assignment = next(node for node in tree.body if isinstance(node, ast.Assign)
                          and any(isinstance(var, ast.Name) and var.id == 'DIGESTED' for var in node.targets))
        selected.update(ast.literal_eval(assignment.value))
        selected.update(ENGINEERING_FILES)
        if 'tools/engine_evidence.py' in route_refs:
            engine = 'examples/engine_cases/filament-g06/'
            selected.update(engine + name for name in ('build.gradle', 'settings.gradle', 'gradle.properties',
                                                        'gradle.lockfile', 'check_readbacks.py'))
            selected.update(name for name in names if name.startswith(engine + 'src/'))
        if b'from package_skill import check_installation' in payloads['tools/gles.py']:
            selected.add('tools/package_skill.py')
        selected.update(path for path in names if path.startswith('examples/android_cases/')
                        and (path.endswith('/build.gradle') or '/src/' in path))
    elif profile == 'lab':
        selected = set(names)
    selected.update(ENTRYPOINTS[profile].values())
    if missing := selected - names:
        raise ValueError(f'profile inputs missing: {sorted(missing)}')

    deferred = {path for path in linked - selected if not any(name.startswith(path + '/') for name in selected)}
    contents = {name: payloads[name] for name in sorted(selected)}
    source_bytes = sum(map(len, contents.values()))
    if BUDGETS[profile] is not None and source_bytes > BUDGETS[profile]:
        raise ValueError(f'{profile} profile is {source_bytes} source bytes, '
                         f'over the {BUDGETS[profile]} byte budget')
    metadata = re.search(rb'^  version: (\S+)\r?$', contents['SKILL.md'], re.M)
    if not metadata or metadata[1] not in (b'1.0.2', b'1.1.5', b'1.1.6'):
        raise ValueError('unsupported SKILL version for distribution profiles')
    version = '1.1.6' if metadata[1] == b'1.1.6' else '1.1.5'
    return contents, {
        'profile': profile, 'version': version, 'status': 'DEVELOPMENT_PREVIEW',
        'license': 'MIT', 'entrypoints': ENTRYPOINTS[profile],
        'doc_sources': sorted(documents), 'lab_or_other_profile_refs': sorted(deferred),
        'external_dependencies': EXTERNAL.get(profile, {}),
        'source_bytes': source_bytes, 'source_bytes_budget': BUDGETS[profile],
    }
