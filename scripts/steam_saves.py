#!/usr/bin/env python3
"""Copy the original Morrowind's saves into OpenMW Frame's load menu. The launcher runs this before the game.

The original's folder is only ever read. A save is converted from a private copy, and what has come in is listed in
saves/steam_saves.json, so the same save comes in once and one that's deleted here stays deleted.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import shutil
import struct
import subprocess
import sys
import time

from frame_setup import atomic_write, steam_libraries

LABEL = 'Steam: '
MAX_SIZE = 64 << 20
MAX_OUTPUT = 256 << 20
MAX_MEMORY = 4 << 30
SAVE_SECONDS = 20    # for one save
TOTAL_SECONDS = 30   # for all of them. What isn't done by then is stopped, and comes in at the next start
SLOW_STARTS = 3      # a save that took too long at this many starts is only tried once a day from then on
DAY = 24 * 60 * 60
WORKERS = 4
NO_TIME = 'there was no time left, and it comes in at the next start'


class LeftAlone(Exception):
    """A save that can't come in as it is."""


class NotNow(LeftAlone):
    """The same, but it may well work at the next start."""


class TooSlow(NotNow):
    """It had all the time that a save gets, and wasn't done. The Frame may have been busy."""


def read_settings(config):
    """Whether Copy Steam Saves is on."""
    section = ''
    try:
        for line in (config / 'settings.cfg').read_text(errors='replace').splitlines():
            line = line.strip()
            if line.startswith('['):
                section = line.strip('[]').lower()
            elif section == 'vr' and line.partition('=')[0].strip().lower() == 'copy steam saves':
                return line.partition('=')[2].strip().lower() != 'false'
    except OSError:
        pass
    return True


def read_config(config):
    """The data folders and content files that the game plays from."""
    data, content = [], set()
    for line in (config / 'openmw.cfg').read_text(errors='surrogateescape').splitlines():
        key, _, value = line.partition('=')
        value = value.strip()
        if key.strip() == 'content':
            content.add(value.lower())
        elif key.strip() == 'data':
            if value.startswith('"'):
                value = re.sub(r'[\\&](.)', r'\1', value[1:value.rfind('"')])
            data.append(Path(value))
    return data, content


def save_folders(home, data):
    """The Saves folder of each copy of the original that Steam has, or that the game plays from."""
    games = [folder.parent if folder.name.lower() == 'data files' else folder for folder in data]
    for library in steam_libraries(home):
        try:
            manifest = (library / 'steamapps/appmanifest_22320.acf').read_text(errors='replace')
        except OSError:
            manifest = ''
        match = re.search(r'"installdir"\s+"([^"\n/]+)"', manifest)
        games.append(library / 'steamapps/common' / (match.group(1) if match else 'Morrowind'))
    seen = set()
    for game in games:
        try:
            folders = [entry for entry in game.iterdir() if entry.name.lower() == 'saves' and entry.is_dir()]
        except OSError:
            continue
        for folder in folders:
            folder = folder.resolve()
            if folder not in seen:
                seen.add(folder)
                yield folder


def stamp(path):
    info = path.stat()
    return [info.st_size, info.st_mtime_ns]


def read_original(path):
    """The save's bytes, without changing even the time that it was last read, where that's allowed."""
    before = stamp(path)
    try:
        handle = os.open(path, os.O_RDONLY | getattr(os, 'O_NOATIME', 0))
    except PermissionError:
        handle = os.open(path, os.O_RDONLY)
    with os.fdopen(handle, 'rb') as source:
        raw = source.read(MAX_SIZE + 1)
    if len(raw) != before[0] or stamp(path) != before:
        raise NotNow('it was still being written')
    return raw


def masters(raw):
    """Checks that this is a whole Morrowind save, and returns the plugins that it was made with."""
    if raw[:4] != b'TES3' or len(raw) < 324 or raw[16:20] != b'HEDR':
        raise LeftAlone("it isn't a Morrowind save")
    if struct.unpack_from('<I', raw, 28)[0] != 32:
        raise LeftAlone("it's a plugin, not a save")
    at = records = 0
    while at < len(raw):
        if at + 16 > len(raw):
            raise LeftAlone('its end is missing')
        at += 16 + struct.unpack_from('<I', raw, at + 4)[0]
        records += 1
    # The header counts the records after it.
    if at != len(raw) or records <= struct.unpack_from('<I', raw, 320)[0]:
        raise LeftAlone('its end is missing')

    result = []
    at, end = 16, 16 + struct.unpack_from('<I', raw, 4)[0]
    while at + 8 <= end:
        name, size = struct.unpack_from('<4sI', raw, at)
        if name == b'MAST':
            result.append(raw[at + 8:min(at + 8 + size, end)].rstrip(b'\0').decode('cp1252', 'replace'))
        at += 8 + size
    return result


