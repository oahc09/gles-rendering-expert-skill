#!/usr/bin/env python3
"""GLES skill CLI: multi-intent routing plus check/diagnose/design/optimize/
experience/verify/doctor over the registered index.

Statuses are explicit in every JSON result: ROUTE_OK / TOOL_OK on success,
INSUFFICIENT_EVIDENCE when inputs cannot support a conclusion, ENV_BLOCKED
when the local environment lacks a required capability, LAB_ONLY when the
feature ships only in the Lab profile, and NO_MATCH / REFUSED_* for routing
or verification requests that must not execute. Runtime/device validation is
reported as NOT_RUN unless a registered verifier actually ran.

The skill install directory (this file's parent tree), the target project
directory (--project-root), the evidence directory (--evidence-dir) and the
caller's cwd are distinct and reported separately. This tool never writes
bytecode or caches into the install directory.
"""
import sys

sys.dont_write_bytecode = True  # before any sibling-module import

import argparse
import gzip
import importlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = Path(__file__).resolve().parent
INDEX = ROOT / 'references/skill-index.json'
CATALOG = ROOT / 'references/coverage/gles-api-catalog.json.gz'
MANIFEST_NAME = 'skill-package-manifest.json'
API_VERSIONS = ('2.0', '3.0', '3.1', '3.2')
GLSL_FOR_API = {'2.0': 100, '3.0': 300, '3.1': 310, '3.2': 320}


# --------------------------------------------------------------------------
# Index loading / validation
# --------------------------------------------------------------------------

def _inside_root(ref):
    path = (ROOT / ref).resolve()
    return path if path.is_relative_to(ROOT) else None


def load_index():
    """Load and validate the skill index.

    Core references (modes/rules/scenarios/cards/strategies) must resolve
    inside the install tree; a broken index is a hard error. Tool-registry
    paths are availability-checked at runtime instead, so a Core/Engineering
    install can report LAB_ONLY rather than crash.
    """
    index = json.loads(INDEX.read_text(encoding='utf-8'))
    refs = [path for paths in index['modes'].values() for path in paths]
    for rule in index['rules'].values():
        refs.extend([rule['reference'], *rule['checks']])
    for scenario in index['scenarios'].values():
        refs.extend(scenario['required_refs'])
        refs.extend(scenario[key] for key in ('verifier', 'replayer') if key in scenario)
    for card in index.get('cards', {}).values():
        refs.append(card['reference'])
    for strategy in index.get('strategies', {}).values():
        if strategy.get('reference'):
            refs.append(strategy['reference'])
    for ref in refs:
        path = _inside_root(ref)
        if path is None or not path.is_file():
            raise ValueError(f'unresolved skill reference: {ref}')
    if set(index.get('strategies', {})) != set(index.get('strategy_ids', ())):
        raise ValueError('strategy registry differs from strategy_ids')
    return index


def install_profile(root=ROOT):
    """'source' for a git/source tree, else the packaged profile name."""
    manifest = root / MANIFEST_NAME
    if manifest.is_file():
        try:
            data = json.loads(manifest.read_text(encoding='utf-8'))
            profile = (data.get('distribution') or {}).get('profile')
            if profile in ('core', 'engineering', 'lab'):
                return profile
            return 'packaged-unknown-profile'
        except (OSError, ValueError):
            return 'packaged-unreadable-manifest'
    return 'source'


# --------------------------------------------------------------------------
# Routing (multi-intent: explicit IDs and aliases both match, always)
# --------------------------------------------------------------------------

def _normalize(text):
    return re.sub(r'\s+', ' ', (text or '').casefold().replace('-', ' ').replace('_', ' ')).strip()


def _id_match(normalized, ident):
    return re.search(rf'(?<![a-z0-9]){re.escape(ident)}(?![a-z0-9])', normalized) is not None


def _alias_hits(normalized, aliases):
    return [alias for alias in aliases if _normalize(alias) and _normalize(alias) in normalized]


