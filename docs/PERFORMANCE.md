# Performance

OpenMW-VR now holds 72 fps at 2160 x 2160 per eye in the places I measured on the Frame, including the trees
near Pelagiad, where it used to run at 36. It still drops frames if you sprint through the hills before
Pelagiad. Most of the fixes are Stephen Moskal's.

## Measurements, 2026-12-23

SteamOS 0.5.11, Mesa 27.0.0-devel, the Performance profile, 72 Hz, launched from Steam. Each run loads the
same save, goes to the same spot at noon in clear weather and holds the head still, then measures 20 seconds.

"Before" is the 4bbd78e release plus patch 27. The release itself can't be measured outdoors: it crashes with
a segmentation fault (exit 139) as soon as the loading screen ends. It did that in all four outdoor runs,
three near Pelagiad and one in Seyda Neen, and ran normally in the Balmora Mages Guild.

| Place | Build | New frames a second | Reprojected | CPU time submitting a frame | CPU time, all threads |
|---|---|---|---|---|---|
| Trees near Pelagiad | before, 1728 | 36 | 50% | 21.5 ms | 49.6 ms |
| | now, 1728 | 72 | 0 to 0.1% | 10.8 ms | 19.8 ms |
| | now, 2160 | 72 | 0.4% | 10.4 ms | 21.7 ms |
| Seyda Neen | before, 1728 | 72 | 3.5% | 11.5 ms | 26.6 ms |
| | now, 1728 | 72 | 0% | 7.0 ms | 14.8 ms |
| | now, 2160 | 72 | 0.1% | 9.0 ms | 16.0 ms |
| Balmora Mages Guild | before, 1728 | 72 | 0% | 3.2 ms | 8.4 ms |
| | now, 1728 | 72 | 0% | 2.8 ms | 6.3 ms |
| | now, 2160 | 72 | 0% | 2.7 ms | 6.3 ms |

The 2160 runs also have 16x anisotropic filtering and linear mipmaps. Reprojection comes from SteamVR's own
frame counters and the submit time is OpenMW's "Rendering traversals" median.

GPU time at the trees, from Mesa's GPU trace in separate runs:

| Build | Median | 95th percentile | Render passes a frame |
|---|---|---|---|
| before, 1728 | 9.9 ms | 10.9 ms | 13 |
| now, 1728 | 4.8 ms | 5.6 ms | 7 |
| now, 2160 | 6.8 ms | 7.8 ms | 7 |

The budget at 72 Hz is 13.9 ms.

### What each change does at the trees

| Added, in order | New frames a second | Reprojected | CPU time, all threads |
|---|---|---|---|
| Before | 36 | 50% | 49.6 ms |
| Preload that stops Mesa's trace markers | 72 | 12.7% | 26.3 ms |
| `transparent postpass = false` | 72 | 0.5% | 21.6 ms |
| `TU_AUTOTUNE_ALGO=profiled` | 72 | 0.3% | 22.0 ms |
| Patch 28, no unused depth copy | 72 | 0.1% | 20.7 ms |
| Patches 29 and 30, menu textures and no final copy | 72 | 0 to 0.1% | 19.8 ms |

The trace markers were the big one. Mesa's driver thread alone took 19.6 ms a frame, mostly writing a kernel
trace marker for every draw call, and it takes 3.0 ms now. From the third row on, the frame rate and
reprojection are too close together to rank the changes.

### Does it look the same?

I compared both eyes at full resolution, before and after, at 1728. In the guild no pixel differs by more
than 5 levels out of 255. Outdoors the clouds, water, leaves and people move, so about 11% of pixels at the
trees and 30% in Seyda Neen differ by more than 8. Two runs at the trees with the same engine binary, one of
them with the postpass off, differ by as much. I couldn't see anything missing or drawn wrong.

These are standing-still numbers in the Performance profile.

## Longer runs and a walk, 2026-12-24

Same setup and the same two builds. Three minutes at the trees at 2160 stayed at 72 fps from start to end, with
0.5% reprojected.

| Place | Build | New frames a second | Reprojected | GPU time, median | GPU time, 95th percentile |
|---|---|---|---|---|---|
| Pelagiad village | before, 1728 | 72 | 1.4% | | |
| | now, 2160 | 72 | 0% | | |
| Seyda Neen | before, 1728 | 72 | 37.5% | 8.4 ms | 10.5 ms |
| | now, 1728 | 72 | 0% | 5.1 ms | 6.0 ms |
| | now, 2160 | 72 | 0.4% | 8.0 ms | 9.0 ms |
| Balmora Mages Guild | now, 1728 | 72 | 0% | 2.3 ms | 3.0 ms |
| | now, 2160 | 72 | 0% | 3.4 ms | 4.2 ms |

The Seyda Neen and guild runs had Mesa's GPU trace on, which slows the old build down more. That's probably why
it reprojects so much here and only 3.5% in the first table. The old build's trace in the guild counted
two frames for each one shown, so I left it out.

The walk is a script that runs from Seyda Neen past Pelagiad for three minutes with Speed at 100, using the
game's own movement, so new cells load on the way.

| Build | New frames a second | Reprojected |
|---|---|---|
| before, 1728 | 50 | 38.2% |
| now, 2160 | 70 | 8.5% |

The new build runs at 66 to 72 fps through the hills between Seyda Neen and Pelagiad, and holds 72 after that.
New cells don't hitch much: where the script ran into one with no jump or screenshot close by, the longest gap
between two frames was 39 ms. The script jumps ahead when it gets stuck on something,
9 times in the new run and 13 in the old one, so the two didn't follow exactly the same path.

