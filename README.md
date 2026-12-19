<p align="right">
  <a href="README.zh-CN.md"><img src="assets/lang-zh.svg" alt="Read in Simplified Chinese" height="34"></a>
  <a href="README.md"><img src="assets/lang-en-active.svg" alt="English (current)" height="34"></a>
</p>

# Anti-Recoil Skill

Turn raw FPS spray recordings into a calibrated, smooth recoil-compensation profile, then refine it from recordings of the compensated weapon. The workflow is delivered as an Agent Skill with deterministic local scripts, a Windows mouse runtime, and a small desktop switcher.

The heavy work runs locally: shot detection, background camera tracking, curve fitting, and mouse-movement playback. AI agents only orchestrate commands and read compact JSON reports, so the workflow remains usable with small models and tight token budgets.

## AI install prompt

Paste this short prompt into an AI agent:

```text
Download and install the anti-recoil skill from https://github.com/Celeritas2026/anti-recoil-skill: copy .agents/skills/anti-recoil into your skills directory, install its dependencies, run scripts/check_env.py, and tell me when it is ready.
```

The agent should install the skill, read its `SKILL.md`, install `requirements.txt`, verify `ffmpeg`/`ffprobe`, and report readiness before asking for footage.

## Quick start

1. Record **1–3** high-bitrate, high-frame-rate videos: use the target weapon in ADS, stand a few meters from a blank wall, do not move the mouse, and hold fire until the magazine is empty. Send the videos to your AI.
2. After the AI builds and enables the profile, open the bundled desktop panel and manually adjust the overall/X/Y multipliers until recoil is nearly gone in game.
3. *(Optional)* With the current profile enabled, record **1–3** more clips under the same weapon and ADS settings: aim at a distant stationary target, do not move the mouse, and hold fire until the magazine is empty. Send them to the AI to refine the recoil skeleton.

## What it does

1. **Initial calibration** — takes 1–3 complete ADS burst recordings, finds every shot from the HUD ammo changes, estimates camera recoil with background feature tracking, and writes a base recoil skeleton.
2. **Application** — loads the profile into a low-overhead Windows helper. The runtime sends only relative mouse movement, uses about 125 Hz smooth microsteps, installs no global mouse hook, and stops immediately when the hold ends.
3. **Iterative refinement** — takes recordings made with the active profile. It fits pre-fire lead, per-shot correction curves, and X/Y scale ratios. Low-confidence axes and single-clip scale changes are gated out instead of being forced.
4. **Desktop control** — a Tkinter panel for profile selection, overall/X/Y linked scales, a live trajectory preview, helper start/stop, and recent logs.

## Requirements

- Windows for the mouse runtime; analysis scripts are Python and can run on other platforms.
- Python 3.10+.
- `ffmpeg` and `ffprobe` on `PATH`.
- Python packages from `requirements.txt` (`numpy`, `opencv-python-headless`).
- Administrator permission for the runtime when injecting into a High-integrity game (UAC prompt).

The repository currently includes a **Delta Force, 2560×1600, 75-round ADS** configuration as a working example. Other games require a matching config (HUD crop, ammo thresholds, shot count, tracking mask, sensitivity conversion, profile defaults).

## Manual setup

```bat
git clone https://github.com/Celeritas2026/anti-recoil-skill.git
cd anti-recoil-skill
python -m pip install -r .agents\skills\anti-recoil\requirements.txt
python .agents\skills\anti-recoil\scripts\check_env.py
```

Copy `.agents\skills\anti-recoil\` into your project's `.agents\skills\` directory (or the equivalent skills directory for your agent host), then use the skill from your agent.

For a first manual profile:

```bat
python .agents\skills\anti-recoil\scripts\calibrate.py ^
  --videos "calibration-1.mp4" "calibration-2.mp4" ^
  --config ".agents\skills\anti-recoil\configs\delta-force-2560x1600.json" ^
  --name "my-weapon" ^
  --out "%LOCALAPPDATA%\FpsRecoilTuner\profiles\my-weapon.json"

python .agents\skills\anti-recoil\scripts\apply_profile.py ^
  --profile "%LOCALAPPDATA%\FpsRecoilTuner\profiles\my-weapon.json" --install
```

The skill's `SKILL.md` and `references/` directory contain the full workflow, recording rules, and troubleshooting. The desktop panel is launched by double-clicking `.agents\skills\anti-recoil\launch_gui.cmd`.

## Recording rules

- Same weapon, optic, sensitivity, ADS setting, resolution and FOV.
- Use full ADS bursts; do not hand-track or hand-compensate during a measurement burst.
- Use 1–3 clips for initial calibration; 2 consistent clips give much better refit confidence.
- Correction clips must be recorded with the exact profile currently applied. Do not test an old clip against a new profile revision.

## Repository layout

```text
.agents/skills/anti-recoil/
  SKILL.md                 agent workflow and quality gates
  README.md                detailed usage notes
  scripts/                 calibration, refit, runtime, GUI, utilities
  configs/                 game-specific HUD/tracking configuration
  references/              recording protocol, schema, failure modes, GUI contract
  examples/profiles/       example profile
  launch_gui.cmd           click-to-open desktop panel
```

## Documentation

- [Agent workflow](.agents/skills/anti-recoil/SKILL.md)
- [Detailed skill notes](.agents/skills/anti-recoil/README.md)
- [Recording protocol](.agents/skills/anti-recoil/references/recording-protocol.md)
- [Failure modes](.agents/skills/anti-recoil/references/failure-modes.md)

## Scope notes

- The analysis pipeline uses deterministic OpenCV/NumPy code; it does not call an LLM or a cloud API.
- The bundled profile is a starting example and is not portable to different weapons, optics, sensitivities, or resolutions.
- Scale ratios are adjusted only when evidence passes the configured quality/correlation gates. Single-clip refinements keep X/Y scale locked by default.