def route(index, mode, task='', *, api='unknown', backend='unknown'):
    """Route a (possibly compound, zh/en) task to scenarios, work orders,
    strategies, knowledge cards, rules and tools. Explicit IDs never suppress
    alias matches: 'G04 壁纸' routes to both g04 and g01."""
    normalized = _normalize(task)
    matches = []

    def record(kind, ident, via, text):
        matches.append({'kind': kind, 'id': ident, 'via': via, 'matched': text})

    # Work orders: explicit ID or distinctive alias.
    orders = {}
    for key, row in index.get('work_orders', {}).items():
        if _id_match(normalized, key):
            orders[key] = row
            record('work_order', key, 'explicit_id', key.upper())
        else:
            hits = _alias_hits(normalized, row.get('aliases', ()))
            if hits:
                orders[key] = row
                record('work_order', key, 'alias', hits[0])

    # Scenarios: explicit ID first, then work-order links, then aliases.
    # All three sources union; none suppresses another.
    cases = []
    for key in index['scenarios']:
        if _id_match(normalized, key):
            cases.append(key)
            record('scenario', key, 'explicit_id', key.upper())
    for order_key, order in orders.items():
        for key in order['scenarios']:
            if key not in cases:
                cases.append(key)
                record('scenario', key, 'work_order', order_key.upper())
    for key, row in index['scenarios'].items():
        hits = _alias_hits(normalized, row.get('aliases', ()))
        if hits:
            record('scenario', key, 'alias', hits[0])
            if key not in cases:
                cases.append(key)

    # Strategies: explicit slug (hyphen/space/underscore) or alias.
    strategies = []
    for key in index.get('strategy_ids', ()):
        if _id_match(normalized, _normalize(key)):
            strategies.append(key)
            record('strategy', key, 'explicit_id', key)
            continue
        hits = _alias_hits(normalized, index.get('strategies', {}).get(key, {}).get('aliases', ()))
        if hits:
            strategies.append(key)
            record('strategy', key, 'alias', hits[0])

    # Knowledge cards: 'card 01' / '卡片01' / slug / alias.
    cards = []
    for key, row in index.get('cards', {}).items():
        via = text = None
        if re.search(rf'(?:card|卡片)\s*{key}(?![0-9])', normalized) or _id_match(normalized, _normalize(row['slug'])):
            via, text = 'explicit_id', f'card {key}'
        else:
            hits = _alias_hits(normalized, row.get('aliases', ()))
            if hits:
                via, text = 'alias', hits[0]
        if via:
            cards.append(key)
            record('card', key, via, text)

    # Rules: always-on backend scope, mode defaults, then alias discovery.
    rule_ids = ['GLES-BACKEND-SCOPE']
    record('rule', 'GLES-BACKEND-SCOPE', 'always', 'evidence scope for every task')
    if mode == 'check':
        rule_ids.insert(0, 'GLES-API-VERTEX-INPUT')
        record('rule', 'GLES-API-VERTEX-INPUT', 'mode_default', 'check')
    if backend == 'angle' or 'windows' in normalized or _id_match(normalized, 'woa'):
        if 'GLES-WINDOWS-CONTEXT' not in rule_ids:
            rule_ids.append('GLES-WINDOWS-CONTEXT')
            record('rule', 'GLES-WINDOWS-CONTEXT', 'context', backend if backend == 'angle' else 'windows')
    for key, row in index['rules'].items():
        if key in rule_ids:
            continue
        if _id_match(normalized, _normalize(key)):
            rule_ids.append(key)
            record('rule', key, 'explicit_id', key)
            continue
        hits = _alias_hits(normalized, row.get('aliases', ()))
        if hits:
            rule_ids.append(key)
            record('rule', key, 'alias', hits[0])

    # Tool discovery: tools serving this mode, plus alias-matched tools.
    profile = install_profile()
    tools = []
    for name, row in index.get('tools', {}).items():
        hits = _alias_hits(normalized, row.get('aliases', ()))
        if mode not in row.get('modes', ()) and not hits:
            continue
        available = (ROOT / row['path']).is_file()
        tools.append({'id': name, 'path': row['path'], 'availability': row.get('availability'),
                      'present_in_install': available,
                      'via': 'alias' if hits else 'mode',
                      'status': 'AVAILABLE' if available else 'LAB_ONLY'})
        if hits:
            record('tool', name, 'alias', hits[0])

    # Lab-only features requested by name.
    lab_only = []
    for feature in index.get('lab_only', ()):
        hits = _alias_hits(normalized, feature.get('aliases', ()))
        if hits:
            lab_only.append({**feature, 'matched': hits[0],
                             'available_here': profile in ('lab', 'source')})
            record('lab_only', feature['id'], 'alias', hits[0])

    case = cases[0] if len(cases) == 1 else None
    scenario = index['scenarios'].get(case, {})
    required = [ref for key in cases for ref in index['scenarios'][key]['required_refs']]
    required.extend(index['modes'][mode])
    required.extend(index['cards'][key]['reference'] for key in cards)
    if strategies:
        required.append('docs/v1.1.5/advisor-evidence.md')
    required.extend(index['rules'][key]['reference'] for key in rule_ids)
    evidence = [note for key in cases for note in index['scenarios'][key]['evidence_needed']]

    matched_any = bool(cases or orders or strategies or cards)
    status = 'ROUTE_OK' if matched_any else 'NO_MATCH'
    if any(not f['available_here'] for f in lab_only):
        status = 'LAB_ONLY'
    result = {
        'mode': mode,
        'status': status,
        'task': task,
        'scenario': case,
        'scenarios': cases,
        'strategies': strategies,
        'work_orders': orders,
        'cards': cards,
        'card_details': {key: index['cards'][key] for key in cards},
        'matches': matches,
        'tools': tools,
        'lab_only': lab_only,
        'install_profile': profile,
        'target': {'api': api, 'backend': backend},
        'required_refs': list(dict.fromkeys(required)),
        'rule_ids': rule_ids,
        'evidence_needed': list(dict.fromkeys(evidence)),
        'registered_verifier': scenario.get('verifier'),
        'registered_replayer': scenario.get('replayer'),
        'blocked_reason': ('Use the linked manual for verification' if mode == 'verify'
                           and not scenario.get('verifier') else None),
        'fallback': 'Read required references and report dynamic checks as NOT_RUN when evidence is missing.',
    }
    if not matched_any:
        result['discovery'] = {
            'scenarios': sorted(index['scenarios']),
            'work_orders': sorted(index.get('work_orders', {})),
            'strategies': list(index.get('strategy_ids', ())),
            'cards': sorted(index.get('cards', {})),
            'hint': 'Name a scenario (G01-G08), work order (B01-B20), strategy, card (card 01-31) or a zh/en keyword.',
        }
    return result


# --------------------------------------------------------------------------
# check: API symbol / extension legality + static shader checks
# --------------------------------------------------------------------------

_CATALOG_CACHE = None


def _catalog():
    global _CATALOG_CACHE
    if _CATALOG_CACHE is None:
        with gzip.open(CATALOG, 'rt', encoding='utf-8') as stream:
            _CATALOG_CACHE = json.load(stream)
    return _CATALOG_CACHE


def check_symbol(symbol, api):
    if not re.fullmatch(r'(?:gl[A-Z]\w*|GL_[A-Z0-9_]+)', symbol):
        raise ValueError('provide one exact GLES command or enum')
    catalog = _catalog()
    group = 'commands' if symbol.startswith('gl') else 'enums'
    row = next((entry for entry in catalog[group] if entry['name'] == symbol), None)
    if api == 'unknown':
        status = 'TARGET_REQUIRED'
    elif symbol in catalog['core_snapshots'][api][group]:
        status = 'CORE'
    elif row and row['extension']:
        status = 'EXTENSION_CHECK_REQUIRED'
    else:
        status = 'NOT_AVAILABLE_IN_CORE'
    return {'symbol': symbol, 'target_api': api, 'status': status,
            'known_to_catalog': row is not None,
            'core_since': row['core_since'] if row else None,
            'core_versions': row.get('core_versions') if row else None,
            'extensions': sorted({ext['name'] for ext in row['extension']}) if row else [],
            'runtime_validation': 'NOT_RUN'}


def check_extension(name, api):
    if not re.fullmatch(r'GL_[A-Z0-9]+(?:_[A-Za-z0-9]+)+', name):
        raise ValueError('provide one exact extension name, e.g. GL_EXT_shader_framebuffer_fetch')
    catalog = _catalog()
    row = next((entry for entry in catalog['extensions'] if entry['name'] == name), None)
    if row is None:
        status = 'UNKNOWN_EXTENSION'
    elif api == 'unknown':
        status = 'TARGET_REQUIRED'
    elif f'gles{api[0]}' in row.get('supported', []) or 'gles2' in row.get('supported', []):
        # Catalog 'supported' is registry applicability, not device presence.
        status = 'REGISTRY_APPLICABLE_RUNTIME_CHECK_REQUIRED'
    else:
        status = 'NOT_APPLICABLE_TO_TARGET'
    provides = {'commands': [], 'enums': []}
    if row:
        for block in row.get('blocks', []):
            provides['commands'].extend(block.get('commands', []))
            provides['enums'].extend(block.get('enums', []))
    return {'extension': name, 'target_api': api, 'status': status,
            'known_to_catalog': row is not None,
            'supported': row.get('supported') if row else None,
            'namespace': row.get('namespace') if row else None,
            'provides': {key: sorted(set(value)) for key, value in provides.items()},
            'note': 'Advertisement on the target device (glGetStringi GL_EXTENSIONS) is still required.',
            'runtime_validation': 'NOT_RUN'}


