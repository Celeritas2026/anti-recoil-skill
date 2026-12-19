#!/usr/bin/env python
"""Build a recoil centerline profile from one or more uncontrolled-burst videos."""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from recoil_common import (  # noqa: E402
    SCHEMA, build_schedule, read_json, set_axis_scales, shot_count,
    state_dir, write_json_atomic,
)
from video_analysis import analyze_video, load_config  # noqa: E402


def default_config_path():
    return HERE.parent / "configs" / "delta-force-2560x1600.json"


def profile_totals(profile):
    _, final = build_schedule(profile)
    return {"right_counts": int(final[0]), "down_counts": int(final[1])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos", nargs="+", required=True)
    ap.add_argument("--config", default=str(default_config_path()))
    ap.add_argument("--name", default="calibrated")
    ap.add_argument("--out", default=None)
    ap.add_argument("--scale", type=float, default=None,
                    help="override the config's initial overall/X/Y scale")
    ap.add_argument("--report", default=None)
    args = ap.parse_args()

    cfg = load_config(args.config)
    expected_shots = int(cfg.get("shot_count") or 0)
    clips = [
        analyze_video(video, cfg, expected_shots=expected_shots or None)
        for video in args.videos
    ]
    counts = [len(c["shot_frames"]) for c in clips]
    if len(set(counts)) != 1:
        raise RuntimeError(f"clips detected different shot counts: {counts}")
    n = counts[0]
    if expected_shots and n != expected_shots:
        raise RuntimeError(f"expected {expected_shots} shots, detected {n}; check HUD config")
    if n < 2:
        raise RuntimeError("at least two shots are needed")

    xs, ys = [], []
    intervals = []
    for c in clips:
        ax = np.array(c["aim_x_right_px"], dtype=float)
        ay = np.array(c["aim_y_up_px"], dtype=float)
        xs.append(ax - ax[0])
        ys.append(ay - ay[0])
        t = np.array(c["shot_times"], dtype=float)
        if len(t) > 2:
            intervals.extend(np.diff(t).tolist())
    xm = np.stack(xs).mean(axis=0)
    ym = np.stack(ys).mean(axis=0)
    xr = np.stack(xs)
    yr = np.stack(ys)
    med_x = np.median(xr, axis=0)
    med_y = np.median(yr, axis=0)
    step_x = np.r_[0.0, np.diff(med_x)]
    step_y = np.r_[0.0, np.diff(med_y)]
    interval_ms = float(np.median(intervals) * 1000.0) if intervals else 89.0
    if interval_ms <= 0:
        raise RuntimeError("invalid shot interval from HUD frames")
    rpm = 60000.0 / interval_ms

    profile = {
        "schema": SCHEMA,
        "schema_version": 1,
        "name": args.name,
        "game": cfg.get("game", "unknown"),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "shot_count": n,
        "resolution": cfg.get("resolution"),
        "gain_x_counts_per_px": float(cfg["gain_x_counts_per_px"]),
        "gain_y_counts_per_px": float(cfg["gain_y_counts_per_px"]),
        "shot_interval_ms": round(interval_ms, 6),
        "steps": [
            {
                "shot": i + 1,
                "dx_right_px": round(float(step_x[i]), 4),
                "dy_up_px": round(float(step_y[i]), 4),
            }
            for i in range(1, n)
        ],
        "pre_fire_lead_x_fraction": 0.0,
        "pre_fire_lead_y_fraction": 0.0,
        "aim_correction_x_px_by_shot": [0.0] * n,
        "aim_correction_y_px_by_shot": [0.0] * n,
        "revision": 1,
        "refit_history": [],
        "calibration": {
            "videos": [Path(c["video"]).name for c in clips],
            "method": "HUD ammo transitions + background SIFT homography",
            "median_interval_ms": round(interval_ms, 4),
            "rpm": round(rpm, 2),
            "tracking_inliers_median": [
                float(np.median(c["inliers"])) for c in clips
            ],
            "tracking_inliers_min": [int(np.min(c["inliers"])) for c in clips],
            "homography_resid_median_px_half": [
                float(np.median(c["resid_median"])) for c in clips
            ],
        },
    }
    profile.update(cfg.get("profile_defaults", {}))
    initial_scale = args.scale if args.scale is not None else float(
        cfg.get("profile_defaults", {}).get("scale", 1.0)
    )
    set_axis_scales(profile, initial_scale, initial_scale)
    profile["calibration"]["shots"] = n
    profile["calibration"]["clips"] = len(clips)
    warnings = []
    if len(clips) == 1:
        warnings.append("single calibration clip: path quality is less reliable")
    min_inliers = float(cfg.get("tracking", {}).get("min_inliers", 50))
    weak = [Path(c["video"]).name for c in clips if np.median(c["inliers"]) < min_inliers]
    if weak:
        warnings.append("low tracking inliers in: " + ", ".join(weak))

    if args.out:
        out_path = Path(args.out)
    else:
        out_path = state_dir() / "profiles" / f"{args.name}.json"
    if out_path.exists():
        history = state_dir() / "history"
        history.mkdir(parents=True, exist_ok=True)
        backup = history / f"{out_path.stem}.{time.strftime('%Y%m%d-%H%M%S')}.json"
        backup.write_text(out_path.read_text(encoding="utf-8"), encoding="utf-8")
    write_json_atomic(out_path, profile)
    report = {
        "ok": True,
        "profile": str(out_path),
        "name": args.name,
        "shots": n,
        "clips": len(clips),
        "shot_interval_ms": round(interval_ms, 4),
        "rpm": round(rpm, 2),
        "initial_scale_x": profile["scale_x"],
        "initial_scale_y": profile["scale_y"],
        "total_counts": profile_totals(profile),
        "tracking_inliers_median": profile["calibration"]["tracking_inliers_median"],
        "warnings": warnings,
    }
    if len(clips) > 1:
        report["interclips_rmse_px"] = {
            "x": float(np.sqrt(np.mean((xr - xr.mean(axis=0)) ** 2))),
            "y": float(np.sqrt(np.mean((yr - yr.mean(axis=0)) ** 2))),
        }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        write_json_atomic(args.report, report)
    elif args.out:
        write_json_atomic(Path(str(out_path) + ".report.json"), report)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
