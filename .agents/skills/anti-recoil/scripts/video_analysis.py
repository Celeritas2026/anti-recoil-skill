"""Shot detection and background-motion tracking for fixed ADS recordings."""
import json
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np


def load_config(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _require_tools():
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise RuntimeError(
                f"{tool} was not found. Install ffmpeg and ensure it is on PATH."
            )


def frame_times(video):
    _require_tools()
    meta = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "frame=best_effort_timestamp_time", "-of", "json", str(video)
    ])
    return [float(f["best_effort_timestamp_time"]) for f in json.loads(meta)["frames"]]


def detect_shot_events(video, cfg, white_diff=None):
    """Detect ammo-digit changes from the configured HUD crop.

    Two phases are supported: white ammo digits, then red low-ammo digits.
    Some HUDs only have one phase; in that case set use_red_phase=false.
    """
    _require_tools()
    hud = cfg["hud"]
    X, Y, W, H = [int(v) for v in hud["ammo_crop"]]
    x0, y0, x1, y1 = [int(v) for v in hud.get("ammo_roi", [0, 0, W, H])]
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(video),
        "-vf", f"crop={W}:{H}:{X}:{Y},format=rgb24",
        "-fps_mode", "passthrough", "-f", "rawvideo", "-"
    ], stderr=subprocess.DEVNULL)
    fr = np.frombuffer(raw, dtype=np.uint8).reshape(-1, H, W, 3)
    roi = fr[:, y0:y1, x0:x1].astype(np.int16)
    if roi.size == 0:
        raise RuntimeError("HUD ammo ROI is empty")
    rgbmin = roi.min(axis=3)
    r, g, b = roi[..., 0], roi[..., 1], roi[..., 2]
    white = (rgbmin > int(hud.get("white_min", 200))).sum(axis=(1, 2))
    red_cfg = hud.get("red", [140, 80, 100])
    red = ((r > int(red_cfg[0]))
           & (r - g > int(red_cfg[1]))
           & (r - b > int(red_cfg[2]))).sum(axis=(1, 2))
    white_floor = float(hud.get("white_floor", 50))
    white_diff = float(hud.get("white_diff", 10) if white_diff is None else white_diff)
    white_events = [
        i for i in range(1, len(fr))
        if white[i - 1] > white_floor and white[i] > white_floor
        and abs(int(white[i]) - int(white[i - 1])) > white_diff
    ]

    r0 = None
    if hud.get("use_red_phase", True):
        r0 = next(
            (i for i in range(1, len(fr))
             if red[i] > float(hud.get("red_onset_above", 500))
             and red[i - 1] < float(hud.get("red_onset_floor", 100))),
            None,
        )
    red_events = []
    if r0 is not None:
        cur = float(np.median(red[r0 + 2:r0 + 5])) if len(red) > r0 + 5 else float(red[r0])
        i = r0 + int(hud.get("plateau_skip", 5))
        plateau_diff = float(hud.get("plateau_diff", 10))
        confirm = int(hud.get("plateau_confirm", 3))
        while i < len(red):
            if abs(float(red[i]) - cur) > plateau_diff:
                new_level = float(np.median(red[i:min(i + confirm, len(red))]))
                if abs(new_level - cur) > plateau_diff and abs(float(red[i]) - new_level) < plateau_diff:
                    red_events.append(i)
                    cur = new_level
                    i += int(hud.get("plateau_skip", 4))
                    continue
            i += 1
    if r0 is not None:
        white_events = [i for i in white_events if i < r0]
        events = white_events + [r0] + red_events
    else:
        events = white_events
    events = sorted(set(int(i) for i in events if 0 <= i < len(fr)))
    return events, {
        "frames": len(fr),
        "white_events": len(white_events),
        "red_onset": r0,
        "red_events": len(red_events),
        "red_peak": int(red.max()) if len(red) else 0,
        "white_diff_used": white_diff,
    }


def detect_with_expected(video, cfg, expected_shots):
    """Try the primary HUD threshold, then configured fallbacks."""
    primary = float(cfg.get("hud", {}).get("white_diff", 10))
    fallbacks = cfg.get("hud", {}).get("white_diff_fallbacks", [8, 7, 6, 5, 12, 15])
    tried = []
    candidates = []
    for value in [primary] + [float(v) for v in fallbacks]:
        if any(abs(value - old) < 1e-9 for old in tried):
            continue
        tried.append(value)
        events, diag = detect_shot_events(video, cfg, white_diff=value)
        candidates.append((len(events), value, events, diag))
        if expected_shots and len(events) == int(expected_shots):
            return events, diag
    details = ", ".join(f"{value:g}->{count}" for count, value, _, _ in candidates)
    raise RuntimeError(
        f"expected {expected_shots} shots in {Path(video).name}; tried white_diff ({details})"
    )


