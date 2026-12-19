#!/usr/bin/env python
"""Refit skeleton timing, per-shot correction, and axis scale from gameplay videos."""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from recoil_common import (  # noqa: E402
    axis_base_counts, axis_gain, axis_lead, axis_scale, base_states_before,
    build_schedule, read_json, set_axis_scales, shot_count, state_dir,
    states_before, write_json_atomic,
)
from video_analysis import analyze_video, load_config  # noqa: E402


def default_config_path():
    return HERE.parent / "configs" / "delta-force-2560x1600.json"


def smooth_centered(values, width):
    values = np.asarray(values, dtype=float)
    width = max(1, int(width))
    half = width // 2
    out = np.empty_like(values)
    for i in range(len(values)):
        lo = max(0, i - half)
        hi = min(len(values), i + half + 1)
        out[i] = float(values[lo:hi].mean())
    return out


def pairwise_corr(rows):
    if len(rows) < 2:
        return None
    vals = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = np.asarray(rows[i]), np.asarray(rows[j])
            if a.std() < 1e-9 or b.std() < 1e-9:
                vals.append(0.0)
            else:
                vals.append(float(np.corrcoef(a, b)[0, 1]))
    return float(np.mean(vals))


def fit_axis(profile, axis, residual_px, cfg, reliable, allow_scale=True):
    refit_cfg = cfg.get("refit", {})
    n = shot_count(profile)
    old_scale = axis_scale(profile, axis)
    gain = axis_gain(profile, axis)
    g_eff = gain * old_scale
    base_counts = axis_base_counts(profile, axis)
    current_counts = states_before(profile, axis)
    current_px = np.array(current_counts, dtype=float) / g_eff
    # R is the observed aim residual relative to shot 1. The compensation state
    # before a shot must change by -R to cancel that residual.
    target_px = current_px - (residual_px - residual_px[0])
    current_lead = axis_lead(profile, axis)
    max_change = float(refit_cfg.get("max_scale_change", 0.2))
    slope = 0.0
    comp_corr = None
    if allow_scale and current_px.std() > 1e-6:
        # Reticle residual versus the compensation already applied. A positive
        # slope means the profile has pushed the aim too far in that direction.
        slope, intercept = np.polyfit(current_px, residual_px - residual_px[0], 1)
        slope = float(slope)
        alpha = float(np.clip(1.0 - slope, 1.0 - max_change, 1.0 + max_change))
        comp_corr = float(np.corrcoef(current_px, residual_px - residual_px[0])[0, 1])
    else:
        alpha = 1.0
    leads = [float(v) for v in refit_cfg.get(
        "lead_candidates", [0.0, 0.25, 0.5, 0.75, 1.0]
    )]
    if not any(abs(v - current_lead) < 1e-9 for v in leads):
        leads.append(current_lead)
    window = int(refit_cfg.get("smooth_window", 5))

    best = None
    for lead in sorted(set(leads)):
        base_state = np.array(base_states_before(base_counts, lead), dtype=float) / g_eff
        raw = target_px / alpha - base_state
        raw[0] = 0.0
        corr = smooth_centered(raw, window)
        corr[0] = 0.0
        predicted = alpha * (base_state + corr) - target_px
        rms = float(np.sqrt(np.mean(predicted ** 2)))
        score = rms + 0.02 * abs(lead - current_lead)
        if best is None or score < best["score"]:
            best = {
                "score": score, "lead": lead, "alpha": float(alpha),
                "correction_px": corr.copy(), "predicted": predicted.copy(),
                "rms": rms,
            }

    before = float(np.mean(np.abs(residual_px - residual_px[0])))
    after = float(np.mean(np.abs(best["predicted"])))
    improve = before - after
    if not reliable:
        return {
            "updated": False, "reason": "low cross-clip correlation",
            "before_mean_abs_px": before, "after_mean_abs_px": after,
            "alpha": 1.0, "lead": current_lead,
        }
    if improve <= 0.05 and after >= before * 0.98:
        return {
            "updated": False, "reason": "no meaningful improvement",
            "before_mean_abs_px": before, "after_mean_abs_px": after,
            "alpha": best["alpha"], "lead": best["lead"],
        }

    new_scale = old_scale * best["alpha"]
    profile[f"scale_{axis}"] = round(new_scale, 6)
    profile[f"pre_fire_lead_{axis}_fraction"] = round(best["lead"], 4)
    profile[f"aim_correction_{axis}_px_by_shot"] = [
        round(float(v), 4) for v in best["correction_px"]
    ]
    return {
        "updated": True,
        "before_mean_abs_px": before,
        "after_mean_abs_px": after,
        "scale_before": old_scale,
        "scale_after": round(new_scale, 6),
        "alpha": round(best["alpha"], 6),
            "lead_before": current_lead,
            "lead_after": round(best["lead"], 4),
            "model_rms_px": round(best["rms"], 4),
            "scale_locked_single_clip": not allow_scale,
            "scale_fit_slope": round(slope, 5),
            "compensation_residual_corr": (round(comp_corr, 4) if comp_corr is not None else None),
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default=None)
    ap.add_argument("--videos", nargs="+", required=True)
    ap.add_argument("--config", default=str(default_config_path()))
    ap.add_argument("--out", default=None)
    ap.add_argument("--report", default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force-axis", choices=["x", "y", "xy"], default=None)
    args = ap.parse_args()

    cfg = load_config(args.config)
    profile_path = Path(args.profile) if args.profile else state_dir() / "active_profile.json"
    profile = read_json(profile_path)
    n = shot_count(profile)
    clips = [analyze_video(v, cfg, expected_shots=n) for v in args.videos]
    for c in clips:
        if len(c["shot_frames"]) != n:
            raise RuntimeError(
                f"{Path(c['video']).name}: detected {len(c['shot_frames'])} shots, "
                f"profile has {n}; use the matching HUD config or restore the matching profile"
            )
        if np.median(c["inliers"]) < float(cfg.get("tracking", {}).get("min_inliers", 50)):
            raise RuntimeError(f"low tracking quality in {Path(c['video']).name}")
    if len(clips) == 1 and not bool(cfg.get("refit", {}).get("allow_single_clip", True)):
        raise RuntimeError("refit needs at least two correction videos")

    rx_rows, ry_rows = [], []
    for clip in clips:
        ax = np.array(clip["aim_x_right_px"], dtype=float)
        ay_up = np.array(clip["aim_y_up_px"], dtype=float)
        rx_rows.append(ax - ax[0])
        ry_rows.append(-(ay_up - ay_up[0]))  # positive = aim down
    rx = np.mean(rx_rows, axis=0)
    ry = np.mean(ry_rows, axis=0)
    corr_x = pairwise_corr(rx_rows)
    corr_y = pairwise_corr(ry_rows)
    min_corr = float(cfg.get("refit", {}).get("min_correlation", 0.5))

    reliable_x = (len(clips) == 1) or (corr_x is not None and corr_x >= min_corr)
    reliable_y = (len(clips) == 1) or (corr_y is not None and corr_y >= min_corr)
    if args.force_axis in ("xy", "x"):
        reliable_x = True
    if args.force_axis in ("xy", "y"):
        reliable_y = True

    before = {
        "scale_x": axis_scale(profile, "x"), "scale_y": axis_scale(profile, "y"),
        "lead_x": axis_lead(profile, "x"), "lead_y": axis_lead(profile, "y"),
        "revision": int(profile.get("revision", 0)),
    }
    allow_scale = len(clips) >= 2 or (
        len(clips) == 1 and bool(cfg.get("refit", {}).get("allow_single_clip_scale", False))
    )
    result_x = fit_axis(profile, "x", rx, cfg, reliable_x, allow_scale=allow_scale) if n > 1 else {"updated": False}
    result_y = fit_axis(profile, "y", ry, cfg, reliable_y, allow_scale=allow_scale) if n > 1 else {"updated": False}
    if result_x.get("updated") or result_y.get("updated"):
        set_axis_scales(profile, axis_scale(profile, "x"), axis_scale(profile, "y"))
        profile["revision"] = int(profile.get("revision", 0)) + 1
        record = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "videos": [Path(c["video"]).name for c in clips],
            "clips": len(clips),
            "correlation": {"x": corr_x, "y": corr_y},
            "before": before,
            "x": result_x,
            "y": result_y,
        }
        profile.setdefault("refit_history", []).append(record)
        out_path = Path(args.out) if args.out else profile_path
        if not args.dry_run:
            backup_dir = state_dir() / "history"
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup = backup_dir / f"{profile_path.stem}.{time.strftime('%Y%m%d-%H%M%S')}.json"
            backup.write_text(profile_path.read_text(encoding="utf-8"), encoding="utf-8")
            write_json_atomic(out_path, profile)
        _, final = build_schedule(profile)
        report = {
            "ok": True,
            "written": not args.dry_run,
            "output_profile": str(out_path if not args.dry_run else profile_path),
            "shots": n,
            "clips": len(clips),
            "correlation": {"x": corr_x, "y": corr_y},
            "x": result_x,
            "y": result_y,
            "revision_before": before["revision"],
            "revision_after": profile["revision"],
            "total_counts_after": {"right": final[0], "down": final[1]},
            "warnings": (
                ["single correction clip: axis scale locked; pass at least two consistent clips to adjust X/Y ratio"]
                if len(clips) == 1 else []
            ),
        }
    else:
        report = {
            "ok": False,
            "error": "no axis passed reliability/improvement gates",
            "correlation": {"x": corr_x, "y": corr_y},
            "x": result_x,
            "y": result_y,
        }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        write_json_atomic(args.report, report)
    return 0 if report.get("ok") else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