_FORBIDDEN_ES3 = [
    (r'\battribute\b', 'attribute is GLSL ES 1.00; use layout(location=N) in'),
    (r'\bvarying\b', 'varying is GLSL ES 1.00; use in/out'),
    (r'\btexture2D\s*\(', 'texture2D is GLSL ES 1.00; use texture()'),
    (r'\btextureCube\s*\(', 'textureCube is GLSL ES 1.00; use texture()'),
    (r'\bgl_FragColor\b', 'gl_FragColor does not exist in GLSL ES 3.00+; declare an out vec4'),
    (r'\bgl_FragData\b', 'gl_FragData does not exist in GLSL ES 3.00+; declare MRT outs'),
    (r'\bftransform\s*\(', 'ftransform is desktop/ES 1.00 only'),
    (r'\bgl_(ModelView|Projection|Normal)Matrix\b', 'built-in matrices do not exist in GLSL ES 3.00+'),
    (r'\bgl_ClipVertex\b', 'gl_ClipVertex does not exist in GLSL ES'),
    (r'\bdouble\b', 'double precision types do not exist in GLSL ES'),
    (r'\bgl_FragDepthEXT\b', 'gl_FragDepthEXT needs GL_EXT_frag_depth (ES 1.00); ES 3.00+ uses gl_FragDepth'),
]
_FORBIDDEN_ES1 = [
    (r'\blayout\s*\(', 'layout qualifiers require GLSL ES 3.00+'),
    (r'^\s*(in|out)\s+(vec|mat|float|int|uint|bool)', 'in/out interface qualifiers require GLSL ES 3.00+'),
    (r'\btexture\s*\(', 'texture() requires GLSL ES 3.00+; ES 1.00 uses texture2D()'),
]


def check_shader(source, stage='fragment', api='unknown'):
    """Real static checks only; compilation/driver behaviour stays NOT_RUN."""
    issues = []

    def issue(severity, code, message, line=None):
        issues.append({'severity': severity, 'code': code, 'message': message, 'line': line})

    lines = source.splitlines()
    # Strip comments for construct scanning, preserving line numbers.
    stripped = []
    in_block = False
    for raw in lines:
        text, out, i = raw, '', 0
        while i < len(text):
            if in_block:
                end = text.find('*/', i)
                if end < 0:
                    i = len(text)
                else:
                    in_block, i = False, end + 2
            elif text.startswith('/*', i):
                in_block, i = True, i + 2
            elif text.startswith('//', i):
                break
            else:
                out += text[i]
                i += 1
        stripped.append(out)
    code = '\n'.join(stripped)

    version = None
    version_line = None
    for number, text in enumerate(stripped, 1):
        match = re.match(r'\s*#\s*version\s+(\d+)\s*(es|core|compatibility)?\s*$', text)
        if match:
            version, version_line = int(match.group(1)), number
            qualifier = match.group(2)
            if version not in (100, 300, 310, 320) or qualifier in ('core', 'compatibility'):
                issue('error', 'DESKTOP_GLSL_VERSION',
                      f'#version {version} {qualifier or ""} is not GLSL ES; use 100, 300 es, 310 es or 320 es', number)
            elif version >= 300 and qualifier != 'es':
                issue('error', 'MISSING_ES_QUALIFIER', f'GLSL ES requires "#version {version} es"', number)
            break
        if text.strip() and not text.strip().startswith('#extension'):
            break
    if version is None:
        issue('error', 'MISSING_VERSION_DIRECTIVE',
              'no leading #version directive; GLES 3.x shaders must start with e.g. "#version 300 es"')
        version = 100  # GLSL ES default when the directive is absent
    else:
        before = [t for t in stripped[:version_line - 1] if t.strip()]
        if before:
            issue('error', 'VERSION_NOT_FIRST', '#version must precede all code (comments/blank lines excepted)', version_line)
    if api not in ('unknown', '2.0') and version == 100:
        issue('warning', 'LEGACY_GLSL_ES_100',
              'GLSL ES 1.00 shader in a GLES 3.x target; migrate to 300 es unless legacy interop is intended', version_line)
    if api != 'unknown' and version > GLSL_FOR_API[api]:
        issue('error', 'VERSION_EXCEEDS_TARGET_API',
              f'GLSL ES {version} exceeds target GLES {api} (max {GLSL_FOR_API[api]} es)', version_line)
    if stage == 'compute' and version < 310:
        issue('error', 'COMPUTE_REQUIRES_310_ES', 'compute shaders require GLSL ES 3.10+', version_line)
    if stage == 'geometry' and version < 320:
        issue('error', 'GEOMETRY_REQUIRES_320_ES', 'geometry shaders require GLSL ES 3.20', version_line)

    forbidden = _FORBIDDEN_ES3 if version >= 300 else _FORBIDDEN_ES1
    for pattern, message in forbidden:
        for number, text in enumerate(stripped, 1):
            if re.search(pattern, text):
                issue('error', 'FORBIDDEN_CONSTRUCT', message, number)
                break

    if stage == 'fragment' and not re.search(r'\bprecision\s+(lowp|mediump|highp)\s+float\s*;', code):
        # Fragment shaders have no default float precision in GLSL ES.
        unqualified = [n for n, t in enumerate(stripped, 1)
                       if re.search(r'^\s*(uniform|in|out)?\s*(float|vec[234]|mat[234])\s+\w+', t)
                       and not re.search(r'\b(lowp|mediump|highp)\b', t)]
        if unqualified or version >= 300:
            issue('error', 'MISSING_FRAGMENT_FLOAT_PRECISION',
                  'fragment shader needs a default float precision (e.g. "precision highp float;") '
                  'or explicit precision on every float declaration', unqualified[0] if unqualified else None)
    if stage == 'compute' and not re.search(r'layout\s*\([^)]*local_size_[xyz]', code):
        issue('error', 'MISSING_LOCAL_SIZE', 'compute shader must declare layout(local_size_x/y/z)')
    if not re.search(r'\bvoid\s+main\s*\(', code):
        issue('error', 'MISSING_MAIN', 'no void main() entry point found')
    if code.count('{') != code.count('}'):
        issue('error', 'UNBALANCED_BRACES', f"braces unbalanced: {code.count('{')} open vs {code.count('}')} close")

    locations = {}
    for number, text in enumerate(stripped, 1):
        for match in re.finditer(r'layout\s*\(\s*location\s*=\s*(\d+)\s*\)\s*(in|out)\b', text):
            key = (match.group(2), match.group(1))
            if key in locations:
                issue('error', 'DUPLICATE_LAYOUT_LOCATION',
                      f'{key[0]} location {key[1]} already declared on line {locations[key]}', number)
            locations[key] = number

    catalog_names = None
    for number, text in enumerate(stripped, 1):
        match = re.match(r'\s*#\s*extension\s+(\S+)\s*:\s*(require|enable|warn|disable)', text)
        if not match:
            continue
        name, behaviour = match.groups()
        if name == 'all':
            issue('warning', 'EXTENSION_ALL', '#extension all is discouraged; name each extension', number)
            continue
        if catalog_names is None:
            catalog_names = {entry['name'] for entry in _catalog()['extensions']}
        if name not in catalog_names:
            issue('warning', 'UNKNOWN_SHADER_EXTENSION',
                  f'{name} is not in the frozen extension catalog; verify spelling and device advertisement', number)
        if version >= 300 and name in ('GL_OES_standard_derivatives', 'GL_EXT_shader_texture_lod',
                                       'GL_OES_texture_float', 'GL_EXT_frag_depth'):
            issue('warning', 'EXTENSION_CORE_IN_ES3',
                  f'{name} functionality is core in GLSL ES 3.00+; the directive is unnecessary', number)

    errors = [i for i in issues if i['severity'] == 'error']
    return {'stage': stage, 'target_api': api, 'glsl_es_version': version,
            'status': 'STATIC_OK' if not errors else 'STATIC_ISSUES',
            'issues': issues, 'runtime_validation': 'NOT_RUN',
            'note': 'Static source checks only; compile/link on the target driver (tools/validate_shaders.py) is NOT_RUN.'}


