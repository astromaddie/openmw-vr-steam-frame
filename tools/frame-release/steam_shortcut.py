#!/usr/bin/env python3
"""Adds, updates, finds and removes OpenMW Frame's entry in the Steam library on a Steam Frame.

    steam_shortcut.py add TITLE LAUNCHER START_DIR [--vr] [--icon PNG] [--art DIR]
                          [--refresh HZ] [--eye PIXELS] [--keep-steam]
    steam_shortcut.py remove LAUNCHER [--keep-steam]
    steam_shortcut.py appid TITLE LAUNCHER       (prints the app ids in use, one per line)

add looks for an entry that's already this game: first one that starts LAUNCHER, then one
called TITLE that starts another OpenMW Frame launcher. If it finds one, the entry keeps its
app id, name, playtime, launch options, tags, artwork and compatibility tool, and only a
launcher, start folder, icon or VR flag that's wrong is changed. An entry that has the title
but starts something else is left alone. remove only takes away entries that start LAUNCHER.

Steam reads its shortcuts when it starts and writes them back when it stops, so it's stopped
while they change and started again after. If nothing has to change it isn't stopped.
--keep-steam never stops it, and refuses if something has to change while it's running.

--art is a folder with header, capsule, hero, logo and icon pictures (.jpg or .png). Only the
ones an entry doesn't have are copied. --refresh and --eye are SteamVR's own settings for the
app (preferredRefreshRate, resolutionOverride), and values that are already set stay. Without
one, a new entry is offered 72 Hz whatever the app asks for (2026-10-16).

Every Steam account on the device is looked at. Before a file is written, the one that was
there is copied beside it as *.openmw-backup.
"""
import binascii
import glob
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time

STEAM = os.path.expanduser("~/.local/share/Steam")
STEAMVR_SETTINGS = os.path.expanduser("~/.config/openvr/config/steamvr.vrsettings")
VRCMD = os.environ.get("VRCMD", "/opt/steamvr/bin/linuxarm64/vrcmd")
LAUNCHER_NAME = "OpenMW Frame"   # the file name scripts/frame_setup.py gives every launcher
ART = {"header": "%d", "capsule": "%dp", "hero": "%d_hero", "logo": "%d_logo", "icon": "%d_icon"}


# ---- files ---------------------------------------------------------------------

def read_file(path):
    with open(path, "rb") as source:
        return source.read()


def replace_file(path, data):
    """Writes data in place of path, with the old file kept as *.openmw-backup."""
    if os.path.exists(path):
        shutil.copy2(path, path + ".openmw-backup")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "wb") as out:
        out.write(data)
    os.replace(path + ".tmp", path)


def vdf_read(data, i=0):
    out = []   # an ordered list of (key, value): a map's order is kept
    while True:
        kind = data[i]
        i += 1
        if kind == 0x08:
            return out, i
        end = data.index(b"\x00", i)
        key = data[i:end].decode("utf-8", "surrogateescape")
        i = end + 1
        if kind == 0x00:
            value, i = vdf_read(data, i)
        elif kind == 0x01:
            end = data.index(b"\x00", i)
            value = data[i:end].decode("utf-8", "surrogateescape")
            i = end + 1
        elif kind == 0x02:
            value = struct.unpack("<I", data[i:i + 4])[0]
            i += 4
        else:
            raise ValueError("unknown VDF field type %d at %d" % (kind, i - 1))
        out.append((key, value))


def vdf_write(items):
    out = bytearray()
    for key, value in items:
        k = key.encode("utf-8", "surrogateescape") + b"\x00"
        if isinstance(value, list):
            out += b"\x00" + k + vdf_write(value) + b"\x08"
        elif isinstance(value, int):
            out += b"\x02" + k + struct.pack("<I", value & 0xFFFFFFFF)
        else:
            out += b"\x01" + k + value.encode("utf-8", "surrogateescape") + b"\x00"
    return bytes(out)


