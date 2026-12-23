import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "scripts/install_server_service.py"
)

spec = importlib.util.spec_from_file_location(
    "install_server_service", SCRIPT
)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class InstallerTests(unittest.TestCase):
    def test_working_directory_is_not_quoted(self):
        source = SCRIPT.read_text()
        self.assertIn("WorkingDirectory={ROOT}", source)
        self.assertNotIn("WorkingDirectory={quote(ROOT)}", source)


if __name__ == "__main__":
    unittest.main()
