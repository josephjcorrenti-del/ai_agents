import select
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CONSOLE = Path(__file__).resolve().parents[1] / "scripts/server_console.py"


class MintConsoleTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def launch(self, source):
        launcher = self.root / "start.sh"
        launcher.write_text("#!/usr/bin/env python3\n" + source)
        launcher.chmod(0o700)
        return subprocess.Popen(
            [sys.executable, "-c", 'import runpy,sys; sys.exit(runpy.run_path(sys.argv[1])["main"]())', str(CONSOLE)], cwd=self.root, stdout=subprocess.PIPE
        )

    def test_console_shutdown(self):
        for status in (0, 9):
            with self.subTest(status=status), self.launch(
                "import sys\nprint('ready', flush=True)\n"
                "print(sys.stdin.readline(), end='')\n"
                "print(sys.stdin.readline(), end='')\n"
                f"sys.exit({status})\n"
            ) as process:
                try:
                    self.assertTrue(select.select([process.stdout], [], [], 5)[0])
                    self.assertEqual(process.stdout.readline(), b"ready\n")
                    process.terminate()
                    output, _ = process.communicate(timeout=5)
                    self.assertEqual(output, b"save-all flush\nstop\n")
                    self.assertEqual(process.returncode, status)
                finally:
                    if process.poll() is None:
                        process.kill()

    def test_start_failure(self):
        with self.launch("raise SystemExit(143)\n") as process:
            self.assertEqual(process.wait(timeout=5), 143)