def load_shortcuts(config):
    """The account's entries, each an ordered list of fields."""
    path = os.path.join(config, "shortcuts.vdf")
    if not os.path.exists(path):
        return []
    data = read_file(path)
    if not data:
        return []
    try:
        items, _ = vdf_read(data)
        (name, entries), = items
        # a file that doesn't come back out byte for byte isn't one to rewrite
        if name.lower() != "shortcuts" or vdf_write(items) + b"\x08" != data:
            raise ValueError("not laid out as expected")
    except (ValueError, IndexError, struct.error) as error:
        raise SystemExit("I can't read %s (%s), so I haven't changed anything" % (path, error))
    return [entry for _, entry in entries]


def save_shortcuts(config, entries):
    items = [("shortcuts", [(str(i), entry) for i, entry in enumerate(entries)])]
    replace_file(os.path.join(config, "shortcuts.vdf"), vdf_write(items) + b"\x08")


def accounts():
    """Each Steam account's config folder. (userdata/0 belongs to nobody.)"""
    return sorted(path for path in glob.glob(os.path.join(STEAM, "userdata/*/config"))
                  if path.split("/")[-2].isdigit() and path.split("/")[-2] != "0")


def account_name(config):
    return "Steam account " + config.split("/")[-2]


# ---- entries -------------------------------------------------------------------

def field(entry, name, default=""):
    for key, value in entry:
        if key.lower() == name.lower():
            return value
    return default


def set_field(entry, name, value):
    for i, (key, _) in enumerate(entry):
        if key.lower() == name.lower():
            entry[i] = (key, value)
            return
    entry.append((name, value))


def unquoted(command):
    """The path in an Exe or StartDir field, which Steam writes with or without quotes."""
    command = command.strip()
    return command[1:].split('"')[0] if command.startswith('"') else command


def same_path(a, b):
    return bool(a) and (os.path.normpath(a) == os.path.normpath(b) or os.path.realpath(a) == os.path.realpath(b))


def is_our_launcher(path):
    """A launcher written by frame_setup.py, from any profile, or where one used to be."""
    if os.path.basename(path) != LAUNCHER_NAME:
        return False
    try:
        return b"/openmw_vr" in read_file(path)
    except FileNotFoundError:
        return True
    except OSError:
        return False


def starting(entries, launcher):
    return [e for e in entries if not field(e, "Devkit", 0) and same_path(unquoted(field(e, "Exe")), launcher)]


def find_entry(entries, title, launcher):
    """(the entry that's already this game or None, entries with its title that aren't it)"""
    named = [e for e in entries if field(e, "AppName") == title and not field(e, "Devkit", 0)]
    others = [e for e in named if not is_our_launcher(unquoted(field(e, "Exe")))]
    found = starting(entries, launcher) or [e for e in named if e not in others]
    others = [e for e in others if e not in found]
    # with more than one, the one that has been played
    return max(found, key=lambda e: field(e, "LastPlayTime", 0), default=None), others


def changes(entry, launcher, start_dir, icon, vr):
    out = {}
    if not same_path(unquoted(field(entry, "Exe")), launcher):
        out["Exe"] = '"%s"' % launcher
        out["StartDir"] = '"%s"' % start_dir
    elif not os.path.isdir(unquoted(field(entry, "StartDir"))):
        out["StartDir"] = '"%s"' % start_dir
    if icon and not os.path.exists(field(entry, "icon")):
        out["icon"] = icon
    if vr and not field(entry, "OpenVR", 0):
        out["OpenVR"] = 1
    return out


def new_entry(entries, title, launcher, start_dir, icon, vr):
    exe = '"%s"' % launcher
    # Steam's own id for a shortcut: crc32 of the quoted program and the name, with the top bit set
    appid = binascii.crc32((exe + title).encode("utf-8", "surrogateescape")) | 0x80000000
    while any(field(e, "appid", 0) == appid for e in entries):
        appid = (appid + 1) | 0x80000000
    return [("appid", appid), ("appname", title), ("Exe", exe), ("StartDir", '"%s"' % start_dir),
            ("icon", icon), ("ShortcutPath", ""), ("LaunchOptions", ""), ("IsHidden", 0),
            ("AllowDesktopConfig", 1), ("AllowOverlay", 1), ("OpenVR", int(vr)),
            ("Devkit", 0), ("DevkitGameID", ""), ("DevkitOverrideAppID", 0),
            ("LastPlayTime", 0), ("FlatpakAppID", ""), ("tags", [])]


