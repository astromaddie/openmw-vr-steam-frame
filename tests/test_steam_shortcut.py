"""Runs the release's install-openmw.sh in a throwaway home, with systemctl, pgrep, steam and uname stubbed.
The real Steam and SteamVR are never touched."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

REPO = Path(__file__).parents[1]
RELEASE = REPO / 'tools/frame-release'
spec = importlib.util.spec_from_file_location('steam_shortcut', RELEASE / 'steam_shortcut.py')
shortcut = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shortcut)

STUBS = {
    'uname': 'echo aarch64',
    'steam': 'echo "steam $*" >> "$HOME/calls"',
    'pgrep': '[ "$*" = "-x steam" ] && [ ! -e "$HOME/stopped" ]',
    # Steam writes its shortcuts as it stops: at-stop.vdf stands for that.
    'systemctl': '''echo "$2" >> "$HOME/calls"
case "$2" in
stop) touch "$HOME/stopped"; [ ! -e "$HOME/at-stop.vdf" ] || cp "$HOME/at-stop.vdf" "$HOME/.local/share/Steam/userdata/101/config/shortcuts.vdf" ;;
start) rm "$HOME/stopped" ;;
esac''',
}
# The real frame_setup.py, without its checks for a Frame and an ARM64 program.
SETUP = '''import importlib.util, sys
spec = importlib.util.spec_from_file_location('frame_setup', %r)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)
setup.check_host = setup.check_binary = lambda *_: None
sys.exit(setup.main())
''' % str(REPO / 'scripts/frame_setup.py')
CONFIG_VDF = '"InstallConfigStore"\n{\n\t"CompatToolMapping"\n\t{\n%s\t}\n}\n'
MAPPING = '\t\t"%d"\n\t\t{\n\t\t\t"name"\t\t"proton_experimental"\n\t\t\t"priority"\t\t"250"\n\t\t}\n'


def entry(appid, name, exe, **fields):
    values = {'appid': appid, 'AppName': name, 'Exe': '"%s"' % exe, 'StartDir': '"%s"' % Path(exe).parent, 'icon': '',
              'LaunchOptions': '', 'IsHidden': 0, 'OpenVR': 1, 'Devkit': 0, 'LastPlayTime': 0, 'tags': [], **fields}
    return list(values.items())


class InstallerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve() / 'home'
        self.steam = self.home / '.local/share/Steam'
        self.launcher = self.home / '.local/share/openmw-frame/OpenMW Frame'
        self.program = self.home / 'Games/OpenMWFrame'
        self.settings = self.home / '.config/openvr/config/steamvr.vrsettings'
        self.data = self.home / 'Morrowind/Data Files'
        self.data.mkdir(parents=True)
        (self.data / 'Morrowind.esm').touch()
        self.release = self.home / 'release'
        (self.release / 'app').mkdir(parents=True)
        (self.release / 'steam').mkdir()
        shutil.copy(RELEASE / 'install-openmw.sh', self.release)
        shutil.copy(RELEASE / 'steam_shortcut.py', self.release / 'steam')
        for name in ('openmw_vr', 'openmw', 'openmw-iniimporter', 'openmw-essimporter', 'setup.sh'):
            (self.release / 'app' / name).write_text('#!/bin/sh\n')
            (self.release / 'app' / name).chmod(0o755)
        (self.release / 'app/frame_setup.py').write_text(SETUP)
        (self.home / 'bin').mkdir()
        for name, body in STUBS.items():
            (self.home / 'bin' / name).write_text('#!/bin/sh\n' + body + '\n')
            (self.home / 'bin' / name).chmod(0o755)
        self.other = entry(7, 'Some Other Game', '/games/other')
        self.account(101, self.other)

    def account(self, number, *entries):
        config = self.steam / 'userdata' / str(number) / 'config'
        config.mkdir(parents=True, exist_ok=True)
        items = [('shortcuts', [(str(i), e) for i, e in enumerate(entries)])]
        (config / 'shortcuts.vdf').write_bytes(shortcut.vdf_write(items) + b'\x08')
        return config / 'shortcuts.vdf'

    def entries(self, number=101):
        return shortcut.load_shortcuts(str(self.steam / 'userdata' / str(number) / 'config'))

    def vr(self):
        return json.loads(self.settings.read_text()) if self.settings.exists() else {}

    def write_vr(self, settings):
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(json.dumps(settings))

    def run_command(self, *command, status=0):
        env = {'HOME': str(self.home), 'PATH': '%s:%s' % (self.home / 'bin', os.environ['PATH']), 'VRCMD': '/nonexistent'}
        (self.home / 'calls').write_text('')
        result = subprocess.run(list(map(str, command)), env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        self.assertFalse((self.home / 'stopped').exists(), 'Steam was left stopped')
        calls = (self.home / 'calls').read_text().split()
        return calls.count('stop'), result.stdout + result.stderr

    def install(self, *args, **kwargs):
        return self.run_command('bash', self.release / 'install-openmw.sh', '--morrowind-dir', self.data, *args, **kwargs)

    def add(self, *args):
        return self.run_command('python3', RELEASE / 'steam_shortcut.py', 'add', 'OpenMW Frame', self.launcher, self.program, *args)

    def test_entry_from_setup_sh_is_left_as_it_is(self):
        """setup.sh lets Steam make the entry, so its app id isn't the one worked out from its name."""
        mine = entry(2900000001, 'OpenMW Frame', self.launcher, StartDir=str(self.launcher.parent) + '/',
                     LaunchOptions='FOO=1 %command%', IsHidden=1, LastPlayTime=1793460525, tags=[('0', 'VR')])
        self.launcher.parent.mkdir(parents=True)
        path = self.account(101, self.other, mine)
        before = path.read_bytes()
        stops, _ = self.install()
        self.assertEqual((stops, path.read_bytes()), (0, before))
        self.assertEqual(self.vr(), {'steam.app.2900000001': {'preferredRefreshRate': 72, 'resolutionOverride': 2160}})
        self.assertIn(str(self.program / 'openmw_vr'), self.launcher.read_text())

    def test_entry_from_the_first_release_is_left_as_it_is(self):
        appid = shortcut.new_entry([], 'OpenMW Frame', str(self.launcher), '', '', False)[0][1]
        path = self.account(101, entry(appid, 'OpenMW Frame', self.launcher, StartDir='"%s"' % self.program, OpenVR=0, LastPlayTime=5))
        before = path.read_bytes()
        self.write_vr({'steam.app.%d' % appid: {'preferredRefreshRate': 90, 'resolutionOverride': 1728}, 'steamvr': {'a': 1}})
        settings = self.settings.read_bytes()
        stops, _ = self.install()
        self.assertEqual((stops, path.read_bytes(), self.settings.read_bytes()), (0, before, settings))

    def test_fresh_install_and_second_run(self):
        path = self.steam / 'userdata/101/config/shortcuts.vdf'
        before = path.read_bytes()
        # another game's playtime changes as Steam stops
        shutil.copy(self.account(101, entry(7, 'Some Other Game', '/games/other', LastPlayTime=99)), self.home / 'at-stop.vdf')
        path.write_bytes(before)
        stops, _ = self.install()
        self.assertEqual(stops, 1)
        other, mine = self.entries()
        self.assertEqual(shortcut.field(other, 'LastPlayTime'), 99)
        self.assertEqual(shortcut.field(mine, 'Exe'), '"%s"' % self.launcher)
        self.assertEqual(Path(str(path) + '.openmw-backup').read_bytes(), (self.home / 'at-stop.vdf').read_bytes())
        after = path.read_bytes()
        self.assertEqual(self.install()[0], 0)
        self.assertEqual(path.read_bytes(), after)

    def test_moved_launcher_keeps_everything_else(self):
        old = self.home / 'old/OpenMW Frame'
        kept = dict(LaunchOptions='FOO=1 %command%', IsHidden=1, LastPlayTime=42, tags=[('0', 'VR')], icon=str(self.home / 'mine.png'))
        (self.home / 'mine.png').touch()
        self.account(101, self.other, entry(1234567890, 'OpenMW Frame', old, **kept))
        config = self.steam / 'config/config.vdf'
        config.parent.mkdir()
        config.write_text(CONFIG_VDF % (MAPPING % 1234567890))
        grid, art = self.steam / 'userdata/101/config/grid', self.home / 'art'
        grid.mkdir()
        art.mkdir()
        (grid / '1234567890p.png').write_text('chosen')
        (art / 'capsule.jpg').write_text('shipped')
        (art / 'hero.jpg').write_text('shipped')
        self.program.mkdir(parents=True)
        stops, _ = self.add('--art', art, '--icon', art / 'hero.jpg', '--vr')
        self.assertEqual(stops, 1)
        expected = entry(1234567890, 'OpenMW Frame', self.launcher, StartDir='"%s"' % self.program, **kept)
        self.assertEqual(self.entries(), [self.other, expected])
        self.assertEqual({p.name: p.read_text() for p in grid.iterdir()}, {'1234567890p.png': 'chosen', '1234567890_hero.jpg': 'shipped'})
        self.assertEqual(config.read_text(), CONFIG_VDF % (MAPPING % 1234567890))
        self.assertEqual(self.add('--art', art, '--vr')[0], 0)

    def test_same_name_for_something_else_is_left_alone(self):
        theirs = entry(55, 'OpenMW Frame', '/games/openmw.sh', LastPlayTime=3)
        self.account(101, theirs)
        _, output = self.install()
        self.assertIn('starts /games/openmw.sh, so I\'m leaving it alone', output)
        self.assertEqual(self.entries()[0], theirs)
        self.assertEqual(shortcut.field(self.entries()[1], 'Exe'), '"%s"' % self.launcher)
        self.assertNotIn('steam.app.55', self.vr())
        self.install('--uninstall')
        self.assertEqual(self.entries(), [theirs])

    def test_two_accounts(self):
        self.launcher.parent.mkdir(parents=True)
        first = self.account(101, entry(2900000001, 'OpenMW Frame', self.launcher, LastPlayTime=8))
        self.account(202)
        (self.steam / 'userdata/0/config').mkdir(parents=True)
        before = first.read_bytes()
        self.assertEqual(self.install()[0], 1)
        self.assertEqual(first.read_bytes(), before)
        second = shortcut.field(self.entries(202)[0], 'appid')
        self.assertEqual(set(self.vr()), {'steam.app.2900000001', 'steam.app.%d' % second})
        self.assertFalse((self.steam / 'userdata/0/config/shortcuts.vdf').exists())
        self.install('--uninstall')
        self.assertEqual((self.entries(101), self.entries(202), self.vr()), ([], [], {}))

    def test_uninstall_takes_only_its_own(self):
        self.write_vr({'steam.app.7': {'preferredRefreshRate': 90}})
        self.install()
        self.install('--profile', 'second')
        self.assertEqual([shortcut.field(e, 'AppName') for e in self.entries()],
                         ['Some Other Game', 'OpenMW Frame', 'OpenMW Frame (second)'])
        appid = shortcut.field(self.entries()[1], 'appid')
        config = self.steam / 'config/config.vdf'
        config.parent.mkdir()
        config.write_text(CONFIG_VDF % (MAPPING % 7 + MAPPING % appid))
        saves = self.launcher.parent / 'saves'
        saves.mkdir()
        self.assertEqual(self.install('--uninstall')[0], 1)
        self.assertEqual([shortcut.field(e, 'AppName') for e in self.entries()], ['Some Other Game', 'OpenMW Frame (second)'])
        self.assertTrue(self.program.exists(), 'the second profile still starts it')
        self.assertTrue(saves.exists())
        self.assertEqual(config.read_text(), CONFIG_VDF % (MAPPING % 7))
        self.assertEqual(self.install('--uninstall')[0], 0)
        self.install('--uninstall', '--profile', 'second')
        self.assertFalse(self.program.exists())
        self.assertEqual((self.entries(), self.vr()), ([self.other], {'steam.app.7': {'preferredRefreshRate': 90}}))

    def test_unreadable_shortcuts_are_left_alone(self):
        path = self.steam / 'userdata/101/config/shortcuts.vdf'
        path.write_bytes(b'\x00shortcuts\x00\x05what')
        stops, _ = self.install(status=1)
        self.assertEqual((stops, path.read_bytes()), (0, b'\x00shortcuts\x00\x05what'))


if __name__ == '__main__':
    unittest.main()
