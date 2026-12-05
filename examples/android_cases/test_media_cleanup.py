"""Run the G05 cleanup failure aggregator with host-injected EGL/codec faults."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent
MAIN = ROOT / "media-dual/src/main/java/org/example/gleslab/mediadual"


def host_compiler():
    java = shutil.which("java")
    javac = shutil.which("javac")
    if not java:
        return None
    if javac:
        return [javac, "--release", "17", "-Xlint:all"]
    # Some cloud images ship jdk.compiler but omit javac and ct.sym.
    modules = subprocess.run([java, "--list-modules"], capture_output=True, text=True,
                             check=True, timeout=10).stdout
    if not any(line.startswith("jdk.compiler@") for line in modules.splitlines()):
        return None
    return [java, "-m", "jdk.compiler/com.sun.tools.javac.Main", "-source", "17", "-target", "17",
            "-Xlint:all,-options"]


class MediaCleanupTest(unittest.TestCase):
    def test_independent_release_steps_and_original_failure(self):
        compiler = host_compiler()
        if not compiler:
            self.skipTest("host JDK compiler unavailable")
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run([
                *compiler, "-Werror", "-d", folder, str(MAIN / "Cleanup.java"),
                str(ROOT / "host-tests/MediaCleanupTest.java"),
            ], check=True, timeout=20)
            subprocess.run([
                "java", "-cp", folder, "org.example.gleslab.mediadual.MediaCleanupTest",
            ], check=True, timeout=20)
