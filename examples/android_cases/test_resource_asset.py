"""Host check for the actual G04 fixture decoder and allocation boundary."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent
MAIN = ROOT / "resource-switch/src/main"


class ResourceAssetTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "host JDK unavailable")
    def test_fixture_decode_and_rejections(self):
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run([
                "javac", "--release", "17", "-Xlint:all", "-Werror", "-d", folder,
                str(MAIN / "java/org/example/gleslab/resourceswitch/ResourceAsset.java"),
                str(ROOT / "host-tests/ResourceAssetTest.java"),
            ], check=True, timeout=20)
            result = subprocess.run([
                "java", "-cp", folder, "org.example.gleslab.resourceswitch.ResourceAssetTest",
                str(MAIN / "assets"),
            ], check=True, timeout=20, capture_output=True, text=True)
            self.assertEqual(result.stdout.strip(), "PASS: G04 fixture decode, malformed input, allocation limit")
