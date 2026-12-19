# Profile Schema

The skill writes `fps-recoil-profile` JSON files.

## Core fields

| Field | Meaning |
|---|---|
| `schema` | `fps-recoil-profile` |
| `schema_version` | Currently `1` |
| `name`, `game` | Human-readable identifiers |
| `shot_count` | Number of shots in a magazine/burst |
| `shot_interval_ms` | Callable/shot interval measured from the HUD |
| `gain_x_counts_per_px`, `gain_y_counts_per_px` | Nominal pixel-to-mouse-count gains |
| `scale_x`, `scale_y` | Effective X and Y multipliers. Changing them changes the whole skeleton plus corrections |
| `scale` | Legacy overall value kept as `sqrt(scale_x * scale_y)` by the GUI |
| `steps` | Shots 2..N; each has `dx_right_px`, `dy_up_px`, optional per-step `scale_x`, `scale_y` |
| `microstep_hz` | Mouse-movement update rate; 125 Hz is the current default |
| `post_shot_delay_ms`, `smooth_end_margin_ms` | Start/end margin of each movement interval |
| `hold_threshold_ms` | Left-button hold time before the helper starts |
| `pre_fire_lead_x_fraction`, `pre_fire_lead_y_fraction` | Fraction 0..1 of each step's correction moved into the interval before its shot |
| `aim_correction_x_px_by_shot`, `aim_correction_y_px_by_shot` | Cumulative per-shot correction in screen-pixel units; applied before each shot |
| `requires_rmb_held` | If true, replay only starts when RMB was already down at LMB down; set false for weapons/games without hold-ADS |
| `require_game_foreground` | Optional foreground-process gate |
| `target_process_names`, `target_window_title_contains` | Foreground filter used when that gate is enabled |
| `release_pulse`, `release_guard_ms`, `release_guard_interval_ms` | Idempotent UP-event cleanup after releasing a burst; intended for games that occasionally lose the physical release |
| `revision`, `refit_history`, `calibration` | Provenance and round history |

## Direction conventions

- `dx_right_px`: recoil displacement of the aim to the **right**.
- `dy_up_px`: recoil displacement of the aim **up**. The helper emits a
  positive downward mouse count to cancel it.
- `aim_correction_*`: positive pixels mean move the aim **down/right** before
  that shot. They are anchored at shot 1 (`index 0 = 0`) so an initially
  off-centre reticle is not baked into the skeleton.

## Axis scale and corrections

`scale_x`/`scale_y` are canonical. The GUI computes the “overall” slider as
`sqrt(scale_x * scale_y)`; moving overall scales both axes proportionally,
while changing X or Y changes only that axis and updates the overall value.

Corrections are stored in screen-pixel units and converted by the runtime using
the effective axis gain (`gain * scale`). For this reason, changing an axis
scale also scales its correction arrays. The refit tool accounts for that when
searching for a new axis scale.

## Refit history

Each successful refit increments `revision` and appends a record containing:

- input clip names;
- residual correlation per axis;
- before/after scale and lead;
- predicted residual RMS;
- input and output count totals.

Do not edit history entries manually unless debugging a profile.