# --------------------------------------------------------------------------
# Paths, project identity, install manifest (F03)
# --------------------------------------------------------------------------

def _git(root, *arguments):
    git = shutil.which('git')
    if not git:
        return None, 'GIT_UNAVAILABLE'
    try:
        proc = subprocess.run([git, '-C', str(root), *arguments], capture_output=True,
                              encoding='utf-8', errors='replace', timeout=30, env=_child_env())
    except (OSError, subprocess.SubprocessError) as error:
        return None, f'GIT_ERROR: {error}'
    if proc.returncode != 0:
        return None, 'NOT_A_GIT_REPO'
    return proc.stdout.strip(), None


def project_identity(project_root):
    """Real git identity of the target project; never fabricates a repo."""
    if project_root is None:
        return None
    root = Path(project_root).expanduser()
    result = {'project_root': str(root.resolve()) if root.exists() else str(root),
              'exists': root.is_dir()}
    if not root.is_dir():
        result['git'] = {'status': 'PROJECT_ROOT_MISSING'}
        return result
    toplevel, error = _git(root, 'rev-parse', '--show-toplevel')
    if error:
        result['git'] = {'status': error}
        return result
    head, _ = _git(root, 'rev-parse', 'HEAD')
    tree, _ = _git(root, 'rev-parse', 'HEAD^{tree}')
    status, _ = _git(root, 'status', '--porcelain=v1')
    if head is None or tree is None or status is None:
        result['git'] = {'status': 'GIT_IDENTITY_UNAVAILABLE', 'toplevel': toplevel}
        return result
    result['git'] = {'status': 'GIT_REPO', 'toplevel': toplevel, 'head': head, 'tree': tree,
                     'is_toplevel': Path(toplevel).resolve() == root.resolve(),
                     'dirty_entries': len(status.splitlines()) if status else 0}
    return result


def paths_report(project_root=None, evidence_dir=None):
    evidence = None
    if evidence_dir is not None:
        path = Path(evidence_dir).expanduser()
        evidence = {'evidence_dir': str(path.resolve()) if path.exists() else str(path),
                    'exists': path.is_dir()}
        if path.is_dir():
            evidence['file_count'] = sum(1 for p in path.rglob('*') if p.is_file())
    project = project_identity(project_root)
    return {
        'skill_install_dir': str(ROOT),
        'install_profile': install_profile(),
        'cwd': str(Path.cwd()),
        'project': project,
        'evidence': evidence,
        'project_is_skill_dir': bool(project and Path(project['project_root']) == ROOT),
        'note': 'Install dir, project dir, evidence dir and cwd are distinct; '
                'outputs belong in the evidence/project dir, never the install dir.',
    }


def validate_install_manifest(root=ROOT):
    """Validate an installed package against skill-package-manifest.json
    (the format written by tools/package_skill.py): every listed file must
    exist with matching size+SHA-256, and no unlisted files may be present."""
    root = Path(root)
    manifest_path = root / MANIFEST_NAME
    if not manifest_path.is_file():
        return {'status': 'NO_MANIFEST_SOURCE_TREE', 'install_dir': str(root),
                'note': 'No skill-package-manifest.json; treating as a source tree, not a packaged install.'}
    from package_skill import check_installation
    try:
        verified = check_installation(root)
    except (OSError, KeyError, ValueError, TypeError) as error:
        return {'status': 'INSTALL_MISMATCH', 'install_dir': str(root), 'error': str(error)}
    return {**verified, 'status': 'INSTALL_VERIFIED', 'install_dir': str(root)}


def _child_env():
    env = dict(os.environ)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    return env


def _import_sibling(name):
    """Lazy-import a tools/ sibling; returns (module, error_status)."""
    if str(TOOLS_DIR) not in sys.path:
        sys.path.insert(0, str(TOOLS_DIR))
    try:
        return importlib.import_module(name), None
    except Exception as error:  # ImportError and module-level failures alike
        return None, f'{type(error).__name__}: {error}'


# --------------------------------------------------------------------------
# diagnose / design
# --------------------------------------------------------------------------

FAULT_TAXONOMY = [
    ('black-screen', ('黑屏', '黑帧', 'black frame', 'black screen', 'blank screen', '白屏', '花屏'),
     ['surface/context generation timeline', 'first-frame readback or screenshot',
      'eglSwapBuffers return + eglGetError', 'visibility/resize events'],
     ['log surfaceCreated/surfaceChanged/surfaceDestroyed with generations',
      'read back the first presented frame', 'check framebuffer completeness before first draw']),
    ('context-loss', ('context lost', '上下文丢失', 'egl_context_lost', '上下文被销毁'),
     ['EGL_CONTEXT_LOST site', 'resource registry generation', 'recreate timeline'],
     ['separate surface loss from context loss', 'drop stale GL names of the lost generation',
      'rebuild from CPU-side registry and verify first frame']),
    ('crash', ('崩溃', 'crash', 'segfault', 'abort', 'native crash', '闪退'),
     ['tombstone/backtrace', 'driver + renderer string', 'last GL call before crash'],
     ['enable GL_KHR_debug callback', 'bisect passes/draws', 'reproduce on a second backend (ANGLE/software)']),
    ('performance', ('卡顿', 'jank', '掉帧', 'fps 低', '帧率低', 'slow frame', 'frame time', '性能差', '发热降频'),
     ['frame-time histogram', 'CPU submit vs GPU time split', 'thermal state', 'draw/state-change counts'],
     ['capture with AGI/Perfetto or vendor profiler on a real device',
      'classify bandwidth vs ALU vs overdraw before changing code',
      'compare baseline/candidate interleaved on the same device']),
    ('memory-leak', ('内存泄漏', 'memory leak', 'fd 泄漏', 'fd leak', '显存增长', 'oom', '内存增长'),
     ['FD count samples', 'GPU memory samples', 'resource create/delete balance per generation'],
     ['sample /proc/self/fd over lifecycle cycles', 'audit RAII ownership per Engine/context generation',
      'check fence retirement of retired resources']),
    ('visual-artifact', ('画面错误', '闪烁', 'flicker', '撕裂', 'tearing', '颜色不对', 'color wrong', 'z-fighting', '深度冲突'),
     ['golden frame readback', 'attachment load/store actions', 'precision declarations'],
     ['read back the suspect pass in isolation', 'check invalidate only on proven-dead attachments',
      'verify sRGB/linear handling and precision error bounds']),
    ('async-resource', ('迟到回调', '异步资源', 'late callback', 'stale callback', '竞态', 'race condition', '取消后'),
     ['request/session/context/drawable generations', 'callback ordering log', 'fence retirement events'],
     ['tag every async completion with generations and drop stale ones',
      'retire old resources only after fence signals', 'keep last-good frame on bad asset/cache']),
    ('camera-video', ('相机', 'camera', '视频', 'video', '编码', 'encoder', 'pts', '背压', 'backpressure'),
     ['Camera2/decoder logs', 'PTS/EOS timeline', 'output MP4 readback', 'external texture generation'],
     ['verify GL_TEXTURE_EXTERNAL_OES ownership', 'check backpressure and EOS handling',
      'read back both preview and encoded outputs']),
    ('text-glyph', ('文字模糊', '字形', 'glyph', '字体', 'text blur', 'atlas 溢出'),
     ['atlas occupancy/eviction log', 'distance-field readback', 'font version + licence'],
     ['check mip/LOD policy for glyph atlas', 'verify linear (non-sRGB) SDF storage',
      'keep 2D fallback for missing glyphs']),
    ('picking', ('拾取', 'picking', '点击不准', 'hit test', '命中错误'),
     ['pick id readback', 'viewport/coordinate transform', 'async readback cancellation'],
     ['compare pick target with presented frame', 'verify resize/coordinate mapping',
      'cancel stale readbacks on scene change']),
]


