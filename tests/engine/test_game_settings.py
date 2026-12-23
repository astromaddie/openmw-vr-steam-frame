"""Every setting in config/game-settings.cfg has to exist in the engine, or the game stops at startup."""
import os
from pathlib import Path
import unittest


def settings(path):
    result = {}
    category = None
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if line.startswith('['):
            category = line.strip('[]')
        elif line and not line.startswith('#'):
            name, value = line.split('=', 1)
            result[category, name.strip()] = value.strip()
    return result


class GameSettingsTests(unittest.TestCase):
    def test_settings_exist_and_change_something(self):
        engine = settings(Path(os.environ['OPENMW_SOURCE']) / 'files/settings-default.cfg')
        shipped = settings(Path(__file__).parents[2] / 'config/game-settings.cfg')
        self.assertTrue(shipped)
        for key, value in shipped.items():
            with self.subTest(setting=key):
                self.assertIn(key, engine)
                self.assertNotEqual(value, engine[key])


if __name__ == '__main__':
    unittest.main()
