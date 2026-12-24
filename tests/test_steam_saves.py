import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = Path(__file__).parents[1] / 'scripts/steam_saves.py'

# Stands in for openmw-essimporter: the "converted" save is the original with a word in front.
IMPORTER = '''#!%s
import sys, time
source, target = sys.argv[-2:]
raw = open(source, 'rb').read()
if b'HANG' in raw: time.sleep(60)
if b'SLOW' in raw and __import__('os').path.exists(sys.argv[0] + '.busy'): time.sleep(60)
if b'CRASH' in raw: import os; os.abort()
if b'BAD!' in raw: open(target, 'wb').write(b'half'); print('Error: no such luck', file=sys.stderr); sys.exit(1)
open(target, 'wb').write(b'converted ' + raw)
''' % sys.executable


def sub(name, data):
    return name + struct.pack('<I', len(data)) + data


def save(player='Nerevar', masters=('Morrowind.esm',), extra=b'', kind=32, count=1):
    header = sub(b'HEDR', struct.pack('<fI', 1.3, kind) + bytes(32 + 256) + struct.pack('<I', count))
    for name in masters:
        header += sub(b'MAST', name.encode() + b'\0') + sub(b'DATA', bytes(8))
    header += sub(b'GMDT', bytes(24 + 64 + 4) + player.encode().ljust(32, b'\0'))
    body = sub(b'NAME', extra)
    return b'TES3' + struct.pack('<III', len(header), 0, 0) + header + b'GLOB' + struct.pack('<III', len(body), 0, 0) + body


class SteamSavesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.build = self.home / 'build'
        self.config = self.home / 'config'
        self.user = self.home / 'user data'
        self.game = self.home / 'games/Morrowind'
        self.originals = self.game / 'Saves'
        for folder in (self.build, self.config, self.user / 'saves', self.game / 'Data Files', self.originals):
            folder.mkdir(parents=True)
        importer = self.build / 'openmw-essimporter'
        importer.write_text(IMPORTER)
        importer.chmod(0o755)
        self.write_config()

    def write_config(self, *content):
        lines = ['data="%s"' % (self.game / 'Data Files')] + ['content=' + name for name in ('Morrowind.esm', *content)]
        (self.config / 'openmw.cfg').write_text('\n'.join(lines) + '\n')

    def original(self, name, raw, when=1_000_000_000):
        path = self.originals / name
        path.write_bytes(raw)
        os.utime(path, (when, when))
        return path

    def run_script(self, *extra):
        subprocess.run([sys.executable, '-B', str(SCRIPT), '--build', str(self.build), '--config', str(self.config),
                        '--user-data', str(self.user), *extra], env={**os.environ, 'HOME': str(self.home)}, check=True,
                       stdout=subprocess.DEVNULL)
        self.assertFalse((self.user / 'steam-saves.tmp').exists())
        return (self.config / 'steam-saves.log').read_text()

    def copies(self):
        return sorted(str(path.relative_to(self.user / 'saves')) for path in (self.user / 'saves').rglob('*.omwsave'))

    def test_a_save_comes_in_once_with_its_date_and_the_original_is_untouched(self):
        original = self.original('quiksave.ess', save())
        before = (original.read_bytes(), original.stat(), sorted(self.originals.iterdir()))
        self.run_script()
        self.assertEqual(self.copies(), ['Steam_Nerevar/Steam_quiksave.omwsave'])
        copy = self.user / 'saves/Steam_Nerevar/Steam_quiksave.omwsave'
        self.assertEqual(copy.read_bytes(), b'converted ' + before[0])
        self.assertEqual(copy.stat().st_mtime, 1_000_000_000)
        after = original.stat()
        self.assertEqual((after.st_mtime_ns, after.st_ctime_ns), (before[1].st_mtime_ns, before[1].st_ctime_ns))
        self.assertEqual(sorted(self.originals.iterdir()), before[2])
        self.assertEqual(self.run_script(), '')
        self.assertEqual(self.copies(), ['Steam_Nerevar/Steam_quiksave.omwsave'])

    def test_a_deleted_copy_stays_deleted_until_the_original_changes(self):
        self.original('a.ess', save())
        self.run_script()
        (self.user / 'saves/Steam_Nerevar/Steam_a.omwsave').unlink()
        self.run_script()
        self.original('a.ess', save(), 1_000_000_500)  # the same save with another date
        self.run_script()
        self.assertEqual(self.copies(), [])
        self.original('a.ess', save(extra=b'more'), 1_000_001_000)
        self.run_script()
        self.assertEqual(self.copies(), ['Steam_Nerevar/Steam_a.omwsave'])

    def test_a_changed_save_replaces_its_copy_unless_the_player_has_saved_over_it(self):
        self.original('a.ess', save())
        self.run_script()
        self.original('a.ess', save(extra=b'two'), 1_000_001_000)
        self.run_script()
        copy = self.user / 'saves/Steam_Nerevar/Steam_a.omwsave'
        self.assertEqual(self.copies(), ['Steam_Nerevar/Steam_a.omwsave'])
        self.assertIn(b'two', copy.read_bytes())
        copy.write_bytes(b'made in VR')
        self.original('a.ess', save(extra=b'three'), 1_000_002_000)
        self.run_script()
        self.assertEqual(copy.read_bytes(), b'made in VR')
        self.assertEqual(self.copies(), ['Steam_Nerevar/Steam_a.omwsave', 'Steam_Nerevar/Steam_a_2.omwsave'])
        self.original('a.ess', save(extra=b'four'), 1_000_003_000)
        self.run_script()
        self.assertEqual(len(self.copies()), 2)
        self.assertIn(b'four', (copy.parent / 'Steam_a_2.omwsave').read_bytes())

    def test_the_same_save_in_two_folders_comes_in_once(self):
        steam = self.home / '.local/share/Steam/steamapps/common/Morrowind/Saves'
        steam.mkdir(parents=True)
        (steam / 'a.ess').write_bytes(save())
        self.original('a.ess', save())
        (steam / 'b.ess').write_bytes(save(extra=b'only in Steam'))
        self.run_script()
        self.assertEqual(self.copies(), ['Steam_Nerevar/Steam_a.omwsave', 'Steam_Nerevar/Steam_b.omwsave'])
        self.assertEqual(self.run_script(), '')

    def test_a_save_made_in_vr_is_never_replaced(self):
        mine = self.user / 'saves/Steam_Nerevar/Steam_a.omwsave'
        mine.parent.mkdir()
        mine.write_bytes(b'mine')
        self.original('a.ess', save())
        self.run_script()
        self.assertEqual(mine.read_bytes(), b'mine')
        self.assertEqual(len(self.copies()), 2)

    def test_missing_plugins_leave_it_alone_until_they_are_there(self):
        self.original('a.ess', save(masters=('Morrowind.esm', 'Bloodmoon.esm')))
        for _ in range(2):
            self.assertIn("a.ess: left alone, because this game doesn't have Bloodmoon.esm", self.run_script())
        self.assertEqual(self.copies(), [])
        self.write_config('bloodmoon.ESM')
        self.run_script()
        self.assertEqual(len(self.copies()), 1)

    def test_bad_files_are_left_alone_and_the_good_one_comes_in(self):
        whole = save()
        self.original('empty.ess', b'')
        self.original('other.ess', b'hello' * 100)
        self.original('plugin.ess', save(kind=0))
        self.original('short.ess', whole[:-3])
        self.original('missing-record.ess', save(count=2))
        self.original('bad.ess', save(extra=b'BAD!'))
        self.original('crash.ess', save(extra=b'CRASH'))
        self.original('hang.ess', save(extra=b'HANG'))
        self.original('good.ESS', whole)
        started = time.monotonic()
        log = self.run_script('--save-seconds', '5')
        self.assertLess(time.monotonic() - started, 30)
        self.assertEqual(self.copies(), ['Steam_Nerevar/Steam_good.omwsave'])
        for name, reason in (('empty', "isn't a Morrowind save"), ('other', "isn't a Morrowind save"),
                             ('plugin', 'a plugin'), ('short', 'end is missing'), ('missing-record', 'end is missing'),
                             ('bad', 'no such luck'), ('crash', 'signal 6'), ('hang', 'too long')):
            self.assertRegex(log, r'(?m)^%s\.ess: left alone, because .*%s' % (name, reason))
        # None of them is tried again, except the one that took too long.
        (self.originals / 'hang.ess').unlink()
        log = ''.join(line + '\n' for line in log.splitlines() if 'hang' not in line)
        (self.build / 'openmw-essimporter').chmod(0o644)
        self.assertEqual(sorted(self.run_script().splitlines()),
                         sorted(line for line in log.splitlines() if 'left alone' in line))

    def test_what_does_not_fit_in_the_time_comes_in_later(self):
        self.original('a.ess', save())
        self.assertIn('next start', self.run_script('--total-seconds', '-1'))
        self.assertEqual(self.copies(), [])
        self.run_script()
        self.assertEqual(len(self.copies()), 1)

    def test_a_save_that_was_too_slow_once_comes_in_at_the_next_start(self):
        busy = self.build / 'openmw-essimporter.busy'
        busy.touch()
        self.original('a.ess', save(extra=b'SLOW'))
        self.original('b.ess', save(player='Fargoth'))
        self.assertRegex(self.run_script('--save-seconds', '5'), 'a.ess: left alone, because it took too long')
        self.assertEqual(self.copies(), ['Steam_Fargoth/Steam_b.omwsave'])
        busy.unlink()
        self.assertEqual(self.run_script(), 'a.ess: copied to Steam_Nerevar/Steam_a.omwsave\n')
        self.assertEqual(self.run_script(), '')
        self.assertEqual(len(self.copies()), 2)
        entry = json.loads((self.user / 'saves/steam_saves.json').read_text())['saves'][str(self.originals / 'a.ess')]
        self.assertNotIn('slow', entry)

    def test_a_save_that_is_always_too_slow_does_not_hold_up_every_start(self):
        path = self.original('a.ess', save(extra=b'HANG'))

        importer = self.build / 'openmw-essimporter'
        known = self.user / 'saves/steam_saves.json'
        for _ in range(3):
            self.assertIn('took too long', self.run_script('--save-seconds', '1'))
        # It isn't even tried now, or this importer that can't run would show up.
        importer.chmod(0o644)
        for _ in range(2):
            self.assertRegex(self.run_script(), r'^a\.ess: left alone for now, .*once a day\n$')
        importer.chmod(0o755)
        # A day later it gets one more go, and a save that has changed gets one right away.
        listed = json.loads(known.read_text())
        listed['saves'][str(path)]['slow']['last'] -= 25 * 60 * 60
        known.write_text(json.dumps(listed))
        self.assertIn('took too long', self.run_script('--save-seconds', '1'))
        self.assertIn('once a day', self.run_script('--save-seconds', '1'))
        self.original('a.ess', save(), 1_000_001_000)
        self.assertIn('copied to', self.run_script())

    def test_the_whole_start_has_a_limit_and_the_newest_go_first(self):
        # Six that hang, for four at a time, and the newest one is fine.
        for number in range(6):
            self.original('hang%d.ess' % number, save(extra=b'HANG%d' % number), 1_000_000_000 + number)
        self.original('new.ess', save(), 1_000_001_000)
        began = time.monotonic()
        log = self.run_script('--save-seconds', '8', '--total-seconds', '10')
        self.assertLess(time.monotonic() - began, 15)  # two rounds of 8 seconds without the limit
        self.assertEqual(self.copies(), ['Steam_Nerevar/Steam_new.omwsave'])
        for number in range(6):
            reason = 'took too long' if number > 1 else 'no time left'
            self.assertRegex(log, r'hang%d\.ess: left alone, because .*%s' % (number, reason))

    def test_every_steam_library_is_looked_in_and_names_can_have_any_case(self):
        library = self.home / 'card/Steam Library'
        (self.home / '.local/share/Steam/steamapps').mkdir(parents=True)
        (self.home / '.local/share/Steam/steamapps/libraryfolders.vdf').write_text('"path" "%s"' % library)
        saves = library / 'steamapps/common/TES3/saves'
        saves.mkdir(parents=True)
        (library / 'steamapps/appmanifest_22320.acf').write_text('"installdir" "TES3"')
        (saves / 'B.Ess').write_bytes(save('Bob'))
        self.run_script()
        self.assertEqual(self.copies(), ['Steam_Bob/Steam_B.omwsave'])

    def test_the_setting_turns_it_off(self):
        self.original('a.ess', save())
        (self.config / 'settings.cfg').write_text('[GUI]\ncopy steam saves = true\n[VR]\ncopy steam saves = false\n')
        self.assertEqual(self.run_script(), 'Copy Steam Saves is off\n')
        self.assertEqual(self.copies(), [])

    def test_no_original_and_a_damaged_list_do_not_matter(self):
        (self.user / 'saves/steam_saves.json').write_text('{"saves": [')
        self.assertEqual(self.run_script(), '')
        self.originals.rename(self.game / 'elsewhere')
        self.assertEqual(self.run_script(), '')
        (self.config / 'openmw.cfg').unlink()
        self.assertIn('Stopped', self.run_script())

    def test_the_list_has_no_leftovers(self):
        self.original('a.ess', save(extra=b'BAD!'))
        self.run_script()
        self.original('a.ess', save(), 1_000_001_000)
        self.run_script()
        entry, = json.loads((self.user / 'saves/steam_saves.json').read_text())['saves'].values()
        self.assertEqual(sorted(entry), ['copy', 'copy_sum', 'stamp', 'sum'])


if __name__ == '__main__':
    unittest.main()