def diagnose(index, routed, task, project_root=None, project_manifest=None):
    normalized = _normalize(task)
    faults = [{'fault_class': name, 'matched': [kw for kw in keywords if _normalize(kw) in normalized],
               'needed_evidence': evidence, 'next_probes': probes}
              for name, keywords, evidence, probes in FAULT_TAXONOMY
              if any(_normalize(kw) in normalized for kw in keywords)]
    if 'g06' in routed['scenarios'] and any(f['fault_class'] == 'black-screen' for f in faults):
        faults.insert(0, {
            'fault_class': 'filament-frame-recovery', 'matched': ['g06', 'black-screen'],
            'needed_evidence': ['Filament version and actual Engine backend',
                                'PID, modelGeneration and surfaceGeneration',
                                'beginFrame result, skipFrame hint if available, endFrame timestamp',
                                'matched actual-present timestamp, GPU wait trace and frame ROI'],
            'next_probes': [
                'Align SwapChain destroy/create and first frame by generation. Reject stale callbacks.',
                'Separate skipped or unsubmitted frames from a submitted black image using ROI and present IDs.',
                'Attribute GPU waiting only with a matching fence or GPU timeline. Keep unknowns explicit.',
                'Restore the last valid model on a live SwapChain and recheck the first frame.',
                'python tools/gles.py verify G06 --strict --evidence <dir> --project-root <checkout>',
            ],
        })
    project = project_identity(project_root)
    context = None
    context_status = 'NOT_REQUESTED'
    if project_root is not None and project_manifest is not None:
        module, error = _import_sibling('project_context')
        if module is None:
            context_status = f'ENV_BLOCKED: {error}'
        else:
            try:
                manifest = json.loads(Path(project_manifest).read_text(encoding='utf-8'))
                context = module.describe(Path(project_root), manifest)
                context_status = 'PROJECT_CONTEXT_CAPTURED'
            except Exception as error:
                context_status = f'INSUFFICIENT_EVIDENCE: {error}'
    elif project_root is not None:
        context_status = ('INSUFFICIENT_EVIDENCE: pass --project-manifest (project_context schema) '
                          'for a source snapshot; git identity only')
    status = 'TOOL_OK' if (faults or routed['scenarios'] or routed['cards']) else 'INSUFFICIENT_EVIDENCE'
    return {'status': status, 'fault_classes': faults,
            'scenarios': routed['scenarios'], 'cards': routed['cards'],
            'needed_evidence': list(dict.fromkeys(
                routed['evidence_needed'] + [e for f in faults for e in f['needed_evidence']])),
            'next_probes': list(dict.fromkeys(p for f in faults for p in f['next_probes'])) or
                           ['record target API/backend/renderer, symptom timeline and a minimal repro first'],
            'project': project, 'project_context_status': context_status,
            'project_context': context, 'runtime_validation': 'NOT_RUN'}


def design(index, routed, task, api='unknown', backend='unknown'):
    constraints = [
        'Target API/backend must be probed at runtime; never assume extension presence from the registry.',
        'Preserve attachment contents unless proven dead (P112-ATTACHMENT); invalidate only after last consumer.',
        'Fragment float precision must be explicit and justified by error bounds (P112-PRECISION).',
        'Delete GL objects only with a live compatible context of the same generation (P112-DELETE).',
    ]
    if api == 'unknown':
        constraints.append('API version unknown: design to the GLES 3.0 baseline and gate 3.1/3.2 features behind capability probes.')
    elif api == '3.0':
        constraints.append('GLES 3.0: no compute/SSBO/geometry shaders; use transform feedback or fragment passes instead.')
    elif api == '3.1':
        constraints.append('GLES 3.1: compute/SSBO available; geometry shaders still require 3.2.')
    if backend in ('angle', 'software', 'emulator'):
        constraints.append(f'Backend {backend}: functional validation only; bandwidth/fill-rate claims need a real device (GLES-BACKEND-SCOPE).')
    resources = []
    for key in routed['scenarios']:
        row = index['scenarios'][key]
        resources.append({'scenario': key, 'manual': row['required_refs'],
                          'evidence_needed': row['evidence_needed']})
    fallbacks = [
        'Keep the last-good frame/resource when a replacement fails validation (bad asset, stale cache, budget).',
        'Feature-gate every extension path with a core-only fallback of equivalent visible output.',
        'On context loss: drop stale names, rebuild from the CPU-side registry, verify the first frame.',
    ]
    if routed['strategies']:
        fallbacks.append('Optimization strategies keep the baseline path until device evidence passes the advisor gates.')
    status = 'TOOL_OK' if (routed['scenarios'] or routed['cards'] or routed['strategies']) else 'INSUFFICIENT_EVIDENCE'
    return {'status': status, 'target': {'api': api, 'backend': backend},
            'capability_constraints': constraints,
            'resource_dependencies': resources,
            'cards': routed['card_details'],
            'strategies': routed['strategies'],
            'fallback': fallbacks,
            'capability_probes_needed': ['GL_VERSION / GL_RENDERER / GL_VENDOR on target',
                                         'glGetStringi(GL_EXTENSIONS) exact names',
                                         'relevant GL_MAX_* limits for the design'],
            'runtime_validation': 'NOT_RUN'}


# --------------------------------------------------------------------------
# optimize / experience (wire existing Decision/Experiment/Advisor modules)
# --------------------------------------------------------------------------

