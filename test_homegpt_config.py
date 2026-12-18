import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import homegpt_config as config


class SettingsTests(unittest.TestCase):
    def test_optional_file_and_windows_text(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            self.assertEqual(config.read_settings(path), {})
            path.write_text('# comment\nHOMEGPT_HOST=\nHOMEGPT_LOCATION="Sample City"\n'
                            'OPENAI_API_KEY=dummy=a#b\n', encoding="utf-8-sig")
            self.assertEqual(config.read_settings(path), {
                "HOMEGPT_LOCATION": "Sample City", "OPENAI_API_KEY": "dummy=a#b"})

    def test_environment_wins_without_exporting_file_secrets(self):
        with patch.dict(os.environ, {"HOMEGPT_MODEL": "windows"}, clear=True), \
                patch.object(config, "_settings", {"HOMEGPT_MODEL": "file", "OPENAI_API_KEY": "dummy"}):
            self.assertEqual(config.setting("HOMEGPT_MODEL"), "windows")
            self.assertEqual(config.setting("OPENAI_API_KEY"), "dummy")
            self.assertNotIn("OPENAI_API_KEY", os.environ)
            self.assertEqual(config.setting("HOMEGPT_VOLUME", "100"), "100")

    def test_errors_hide_private_values(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            for line in ("dummy-secret", 'OPENAI_API_KEY="dummy-secret'):
                path.write_text(line, encoding="utf-8")
                with self.assertRaises(SystemExit) as error:
                    config.read_settings(path)
                self.assertNotIn("dummy-secret", str(error.exception))