## Older measurements, October 2026

These are from before all of the above, on SteamOS 0.4, and come from Stephen Moskal's original port.

SteamVR logs a summary for each app session. After quitting, `journalctl --user | grep -A6 "Process openmw_vr"`
shows how many frames the compositor *presented* (72 per second), how many of those were *reprojected*
because the game didn't deliver a new frame in time, and the game's average CPU and GPU time per frame.

| Session (2026-10-01) | Clocks | Eye resolution | CPU per frame | GPU per frame | Reprojected | Game's own rate |
|---|---|---|---|---|---|---|
| 11.6 min of play | SteamOS default | 1440×1440 | 15.3 ms | 28.6 ms | 57% | ~31 fps |
| 10.7 min of play, bigger UI, mirror off | SteamOS default | 1440×1440 | 16.1 ms | 28.4 ms | 55% | ~33 fps |
| 2.6 min of play | **Performance mode** | **1728×1728** | 15.4 ms | **23.1 ms** | 44% | ~40 fps |
| Main menu only, headset not worn | default | — | 6.7 ms | 29.1 ms | 51% | ~35 fps |

The budget at 72 Hz is **13.9 ms** of CPU and of GPU time per frame. "Game's own rate" is presents minus
reprojected frames, divided by the session length.

### What those numbers said

- **The game runs at about a third to half of 72 fps, and SteamVR fills the gaps.** Reprojection re-presents
  the last frame warped to the newest head pose. That's why it feels smooth enough to play.
- **SteamVR picks the resolution.** With "Auto" render resolution it recommended 1728×1728 at first, dropped
  to 1440×1440 after measuring the game at default clocks, and went back to 1728×1728 in Performance mode.
  The panels are 2160×2160, so 1440 shows less than half the pixels the display has.
- **Frame time doesn't scale with clock speed.** CPU time stayed at 15–16 ms whether the CPU was capped at
  2.0 GHz or running at up to 3.1 GHz, and the GPU reported about 29 ms at the nearly empty main menu while
  its clock sat at 310–500 MHz. So a large part of each frame is waiting and per-frame overhead, not raw
  computation. The trace markers above are probably a big part of it.
- **About 40 fps can feel worse than 36.** Between half rate (36) and full rate (72), SteamVR keeps switching
  between presenting new frames and reprojecting, so the motion cadence is uneven. That matches how
  Performance mode felt: sharper, but not smoother, maybe more stuttery.

## SteamOS clock caps

By default SteamOS limits the Frame well below what the chip can do:

| | Hardware maximum | SteamOS default | Performance mode |
|---|---|---|---|
| CPU prime core (cpu7) | 3052 MHz | 2035 MHz | 3052 MHz |
| CPU big cores (cpu2–4) | 3148 MHz | 2035 MHz | 3148 MHz |
| CPU mid cores (cpu5–6) | 2956 MHz | 2035 MHz | 2956 MHz |
| CPU little cores (cpu0–1) | 2265 MHz | 2035 MHz | 2265 MHz |
| GPU (Adreno 750) | 903 MHz | 629 MHz ("auto") | 903 MHz |

`steamosctl` reports it: in the default state `get-cpu-boost-state` is `disabled` and
`get-gpu-performance-level` is `auto` with a 629 MHz ceiling. Nothing was thermally throttled during our
tests (all cooling devices at 0, CPU around 64–71 °C). Choosing **Performance** in Steam's quick-menu
performance settings lifted both caps. It's worth using for OpenMW-VR, at the cost of more heat, fan noise
and battery drain.

## Current settings

The package ships a [`settings.cfg`](../config/game-settings.cfg) next to the engine, which sets 2160 x 2160 per
eye, 16x anisotropic filtering, linear mipmaps and no transparent postpass. OpenMW reads it even though the
launcher passes `--replace config`; `openmw.log` lists it under "Loading settings file". Your own `settings.cfg`
is read after it and wins.

- The installer asks SteamVR for 2160 too, unless SteamVR already has a size for the game. The first release
  set 1728 there, and that stays. Because the engine's size is fixed, SteamVR's resolution slider doesn't change
  it. Set the four `eye resolution` lines under `[VR]` to `auto` to get that back.
- Turn `transparent postpass` back on if you use a post-processing shader that needs the depth of
  transparent objects.

The launcher sets `TU_AUTOTUNE_ALGO=profiled` unless you've set it yourself, and preloads
`lib/no_trace_marker.so`. `OPENMW_FRAME_TRACE_MARKERS=1` leaves the preload out, for example to record a trace.
`OPENMW_VR_COPY_TO_SWAPCHAIN=1` brings back the final copy that patch 30 removes.

OpenMW's other defaults were already light: shadows, water shader and refraction, distant terrain, groundcover,
post-processing and anti-aliasing are all off; view distance is 7168 units; up to 8 lights per object.

## Next steps

1. **Multiview.** Each eye is currently culled and drawn separately ("Disabling Multiview (OSG does not
   support multiview)"). Zink supports `GL_OVR_multiview2`, but OpenMW's multiview path needs an
   OpenSceneGraph with `OSG_HAS_MULTIVIEW` (3.7 / master); the 3.6.5 fork doesn't have it. Switching OSG
   means a full rebuild and some compatibility risk. It could save a lot of the CPU time per eye.
2. **Cheaper VR GUI.** Every visible VR GUI layer renders the GUI into its own 1024×1024 texture and
   regenerates its mipmaps every frame, even when nothing changed. Outdoors with only the HUD up that's under
   0.1 ms of GPU time now, so it only matters if the CPU side turns out to cost something.
