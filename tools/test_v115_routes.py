from dataclasses import replace
from pathlib import Path
import re
import unittest

from closure_criteria import Criterion, VerifiedEvidence, compose
from gles import check_symbol, load_index, route


class RouteTest(unittest.TestCase):
    def test_routes_preserve_source_work_orders(self):
        index = load_index()
        self.assertEqual(set(index['scenarios']), {f'g{i:02d}' for i in range(1, 9)})
        plan = Path(__file__).resolve().parents[1] / 'docs/GLES_Rendering_Expert_Skill_v1.1.3_Development_Plan_2026-11-28.md'
        rows = re.findall(r'^\| (B\d\d) [^|]+ \| ([^|]+) \| ([^|]+?) \|$', plan.read_text(encoding='utf-8'), re.M)
        self.assertEqual(len(rows), 20)
        self.assertEqual(set(index['work_orders']), {code.lower() for code, _, _ in rows})
        for code, targets, acceptance in rows:
            with self.subTest(code=code):
                decision = route(index, 'route', code)
                self.assertEqual(decision['scenarios'], [key.lower() for key in re.findall(r'G0[1-8]', targets)])
                self.assertEqual(decision['work_orders'][code.lower()]['acceptance'], acceptance)
        self.assertEqual(route(index, 'route', 'B20')['work_orders']['b20']['work_packages'], ['W02', 'W10'])

    def test_first_workflow_and_unknown_target(self):
        index = load_index()
        result = route(index, 'verify', '异步资源切换，迟到回调')
        self.assertEqual(result['scenario'], 'g04')
        self.assertEqual(result['target'], {'api': 'unknown', 'backend': 'unknown'})
        self.assertIn('examples/android_cases/resource-switch/README.md', result['required_refs'])
        self.assertTrue(result['registered_replayer'].endswith('replay-g04.py'))
        self.assertIsNone(route(index, 'diagnose', 'Mali 黑屏')['registered_verifier'])

    def test_other_android_business_manuals(self):
        index = load_index()
        for task, expected, guide in (('壁纸黑屏', 'g01', 'wallpaper'), ('Camera2 双输出', 'g05', 'media-dual')):
            result = route(index, 'diagnose', task)
            self.assertEqual(result['scenario'], expected)
            self.assertIn(f'examples/android_cases/{guide}/README.md', result['required_refs'])
            self.assertIsNone(result['registered_replayer'])

    def test_explicit_id_and_alias_both_match(self):
        # F02: an explicit scenario ID must not suppress alias matches.
        result = route(load_index(), 'route', 'G04 壁纸')
        self.assertEqual(result['scenarios'], ['g04', 'g01'])
        self.assertEqual(result['status'], 'ROUTE_OK')

    def test_exact_core_membership(self):
        for symbol in ('glVertexAttribPointer', 'glVertexAttribIPointer'):
            self.assertEqual(check_symbol(symbol, '3.0')['status'], 'CORE')
        self.assertEqual(check_symbol('glVertex3f', '3.0')['status'], 'NOT_AVAILABLE_IN_CORE')
        self.assertNotEqual(check_symbol('glDispatchCompute', '3.0')['status'], 'CORE')
        self.assertEqual(check_symbol('glDispatchCompute', '3.1')['status'], 'CORE')
        with self.assertRaises(ValueError):
            check_symbol('glVertex*', '3.0')


class ClosureTest(unittest.TestCase):
    def test_multiple_receipts_and_reopening(self):
        target = {'commit': '1' * 40, 'tree': '2' * 40}
        criteria = {'host': Criterion('HOST'), 'avd': Criterion('AVD'), 'visual': Criterion('AVD')}
        alternatives = [('host', 'avd', 'visual')]
        host = VerifiedEvidence('host', 'run1', 'a' * 64, *target.values(), 'HOST', ('host',), 'CLOSED')
        avd = VerifiedEvidence('avd', 'run2', 'b' * 64, *target.values(), 'AVD', ('avd', 'visual'), 'CLOSED')
        result = compose(criteria, alternatives, [host, avd], **target)
        self.assertEqual(result['closure'], 'CLOSED')
        self.assertEqual(result['unique_runs_by_criterion'], dict(host=1, avd=1, visual=1))
        reopened = compose(criteria, alternatives, [host, avd], revoked=['avd'], was_closed=True, **target)
        self.assertEqual((reopened['closure'], reopened['reopened']), ('OPEN', True))
        self.assertEqual(compose(criteria, alternatives, [host, replace(avd, closure='EXPIRED')],
                                 **target)['closure'], 'OPEN')
        self.assertEqual(compose(criteria, alternatives + [('host',)], [host], **target)['closure'], 'CLOSED')
        for bad in (avd, replace(avd, receipt_id='clone', execution_id='run3')):
            with self.assertRaisesRegex(ValueError, 'duplicate'):
                compose(criteria, alternatives, [host, avd, bad], **target)
        for bad in (replace(avd, source_tree='f' * 40), replace(avd, scope='PHYSICAL')):
            with self.assertRaisesRegex(ValueError, 'mismatch'):
                compose(criteria, alternatives, [host, bad], **target)
