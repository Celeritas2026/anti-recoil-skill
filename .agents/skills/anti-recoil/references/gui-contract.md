# GUI and Runtime Contract

## State directory

Default:

```text
%LOCALAPPDATA%\FpsRecoilTuner
```

Override for development with the `FPS_RECOIL_STATE_DIR` environment variable.

Files:

| File | Purpose |
|---|---|
| `profiles/*.json` | Profile library |
| `active_profile.json` | Currently applied profile; hot-reloaded by the runtime |
| `helper.status` | Runtime state (idle/active/elevated/profile/scale/numeric summary) |
| `helper.log` | Concise runtime log |
| `helper.pid` | PIDs for start/stop checks |
| `stop.flag` | Created by the GUI to ask the runtime to exit |
| `history/*.json` | Backups created by calibration/refit |

## UI behavior required

If a generated desktop panel is missing or needs replacement, it must provide:

1. profile list, import and selection;
2. a script toggle that launches the elevated runtime and can request a stop;
3. linked overall/X/Y sliders with the semantics in `profile-schema.md`;
4. live helper state from `helper.status`;
5. concise recent log output.

The included `scripts/recoil_desktop.pyw` implements this contract with Tkinter.
It writes the selected profile to `active_profile.json`; the runtime reloads it
after the left mouse button is released (~0.2 s) while the helper is not in a
compensated burst.

## Starting the runtime

The UI requests elevation with Windows `ShellExecuteW(..., "runas", ...)`. The
runtime chooses the active profile and performs its own self-check. Keep the UI
unelevated unless a specific installation requires otherwise; only the runtime
needs administrator rights to inject input into a High-integrity game.

The runtime:

- polls physical buttons and does not install a global low-level hook;
- stops queuing movement immediately when the active hold ends;
- sends only relative mouse movement plus optional idempotent button-up cleanup;
- writes status at most once per second;
- hot-reloads the active profile without restarting.

## Packaging

For a Python-installed skill, `launch_gui.cmd` starts the `.pyw` file. For a
portable release, build the GUI and runtime separately with PyInstaller; the
helper must remain a separate elevated process. The analysis scripts can stay
as bundled Python scripts because they run before the runtime starts.
