#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Elevated Windows mouse-movement runtime for FpsRecoilTuner profiles."""
import argparse
import ctypes
import os
import sys
import time
from ctypes import wintypes as wt
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from recoil_common import (  # noqa: E402
    build_schedule, read_json, shot_count, state_dir,
)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
winmm = ctypes.WinDLL("winmm")
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

VK_LBUTTON = 0x01
VK_RBUTTON = 0x02
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTUP = 0x0010
ULONG_PTR = ctypes.c_size_t
MUTEX_NAME = "FpsRecoilTuner_Helper_v1"


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("mi", MOUSEINPUT)]


user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_ushort
user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wt.UINT
user32.GetForegroundWindow.restype = wt.HWND
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)
]
kernel32.QueryFullProcessImageNameW.restype = wt.BOOL
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CloseHandle.restype = wt.BOOL
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
kernel32.CreateMutexW.restype = wt.HANDLE
winmm.timeBeginPeriod.argtypes = [wt.UINT]
winmm.timeEndPeriod.argtypes = [wt.UINT]
shell32.IsUserAnAdmin.restype = wt.BOOL

STATE = state_dir()
LOG_PATH = STATE / "helper.log"
STATUS_PATH = STATE / "helper.status"
PID_PATH = STATE / "helper.pid"
STOP_PATH = STATE / "stop.flag"
ACTIVE_PATH = STATE / "active_profile.json"


def is_admin():
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False


def now_log(msg):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"{stamp}.{int(time.time() * 1000) % 1000:03d} {msg}\n")
    except OSError:
        pass


def set_status(text):
    try:
        STATUS_PATH.write_text(text, encoding="utf-8")
    except OSError:
        pass


def key_down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def foreground_info():
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    title = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, title, 512)
    exe = ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if handle:
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wt.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                exe = Path(buf.value).name.lower()
        finally:
            kernel32.CloseHandle(handle)
    return exe, title.value


def is_target(profile, exe, title):
    names = {str(x).lower() for x in profile.get("target_process_names", [])}
    titles = [str(x) for x in profile.get("target_window_title_contains", [])]
    return bool(exe and exe.lower() in names) or any(
        str(t).lower() in title.lower() for t in titles if t
    )


def send_move(dx, dy):
    inp = INPUT()
    inp.type = 0
    inp.mi.dx, inp.mi.dy = int(dx), int(dy)
    inp.mi.mouseData = 0
    inp.mi.dwFlags = MOUSEEVENTF_MOVE
    inp.mi.time = 0
    inp.mi.dwExtraInfo = 0
    return user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) == 1


def send_button_up(flags_list):
    sent = 0
    for flag in flags_list:
        inp = INPUT()
        inp.type = 0
        inp.mi.dx = inp.mi.dy = 0
        inp.mi.mouseData = 0
        inp.mi.dwFlags = flag
        inp.mi.time = 0
        inp.mi.dwExtraInfo = 0
        sent += int(user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) == 1)
    return sent


def load_profile_file(path):
    profile = read_json(path)
    steps, total = build_schedule(profile)
    return profile, steps, total


def status_text(profile, steps, total, state, elevated, require_fg, pid):
    return (
        f"state={state}\n"
        f"elevated={'yes' if elevated else 'no'}\n"
        f"input=poll\n"
        f"profile={profile.get('name', '')}\n"
        f"revision={int(profile.get('revision', 0))}\n"
        f"require_game_foreground={'yes' if require_fg else 'no'}\n"
        f"requires_rmb={'yes' if bool(profile.get('requires_rmb_held', True)) else 'no'}\n"
        f"scale_x={profile.get('scale_x', profile.get('scale', 1.0))}\n"
        f"scale_y={profile.get('scale_y', profile.get('scale', 1.0))}\n"
        f"microsteps={len(steps)}\n"
        f"shots={shot_count(profile)}\n"
        f"total_counts={total}\n"
        f"pid={pid}\n"
    )


