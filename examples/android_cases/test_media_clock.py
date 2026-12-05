"""Host check for the recording timeline used by the G05 sample."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent
MAIN = ROOT / "media-dual/src/main/java/org/example/gleslab/mediadual"


class MediaClockTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "host JDK unavailable")
    def test_origin_stale_timestamps_gaps_and_seek(self):
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run([
                "javac", "--release", "17", "-Xlint:all", "-Werror", "-d", folder,
                str(MAIN / "MediaClock.java"), str(ROOT / "host-tests/MediaClockTest.java"),
            ], check=True, timeout=20)
            subprocess.run([
                "java", "-cp", folder, "org.example.gleslab.mediadual.MediaClockTest",
            ], check=True, timeout=20)
