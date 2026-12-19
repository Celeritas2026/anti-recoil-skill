# Failure Modes and Fixes

## Shot detection count is wrong

Symptoms: `expected 75 shots ... tried white_diff (...)`.

1. Check `hud.ammo_crop` and `hud.ammo_roi`; coordinates are `[x, y, w, h]` for
   the crop and `[x0, y0, x1, y1]` inside it.
2. Check whether the game has white ammo digits, red low-ammo digits, or both.
   Set `hud.use_red_phase` accordingly.
3. The detector retries the configured `hud.white_diff_fallbacks` to recover a
   single missed digit transition.
4. If the HUD is very different, create a new config; do not lower thresholds
   until false shot events appear.
5. If the count still fails, ask the user to record a clean full burst rather
   than guessing a profile.

## Low tracking quality

Symptoms: `Too few feature matches`, low `tracking_inliers_median`, or failed
homography.

- Increase the static background area; avoid having the gun cover most of it.
- Adjust `tracking.mask_rects` to exclude the gun/HUD but not too much of the
  scene.
- Avoid muzzle flash/explosion covering the background for the whole burst.
- Keep resolution and FOV consistent. Lowering `tracking.min_inliers` is only a
  diagnostic step, not a fix for a poor recording.

## Correction axis skipped

Symptoms: `x.updated=false` because cross-clip correlation is low.

This usually means the player moved the mouse during the burst, the target
moved, or the clips were recorded with different profiles/settings. Do not force
the axis. Re-record two controlled bursts with the same profile.

A single correction clip leaves axis scale locked by default. Provide two
clips to let the tool adjust X/Y ratios.

## Wrong profile used for a correction round

Every refit assumes the videos were produced by the input profile. If the profile
was changed after recording, the measured residual is not attributable to the
new profile.

- Re-record with the currently applied profile.
- Restore the profile version used for the old videos from
  `%LOCALAPPDATA%\FpsRecoilTuner\history\`.

## Helper does not move the mouse in game

- The game runs at High integrity. Start the helper via the GUI and confirm the
  UAC prompt; the status should say `elevated=yes`.
- The profile must be active and have non-zero shots/steps.
- Log `START` means the helper saw the hold; `DONE`/`STOP` should follow.
- Do not install a global `WH_MOUSE_LL` hook. The helper uses low-overhead
  polling; the hook approach previously caused host-wide input latency.

## Firing does not stop immediately

- Keep `microstep_hz` around 100–125; do not raise it to hundreds of Hz.
- Do not use a global mouse hook.
- Set `requires_rmb_held=true` only when ADS really uses hold-right-button.
- If the game commonly loses the button-up event, enable `release_pulse` and
  use a short `release_guard_ms` (100 ms by default).
- A last queued bullet in a full-auto weapon is game-side fire cadence; compare
  with the helper stopped before treating it as a profile bug.

## GUI or runtime does not start

- Run `python scripts\check_env.py`; check Python/ffmpeg/OpenCV.
- `launch_gui.cmd` uses `pythonw`; if it is absent, run
  `python scripts\recoil_desktop.pyw` to see the error.
- If the GUI is frozen/packaged, the runtime still needs a Python interpreter or
  a separately built runtime executable.
- The helper requires Windows and an elevated process; stop it with the GUI
  button (it writes `stop.flag` in the state directory).

## Other games

The bundled config is Delta Force 2560×1600. To support another game, copy the
config and change:

- HUD crop, ROI, shot count, white/red thresholds;
- background mask rectangles;
- gains and default scale;
- foreground process/window names;
- `requires_rmb_held` and key behavior.

Use short test clips to validate shot detection and tracking before a full
calibration batch. Do not claim support for a game until its shot count and
tracking quality pass.