def optimize(index, routed, task, *, api='unknown', backend='unknown', request_path=None,
             advisor_input_path=None, labels=(), extensions=(), entrypoints=(), objective='frame_time'):
    result = {'status': 'INSUFFICIENT_EVIDENCE', 'strategies': routed['strategies'],
              'experiments': {}, 'decision': None, 'advisor': None,
              'needed_inputs': [], 'runtime_validation': 'NOT_RUN',
              'note': 'No automatic renderer mutation; production selection stays baseline until device evidence passes.'}
    experiments, error = _import_sibling('optimization_experiments')
    if experiments is None:
        result.update(status='ENV_BLOCKED', error=error)
        return result
    for strategy in routed['strategies'] or list(index['strategy_ids']):
        experiment = experiments.STRATEGY_EXPERIMENTS.get(strategy)
        if experiment:
            result['experiments'][strategy] = experiments.resolve(experiment)

    decision_module, error = _import_sibling('gpu_decision_v111')
    if decision_module is None:
        result.update(status='ENV_BLOCKED', error=error)
        return result

    request = None
    if request_path is not None:
        try:
            request = json.loads(Path(request_path).read_text(encoding='utf-8'))
        except (OSError, ValueError) as read_error:
            result.update(status='INSUFFICIENT_EVIDENCE', error=f'cannot read --request: {read_error}')
            return result
    elif routed['strategies'] or labels:
        if api == 'unknown':
            result['needed_inputs'].append('--api (target GLES version) or a full --request JSON')
        else:
            strategy_rows = {row['id']: row for row in
                             json.loads((ROOT / 'references/decision/v111-strategies.json').read_text(encoding='utf-8'))}
            wanted = routed['strategies'] or list(strategy_rows)
            derived_labels = sorted(set(labels) | {label for s in wanted
                                                   for label in strategy_rows.get(s, {}).get('labels', [])})
            from datetime import date
            request = {'schema_version': 1,
                       'target': {'gles': api, 'extensions': sorted(set(extensions)),
                                  'entrypoints': sorted(set(entrypoints)), 'probes': {}},
                       'workload': {'labels': derived_labels},
                       'objective': {objective: 1.0},
                       'as_of': date.today().isoformat(),
                       'allowed_actions': ['analyze', 'propose']}
            if not entrypoints:
                result['needed_inputs'].append(
                    '--entrypoints actually present on target (Decision blocks strategies whose entrypoints are undeclared)')
            if not extensions:
                result['needed_inputs'].append('--extensions actually advertised on target, if any strategy needs one')
    else:
        result['needed_inputs'].extend(['a strategy name/alias or --labels describing the workload',
                                        '--api (target GLES version) or a full --request JSON'])

    if request is not None:
        try:
            result['decision'] = decision_module.decide(request)
            result['status'] = 'TOOL_OK'
        except Exception as decide_error:
            result.update(status='INSUFFICIENT_EVIDENCE', error=f'Decision rejected input: {decide_error}')

    if advisor_input_path is not None:
        advisor, error = _import_sibling('optimization_advisor')
        if advisor is None:
            result.update(status='ENV_BLOCKED', error=error)
            return result
        try:
            payload = json.loads(Path(advisor_input_path).read_text(encoding='utf-8'))
            result['advisor'] = advisor.advise(payload, Path(advisor_input_path).resolve().parent)
            result['status'] = 'TOOL_OK'
        except Exception as advise_error:
            result.update(status='INSUFFICIENT_EVIDENCE', error=f'Advisor rejected input: {advise_error}')
    return result


def experience(index, routed, task, *, store=None, evidence_dir=None, strategy=None, limit=20):
    """Real query over experience data: the governed sqlite store when given,
    otherwise the bundled v111 case registry. Filters by strategy/label/task."""
    wanted_strategy = strategy or (routed['strategies'][0] if len(routed['strategies']) == 1 else None)
    if store is not None:
        if evidence_dir is None:
            return {'status': 'INSUFFICIENT_EVIDENCE', 'cases': [],
                    'needed_inputs': ['--evidence-dir (receipt root) is required with --store'],
                    'runtime_validation': 'NOT_RUN'}
        module, error = _import_sibling('experience_cases')
        if module is None:
            return {'status': 'ENV_BLOCKED', 'cases': [], 'error': error, 'runtime_validation': 'NOT_RUN'}
        try:
            import sqlite3
            db = sqlite3.connect(Path(store).resolve(strict=True).as_uri() + '?mode=ro', uri=True)
            db.row_factory = sqlite3.Row
            try:
                module.validate_history(db)
                rows = module.query(db, Path(evidence_dir), strategy=wanted_strategy)
                rows = [row for row in rows if row['effective_state'] in {'CANDIDATE', 'REPRODUCED_SOFTWARE'}]
            finally:
                db.close()
        except Exception as query_error:
            return {'status': 'INSUFFICIENT_EVIDENCE', 'cases': [],
                    'error': f'experience store query failed: {query_error}', 'runtime_validation': 'NOT_RUN'}
        return {'status': 'TOOL_OK' if rows else 'NO_MATCHES', 'source': 'experience_store',
                'store': str(store), 'filter': {'strategy': wanted_strategy},
                'cases': rows[:limit], 'count': len(rows), 'runtime_validation': 'NOT_RUN'}

    cases_path = ROOT / 'references/experience/v111-cases.json'
    if not cases_path.is_file():
        return {'status': 'ENV_BLOCKED', 'cases': [],
                'error': 'bundled experience registry missing from this install profile',
                'runtime_validation': 'NOT_RUN'}
    rows = json.loads(cases_path.read_text(encoding='utf-8'))
    normalized = _normalize(task)
    selected = []
    for row in rows:
        if wanted_strategy and row.get('strategy') != wanted_strategy:
            continue
        if routed['strategies'] and row.get('strategy') not in routed['strategies']:
            continue
        if normalized and not routed['strategies']:
            haystack = _normalize(' '.join([row.get('id', ''), row.get('strategy', ''),
                                            *row.get('labels', []), row.get('profile') or '']))
            if not any(token in haystack for token in normalized.split() if len(token) > 2):
                continue
        selected.append(row)
    return {'status': 'TOOL_OK' if selected else 'NO_MATCHES', 'source': 'bundled_registry',
            'registry': 'references/experience/v111-cases.json',
            'filter': {'strategy': wanted_strategy, 'strategies': routed['strategies']},
            'cases': selected[:limit], 'count': len(selected),
            'note': 'Bundled cases are reference evidence; governed store cases need --store + --evidence-dir.',
            'runtime_validation': 'NOT_RUN'}


# --------------------------------------------------------------------------
# doctor
# --------------------------------------------------------------------------

