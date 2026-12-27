"""F02/F03 closure tests for tools/gles.py: multi-intent routing over all
31 cards / G01-G08 / B01-B20 / 6 strategies, real check/diagnose/design/
optimize/experience/doctor behaviour, registered-only verify, project vs
install vs evidence paths, manifest validation, and no bytecode writes into
the install tree."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

from gles import (ROOT, check_extension, check_shader, check_symbol, diagnose,
                  design, doctor, experience, load_index, main, optimize,
                  paths_report, project_identity, route, validate_install_manifest)


def run_cli(*arguments, cwd=None, env_extra=None):
    env = dict(os.environ)
    env.pop('PYTHONDONTWRITEBYTECODE', None)
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run([sys.executable, str(ROOT / 'tools/gles.py'), *arguments],
                          capture_output=True, text=True, cwd=cwd or ROOT, env=env, timeout=120)
    return proc.returncode, json.loads(proc.stdout) if proc.stdout.strip() else {}, proc.stderr


class RoutingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = load_index()

    def test_explicit_id_and_alias_both_match(self):
        result = route(self.index, 'route', 'G04 壁纸')
        self.assertEqual(result['status'], 'ROUTE_OK')
        self.assertEqual(result['scenarios'], ['g04', 'g01'])
        vias = {(m['id'], m['via']) for m in result['matches']}
        self.assertIn(('g04', 'explicit_id'), vias)
        self.assertIn(('g01', 'alias'), vias)

    def test_every_card_routable_by_id_slug_and_alias(self):
        self.assertEqual(len(self.index['cards']), 31)
        for card_id, row in self.index['cards'].items():
            for probe in (f'card {card_id}', f'卡片{card_id}', row['slug'], row['aliases'][0]):
                with self.subTest(card=card_id, probe=probe):
                    self.assertIn(card_id, route(self.index, 'route', probe)['cards'])

    def test_every_scenario_work_order_strategy_routable(self):
        for scenario_id, row in self.index['scenarios'].items():
            for probe in (scenario_id.upper(), row['aliases'][0]):
                with self.subTest(scenario=scenario_id, probe=probe):
                    self.assertIn(scenario_id, route(self.index, 'route', probe)['scenarios'])
        self.assertEqual(len(self.index['work_orders']), 20)
        for order_id, row in self.index['work_orders'].items():
            for probe in (order_id.upper(), row['aliases'][0]):
                with self.subTest(work_order=order_id, probe=probe):
                    result = route(self.index, 'route', probe)
                    self.assertIn(order_id, result['work_orders'])
                    for linked in row['scenarios']:
                        self.assertIn(linked, result['scenarios'])
        self.assertEqual(len(self.index['strategy_ids']), 6)
        for strategy_id, row in self.index['strategies'].items():
            for probe in (strategy_id, strategy_id.replace('-', ' '), row['aliases'][0]):
                with self.subTest(strategy=strategy_id, probe=probe):
                    self.assertIn(strategy_id, route(self.index, 'route', probe)['strategies'])

    def test_compound_chinese_english_multi_intent(self):
        result = route(self.index, 'route', 'G04 壁纸 MSAA 后处理 discard-dead-attachment B17 card 08')
        self.assertTrue({'g04', 'g01', 'g02'} <= set(result['scenarios']))
        self.assertEqual(result['strategies'], ['discard-dead-attachment'])
        self.assertTrue({'08', '10', '23'} <= set(result['cards']))
        self.assertIn('b17', result['work_orders'])
        self.assertIn('GLES-BACKEND-SCOPE', result['rule_ids'])

    def test_rule_and_tool_discovery(self):
        result = route(self.index, 'diagnose', 'Mali PLS 规则 经验库')
        self.assertIn('GLES-MALI-PLS', result['rule_ids'])
        tools = {tool['id']: tool for tool in result['tools']}
        self.assertEqual(tools['experience-cases']['via'], 'alias')
        self.assertTrue(tools['experience-cases']['present_in_install'])

    def test_no_match_offers_discovery(self):
        result = route(self.index, 'route', 'unregistered-provider-case')
        self.assertEqual(result['status'], 'NO_MATCH')
        self.assertEqual(result['scenarios'], [])
        self.assertEqual(len(result['discovery']['cards']), 31)
        self.assertIsNone(result['registered_verifier'])


class CheckTest(unittest.TestCase):
    def test_symbol_legality(self):
        self.assertEqual(check_symbol('glVertexAttribPointer', '3.0')['status'], 'CORE')
        self.assertEqual(check_symbol('glDispatchCompute', '3.0')['status'], 'NOT_AVAILABLE_IN_CORE')
        self.assertEqual(check_symbol('glDispatchCompute', '3.1')['status'], 'CORE')
        self.assertEqual(check_symbol('glVertex3f', '3.0')['status'], 'NOT_AVAILABLE_IN_CORE')
        self.assertEqual(check_symbol('glVertexAttribPointer', 'unknown')['status'], 'TARGET_REQUIRED')
        with self.assertRaises(ValueError):
            check_symbol('glVertex*', '3.0')

    def test_extension_legality(self):
        result = check_extension('GL_EXT_shader_framebuffer_fetch', '3.0')
        self.assertEqual(result['status'], 'REGISTRY_APPLICABLE_RUNTIME_CHECK_REQUIRED')
        self.assertEqual(result['runtime_validation'], 'NOT_RUN')
        self.assertEqual(check_extension('GL_EXT_no_such_extension_xyz', '3.0')['status'],
                         'UNKNOWN_EXTENSION')

    def test_shader_static_ok_and_issues(self):
        good = '#version 300 es\nprecision highp float;\nout vec4 c;\nvoid main() { c = vec4(1.0); }\n'
        self.assertEqual(check_shader(good, 'fragment', '3.0')['status'], 'STATIC_OK')
        bad = '#version 300 es\nvoid main() { gl_FragColor = texture2D(s, uv); }\n'
        result = check_shader(bad, 'fragment', '3.0')
        self.assertEqual(result['status'], 'STATIC_ISSUES')
        codes = {issue['code'] for issue in result['issues']}
        self.assertIn('FORBIDDEN_CONSTRUCT', codes)
        self.assertIn('MISSING_FRAGMENT_FLOAT_PRECISION', codes)
        self.assertEqual(result['runtime_validation'], 'NOT_RUN')

    def test_shader_version_rules(self):
        desktop = '#version 450 core\nvoid main() {}\n'
        codes = {i['code'] for i in check_shader(desktop, 'vertex', '3.2')['issues']}
        self.assertIn('DESKTOP_GLSL_VERSION', codes)
        too_new = '#version 320 es\nprecision highp float;\nout vec4 c;\nvoid main() { c = vec4(1.0); }\n'
        codes = {i['code'] for i in check_shader(too_new, 'fragment', '3.0')['issues']}
        self.assertIn('VERSION_EXCEEDS_TARGET_API', codes)
        compute = '#version 300 es\nlayout(local_size_x = 8) in;\nvoid main() {}\n'
        codes = {i['code'] for i in check_shader(compute, 'compute', '3.1')['issues']}
        self.assertIn('COMPUTE_REQUIRES_310_ES', codes)


class ModeSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = load_index()

    def test_diagnose_classifies_and_lists_probes(self):
        task = 'Filament 前后台切换后偶发黑帧'
        filament = diagnose(self.index, route(self.index, 'diagnose', task), task)
        self.assertEqual(filament['fault_classes'][0]['fault_class'], 'filament-frame-recovery')
        self.assertEqual(filament['runtime_validation'], 'NOT_RUN')
        self.assertTrue(any('actual-present' in item for item in filament['needed_evidence']))
        routed = route(self.index, 'diagnose', '异步资源切换，迟到回调')
        result = diagnose(self.index, routed, '异步资源切换，迟到回调')
        self.assertEqual(result['status'], 'TOOL_OK')
        self.assertIn('async-resource', [f['fault_class'] for f in result['fault_classes']])
        self.assertTrue(result['needed_evidence'] and result['next_probes'])
        vague = diagnose(self.index, route(self.index, 'diagnose', 'something odd'), 'something odd')
        self.assertEqual(vague['status'], 'INSUFFICIENT_EVIDENCE')

    def test_design_structured_advice(self):
        routed = route(self.index, 'design', 'Unity URP 玻璃水体')
        result = design(self.index, routed, 'Unity URP 玻璃水体', api='3.0', backend='angle')
        self.assertEqual(result['status'], 'TOOL_OK')
        self.assertTrue(result['capability_constraints'])
        self.assertTrue(result['resource_dependencies'])
        self.assertTrue(result['fallback'])
        self.assertTrue(any('3.0' in c for c in result['capability_constraints']))

    def test_optimize_wires_decision_and_experiments(self):
        routed = route(self.index, 'optimize', 'discard-dead-attachment')
        result = optimize(self.index, routed, 'discard-dead-attachment', api='3.0',
                          entrypoints=['glInvalidateFramebuffer'])
        self.assertEqual(result['status'], 'TOOL_OK')
        self.assertIn('discard-dead-attachment', result['experiments'])
        candidates = {c['strategy']: c['status'] for c in result['decision']['candidates']}
        self.assertIn('discard-dead-attachment', candidates)
        bare = optimize(self.index, route(self.index, 'optimize', ''), '')
        self.assertEqual(bare['status'], 'INSUFFICIENT_EVIDENCE')
        self.assertTrue(bare['needed_inputs'])
        self.assertEqual(len(bare['experiments']), 6)

    def test_experience_queries_bundled_registry(self):
        routed = route(self.index, 'experience', 'framebuffer fetch')
        result = experience(self.index, routed, 'framebuffer fetch')
        self.assertEqual(result['status'], 'TOOL_OK')
        self.assertGreaterEqual(result['count'], 1)
        self.assertTrue(all(c['strategy'] == 'coherent-framebuffer-fetch' for c in result['cases']))
        none = experience(self.index, route(self.index, 'experience', 'zzz-no-such-case'), 'zzz-no-such-case')
        self.assertEqual(none['status'], 'NO_MATCHES')

    def test_doctor_reports_real_environment(self):
        result = doctor(self.index)
        self.assertIn(result['status'], ('TOOL_OK', 'ENV_BLOCKED'))
        self.assertEqual(result['index']['cards_indexed'], 31)
        self.assertEqual(result['index']['card_files'], 31)
        self.assertTrue(result['python']['dont_write_bytecode'])
        self.assertIn('adb', result['tools_on_path'])
        self.assertEqual(result['modules']['gpu_decision_v111'], 'IMPORTABLE')


class VerifyGuardTest(unittest.TestCase):
    def test_unknown_verify_refuses_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, payload, _ = run_cli('verify', 'unregistered-provider-case',
                                       '--evidence', tmp)
            self.assertEqual(code, 2)
            self.assertEqual(payload['status'], 'REFUSED_AMBIGUOUS_OR_UNREGISTERED')
            self.assertFalse(payload['executed'])

    def test_ambiguous_verify_refuses_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, payload, _ = run_cli('verify', 'G04', '壁纸', '--evidence', tmp)
            self.assertEqual(code, 2)
            self.assertFalse(payload['executed'])
            self.assertEqual(payload['scenarios'], ['g04', 'g01'])

    def test_registered_verify_runs_and_reports_actual_result(self):
        # Empty evidence dir: the registered G04 verifier must actually run
        # and fail on missing evidence, with its real exit code surfaced.
        with tempfile.TemporaryDirectory() as tmp:
            code, payload, _ = run_cli('verify', 'G04', '--evidence', tmp)
            self.assertTrue(payload['executed'])
            self.assertEqual(payload['registered_path'],
                             'examples/android_cases/resource-switch/verify-g04.py')
            self.assertNotEqual(code, 0)
            self.assertEqual(payload['status'], 'VERIFY_FAIL')
            self.assertEqual(payload['exit_code'], code)


class PathAndInstallTest(unittest.TestCase):
    def test_project_root_git_and_non_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / 'plain'
            plain.mkdir()
            self.assertEqual(project_identity(plain)['git']['status'], 'NOT_A_GIT_REPO')
            repo = Path(tmp) / 'repo'
            repo.mkdir()
            env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t',
                       GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@t')
            subprocess.run(['git', 'init', '-q', str(repo)], check=True, env=env)
            (repo / 'a.txt').write_text('x', encoding='utf-8')
            subprocess.run(['git', '-C', str(repo), 'add', 'a.txt'], check=True, env=env)
            subprocess.run(['git', '-C', str(repo), 'commit', '-qm', 'init'], check=True, env=env)
            identity = project_identity(repo)
            self.assertEqual(identity['git']['status'], 'GIT_REPO')
            self.assertRegex(identity['git']['head'], r'^[0-9a-f]{40}$')
            self.assertTrue(identity['git']['is_toplevel'])
            code, payload, _ = run_cli('diagnose', '壁纸黑屏', '--project-root', str(repo),
                                       '--evidence-dir', tmp)
            self.assertEqual(code, 0)
            self.assertEqual(payload['paths']['project']['git']['status'], 'GIT_REPO')
            self.assertNotEqual(payload['paths']['skill_install_dir'],
                                payload['paths']['project']['project_root'])
            self.assertTrue(payload['paths']['evidence']['exists'])

    def test_install_manifest_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            code, payload, _ = run_cli('doctor', '--install-dir', str(root))
            self.assertEqual((code, payload['status']), (3, 'ENV_BLOCKED'))
            files = {}
            for name, data in (('SKILL.md', b'# skill\n'), ('LICENSE', b'MIT\n'),
                               ('tools/gles.py', b'# cli\n')):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                files[name] = {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
            manifest = {'schema_version': 1, 'candidate': '1.1.5', 'skill_version': '1.1.5',
                        'source_commit': 'a' * 40, 'source_tree': 'b' * 40,
                        'distribution': {'profile': 'engineering', 'version': '1.1.5',
                                         'status': 'DEVELOPMENT_PREVIEW', 'entrypoints': {'route': 'tools/gles.py'},
                                         'source_bytes': sum(row['size'] for row in files.values()),
                                         'source_bytes_budget': 6 * 1024**2}, 'files': files}
            (root / 'skill-package-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            self.assertEqual(validate_install_manifest(root)['status'], 'INSTALL_VERIFIED')
            (root / 'SKILL.md').write_bytes(b'tampered\n')
            result = validate_install_manifest(root)
            self.assertEqual(result['status'], 'INSTALL_MISMATCH')
            self.assertIn('SKILL.md', result['error'])
            code, payload, _ = run_cli('doctor', '--install-dir', str(root))
            self.assertEqual(payload['doctor']['install']['status'], 'INSTALL_MISMATCH')
            self.assertEqual(payload['status'], 'ENV_BLOCKED')
            self.assertEqual(code, 3)
            (root / 'skill-package-manifest.json').write_text('{invalid', encoding='utf-8')
            code, payload, _ = run_cli('doctor', '--install-dir', str(root))
            self.assertEqual((code, payload['status']), (3, 'ENV_BLOCKED'))

    def test_lab_only_message_and_routing(self):
        # Source tree has Lab features; simulate a non-Lab install profile by
        # checking the routing payload contract instead of faking an install.
        result = route(load_index(), 'route', '冻结题集评测')
        self.assertEqual(len(result['lab_only']), 1)
        self.assertTrue(result['lab_only'][0]['route_refs'])
        self.assertIn('Lab', result['lab_only'][0]['message'])

    def test_no_bytecode_written_into_install_tree(self):
        def snapshot():
            return {str(p.relative_to(ROOT)) for p in ROOT.rglob('__pycache__/*') if p.is_file()}
        before = snapshot()
        for arguments in (('route', 'G04', '壁纸'), ('doctor',),
                          ('experience', 'framebuffer', 'fetch'),
                          ('optimize', 'discard-dead-attachment', '--api', '3.0')):
            code, _, stderr = run_cli(*arguments)
            self.assertEqual(code, 0, stderr)
        self.assertEqual(snapshot() - before, set())


class DocumentedCommandsTest(unittest.TestCase):
    def test_documented_commands_keep_key_fields(self):
        code, payload, _ = run_cli('route', 'G04')
        self.assertEqual((code, payload['scenario']), (0, 'g04'))
        code, payload, _ = run_cli('diagnose', '异步资源切换，迟到回调')
        self.assertEqual(payload['scenario'], 'g04')
        self.assertIn('examples/android_cases/resource-switch/README.md', payload['required_refs'])
        code, payload, _ = run_cli('check', '--api', '3.0', '--symbol', 'glVertexAttribPointer')
        self.assertEqual(payload['symbol_check']['status'], 'CORE')
        code, payload, _ = run_cli('verify', 'G04')
        self.assertTrue(payload['registered_replayer'].endswith('replay-g04.py'))
        self.assertFalse(payload['executed'])
        code, payload, _ = run_cli('optimize')
        self.assertIn(payload['status'], ('TOOL_OK', 'INSUFFICIENT_EVIDENCE', 'ENV_BLOCKED'))


if __name__ == '__main__':
    unittest.main()
