#!/usr/bin/env bash
# Installs OpenMW Frame (Morrowind VR) on a Valve Steam Frame as an ordinary Steam library entry.
#
#   ./install-openmw.sh                        on the Frame itself (a terminal or SSH)
#   ./install-openmw.sh --frame steamos@frame.local
#                                              from a computer that can SSH to the Frame:
#                                              copies this folder over and runs it there
#   ./install-openmw.sh --uninstall            takes the library entry and the program folder
#                                              away again (your saves and settings stay)
#
# Options (they go after --frame <host> too):
#   --dir <folder>             where the program goes (default ~/Games/OpenMWFrame)
#   --title <name>             the name of a new library entry (default "OpenMW Frame", with
#                              the profile's name after it when you use --profile)
#   --profile <name>           folder name for settings and saves, under ~/.config and
#                              ~/.local/share (default openmw-frame)
#   --morrowind-dir <folder>   your Morrowind install: the folder with Morrowind.esm, or the one
#                              above it that holds "Data Files". Not needed when Morrowind is
#                              installed through Steam (app 22320), which is found by itself.
#   --import-saves <folder>    copy saves from another OpenMW profile (nothing is overwritten)
#   --purge                    with --uninstall: also delete the settings and saves
#
# No game data is included. You need your own copy of Morrowind (Tribunal and Bloodmoon are
# used when they're installed). Steam restarts once when a library entry is added, so don't run
# this while you're playing. Running it again upgrades the program and keeps your settings and
# saves. An entry that's already in your library stays as it is, with its name, playtime, artwork
# and launch options, and Steam only restarts if something about it has to change.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
install_dir=""
title=""
profile="openmw-frame"
morrowind=""
saves=""
uninstall=0
purge=0
steam_root="$HOME/.local/share/Steam"

say() { printf '%s\n' "$*"; }
die() { printf 'install-openmw: %s\n' "$*" >&2; exit 1; }

frame_target=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --frame) frame_target="${2:-}"; [[ -n "$frame_target" ]] || die "--frame needs the headset's SSH address, like steamos@frame.local"; shift 2 ;;
        --dir) install_dir="${2:-}"; [[ -n "$install_dir" ]] || die "--dir needs a folder"; shift 2 ;;
        --title) title="${2:-}"; [[ -n "$title" ]] || die "--title needs a name"; shift 2 ;;
        --profile) profile="${2:-}"; [[ -n "$profile" ]] || die "--profile needs a name"; shift 2 ;;
        --morrowind-dir) morrowind="${2:-}"; [[ -n "$morrowind" ]] || die "--morrowind-dir needs a folder"; shift 2 ;;
        --import-saves) saves="${2:-}"; [[ -n "$saves" ]] || die "--import-saves needs a folder"; shift 2 ;;
        --uninstall) uninstall=1; shift ;;
        --purge) purge=1; shift ;;
        -h|--help) sed -n '2,28p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "unknown option $1" ;;
    esac