def missing_plugins(raw, content):
    return [name for name in masters(raw) if name.lower() not in content]


def convert(raw, name, options, temporary, deadline):
    """Runs the importer on a copy of the save. Returns the converted file."""
    seconds = min(options.save_seconds, deadline - time.monotonic())
    if seconds <= 0:
        raise NotNow(NO_TIME)
    source = temporary / (name + '.ess')
    target = temporary / (name + '.omwsave')
    source.write_bytes(raw)
    env = os.environ.copy()
    env['LD_LIBRARY_PATH'] = str(options.build / 'lib') + ':' + env.get('LD_LIBRARY_PATH', '')

    def limit():
        resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))
        resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_OUTPUT, MAX_OUTPUT))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    command = [str(options.build / 'openmw-essimporter'), '--replace', 'config', '--config', str(options.config),
               '--user-data', str(options.user_data), '--resources', str(options.build / 'resources'),
               '--label', LABEL, str(source), str(target)]
    try:
        result = subprocess.run(command, env=env, cwd=temporary, stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=seconds, preexec_fn=limit)
    except subprocess.TimeoutExpired:
        if seconds < options.save_seconds:
            raise NotNow(NO_TIME) from None
        raise TooSlow('it took too long to convert, and is tried again later') from None
    if result.returncode or not target.is_file():
        reason = re.findall(r'^Error: (.*)', result.stderr.decode(errors='replace'), re.M)
        if result.returncode < 0:
            reason = ['the importer stopped with signal %d' % -result.returncode]
        raise LeftAlone("it couldn't be converted (%s)" % (reason[-1][:200] if reason else 'no reason given'))
    return target


def character_folder(raw):
    """OpenMW has a folder for each character. The name is in the header, after the player's health and cell."""
    end = 16 + struct.unpack_from('<I', raw, 4)[0]
    at = raw.find(b'GMDT', 16, end)
    name = raw[at + 8 + 92:at + 8 + 124].split(b'\0')[0].decode('cp1252', 'replace') if at >= 0 else ''
    return 'Steam_' + re.sub(r'[^A-Za-z0-9]', '_', name)[:32]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def digest_file(path):
    try:
        return digest(path.read_bytes())
    except OSError:
        return None