def doctor(index, *, install_dir=None, project_root=None, evidence_dir=None):
    root = Path(install_dir).expanduser() if install_dir else ROOT
    manifest = validate_install_manifest(root)
    if install_dir is not None and root.resolve() != ROOT and manifest['status'] == 'NO_MANIFEST_SOURCE_TREE':
        manifest['status'] = 'INSTALL_MISMATCH'
        manifest['error'] = 'explicit install directory has no package manifest'
    modules = {}
    for name in ('gpu_decision_v111', 'optimization_advisor', 'optimization_experiments',
                 'experience_cases', 'advisor_evidence', 'project_context', 'closure_criteria'):
        module, error = _import_sibling(name)
        modules[name] = 'IMPORTABLE' if module is not None else f'UNAVAILABLE: {error}'
    tools = {}
    for name in ('adb', 'java', 'gradle', 'git', 'glslangValidator'):
        tools[name] = shutil.which(name)
    sdk_root = os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT')
    sdk = {'env': 'ANDROID_HOME/ANDROID_SDK_ROOT', 'path': sdk_root,
           'exists': bool(sdk_root and Path(sdk_root).is_dir()),
           'platform_tools_adb': bool(sdk_root and (Path(sdk_root) / 'platform-tools' / ('adb.exe' if os.name == 'nt' else 'adb')).is_file())}
    cards = sorted((ROOT / 'references/cards').glob('[0-9][0-9]-*.md'))
    python_ok = sys.version_info >= (3, 10)
    gaps = []
    if not python_ok:
        gaps.append('Python 3.10+ required')
    if manifest['status'] == 'INSTALL_MISMATCH':
        gaps.append('install manifest mismatch (see install.error)')
    if not tools['adb'] and not sdk['platform_tools_adb']:
        gaps.append('adb/Android SDK not found: device replay/verify unavailable (ENV_BLOCKED for those paths)')
    if not tools['gradle']:
        gaps.append('gradle not on PATH: G04 replay needs --gradle with an installed executable')
    if not tools['glslangValidator']:
        gaps.append('glslangValidator not found: shader compile validation NOT_RUN (static checks still available)')
    status = 'TOOL_OK' if python_ok and manifest['status'] in {'INSTALL_VERIFIED', 'NO_MANIFEST_SOURCE_TREE'} else 'ENV_BLOCKED'
    return {'status': status,
            'python': {'version': platform.python_version(), 'executable': sys.executable,
                       'ok': python_ok, 'dont_write_bytecode': sys.dont_write_bytecode},
            'platform': {'system': platform.system(), 'machine': platform.machine()},
            'install': manifest,
            'install_profile': install_profile(root) if install_dir else install_profile(),
            'index': {'scenarios': len(index['scenarios']), 'work_orders': len(index.get('work_orders', {})),
                      'strategies': len(index.get('strategy_ids', ())), 'cards_indexed': len(index.get('cards', {})),
                      'card_files': len(cards), 'rules': len(index['rules'])},
            'modules': modules,
            'tools_on_path': {name: path is not None for name, path in tools.items()},
            'tool_paths': tools,
            'android_sdk': sdk,
            'capability_gaps': gaps,
            'paths': paths_report(project_root, evidence_dir),
            'runtime_validation': 'NOT_RUN'}


# --------------------------------------------------------------------------
# verify: registered verifiers only, fixed argv, no arbitrary shell
# --------------------------------------------------------------------------

def _registered(index, kind):
    return {scenario[kind] for scenario in index['scenarios'].values() if kind in scenario}


