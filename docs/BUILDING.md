# Building OpenMW-VR on the Steam Frame

Everything here runs **on the headset**. The Frame's SteamOS VR image already includes a full native
toolchain (GCC 15.1, CMake 3.29, Ninja 1.12, Git, Python 3), so the build needs nothing installed into the
read-only OS and no cross-compiler. Building on the headset also guarantees the result links against exactly
the system libraries it will run with.

## Getting a shell on the headset

Use either:

- **Konsole in Desktop Mode** on the headset, or
- **SSH** from another computer (what we used). The Frame's user is `steamos`. On SteamOS that generally
  means giving the user a password in Desktop Mode (`passwd`) and enabling the SSH server
  (`sudo systemctl enable --now sshd`); then from your computer:

  ```sh
  ssh steamos@<headset-ip>
  # optional: key-based login and a short alias
  ssh-keygen -t ed25519 -f ~/.ssh/frame_ed25519 -N ""
  ssh-copy-id -i ~/.ssh/frame_ed25519.pub steamos@<headset-ip>
  printf 'Host frame\n  HostName <headset-ip>\n  User steamos\n  IdentityFile ~/.ssh/frame_ed25519\n  IdentitiesOnly yes\n' >> ~/.ssh/config
  ```

Then put this repository on the headset, for example `git clone https://github.com/stephen-moskal/openmw-vr-steam-frame.git ~/openmw-vr-steam-frame`,
or `scp -r openmw-vr-steam-frame frame:` from your computer.

## Running the build

```sh
systemd-run --user --collect --unit=openmw-vr-build -p Nice=19 -p MemoryHigh=6G -p MemoryMax=8G \
    ~/openmw-vr-steam-frame/scripts/build.sh
```

- `systemd-run --user` runs the build as a background service, so it survives an SSH disconnect.
  Running `scripts/build.sh` directly in a terminal works too.
