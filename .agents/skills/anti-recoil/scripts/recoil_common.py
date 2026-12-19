"""Shared, dependency-free helpers for FPS recoil profiles and schedules."""
import json
import math
import os
import time
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCHEMA = "fps-recoil-profile"


def clamp(value, lo, hi):
    return max(lo, min(hi, value))


def state_dir():
    override = os.environ.get("FPS_RECOIL_STATE_DIR")
    if override:
        base = Path(override)
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "FpsRecoilTuner"
    else:
        base = Path.home() / ".fps_recoil_tuner"
    base.mkdir(parents=True, exist_ok=True)
    return base


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def shot_count(profile):
    field = profile.get("shot_count")
    if field:
        return int(field)
    steps = profile.get("steps") or []
    if not steps:
        return 1
    return max(int(s["shot"]) for s in steps)


def axis_scale(profile, axis):
    return float(profile.get(f"scale_{axis}", profile.get("scale", 1.0)))


def axis_gain(profile, axis):
    return float(profile[f"gain_{axis}_counts_per_px"])


def effective_gain(profile, axis):
    return axis_gain(profile, axis) * axis_scale(profile, axis)


def axis_lead(profile, axis):
    return clamp(float(profile.get(f"pre_fire_lead_{axis}_fraction", 0.0)), 0.0, 1.0)


def axis_correction_px(profile, axis):
    n = shot_count(profile)
    values = [0.0] * n
    raw = profile.get(f"aim_correction_{axis}_px_by_shot")
    if isinstance(raw, list):
        for i, value in enumerate(raw[:n]):
            try:
                values[i] = float(value)
            except (TypeError, ValueError):
                pass
    elif isinstance(raw, dict):
        for key, value in raw.items():
            try:
                i = int(key) - 1
                if 0 <= i < n:
                    values[i] = float(value)
            except (TypeError, ValueError):
                continue
    values[0] = 0.0
    return values


def axis_correction_counts(profile, axis, correction_px=None):
    n = shot_count(profile)
    values = correction_px if correction_px is not None else axis_correction_px(profile, axis)
    gain = effective_gain(profile, axis)
    return [int(round(float(v) * gain)) for v in values[:n]]


def axis_base_counts(profile, axis):
    """Cumulative base compensation counts after each shot, zero corrections.

    Index 0 is shot 1.  For x, positive counts move the aim right; for y,
    positive counts move the aim down.
    """
    n = shot_count(profile)
    gain = axis_gain(profile, axis)
    scale = axis_scale(profile, axis)
    steps = sorted(profile.get("steps") or [], key=lambda s: int(s["shot"]))
    by_shot = {int(s["shot"]): s for s in steps}
    out = [0] * n
    cumulative = 0.0
    for shot in range(2, n + 1):
        step = by_shot.get(shot)
        if step:
            override = float(step.get(f"scale_{axis}", 1.0))
            if axis == "x":
                cumulative += -float(step["dx_right_px"]) * gain * scale * override
            else:
                cumulative += float(step["dy_up_px"]) * gain * scale * override
        out[shot - 1] = int(round(cumulative))
    return out


def base_states_before(base_counts, lead):
    n = len(base_counts)
    states = [0.0] * n
    for i in range(1, n):
        prev, cur = base_counts[i - 1], base_counts[i]
        states[i] = prev + lead * (cur - prev)
    return states


def states_before(profile, axis):
    """Compensation state in counts immediately before each shot."""
    n = shot_count(profile)
    base = axis_base_counts(profile, axis)
    corr = axis_correction_counts(profile, axis)
    states = base_states_before(base, axis_lead(profile, axis))
    for i in range(n):
        states[i] += corr[i]
    states[0] = 0.0
    return states


def final_state(profile, axis):
    base = axis_base_counts(profile, axis)
    corr = axis_correction_counts(profile, axis)
    return base[-1] + corr[-1]


def build_schedule(profile):
    """Turn a profile into (microsteps, final_counts)."""
    n = shot_count(profile)
    if n < 2:
        return [], (0, 0)
    interval = float(profile["shot_interval_ms"])
    post = float(profile.get("post_shot_delay_ms", 8.0))
    margin = float(profile.get("smooth_end_margin_ms", 5.0))
    rate = float(profile.get("microstep_hz", 125.0))
    hold = float(profile.get("hold_threshold_ms", 65.0))

    base_x = axis_base_counts(profile, "x")
    base_y = axis_base_counts(profile, "y")
    corr_x = axis_correction_counts(profile, "x")
    corr_y = axis_correction_counts(profile, "y")
    lead_x = axis_lead(profile, "x")
    lead_y = axis_lead(profile, "y")
    states_x = base_states_before(base_x, lead_x)
    states_y = base_states_before(base_y, lead_y)
    for i in range(n):
        states_x[i] += corr_x[i]
        states_y[i] += corr_y[i]
    states_x[0] = states_y[0] = 0.0
    final_x = base_x[-1] + corr_x[-1]
    final_y = base_y[-1] + corr_y[-1]

    microsteps = []
    for interval_idx in range(1, n + 1):
        start_x, start_y = (0.0, 0.0) if interval_idx == 1 else (
            states_x[interval_idx - 1], states_y[interval_idx - 1]
        )
        if interval_idx < n:
            target_x, target_y = states_x[interval_idx], states_y[interval_idx]
        else:
            target_x, target_y = final_x, final_y
        start_ms = hold if interval_idx == 1 else (interval_idx - 1) * interval + post
        end_ms = interval_idx * interval - margin
        if end_ms <= start_ms:
            end_ms = start_ms + 1.0
        duration_ms = end_ms - start_ms
        ticks = max(1, int(round(duration_ms / 1000.0 * rate)))
        if interval_idx == 1 and (target_x != start_x or target_y != start_y):
            ticks = max(6, ticks)
        sent_x, sent_y = int(round(start_x)), int(round(start_y))
        tx, ty = int(round(target_x)), int(round(target_y))
        for k in range(1, ticks + 1):
            s = k / ticks
            ease = s * s * (3.0 - 2.0 * s)
            want_x = int(round(start_x + (target_x - start_x) * ease))
            want_y = int(round(start_y + (target_y - start_y) * ease))
            dx, dy = want_x - sent_x, want_y - sent_y
            if dx or dy:
                microsteps.append({
                    "shot": min(interval_idx + 1, n),
                    "offset_ns": int(round((start_ms + duration_ms * s) * 1_000_000)),
                    "dx": dx,
                    "dy": dy,
                    "cum_x": want_x,
                    "cum_y": want_y,
                })
                sent_x, sent_y = want_x, want_y
        if sent_x != tx or sent_y != ty:
            microsteps.append({
                "shot": min(interval_idx + 1, n),
                "offset_ns": int(round(end_ms * 1_000_000)),
                "dx": tx - sent_x,
                "dy": ty - sent_y,
                "cum_x": tx,
                "cum_y": ty,
            })
    return microsteps, (final_x, final_y)


def set_axis_scales(profile, sx, sy):
    profile["scale_x"] = round(float(sx), 6)
    profile["scale_y"] = round(float(sy), 6)
    profile["scale"] = round(math.sqrt(max(0.0, float(sx) * float(sy))), 6)


def revision(profile):
    return int(profile.get("revision", 0))