def build_mask(h, w, cfg):
    mask = np.full((h, w), 255, np.uint8)
    for x0, y0, x1, y1 in cfg["tracking"].get("mask_rects", []):
        mask[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)] = 0
    return mask


def track_background(video, shot_frames, cfg):
    """Return camera aim offsets (right / up) at requested frame indices."""
    _require_tools()
    tr = cfg["tracking"]
    resize = float(tr.get("scale", 0.5))
    sift = cv2.SIFT_create(
        nfeatures=int(tr.get("sift_features", 6000)),
        contrastThreshold=float(tr.get("contrast", 0.008)),
        edgeThreshold=int(tr.get("edge", 20)),
    )
    matcher = cv2.BFMatcher(cv2.NORM_L2)
    cap = cv2.VideoCapture(str(video))
    ok, first = cap.read()
    if not ok:
        raise RuntimeError("Failed to read first video frame")
    g0 = cv2.cvtColor(
        cv2.resize(first, None, fx=resize, fy=resize, interpolation=cv2.INTER_AREA),
        cv2.COLOR_BGR2GRAY,
    )
    mask = build_mask(*g0.shape, cfg)
    k0, d0 = sift.detectAndCompute(g0, mask)
    if d0 is None or len(k0) < 20:
        raise RuntimeError("Too few background features in the first frame")
    wanted = set(int(i) for i in shot_frames)
    center = np.array([g0.shape[1] / 2.0, g0.shape[0] / 2.0, 1.0])
    out = {}
    frame = 0
    while True:
        ok, image = cap.read()
        if not ok:
            break
        frame += 1
        if frame not in wanted:
            continue
        gray = cv2.cvtColor(
            cv2.resize(image, None, fx=resize, fy=resize, interpolation=cv2.INTER_AREA),
            cv2.COLOR_BGR2GRAY,
        )
        k, d = sift.detectAndCompute(gray, mask)
        if d is None:
            raise RuntimeError(f"No features at shot frame {frame}")
        matches = matcher.knnMatch(d0, d, k=2)
        good = [m for m, n in matches if m.distance < float(tr.get("ratio", 0.72)) * n.distance]
        if len(good) < 20:
            raise RuntimeError(f"Too few feature matches at shot frame {frame}")
        src = np.float32([k0[m.queryIdx].pt for m in good])
        dst = np.float32([k[m.trainIdx].pt for m in good])
        H, inliers = cv2.findHomography(
            src, dst, cv2.RANSAC, float(tr.get("ransac_px", 1.8)),
            maxIters=5000, confidence=0.9995,
        )
        if H is None or inliers is None:
            raise RuntimeError(f"Homography failed at shot frame {frame}")
        q = H @ center
        q = q[:2] / q[2]
        ii = inliers.ravel().astype(bool)
        pred = cv2.perspectiveTransform(src[ii].reshape(-1, 1, 2), H).reshape(-1, 2)
        residual = np.linalg.norm(pred - dst[ii], axis=1)
        # World shift is opposite to camera aim. Convert to native pixels.
        out[frame] = {
            "aim_x_right_px": float(-(q[0] - g0.shape[1] / 2.0) / resize),
            "aim_y_up_px": float((q[1] - g0.shape[0] / 2.0) / resize),
            "inliers": int(ii.sum()),
            "resid_median_px_half": float(np.median(residual)) if len(residual) else 0.0,
        }
        if len(out) % 15 == 0:
            print(f"{video}: tracked {len(out)}/{len(wanted)} frames", flush=True)
    missing = wanted - set(out)
    if missing:
        raise RuntimeError(f"Tracking missed frames: {sorted(missing)[:10]}")
    return out


def analyze_video(video, cfg, expected_shots=None):
    if expected_shots:
        events, diag = detect_with_expected(video, cfg, expected_shots)
    else:
        events, diag = detect_shot_events(video, cfg)
    times = frame_times(video)
    if not events:
        raise RuntimeError(f"No shots detected in {video}")
    vk = track_background(video, events, cfg)
    shot_times = [times[i] if i < len(times) else i / 120.0 for i in events]
    aim_x = [vk[i]["aim_x_right_px"] for i in events]
    aim_y = [vk[i]["aim_y_up_px"] for i in events]
    return {
        "video": str(video),
        "frames": diag["frames"],
        "shot_frames": events,
        "shot_times": shot_times,
        "aim_x_right_px": aim_x,
        "aim_y_up_px": aim_y,
        "inliers": [vk[i]["inliers"] for i in events],
        "resid_median": [vk[i]["resid_median_px_half"] for i in events],
        "detection": diag,
    }