def selftest(args):
    path = Path(args.profile) if args.profile else ACTIVE_PATH
    profile, steps, total = load_profile_file(path)
    print("profile:", path, profile.get("name"))
    print("python bits:", ctypes.sizeof(ctypes.c_void_p) * 8, "INPUT size:", ctypes.sizeof(INPUT))
    print("shots:", shot_count(profile), "microsteps:", len(steps), "total counts:", total)
    print("first 3:", steps[:3])
    print("last 3:", steps[-3:])
    print("max |dx|,|dy|:", max(abs(s["dx"]) for s in steps), max(abs(s["dy"]) for s in steps))
    print("scales:", profile.get("scale_x", profile.get("scale", 1.0)),
          profile.get("scale_y", profile.get("scale", 1.0)))
    print("leads:", profile.get("pre_fire_lead_x_fraction", 0.0),
          profile.get("pre_fire_lead_y_fraction", 0.0))
    expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    assert ctypes.sizeof(INPUT) == expected
    offs = [s["offset_ns"] for s in steps]
    assert offs == sorted(offs)
    print("selftest OK")


def main(args):
    path = Path(args.profile) if args.profile else ACTIVE_PATH
    try:
        profile, steps, total = load_profile_file(path)
    except Exception as exc:
        now_log(f"profile load failed for {path}: {exc!r}")
        set_status(f"state=no_profile\nprofile_path={path}\nerror={exc}\n")
        return 1
    hold_ns = int(float(profile.get("hold_threshold_ms", 65.0)) * 1_000_000)
    require_fg = bool(profile.get("require_game_foreground", False))
    use_rmb = bool(profile.get("requires_rmb_held", True))
    elevated = is_admin()
    mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if ctypes.get_last_error() == 183:
        now_log("another helper instance is already running")
        return 1
    PID_PATH.write_text(str(os.getpid()), encoding="ascii")
    try:
        STOP_PATH.unlink()
    except OSError:
        pass
    winmm.timeBeginPeriod(1)
    now_log(f"helper ready pid={os.getpid()} elevated={elevated} profile={profile.get('name')} "
            f"rev={profile.get('revision', 0)} shots={shot_count(profile)} microsteps={len(steps)} "
            f"total={total} scale_x={profile.get('scale_x', profile.get('scale', 1.0))} "
            f"scale_y={profile.get('scale_y', profile.get('scale', 1.0))} input=poll "
            f"hz={profile.get('microstep_hz', 125.0)}")
    if not elevated:
        now_log("WARNING: helper is not elevated; a high-integrity game may ignore SendInput")
    try:
        profile_mtime = path.stat().st_mtime_ns
    except OSError:
        profile_mtime = 0
    lmb_prev = key_down(VK_LBUTTON)
    rmb_prev = key_down(VK_RBUTTON)
    session_id = 0
    candidate_t0 = None
    consumed_session = None
    active = False
    active_t0 = 0
    next_idx = 0
    pulse_armed = False
    guard_left = guard_right = False
    guard_until = last_guard_pulse = 0
    last_status = last_reload_check = 0
    try:
        while not STOP_PATH.exists():
            now = time.perf_counter_ns()
            lmb = key_down(VK_LBUTTON)
            rmb = key_down(VK_RBUTTON)
            if lmb and not lmb_prev:
                session_id += 1
                if (not use_rmb) or rmb:
                    candidate_t0 = now
                    now_log("LMB down; hold timer started")
            if (not lmb) and lmb_prev:
                if candidate_t0 is not None and not active:
                    now_log("LMB released before hold threshold; ignored")
                candidate_t0 = None
            if use_rmb and (not rmb) and rmb_prev:
                candidate_t0 = None
            if active and not (lmb and (rmb if use_rmb else True)):
                now_log(f"STOP: button released (sent {next_idx}/{len(steps)})")
                active = False

            if (not active) and (not lmb) and now - last_reload_check > 200_000_000:
                last_reload_check = now
                try:
                    mtime = path.stat().st_mtime_ns
                    if mtime != profile_mtime:
                        p2, s2, t2 = load_profile_file(path)
                        profile, steps, total = p2, s2, t2
                        hold_ns = int(float(p2.get("hold_threshold_ms", 65.0)) * 1_000_000)
                        require_fg = bool(p2.get("require_game_foreground", False))
                        use_rmb = bool(p2.get("requires_rmb_held", True))
                        profile_mtime = mtime
                        last_status = 0
                        now_log(f"PROFILE RELOADED profile={p2.get('name')} rev={p2.get('revision', 0)} "
                                f"shots={shot_count(p2)} microsteps={len(s2)} total={t2}")
                except Exception as exc:
                    now_log(f"profile reload failed: {exc!r}")

            if (not active) and candidate_t0 is not None and lmb and (
                rmb if use_rmb else True
            ):
                if session_id != consumed_session and now - candidate_t0 >= hold_ns:
                    if (not require_fg) or is_target(profile, *foreground_info()):
                        active = True
                        active_t0 = candidate_t0
                        next_idx = 0
                        consumed_session = session_id
                        candidate_t0 = None
                        pulse_armed = True
                        now_log(f"START: poll trigger; {len(steps)} microsteps; "
                                f"first move at {(steps[0]['offset_ns'] / 1e6 if steps else 0):.2f} ms")
                    else:
                        consumed_session = session_id
                        candidate_t0 = None
                        now_log("ignored: foreground is not target")

            if pulse_armed and profile.get("release_pulse", True):
                up_flags, up_names = [], []
                if lmb_prev and not lmb:
                    up_flags.append(MOUSEEVENTF_LEFTUP)
                    up_names.append("LEFT")
                    guard_left = True
                if use_rmb and rmb_prev and not rmb:
                    up_flags.append(MOUSEEVENTF_RIGHTUP)
                    up_names.append("RIGHT")
                    guard_right = True
                if up_flags:
                    send_button_up(up_flags)
                    guard_ms = float(profile.get("release_guard_ms", 100.0))
                    guard_until = now + int(guard_ms * 1_000_000)
                    last_guard_pulse = now
                    now_log("RELEASE PULSE: " + "+".join(up_names) + f"; GUARD {guard_ms:g} ms")
                released_all = (not lmb) and ((not rmb) if use_rmb else True)
                if released_all:
                    pulse_armed = False

            if guard_left or guard_right:
                if now >= guard_until:
                    guard_left = guard_right = False
                else:
                    if guard_left and (lmb or key_down(VK_LBUTTON)):
                        guard_left = False
                    if guard_right and (rmb or key_down(VK_RBUTTON)):
                        guard_right = False
                    guard_interval_ns = int(float(profile.get("release_guard_interval_ms", 10.0)) * 1e6)
                    if (guard_left or guard_right) and now - last_guard_pulse >= guard_interval_ns:
                        flags = []
                        if guard_left:
                            if key_down(VK_LBUTTON):
                                guard_left = False
                            else:
                                flags.append(MOUSEEVENTF_LEFTUP)
                        if guard_right:
                            if key_down(VK_RBUTTON):
                                guard_right = False
                            else:
                                flags.append(MOUSEEVENTF_RIGHTUP)
                        if flags:
                            send_button_up(flags)
                        last_guard_pulse = now

            if active:
                while next_idx < len(steps) and now >= active_t0 + steps[next_idx]["offset_ns"]:
                    step = steps[next_idx]
                    if not send_move(step["dx"], step["dy"]):
                        now_log(f"SendInput failed at shot {step['shot']} err={ctypes.get_last_error()}")
                    next_idx += 1
                if next_idx >= len(steps):
                    now_log(f"DONE: sent {len(steps)} microsteps, total={total}")
                    active = False
            lmb_prev, rmb_prev = lmb, rmb
            if now - last_status > 1_000_000_000:
                last_status = now
                set_status(status_text(profile, steps, total, "active" if active else "idle",
                                       elevated, require_fg, os.getpid()))
            time.sleep(0.0005)
    except KeyboardInterrupt:
        pass
    finally:
        winmm.timeEndPeriod(1)
        now_log("helper exiting")
        set_status("state=stopped\n")
        try:
            PID_PATH.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default=None)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest(args)
    else:
        sys.exit(main(args))