def place(converted, folder, name, old, mtime):
    """Puts the converted save in the load menu's folder, without touching anything that the player has saved."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (name + '.omwsave')
    number = 1
    while target.exists() and not (old and target.name == Path(old['copy']).name
                                   and folder.name == Path(old['copy']).parent.name
                                   and digest_file(target) == old['copy_sum']):
        number += 1
        target = folder / ('%s_%d.omwsave' % (name, number))
    copied = digest_file(converted)
    os.utime(converted, ns=(mtime, mtime))
    os.replace(converted, target)
    return target, copied


class Importer:
    def __init__(self, options):
        self.options = options
        self.saves = options.user_data / 'saves'
        self.list = self.saves / 'steam_saves.json'
        self.notes = []
        try:
            self.known = json.loads(self.list.read_text())['saves']
            if not all(isinstance(value, dict) for value in self.known.values()):
                raise ValueError
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.known = {}
        self.data, self.content = read_config(options.config)
        # Saves that were left alone are worth another go when the importer or the plugins have changed.
        self.version = digest(repr((stamp(options.build / 'openmw-essimporter'), sorted(self.content))).encode())[:16]

    def note(self, path, text):
        self.notes.append('%s: %s' % (path.name, text))

    def find(self, home):
        found = []
        for folder in save_folders(home, self.data):
            try:
                entries = [entry for entry in folder.iterdir() if entry.suffix.lower() == '.ess' and entry.is_file()]
                found += [(stamp(entry), entry) for entry in entries]
            except OSError as error:
                self.notes.append('%s: %s' % (folder, error.strerror))
        return sorted(found, key=lambda item: -item[0][1])

    def is_done(self, now, path):
        entry = self.known.get(str(path))
        if entry and self.slow_starts(entry, now) >= SLOW_STARTS and 0 <= time.time() - entry['slow']['last'] < DAY:
            self.note(path, 'left alone for now, because it keeps taking too long to convert. It\'s tried once a day')
            return True
        if not entry or entry.get('stamp') != now:
            return False
        if 'error' in entry:
            if entry.get('version') != self.version:
                return False
            self.note(path, 'left alone, because ' + entry['error'])
        return True

    def slow_starts(self, entry, now):
        """How many starts in a row this same save has taken too long, with this importer and these plugins."""
        slow = entry.get('slow', {})
        return slow['starts'] if slow.get('stamp') == now and slow.get('version') == self.version else 0

    def bring_in(self, now, path, temporary, number, deadline):
        """Returns the save's new entry for the list."""
        if now[0] > MAX_SIZE:
            raise LeftAlone("it's too big")
        raw = read_original(path)
        missing = missing_plugins(raw, self.content)
        if missing:
            raise LeftAlone("this game doesn't have " + ', '.join(missing))
        checksum = digest(raw)
        old = self.known.get(str(path))
        for entry in self.known.values():
            if entry.get('sum') == checksum and 'copy' in entry:
                return {key: entry[key] for key in ('sum', 'copy', 'copy_sum')} | {'stamp': now}, None
        converted = convert(raw, str(number), self.options, temporary, deadline)
        name = 'Steam_' + (re.sub(r'[^A-Za-z0-9]', '_', path.stem)[:48] or 'save')
        entry = {'stamp': now, 'sum': checksum}
        return entry, (converted, self.saves / character_folder(raw), name, old if old and 'copy' in old else None)

    def run(self, home):
        deadline = time.monotonic() + self.options.total_seconds
        waiting = [item for item in self.find(home) if not self.is_done(*item)]
        if not waiting:
            return
        from concurrent.futures import ThreadPoolExecutor  # it takes a while to load, so not at every start
        temporary = self.options.user_data / 'steam-saves.tmp'
        shutil.rmtree(temporary, ignore_errors=True)
        temporary.mkdir(parents=True)

        def work(item):
            number, (now, path) = item
            if time.monotonic() > deadline:
                return NotNow(NO_TIME)
            try:
                return self.bring_in(now, path, temporary, number, deadline)
            except LeftAlone as reason:
                return reason
            except Exception as error:  # whatever is wrong with one save, the others and the game go on
                return NotNow('something went wrong (%s)' % error)

        try:
            with ThreadPoolExecutor(WORKERS) as pool:
                for (now, path), result in zip(waiting, pool.map(work, enumerate(waiting))):
                    if isinstance(result, LeftAlone):
                        self.note(path, 'left alone, because ' + str(result))
                        # Keep what's known about an earlier version of it, so its copy can still be replaced.
                        entry = dict(self.known.get(str(path), {}))
                        if isinstance(result, TooSlow):
                            entry['slow'] = {'stamp': now, 'version': self.version, 'last': time.time(),
                                             'starts': self.slow_starts(entry, now) + 1}
                        elif isinstance(result, NotNow):
                            continue
                        else:
                            entry.update(stamp=now, error=str(result), version=self.version)
                        self.known[str(path)] = entry
                    else:
                        entry, converted = result
                        # The same save can be in two folders, and then it comes in once.
                        twin = next((known for known in self.known.values()
                                     if known.get('sum') == entry['sum'] and 'copy' in known), None)
                        if twin:
                            entry = dict(entry, copy=twin['copy'], copy_sum=twin['copy_sum'])
                        elif converted:
                            target, copied = place(*converted, now[1])
                            entry.update(copy=str(target.relative_to(self.saves)), copy_sum=copied)
                            self.note(path, 'copied to ' + entry['copy'])
                        self.known[str(path)] = entry
                    # After each one, so that nothing comes in twice if this is stopped halfway.
                    atomic_write(self.list, json.dumps({'version': 1, 'saves': self.known}, indent=1) + '\n')
        finally:
            shutil.rmtree(temporary, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--user-data', type=Path, required=True)
    parser.add_argument('--save-seconds', type=float, default=SAVE_SECONDS, help=argparse.SUPPRESS)
    parser.add_argument('--total-seconds', type=float, default=TOTAL_SECONDS, help=argparse.SUPPRESS)
    options = parser.parse_args()
    notes = ['Copy Steam Saves is off']
    try:
        if read_settings(options.config):
            importer = Importer(options)
            notes = importer.notes
            importer.run(Path.home())
    except Exception as error:  # the game starts whatever happens here
        notes.append('Stopped: %s' % error)
    try:
        atomic_write(options.config / 'steam-saves.log', ''.join(note + '\n' for note in notes))
    except OSError:
        pass
    for note in notes:
        print('Steam saves:', note)
    return 0


if __name__ == '__main__':
    sys.exit(main())
