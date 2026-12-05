"""Regression checks for G05 log session identity and pinned build evidence."""
import contextlib
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

MODULE = Path(__file__).resolve().parent / "media-dual"
sys.path.insert(0, str(MODULE))
try:
    import g05_build_receipt as receipt
    spec = importlib.util.spec_from_file_location("verify_g05", MODULE / "verify-g05.py")
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
finally:
    sys.path.pop(0)


class SessionTest(unittest.TestCase):
    @staticmethod
    def fixture():
        rows = ["event=renderer api=GLES renderer=fixture"]
        for generation, mode in enumerate(sorted(verifier.MODES), 1):
            prefix = f" mode={mode} generation={generation} "
            if mode in verifier.COUNTS:
                rows.extend(["event=frame_encoded" + prefix + "marker=0",
                             "event=recording_finalized" + prefix + "file=fixture"])
            rows.append("event=input_stopped" + prefix + "reason=fixture")
        return "\n".join("12-05 12:21:00.397 123 456 I G05Media: " + row for row in rows)

    def test_one_owner_and_disjoint_generations(self):
        _, renderer, sessions = verifier.session_log(self.fixture())
        self.assertEqual(renderer, "api=GLES renderer=fixture")
        self.assertEqual(sessions["pid"], 123)
        self.assertEqual(set(sessions["generations"]), verifier.MODES)

    def test_reject_mixed_session(self):
        log = self.fixture()
        first = next(line for line in log.splitlines() if "recording_finalized" in line)
        changed = first.replace("generation=1 ", "generation=99 ")
        self.assertNotEqual(first, changed)
        for adverse, message in [
            (log.replace(first, changed), "mixed G05 generations"),
            (log.replace(first, first.replace("123 456", "999 456")), "different owner"),
            (log.replace(first, "") + "\n" + first, "must end at input_stopped"),
        ]:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                verifier.session_log(adverse)


class BuildTest(unittest.TestCase):
    @contextlib.contextmanager
    def build_fixture(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args]).decode().strip()
            git("init", "-q")
            sources = {
                f"{receipt.PROJECT}/settings.gradle": b"fixture settings",
                f"{receipt.MODULE}/build.gradle": b"fixture build",
                f"{receipt.MODULE}/src/main/AndroidManifest.xml": b"fixture manifest",
            }
            for name, data in sources.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            git("add", ".")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.test", "commit", "-qm", "fixture")
            commit = git("rev-parse", "HEAD")
            with patch.object(receipt, "ROOT", root):
                yield root, commit, git

    def test_isolated_builder_binds_apk_to_pinned_blob(self):
        with self.build_fixture() as (root, commit, git):
            chosen = root / receipt.MODULE / "src/main/AndroidManifest.xml"
            chosen.write_bytes(b"dirty inputs must not be built")
            tool_inventory = {k: dict(file_count=1, sha256="a" * 64) for k in
                              ("java", "android_platform_35", "android_build_tools", "resolved_gradle_artifacts")}
            actual_run = subprocess.run

            def gradle(argv, **kwargs):
                if argv[0] == "git":
                    return actual_run(argv, **kwargs)
                if "--version" in argv:
                    return subprocess.CompletedProcess(argv, 0, stdout="Gradle 8.11.1\n")
                stage = Path(argv[2])
                self.assertEqual((stage / "media-dual/src/main/AndroidManifest.xml").read_bytes(), b"fixture manifest")
                self.assertEqual(argv[3:], receipt.TASKS)
                apk = stage / "media-dual/build/outputs/apk/debug" / receipt.APK
                apk.parent.mkdir(parents=True)
                apk.write_bytes(b"PK\x03\x04fixture apk")
                kwargs["stdout"].write(b"fixture Gradle build run")
                return subprocess.CompletedProcess(argv, 0)

            output = root / "evidence"
            with patch.object(receipt, "toolchain_inventory", return_value=tool_inventory), patch.object(
                receipt.subprocess, "run", side_effect=gradle
            ), patch.dict(os.environ, {"JAVA_TOOL_OPTIONS": "", "JDK_JAVA_OPTIONS": "", "_JAVA_OPTIONS": "", "GRADLE_OPTS": ""}):
                got = receipt.build(output, commit, root / "fake-gradle", root, root, root)
            (output / "installed-apk-sha256.txt").write_text(got["apk_sha256"] + "  installed.apk\n")
            self.assertEqual(receipt.check_receipt(output, historical=True), got)
            with self.assertRaisesRegex(ValueError, "current build inputs differ"):
                receipt.check_receipt(output)
            git("restore", "--", str(chosen.relative_to(root)))
            self.assertEqual(receipt.check_receipt(output), got)
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.test", "commit", "--allow-empty",
                "-qm", "different checkout")
            with self.assertRaisesRegex(ValueError, "different commit"):
                receipt.check_receipt(output)
            self.assertEqual(receipt.check_receipt(output, historical=True), got)
            (output / receipt.APK).write_bytes(b"different APK bytes")
            with self.assertRaisesRegex(ValueError, "captured and built APK hashes differ"):
                receipt.check_receipt(output, historical=True)


if __name__ == "__main__":
    unittest.main()