def fill_art(config, art, appid):
    grid = os.path.join(config, "grid")
    os.makedirs(grid, exist_ok=True)
    for source, name in ART.items():
        if glob.glob(os.path.join(grid, name % appid + ".*")):
            continue
        for ext in (".jpg", ".png"):
            if os.path.exists(os.path.join(art, source + ext)):
                shutil.copyfile(os.path.join(art, source + ext), os.path.join(grid, name % appid + ext))
                break


# ---- what's kept under the app id elsewhere ------------------------------------

def remove_compat(appid):
    """Takes the app id's entry out of config.vdf's CompatToolMapping. Other sections key
    blocks by app id too, so only the text between that section's braces is touched."""
    path = os.path.join(STEAM, "config/config.vdf")
    if not os.path.exists(path):
        return
    text = read_file(path).decode("utf-8", "surrogateescape")
    m = re.search(r'\n\t*"CompatToolMapping"\n\t*\{\n', text)
    if not m:
        return
    depth, end = 1, m.end()
    while depth and end < len(text):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        end += 1
    body = re.sub(r'\t*"%d"\n\t*\{\n(?:\t*"[^"]*"\t+"[^"]*"\n)*\t*\}\n' % appid, "", text[m.end():end - 1])
    new = text[:m.end()] + body + text[end - 1:]
    if new != text:
        replace_file(path, new.encode("utf-8", "surrogateescape"))


def steamvr_settings():
    if not os.path.exists(STEAMVR_SETTINGS):
        return {}
    try:
        return json.loads(read_file(STEAMVR_SETTINGS))
    except ValueError:
        return None


def set_steamvr(appid, refresh, eye):
    """SteamVR's settings for the app, where it has none: live with vrcmd if SteamVR runs, else in its file."""
    section = "steam.app.%d" % appid
    settings = steamvr_settings()
    if settings is None:
        print("SteamVR: I can't read %s, so I left its settings alone" % STEAMVR_SETTINGS)
        return
    there = settings.get(section, {})
    for flag, key, value in (("--set-settings-float", "preferredRefreshRate", refresh),
                             ("--set-settings-int", "resolutionOverride", eye)):
        if value is None:
            continue
        if key in there:
            print("SteamVR: %s.%s stays at %s" % (section, key, there[key]))
            continue
        name = "%s.%s" % (section, key)
        live = os.path.exists(VRCMD) and subprocess.run([VRCMD, flag, name, str(value)], capture_output=True, text=True)
        if not (live and live.returncode == 0 and name + "=" in live.stdout):
            settings = steamvr_settings() or {}
            settings.setdefault(section, {})[key] = value
            replace_file(STEAMVR_SETTINGS, json.dumps(settings, indent=3).encode())
        print("SteamVR: %s set to %s" % (name, value))


def remove_steamvr(appid):
    settings = steamvr_settings()
    if settings and settings.pop("steam.app.%d" % appid, None) is not None:
        replace_file(STEAMVR_SETTINGS, json.dumps(settings, indent=3).encode())
    for path in glob.glob(os.path.join(os.path.dirname(STEAMVR_SETTINGS), "openxr/steam.app.%d_*_binding.json" % appid)):
        os.remove(path)


# ---- Steam ---------------------------------------------------------------------

def steam_running():
    return subprocess.run(["pgrep", "-x", "steam"], capture_output=True).returncode == 0


class SteamStopped:
    """Steam is stopped inside the with block, and started again if this stopped it."""

    def __init__(self, keep):
        self.keep = keep
        self.service = self.stopped = False

    def __enter__(self):
        if not steam_running():
            return
        if self.keep:
            raise SystemExit("Steam is running, and it has to be stopped to change its shortcuts")
        print("Stopping Steam for a moment ...", flush=True)
        self.service = subprocess.run(["systemctl", "--user", "is-active", "-q", "steam.service"]).returncode == 0
        self.stopped = True
        if self.service:
            subprocess.run(["systemctl", "--user", "stop", "steam.service"], check=True)
        else:
            subprocess.run(["steam", "-shutdown"], capture_output=True)
        for _ in range(60):
            if not steam_running():
                return
            time.sleep(1)
        self.__exit__()
        raise SystemExit("Steam didn't stop, so I haven't changed its shortcuts")

    def __exit__(self, *_):
        if self.service:
            subprocess.run(["systemctl", "--user", "start", "steam.service"], check=True)
            print("Steam started again.")
        elif self.stopped:
            print("Start Steam again to see the change.")


