"""Exact installed manifest checking, using only local inert fixture files."""
import json
from pathlib import Path
import tempfile
import unittest

from package_skill import INDEX, check_installation, digest


class PackageInventoryTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root = Path(self.work.name).resolve()
        self.files = {'SKILL.md': b'skill', 'LICENSE': b'license', 'tools/check.py': b'# example'}
        for name, value in self.files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value)
        self.manifest = {'schema_version': 1, 'candidate': '1.1.3', 'skill_version': '1.0.2',
                         'files': {k: digest(v) for k, v in self.files.items()}}
        self.write_manifest()

    def write_manifest(self):
        (self.root / INDEX).write_text(json.dumps(self.manifest), encoding='utf-8')

    def test_clean_install_passes(self):
        self.assertEqual(check_installation(self.root)['status'], 'PACKAGE_VERIFIED')

    def test_rejects_extra_files_even_if_nested(self):
        (self.root / 'tools/stale.txt').write_text('extra entry', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, "extra=.*tools/stale.txt"):
            check_installation(self.root)

    def test_rejects_an_untracked_cache_directory(self):
        (self.root / 'tools/__pycache__').mkdir()
        with self.assertRaisesRegex(ValueError, "extra=.*__pycache__"):
            check_installation(self.root)

    def test_rejects_missing_file(self):
        (self.root / 'tools/check.py').unlink()
        with self.assertRaisesRegex(ValueError, "missing=.*tools/check.py"):
            check_installation(self.root)

    def test_rejects_manifest_pruning_while_file_remains(self):
        del self.manifest['files']['tools/check.py']
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "extra=.*tools/check.py"):
            check_installation(self.root)

    def test_rejects_same_size_content_change(self):
        (self.root / 'SKILL.md').write_bytes(b'other')
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            check_installation(self.root)

    def test_rejects_directory_link(self):
        try:
            (self.root / 'alias').symlink_to('tools', target_is_directory=True)
        except (NotImplementedError, OSError):
            self.skipTest('symlinks unavailable')
        with self.assertRaisesRegex(ValueError, 'a link'):
            check_installation(self.root)