def run_registered(index, routed, kind, argv_tail):
    """Execute only an index-registered verifier/replayer with fixed argv."""
    registered = _registered(index, kind)
    target = routed.get(f'registered_{kind}')
    if len(routed['scenarios']) != 1 or not target:
        return {'status': 'REFUSED_AMBIGUOUS_OR_UNREGISTERED', 'executed': False,
                'scenarios': routed['scenarios'],
                'explanation': 'Auto-execution requires exactly one routed scenario with a '
                               f'registered {kind}; unknown or ambiguous tasks are never executed. '
                               f'Registered {kind}s: {sorted(registered)}',
                'runtime_validation': 'NOT_RUN'}, 2
    if target not in registered:
        return {'status': 'REFUSED_NOT_ALLOWLISTED', 'executed': False,
                'explanation': f'{target} is not in the index allowlist'}, 2
    path = _inside_root(target)
    if path is None or not path.is_file():
        return {'status': 'ENV_BLOCKED', 'executed': False,
                'explanation': f'registered {kind} missing from this install: {target}'}, 3
    argv = [sys.executable, str(path), *argv_tail]
    proc = subprocess.run(argv, capture_output=True, encoding='utf-8', errors='replace', timeout=1800, env=_child_env())
    facts = {}
    if target.endswith(('/verify-g04.py', '/replay-g04.py', '/engine_evidence.py')):
        if proc.returncode == 0:
            report = json.loads(proc.stdout)
            facts = {key: report[key] for key in ('scope', 'verification_level', 'event_locations',
                                                   'source_head', 'source_tree', 'fallbacks', 'source_commit',
                                                   'grade', 'adapter', 'api', 'recoveries') if key in report}
        else:
            facts['reason'] = proc.stderr.strip()[-1500:]
    return {**facts, 'status': 'VERIFY_PASS' if proc.returncode == 0 else 'VERIFY_FAIL',
            'executed': True, 'registered_path': target, 'argv': argv,
            'exit_code': proc.returncode,
            'stdout_tail': proc.stdout[-4000:], 'stderr_tail': proc.stderr[-4000:],
            'runtime_validation': 'EXECUTED_REGISTERED_VERIFIER'}, proc.returncode


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    index = load_index()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=list(index['modes']))
    parser.add_argument('task', nargs='*', default=[],
                        help='task text (zh/en, compound allowed), e.g. route G04 壁纸')
    parser.add_argument('--api', choices=['unknown', *API_VERSIONS], default='unknown')
    parser.add_argument('--backend', choices=['unknown', 'native', 'angle', 'software', 'emulator'],
                        default='unknown')
    parser.add_argument('--project-root', type=Path, help='target project directory (not the skill install dir)')
    parser.add_argument('--evidence-dir', type=Path, help='evidence directory (inputs/outputs live here)')
    parser.add_argument('--install-dir', type=Path, help='doctor: validate this install dir instead of the running one')
    parser.add_argument('--project-manifest', type=Path, help='diagnose: project_context manifest JSON')
    parser.add_argument('--strict', action='store_true', help='require G04 provenance or G06 lifecycle evidence')
    parser.add_argument('--evidence', type=Path, help='verify: evidence dir for the registered verifier')
    parser.add_argument('--symbol', action='append', default=[], help='check: exact gl*/GL_* symbol (repeatable)')
    parser.add_argument('--extension', action='append', default=[], help='check: exact GL_* extension (repeatable)')
    parser.add_argument('--shader-file', type=Path, help='check: GLSL ES shader source file (static checks)')
    parser.add_argument('--shader-stage', choices=['vertex', 'fragment', 'compute', 'geometry'],
                        default='fragment')
    parser.add_argument('--replay-out', type=Path, help='verify: new evidence dir for the registered replayer')
    parser.add_argument('--serial', help='verify replay: adb device serial')
    parser.add_argument('--gradle', default='gradle')
    parser.add_argument('--request', type=Path, help='optimize: gpu_decision request JSON')
    parser.add_argument('--advisor-input', type=Path, help='optimize: optimization_advisor input JSON')
    parser.add_argument('--labels', default='', help='optimize: comma-separated workload labels')
    parser.add_argument('--extensions', default='', help='optimize: comma-separated advertised extensions')
    parser.add_argument('--entrypoints', default='', help='optimize: comma-separated present entrypoints')
    parser.add_argument('--objective', default='frame_time',
                        choices=['frame_time', 'bandwidth', 'memory', 'quality', 'power', 'startup'])
    parser.add_argument('--store', type=Path, help='experience: governed experience sqlite store')
    parser.add_argument('--strategy', help='experience/optimize: exact strategy id filter')
    parser.add_argument('--limit', type=int, default=20)
    args = parser.parse_args(argv)
    task = ' '.join(args.task)
    result = route(index, args.mode, task, api=args.api, backend=args.backend)
    result['paths'] = paths_report(args.project_root, args.evidence_dir)

    def emit(payload, code=0):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return code

    if result['status'] == 'LAB_ONLY' and args.mode != 'doctor':
        result['message'] = ('This feature ships only in the Lab profile; current install profile is '
                             f"{result['install_profile']}. Follow lab_only[].route_refs or use a Lab/source install.")
        return emit(result, 3)

    if args.strict and (args.mode != 'verify' or not args.evidence or result.get('scenarios') not in (['g04'], ['g06'])):
        parser.error('--strict requires verify G04 or G06 with --evidence')
    if args.mode == 'verify' and (args.evidence or args.replay_out):
        if args.evidence and args.replay_out:
            result.update(status='REFUSED_CONFLICTING_INPUT', executed=False,
                          explanation='--evidence (verify existing) and --replay-out (capture new) are separate runs')
            return emit(result, 2)
        project = args.project_root.resolve() if args.project_root else ROOT
        if install_profile() != 'source':
            if not args.project_root or project.is_relative_to(ROOT):
                result.update(status='ENV_BLOCKED', executed=False,
                              explanation='Installed verification requires --project-root pointing to the original source checkout.')
                return emit(result, 3)
            if args.replay_out and args.replay_out.resolve().is_relative_to(ROOT):
                result.update(status='REFUSED_INSTALL_OUTPUT', executed=False,
                              explanation='Replay evidence must be outside the installed skill.')
                return emit(result, 2)
        if args.replay_out:
            if not args.serial:
                result.update(status='INSUFFICIENT_EVIDENCE', executed=False,
                              explanation='--replay-out requires --serial (adb device serial)')
                return emit(result, 2)
            gradle = shutil.which(args.gradle) if os.sep not in args.gradle else (
                args.gradle if Path(args.gradle).is_file() else None)
            if not gradle:
                result.update(status='ENV_BLOCKED', executed=False,
                              explanation='Gradle not found; pass --gradle with an installed executable')
                return emit(result, 3)
            outcome, code = run_registered(index, result, 'replayer',
                                           [str(project), str(args.replay_out.resolve()), args.serial, gradle])
        else:
            params = ['--strict'] if args.strict else []
            if result.get('scenarios') == ['g06']:
                params.extend(['g06-emulator', str(args.evidence.resolve()), '--project-root', str(project)])
            else:
                params.extend([str(project), str(args.evidence.resolve())])
            outcome, code = run_registered(index, result, 'verifier', params)
        result.update(outcome)
        return emit(result, code)

    if args.mode == 'check':
        checks = {}
        try:
            if args.symbol:
                checks['symbol_checks'] = [check_symbol(s, args.api) for s in args.symbol]
                checks['symbol_check'] = checks['symbol_checks'][0]
            if args.extension:
                checks['extension_checks'] = [check_extension(e, args.api) for e in args.extension]
            if args.shader_file:
                source = args.shader_file.read_text(encoding='utf-8')
                checks['shader_check'] = check_shader(source, args.shader_stage, args.api)
        except (ValueError, OSError) as error:
            result.update(status='INSUFFICIENT_EVIDENCE', error=str(error))
            return emit(result, 2)
        result.update(checks)
        if checks:
            bad = any(c['status'] in ('NOT_AVAILABLE_IN_CORE', 'UNKNOWN_EXTENSION', 'NOT_APPLICABLE_TO_TARGET')
                      for c in checks.get('symbol_checks', []) + checks.get('extension_checks', []))
            shader_bad = checks.get('shader_check', {}).get('status') == 'STATIC_ISSUES'
            result['status'] = 'ISSUES_FOUND' if (bad or shader_bad) else 'TOOL_OK'
        elif result['status'] == 'NO_MATCH':
            result['status'] = 'INSUFFICIENT_EVIDENCE'
            result['needed_inputs'] = ['--symbol, --extension or --shader-file to check, or a routable task']
        else:
            result['status'] = 'ROUTE_OK'
        result['runtime_validation'] = 'NOT_RUN'
        return emit(result, 1 if result['status'] == 'ISSUES_FOUND' else 0)

    if args.mode == 'diagnose':
        result['diagnosis'] = diagnose(index, result, task, args.project_root, args.project_manifest)
        result['status'] = result['diagnosis']['status']
        return emit(result)
    if args.mode == 'design':
        result['design'] = design(index, result, task, args.api, args.backend)
        result['status'] = result['design']['status']
        return emit(result)
    if args.mode == 'optimize':
        split = lambda value: [v.strip() for v in value.split(',') if v.strip()]
        if args.strategy and args.strategy in index['strategy_ids'] and args.strategy not in result['strategies']:
            result['strategies'].append(args.strategy)
        result['optimization'] = optimize(
            index, result, task, api=args.api, backend=args.backend,
            request_path=args.request, advisor_input_path=args.advisor_input,
            labels=split(args.labels), extensions=split(args.extensions),
            entrypoints=split(args.entrypoints), objective=args.objective)
        result['status'] = result['optimization']['status']
        return emit(result, 3 if result['status'] == 'ENV_BLOCKED' else 0)
    if args.mode == 'experience':
        result['experience'] = experience(index, result, task, store=args.store,
                                          evidence_dir=args.evidence_dir,
                                          strategy=args.strategy, limit=args.limit)
        result['status'] = result['experience']['status']
        return emit(result, 3 if result['status'] == 'ENV_BLOCKED' else 0)
    if args.mode == 'doctor':
        result['doctor'] = doctor(index, install_dir=args.install_dir,
                                  project_root=args.project_root, evidence_dir=args.evidence_dir)
        result['status'] = result['doctor']['status']
        result['tools_on_path'] = result['doctor']['tools_on_path']
        return emit(result, 3 if result['status'] == 'ENV_BLOCKED' else 0)
    if args.mode == 'verify':
        # No evidence/replay requested: report registration state, never execute.
        if len(result['scenarios']) == 1 and result['registered_verifier']:
            result['status'] = 'ROUTE_OK'
            result['next_step'] = 'Pass --evidence <dir> to run the registered verifier.'
            if result['registered_replayer']:
                result['next_step'] += ' Use --serial + --replay-out to capture.'
        elif len(result['scenarios']) > 1:
            result['status'] = 'REFUSED_AMBIGUOUS_OR_UNREGISTERED'
            result['explanation'] = 'Multiple scenarios routed; name exactly one registered scenario to verify.'
        else:
            result['status'] = 'INSUFFICIENT_EVIDENCE'
        result['executed'] = False
        result['runtime_validation'] = 'NOT_RUN'
        return emit(result)
    return emit(result)


if __name__ == '__main__':
    raise SystemExit(main())