- `Nice=19` keeps the build from competing with SteamVR, and the memory limits keep the compiler from
  pushing the rest of the system into swap. With 6 parallel jobs the build peaked at about 6 GB; the
  default is 4. Read [Memory pressure can crash the headset](#memory-pressure-can-crash-the-headset) first.
- Watch it with `tail -f ~/openmw-vr/logs/build.log`. `~/openmw-vr/logs/status` reads `RUNNING`, then `OK`
  or `FAILED <exit code>`.
- The script is resumable: run it again after a failure or an interruption and it skips finished steps,
  re-applies only missing patches and lets Ninja continue where it stopped.
- Overrides: `JOBS=<n>` sets the number of parallel compile jobs (default 4; 6 is faster when nothing else
  is running, fewer if a compiler gets `Killed`), `ROOT=<dir>` builds somewhere other than `~/openmw-vr`,
  and `REF=<tag>` builds a different OpenMW-VR tag.

Pass overrides to `systemd-run` with `-E`, for example `-E JOBS=4`.

## What build.sh does

| Step | Details |
|---|---|
| Boost 1.83.0 | SteamOS ships Boost's runtime libraries but no headers or CMake files. OpenMW needs `program_options` and `iostreams`, so they're built as static libraries into `~/openmw-vr/deps`. Only `stream.hpp` is used from iostreams, so it's built without compression filters. |
| Source | Shallow clone of the **`openmw-vr-0.51-rc1`** tag from `https://gitlab.com/madsbuvi/openmw` into `~/openmw-vr/src`. Not the `openmw-vr` branch: see [TECHNICAL-NOTES.md](TECHNICAL-NOTES.md#which-openmw-vr-source-to-build). |
| Patches | Applies each file in [`patches/`](../patches) unless it's already applied. |
| Configure | CMake with Ninja, `Release`. OpenMW's options are set to download and statically link the libraries SteamOS doesn't have (table below). The launcher, editor and wizard (Qt tools) aren't built. |
| Build | `cmake --build -- -k 0`: Ninja keeps compiling past a failure so one run shows every broken file. |

### Where each dependency comes from

| From SteamOS (dynamically linked) | Downloaded and linked statically by OpenMW's CMake | Built by build.sh |
|---|---|---|
| SDL2 2.30, FFmpeg 7.0, OpenAL Soft 1.23, LuaJIT 2.1, ICU 74, SQLite 3.45, LZ4, zlib, FreeType, libpng, libjpeg, X11, OpenGL (libglvnd → Mesa Zink) | OpenSceneGraph 3.6.5 (OpenMW's fork, commit `01cc2b58`), Bullet 3.17 (double precision), MyGUI 3.4.3, recastnavigation (OpenMW's fork, `03259f32`), yaml-cpp (`c2680200`), OpenXR SDK `release-1.0.24` (static loader with bundled jsoncpp) | Boost 1.83.0 (`program_options`, `iostreams`) |

The OpenXR loader is built into the binary, so nothing needs installing for OpenXR either. At runtime it
reads `~/.config/openxr/1/active_runtime.json`, which on the Frame points at SteamVR's ARM64 runtime.

### CMake options and why

| Option | Why |
|---|---|
| `OPENMW_USE_SYSTEM_OSG/BULLET/MYGUI/YAML_CPP=OFF` | Not packaged on SteamOS; OpenMW fetches pinned versions |
| `OPENMW_USE_SYSTEM_RECASTNAVIGATION=OFF` | Same (this is OpenMW's default) |
| `CMAKE_PREFIX_PATH=~/openmw-vr/deps`, `Boost_USE_STATIC_LIBS=ON` | Use the Boost built above |
| `CMAKE_CXX_FLAGS="-include cstdint"` | Some pinned dependencies predate GCC 13, which stopped including `<cstdint>` transitively; a precaution for GCC 15 |
| `BUILD_OPENMW_VR=ON`, `BUILD_OPENMW=ON`, `BUILD_MWINIIMPORTER=ON`, `BUILD_ESSIMPORTER=ON` | The VR game, the same engine without VR, the Morrowind.ini importer `setup.sh` uses, and the converter for original saves |
| `BUILD_LAUNCHER/OPENCS/WIZARD=OFF` | Qt tools aren't needed and would pull in more of Qt |
| Other `BUILD_*` tools `OFF` | Not needed to play; saves build time |

### Cross-compiling on an x86-64 PC

[`tools/docker/Dockerfile.cross`](../tools/docker/Dockerfile.cross) has an ARM64 cross-compiler and the same
Ubuntu ARM64 libraries as the usual build image, so the compiler runs at full speed instead of under
emulation. `scripts/build.sh` runs in it unchanged:

```sh
docker build -t openmw-frame-cross -f tools/docker/Dockerfile.cross tools/docker
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/work -v "$PWD:/repo:ro" -v "$PWD/.build:/work" \
    -e ROOT=/work -e JOBS=8 openmw-frame-cross bash /repo/scripts/build.sh
```

The host needs ARM64 emulation registered (Docker Desktop does that), because CMake runs a few small test
programs. Package the result in the ARM64 image as before: `package.sh` looks up the ARM64 libraries it bundles.

## Patches

| Patch | Why the Frame needs it |
|---|---|
| [`01-skip-osgdb-dae-without-collada.patch`](../patches/01-skip-osgdb-dae-without-collada.patch) | SteamOS has no COLLADA DOM, so the fetched OpenSceneGraph never builds its `.dae` plugin, and OpenMW's configure step fails on the missing `osgdb_dae` target. The patch drops the plugin when COLLADA is missing. Vanilla Morrowind models are NIF, so only some mods notice. |
| [`02-shadowmanager-guard.patch`](../patches/02-shadowmanager-guard.patch) | OpenMW-VR's VR GUI and laser pointer set up their render state before OpenMW has created its ShadowManager, which aborts startup with "No ShadowManager exists yet". The patch only disables shadows on them once a ShadowManager exists. The upstream source already comments out a third such call for the same reason. |
| [`03-larger-vr-ui.patch`](../patches/03-larger-vr-ui.patch) | Makes every auto-sized VR menu and HUD panel about a third larger (768 instead of 1024 pixels per meter), so Morrowind's small text is easier to read. The panels' render textures keep their size, so it costs no GPU time. Optional. |
| [`04`](../patches/04-engine-frame-input-lifecycle.patch) to [`26`](../patches/26-modal-ui-priority.patch) | This fork's controls, settings panel, scale and posture, diagnostics, menu and shutdown work. Each file starts with what it does. |
| [`27-copy-depth-with-stencil.patch`](../patches/27-copy-depth-with-stencil.patch) | Without it the game crashes as soon as an outdoor area is on screen on SteamOS 0.5.11. Stephen Moskal's patch 09. |
| [`28-skip-unused-opaque-depth-copy.patch`](../patches/28-skip-unused-opaque-depth-copy.patch) | Skips a depth copy that only post-processing and soft particles read. His patch 11. |
| [`29-single-sample-menu-textures.patch`](../patches/29-single-sample-menu-textures.patch) | The menu and HUD textures were multisampled by accident. His patch 13. |
| [`30-draw-into-the-runtime-image.patch`](../patches/30-draw-into-the-runtime-image.patch) | Draws each eye straight into SteamVR's image instead of copying it there at the end. His patch 12, merged by hand over the diagnostics here. |
| [`31-import-original-saves.patch`](../patches/31-import-original-saves.patch) | Brings over what `openmw-essimporter` used to leave out of an original save: the journal, topics, start spells, and how people behave. See [SAVES.md](SAVES.md). |
| [`32-copy-steam-saves-setting.patch`](../patches/32-copy-steam-saves-setting.patch) | The "Copy Steam Saves" switch in VR Settings. |

What patches 27 to 30 do to the frame time is in [PERFORMANCE.md](PERFORMANCE.md).

## Build output

`~/openmw-vr/build` is also the install: the engine runs in place, with its local `openmw.cfg` pointing at
`./resources`. The files that matter are `openmw_vr`, `openmw`, `openmw-iniimporter`, `openmw-essimporter`,
`openmw.cfg`, `defaults.bin`, `overrides.bin`, `settings.cfg`, `gamecontrollerdb.txt`, `openxrinteractionprofiles.xml`,
`resources/` and `lib/no_trace_marker.so`. `scripts/package.sh` copies those into the binary release.

- `settings.cfg` comes from [`config/game-settings.cfg`](../config/game-settings.cfg). OpenMW reads it after
  its own defaults and before the player's settings, so the player's file wins.
- `no_trace_marker.so` comes from [`shim/no_trace_marker.c`](../shim/no_trace_marker.c), which Stephen Moskal
  wrote. The launcher preloads it so Mesa doesn't write to the kernel's trace buffer on every draw call.

## Timing and resources

Measured on the Frame (Snapdragon 8 Gen 3, 8 cores; SteamVR running), 6 parallel jobs, nice 19:

| Phase | Time |
|---|---|
| Boost download and build | about 1 minute |
| Clone, patch, configure (includes downloading the dependencies) | under 1 minute |
| Compile and link (from scratch, 1777 steps) | about 35 minutes with 6 jobs; expect longer with the default 4 |
| Rebuild after switching from the branch to the release tag | 16 minutes (323 steps) |

Disk: about 5 GB under `~/openmw-vr`. Memory: the Lua-binding sources need about 1.2 GB per compiler, and
with 6 jobs the build peaked just under the 6 GB `MemoryHigh` limit without any compiler being killed.

## Memory pressure can crash the headset

On SteamOS 0.4.3 (kernel `6.18.0-ge66bc2ca6f8c`) the headset **crashed and rebooted** during a build: a
kernel NULL-pointer dereference in `kswapd0`, the kernel thread that reclaims memory when it runs low. At
the time the build was compiling OpenSceneGraph with 6 jobs while SteamVR was running and Steam was
installing a large game. Three earlier builds with the same settings on SteamOS 0.4.2 were fine. To make it
less likely:

- pause Steam downloads and installs, and close games, before building
- keep the default `JOBS=4` (or lower) and the `MemoryHigh`/`MemoryMax` limits
- don't wear the headset during the build. A crash only costs a reboot: `/home` is journaled ext4 and
  `build.sh` resumes where it stopped.

## Updating

- **A new OpenMW-VR release:** `REF=<new tag> scripts/build.sh`. The script switches the checkout,
  re-applies the patches and rebuilds what changed. A patch that no longer applies stops the build;
  check whether upstream fixed that issue and drop or refresh the patch.
- **A SteamOS update:** the build keeps working as long as SteamOS still ships the same library versions.
  It survived the 0.4.2 → 0.4.3 update. If `ldd ~/openmw-vr/build/openmw_vr | grep "not found"` prints
  anything, delete `~/openmw-vr/build` and run `build.sh` again.

## Uninstalling

```sh
rm -rf ~/openmw-vr ~/openmw-vr-steam-frame      # build, binaries, launcher, scripts
rm -rf ~/.config/openmw ~/.local/share/openmw   # OpenMW settings, logs and saved games
```

Then remove **OpenMW-VR** from the Steam library (Manage → Remove non-Steam game from your library).
Your Morrowind installation isn't touched by any of this.