# ---- commands ------------------------------------------------------------------

def add(title, launcher, start_dir, vr, icon, art, refresh, eye, keep):
    if not accounts():
        raise SystemExit("No Steam account here yet: sign in to Steam, then run this again")

    def pending(config):
        entry, _ = find_entry(load_shortcuts(config), title, launcher)
        return entry is None or changes(entry, launcher, start_dir, icon, vr)

    for config in accounts():
        for entry in find_entry(load_shortcuts(config), title, launcher)[1]:
            print("%s: another entry called %s starts %s, so I'm leaving it alone"
                  % (account_name(config), title, unquoted(field(entry, "Exe"))))
    if any(pending(config) for config in accounts()):
        with SteamStopped(keep):
            for config in accounts():   # (read again: Steam writes them as it stops)
                entries = load_shortcuts(config)
                entry, _ = find_entry(entries, title, launcher)
                if entry is None:
                    entry = new_entry(entries, title, launcher, start_dir, icon, vr)
                    entries.append(entry)
                    did = "added"
                else:
                    update = changes(entry, launcher, start_dir, icon, vr)
                    if not update:
                        continue
                    for key, value in update.items():
                        set_field(entry, key, value)
                    did = "updated (%s)" % ", ".join(update)
                save_shortcuts(config, entries)
                print("%s: %s %s, app id %d" % (account_name(config), field(entry, "AppName"), did, field(entry, "appid")))
    else:
        print("%s is in the Steam library already, and nothing about its entry has to change." % title)

    used = set()
    for config in accounts():
        entry, _ = find_entry(load_shortcuts(config), title, launcher)
        used.add(field(entry, "appid"))
        if art:
            fill_art(config, art, field(entry, "appid"))
    for appid in sorted(used):
        set_steamvr(appid, refresh, eye)


def remove(launcher, keep):
    if not any(starting(load_shortcuts(config), launcher) for config in accounts()):
        print("No Steam library entry starts %s." % launcher)
        return
    gone = set()
    with SteamStopped(keep):
        for config in accounts():
            entries = load_shortcuts(config)
            ours = starting(entries, launcher)
            if not ours:
                continue
            save_shortcuts(config, [e for e in entries if e not in ours])
            for entry in ours:
                appid = field(entry, "appid")
                gone.add(appid)
                for name in ART.values():
                    for path in glob.glob(os.path.join(config, "grid", name % appid + ".*")):
                        os.remove(path)
                print("%s: %s removed, app id %d" % (account_name(config), field(entry, "AppName"), appid))
        for appid in gone:
            remove_compat(appid)
            remove_steamvr(appid)


def main(argv):
    flags, options, words = {"--vr", "--keep-steam"}, {"--icon", "--art", "--refresh", "--eye"}, []
    given = {}
    rest = iter(argv[1:])
    for word in rest:
        if word in flags:
            given[word] = True
        elif word in options:
            given[word] = next(rest)
        else:
            words.append(word)
    number = lambda name: int(given[name]) if name in given else None
    keep = "--keep-steam" in given
    if len(words) == 4 and words[0] == "add":
        add(*words[1:], "--vr" in given, given.get("--icon", ""), given.get("--art"),
            number("--refresh"), number("--eye"), keep)
    elif len(words) == 2 and words[0] == "remove":
        remove(words[1], keep)
    elif len(words) == 3 and words[0] == "appid":
        found = {field(e, "appid") for e in (find_entry(load_shortcuts(c), *words[1:])[0] for c in accounts()) if e}
        print("\n".join(map(str, sorted(found))))
        return 0 if found else 1
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
