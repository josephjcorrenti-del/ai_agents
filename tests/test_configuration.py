import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from minecraft_interface.configuration import resolve, ROOT


class ConfigurationTests(unittest.TestCase):
    def test_migration_and_bound_grants(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            legacy = ROOT / 'tests/fixtures/player.json'
            command = [sys.executable, str(ROOT / 'scripts/migrate_configuration.py'), str(legacy),
                       '--config-dir', tmp, '--server', 's', '--experiment', 'e', '--player', 'p',
                       '--server-directory', tmp, '--authorize-trial', '--authorize-start']
            subprocess.run(command, check=True, capture_output=True)
            config = resolve(directory, 'e', 'p')
            self.assertEqual(config, json.loads(legacy.read_text()))
            self.assertTrue(config.trial and config.managed)
            config['world'] = 'other'
            self.assertFalse(config.trial or config.managed)
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            self.assertTrue(resolve(directory, 'e', 'p').managed)
            path = directory / 'players.json'
            path.write_text(json.dumps({'p': {'username': 'other', 'auth_ui': 'auto'}}))
            self.assertFalse(resolve(directory, 'e', 'p').trial)
            self.assertFalse(resolve(directory, 'e', 'p').managed)
            (directory / 'authorization.json').unlink()
            with self.assertRaises(FileNotFoundError):
                resolve(directory, 'e', 'p')

    def test_examples_never_grant(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for path in (ROOT / 'config').glob('*.example.json'):
                (directory / path.name.replace('.example', '')).write_bytes(path.read_bytes())
            config = resolve(directory, 'example', 'example')
            self.assertFalse(config.trial or config.managed)
            with self.assertRaises(KeyError):
                resolve(directory, 'missing', 'example')
