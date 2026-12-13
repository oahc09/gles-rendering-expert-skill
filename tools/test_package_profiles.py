import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from package_profiles import BUDGETS
from package_skill import INDEX, check_installation, digest, install, write


class ProfileInstallTest(unittest.TestCase):
    def pack(self, path, files, *, budget=2097152, commit='1' * 40):
        manifest = {
            'schema_version': 1, 'candidate': '1.1.5', 'skill_version': '1.0.2',
            'source_commit': commit, 'source_tree': '2' * 40,
            'files': {name: digest(value) for name, value in files.items()},
            'distribution': {'version': '1.1.5', 'profile': 'core', 'status': 'DEVELOPMENT_PREVIEW',
                             'entrypoints': {'first_run': 'SKILL.md'}, 'source_bytes_budget': budget,
                             'source_bytes': sum(map(len, files.values()))},
        }
        with ZipFile(path, 'x') as archive:
            for name, data in files.items():
                write(archive, name, data)
            write(archive, INDEX, json.dumps(manifest).encode())

    def test_dry_run_idempotence_and_user_change(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            archive, target = root / 'core.zip', root / 'install'
            self.pack(archive, {'SKILL.md': b'initial', 'LICENSE': b'license'})
            self.assertEqual(install(archive, target, dry_run=True)['status'], 'READY_TO_INSTALL')
            self.assertFalse(target.exists())
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                install(archive, target, expected_sha256='0' * 64)
            self.assertFalse(target.exists())
            install(archive, target)
            self.assertEqual(install(archive, target)['status'], 'ALREADY_INSTALLED')
            skill = target / 'SKILL.md'
            skill.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                install(archive, target)
            self.assertEqual(skill.read_bytes(), b'changed')

    def test_preflight_rejects_directory_case_conflict_and_escape(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for index, extra in enumerate(({'A/one': b'1', 'a/two': b'2'}, {'../outside': b'x'})):
                with self.subTest(extra=extra):
                    archive, target = root / f'{index}.zip', root / f'install-{index}'
                    self.pack(archive, {'SKILL.md': b'skill', 'LICENSE': b'license', **extra})
                    with self.assertRaisesRegex(ValueError, 'directory conflict|invalid archive path'):
                        install(archive, target)
                    self.assertFalse(target.exists())


class ProfileBudgetAndLifecycleTest(unittest.TestCase):
    pack = ProfileInstallTest.pack
    def test_canonical_budgets(self):
        self.assertEqual(BUDGETS, {'core': 2 * 1024**2, 'engineering': 6 * 1024**2, 'lab': None})

    def test_over_budget_and_widened_budget_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            big = {'SKILL.md': b'x' * (2 * 1024**2), 'LICENSE': b'license'}
            archive = root / 'big.zip'
            self.pack(archive, big)
            with self.assertRaisesRegex(ValueError, 'exceed the profile budget'):
                install(archive, root / 'big-install')
            widened = root / 'widened.zip'
            self.pack(widened, {'SKILL.md': b'skill', 'LICENSE': b'license'}, budget=10**9)
            with self.assertRaisesRegex(ValueError, 'canonical profile budget'):
                install(widened, root / 'widened-install')

    def test_upgrade_to_new_directory_and_rollback_recheck(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first, second = root / 'a.zip', root / 'b.zip'
            self.pack(first, {'SKILL.md': b'version-a', 'LICENSE': b'license'})
            self.pack(second, {'SKILL.md': b'version-b', 'LICENSE': b'license'}, commit='3' * 40)
            install(first, root / 'install-a')
            install(second, root / 'install-b')
            self.assertEqual(check_installation(root / 'install-b')['source_commit'], '3' * 40)
            # Rollback is re-checking the untouched earlier directory.
            self.assertEqual(check_installation(root / 'install-a')['source_commit'], '1' * 40)
            with self.assertRaisesRegex(ValueError, 'different package'):
                install(second, root / 'install-a')
            (root / 'install-b' / 'SKILL.md').write_bytes(b'tampered!')
            with self.assertRaisesRegex(ValueError, 'hash mismatch|size mismatch'):
                check_installation(root / 'install-b')
