#!/usr/bin/env bash
# Wraps a finished binary package (scripts/package.sh output) into the Steam Frame install zip.
#
#   tools/frame-release/make-release.sh PACKAGE.tar.xz OUT_DIR [VERSION]
#
# Writes OUT_DIR/OpenMWFrame-v<VERSION>-SteamFrame-install.zip, OUT_DIR/OpenMWFrame-v<VERSION>-source.tar.xz
# (the engine source archive that package.sh left beside the package) and OUT_DIR/SHA256SUMS.
# The repo's current scripts/setup.sh, frame_setup.py and steam_saves.py replace the package's copies
# (they're Python and shell only) and the package's own SHA256SUMS is rewritten to match.
# Refuses anything that looks like Morrowind game data or a save.
set -euo pipefail
src="${1:?package .tar.xz}"; out="${2:?output dir}"; ver="${3:-0.2.0}"
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
top="OpenMWFrame-v$ver-SteamFrame"
mkdir -p "$work/$top/app" "$work/$top/steam" "$out"; out="$(cd "$out" && pwd)"
src="$(cd "$(dirname "$src")" && pwd)/$(basename "$src")"
tar -xf "$src" -C "$work/$top/app" --strip-components=1
[[ -x "$work/$top/app/openmw_vr" ]] || { echo "no openmw_vr in the package" >&2; exit 1; }
cp "$repo/scripts/setup.sh" "$repo/scripts/frame_setup.py" "$repo/scripts/steam_saves.py" "$work/$top/app/"
chmod +x "$work/$top/app/setup.sh"
python3 - "$work/$top/app" <<'PY'
import hashlib, sys
from pathlib import Path
root = Path(sys.argv[1])
lines = [hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + str(p.relative_to(root))
         for p in sorted(root.rglob('*')) if p.is_file() and not p.is_symlink() and p.name != 'SHA256SUMS']
(root / 'SHA256SUMS').write_text('\n'.join(lines) + '\n')
PY
cp "$here/steam_shortcut.py" "$work/$top/steam/"
cp "$here/install-openmw.sh" "$work/$top/"; chmod +x "$work/$top/install-openmw.sh"
cat > "$work/$top/README.txt" <<'TXT'
OpenMW Frame: Morrowind VR on the Steam Frame

Run ./install-openmw.sh on the Frame (a terminal or SSH), or from a computer that can SSH
to it: ./install-openmw.sh --frame steamos@frame.local. It puts the program in
~/Games/OpenMWFrame, adds OpenMW Frame to your Steam library and sets up your settings
and saves in ~/.config/openmw-frame and ~/.local/share/openmw-frame.

You need your own copy of Morrowind. Install it from Steam (app 22320) and it's found by
itself, or pass --morrowind-dir /path/to/Morrowind. Tribunal and Bloodmoon are used when
they're there. No game data is in this download.

Saves from the original Morrowind show up in the load menu by themselves, marked "Steam:".
If you've been playing on a PC, start the original on the Frame once first, because Steam
only brings cloud saves down then.

./install-openmw.sh --help lists the options. Run it again to upgrade: your settings,
saves and library entry stay. ./install-openmw.sh --uninstall removes the library entry and
the program folder.

The engine is OpenMW-VR with patches, GPL-3.0. The matching source is the separate
source archive on the release page and the patches/ folder in app/.
TXT
# OpenMW's own resources hold .dds/.nif files (omw_* and similar). Morrowind's data would be .esm/.esp/.bsa etc.
if find "$work/$top" -type f \( -iname '*.esm' -o -iname '*.esp' -o -iname '*.bsa' -o -iname '*.omwsave' -o -iname '*.ess' -o -iname '*.omwaddon' -o -iname '*.omwgame' -o -iname 'morrowind.ini' \) | grep .; then
    echo "game or save data in the package" >&2; exit 1
fi
if find "$work/$top" -type f \( -iname '*.nif' -o -iname '*.dds' -o -iname '*.tga' -o -iname '*.wav' -o -iname '*.mp3' \) ! -path "$work/$top/app/resources/*" | grep .; then
    echo "game-looking assets outside OpenMW's own resources" >&2; exit 1
fi
zip="$out/OpenMWFrame-v$ver-SteamFrame-install.zip"
rm -f "$zip"
(cd "$work" && zip -qr -X "$zip" "$top")
install -m 644 "${src%.tar.xz}-source.tar.xz" "$out/OpenMWFrame-v$ver-source.tar.xz"
(cd "$out" && sha256sum "OpenMWFrame-v$ver-SteamFrame-install.zip" "OpenMWFrame-v$ver-source.tar.xz" > SHA256SUMS && cat SHA256SUMS)
