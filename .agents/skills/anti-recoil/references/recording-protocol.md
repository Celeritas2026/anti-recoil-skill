# Recording Protocol

## Goal

The pipeline measures **camera motion relative to the first shot**, then turns it
into a mouse-movement profile. Manual mouse motion, changing weapons, moving the
mouse during the burst and changing ADS state all contaminate the measurement.

## Initial calibration clips

Record 1–3 complete bursts; 2–3 is strongly preferred.

- Same weapon, optic, sensitivity, ADS setting, resolution and FOV.
- Hold ADS for the entire burst.
- Do not manually control recoil or track a moving target.
- Keep the viewpoint otherwise still.
- Include a stable, high-contrast background. Avoid muzzle flash covering the
  whole background; the script uses RANSAC and masks the gun/HUD.
- A full magazine is ideal. The bundled Delta Force config expects 75 shots.
- Keep the same video encoder/frame rate. Higher frame rate improves shot-time
  alignment. 120 fps is preferred.

The first shot is the reference. The reticle does not need to start exactly on
the target body's centre, but keep that initial aim unchanged during the burst.

## Correction clips

Record after applying the current profile:

- 2 complete bursts are preferred for adjusting X/Y ratios;
- 1 burst can be used for skeleton/pre-fire correction, but axis ratios remain
  locked by default;
- do not manually move the mouse or manually compensate;
- do not change skins, attachments, sensitivity, ADS FOV or weapon;
- use the exact profile active at recording time. Do not use old clips against
  a newer profile version.

## Naming and sessions

Keep one folder per weapon/optic/sensitivity setup, for example:

```text
D:\recoil\{game}\{weapon}-{optic}\
  calibration-1.mp4
  calibration-2.mp4
  corrected-round1-a.mp4
  corrected-round1-b.mp4
```

Do not delete earlier profile versions. The skill stores backups under
`%LOCALAPPDATA%\FpsRecoilTuner\history\`.

## What the scripts determine

- Shot times from HUD ammunition changes;
- RPM / shot interval;
- Camera aim displacement from background feature tracking;
- Initial skeleton and per-axis compensation scale;
- Pre-fire lead, per-shot corrections and axis scales in refinement rounds.

The scripts do not infer game settings from nothing. The gains in the config
must be appropriate for the game's sensitivity/FOV/ADS conversion, or must be
corrected in later refit rounds using real recordings.