done
[[ "$profile" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || die "--profile must be a plain folder name (letters, digits, . _ -)"
if [[ -z "$title" ]]; then
    title="OpenMW Frame"
    [[ "$profile" == openmw-frame ]] || title="OpenMW Frame ($profile)"
fi

# ---- from a computer: run it on the Frame ---------------------------------------
if [[ -n "$frame_target" ]]; then
    tmp="/tmp/openmw-install-$$"
    args=(--title "$title" --profile "$profile")
    [[ -z "$install_dir" ]] || args+=(--dir "$install_dir")
    [[ -z "$morrowind" ]] || args+=(--morrowind-dir "$morrowind")
    [[ -z "$saves" ]] || args+=(--import-saves "$saves")
    (( uninstall )) && args+=(--uninstall)
    (( purge )) && args+=(--purge)
    say "Copying the installer to $frame_target ..."
    ssh -n "$frame_target" "mkdir -p $tmp"
    scp -q -r "$here"/. "$frame_target:$tmp/"
    status=0
    ssh -t "$frame_target" "bash $tmp/install-openmw.sh $(printf '%q ' "${args[@]}")" || status=$?
    ssh -n "$frame_target" "rm -rf $tmp"
    exit $status
fi

[[ -n "$install_dir" ]] || install_dir="$HOME/Games/OpenMWFrame"
# a folder given as ~/x or $HOME/x means the Frame's home
for v in install_dir morrowind saves; do
    p="${!v}"
    p="${p/#\~/$HOME}"
    p="${p/#\$HOME/$HOME}"
    printf -v "$v" '%s' "$p"
done
[[ "$install_dir" == /* ]] || die "--dir needs a full path"

[[ "$(uname -m)" == "aarch64" && -d "$steam_root" ]] \
    || die "run this on the Steam Frame (or use --frame steamos@<headset> from a computer)"

config_dir="${XDG_CONFIG_HOME:-$HOME/.config}/$profile"
data_dir="${XDG_DATA_HOME:-$HOME/.local/share}/$profile"
launcher="$data_dir/OpenMW Frame"

game_running() { pgrep -f '[r]eaper SteamLaunch' >/dev/null 2>&1; }
helper="$here/steam/steam_shortcut.py"

# ---- uninstall -------------------------------------------------------------------
if (( uninstall )); then
    game_running && die "a game is running; quit it first (Steam restarts once to drop the entry)"
    python3 "$helper" remove "$launcher"
    rm -f "$launcher" "$config_dir/frame-install.json"
    # Another profile can start the same program folder.
    others="$(grep -lsF -e "$install_dir/openmw_vr" -e "$(realpath -m "$install_dir")/openmw_vr" "$(dirname "$data_dir")"/*/"OpenMW Frame" || true)"
    if [[ -n "$others" ]]; then
        say "I kept $install_dir, because this still starts it: $others"
    elif [[ -f "$install_dir/openmw_vr" ]]; then
        rm -rf "$install_dir"
    fi
    rmdir "$(dirname "$install_dir")" 2>/dev/null || true
    if (( purge )); then
        rm -rf "$config_dir" "$data_dir"
        say "OpenMW Frame is uninstalled, and its settings and saves are deleted."
    else
        say "OpenMW Frame is uninstalled. Your settings are in $config_dir and your saves in $data_dir/saves."
    fi
    exit 0
fi

[[ -x "$here/app/openmw_vr" ]] || die "no app/openmw_vr next to this script"
game_running && die "a game is running; quit it first (Steam may restart during the install)"
command -v python3 >/dev/null || die "python3 is needed"

# ---- files -----------------------------------------------------------------------
say "Installing to $install_dir ..."
mkdir -p "$install_dir"
# The program files are replaced as a set; settings and saves live in $config_dir and $data_dir.
for item in "$here"/app/*; do
    rm -rf "${install_dir:?}/$(basename "$item")"
done
cp -a "$here/app/." "$install_dir/"
rm -rf "$install_dir/steam"
mkdir -p "$install_dir/steam"
cp "$here/steam/steam_shortcut.py" "$install_dir/steam/"
chmod +x "$install_dir/openmw_vr" "$install_dir/openmw" "$install_dir/openmw-iniimporter" \
    "$install_dir/openmw-essimporter" "$install_dir/setup.sh"

# ---- profile, Morrowind data, launcher ---------------------------------------------
args=("$install_dir" --no-steam --profile "$profile")
[[ -z "$morrowind" ]] || args+=(--morrowind-dir "$morrowind")
[[ -z "$saves" ]] || args+=(--import-saves "$saves")
status=0
python3 "$install_dir/frame_setup.py" "${args[@]}" || status=$?
if (( status == 3 )); then
    cat <<EOT

The program is installed, but I couldn't find Morrowind. No game data comes with
this download. Do one of these, then run this installer again:

  - Install Morrowind from your Steam library (Steam app 22320) on the Frame.
  - Or copy your own Morrowind folder (the one holding "Data Files") to the Frame
    and run this with --morrowind-dir /path/to/Morrowind.

Your settings and saves are kept between runs.
EOT
    exit 0
elif (( status != 0 )); then
    exit "$status"
fi
[[ -x "$launcher" ]] || die "the launcher wasn't made at $launcher"

# ---- the library entry -------------------------------------------------------------
say "Checking the Steam library ..."
python3 "$install_dir/steam/steam_shortcut.py" add "$title" "$launcher" "$install_dir" --refresh 72 --eye 2160

cat <<EOF

Done. Start OpenMW Frame from your Steam library (not from a terminal, or the controllers
won't reach it). It opens in VR.

Settings: $config_dir
Saves:    $data_dir/saves
No game data is included in this download. Morrowind is read where it was found
(see data= in $config_dir/openmw.cfg).
EOF
