"""Integration fault injection around real Mesa calls. Set GLES_FENCE_TEST_CONFIG to run."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import strategies


CONFIG = os.environ.get('GLES_FENCE_TEST_CONFIG')
ARTIFACTS = os.environ.get('GLES_FENCE_TEST_ARTIFACTS')


@unittest.skipUnless(CONFIG, 'requires a software GLES runtime configuration')
class FenceReceiptTest(unittest.TestCase):
    def test_ring_and_termination_paths(self):
        for fault, outcome, kind, fallback, position in (
            ('none', 'HOST_PASS', None, None, None),
            ('null', 'FAIL', 'FENCE_CREATE_FAILED', 'FALLBACK_APPLIED', (0, 0)),
            ('timeout', 'BLOCKED', 'FENCE_TIMEOUT', 'FALLBACK_APPLIED', (2, 0)),
            ('wait_failed', 'FAIL', 'FENCE_WAIT_FAILED', 'FALLBACK_APPLIED', (2, 0)),
            ('cleanup', 'FAIL', 'FENCE_CREATE_FAILED', 'FALLBACK_UNSAFE', (0, 0)),
            ('retire', 'FAIL', 'RING_CLEANUP_FAILED', 'FALLBACK_UNSAFE', (2, 0)),
            ('fallback', 'FAIL', 'FENCE_CREATE_FAILED', 'FALLBACK_FAILED', (0, 0)),
            ('draw', 'FAIL', 'RING_RENDER_FAILED', 'FALLBACK_APPLIED', (0, 0)),
        ):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as folder:
                output = Path(ARTIFACTS or folder) / f'{fault}.json'
                saved = output.with_name(output.name + '.checkpoint.json')
                self.run_case(fault, outcome, kind, fallback, position, output, saved)

    def run_case(self, fault, outcome, kind, fallback, position, output, saved):
        actual_render = strategies.render_ring
        injected = False

        def render(host, variant):
            nonlocal injected
            if fault == 'fallback' and injected:
                self.assertTrue(saved.is_file(), 'checkpoint must precede fallback')
                raise RuntimeError('injected baseline recovery error')
            if variant != 'candidate':
                return actual_render(host, variant)
            actual_fn = host.fn

            def replace(name, *signature):
                actual = actual_fn(name, *signature)

                def invoke(*args):
                    nonlocal injected
                    if name == 'glFenceSync' and fault in {'null', 'cleanup', 'fallback'}:
                        injected = True
                        return None
                    if name == 'glClientWaitSync' and fault in {'timeout', 'wait_failed'}:
                        return 0x911B if fault == 'timeout' else 0x911D
                    if name == 'glDeleteProgram' and fault == 'cleanup':
                        raise RuntimeError('injected cleanup error')
                    if name == 'glDeleteSync' and fault == 'retire':
                        raise RuntimeError('injected fence retirement error')
                    if name == 'glDrawArrays' and fault == 'draw':
                        return actual(*args[:2], -1)
                    return actual(*args)

                return invoke

            with patch.object(host, 'fn', replace):
                return actual_render(host, variant)

        with patch.object(strategies, 'render_ring', render):
            report = strategies.run(Path(CONFIG), strategies.RING, 'equivalent', output)
        self.assertEqual(report['status'], outcome)
        self.assertEqual(json.loads(output.read_text()), report)
        if kind is None:
            self.assertFalse(saved.exists())
            self.assertTrue(report['guards']['stale_generation_rejected'])
            return
        guards = report['guards']['execution_failure']
        self.assertEqual((guards['kind'], guards['frame'], guards['slot']), (kind, *position))
        self.assertEqual(guards['recovery']['outcome'], fallback)
        self.assertEqual([row['variant'] for row in report['observations']], ['baseline'] * 4)
        self.assertTrue(all(row['quality_pass'] for row in report['observations']))
        checkpoint = json.loads(saved.read_text())
        self.assertEqual(len(checkpoint['observations']), 4)
        self.assertEqual(checkpoint['guards']['execution_failure']['recovery']['status'], 'NOT_ATTEMPTED')
        if fault in {'cleanup', 'retire'}:
            self.assertTrue(guards['cleanup_errors'])
        if fault == 'draw':
            self.assertEqual(guards['gl_error'], 0x0501)
