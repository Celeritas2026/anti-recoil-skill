#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Small click-open profile switcher, scale panel, and helper toggle."""
import ctypes
import math
import os
import shutil
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from recoil_common import (  # noqa: E402
    axis_base_counts, axis_correction_counts, axis_scale, clamp, read_json,
    set_axis_scales, shot_count, state_dir, write_json_atomic,
)

if os.name == "nt":
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32.ShellExecuteW.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_bool
else:
    shell32 = kernel32 = None

STATE = state_dir()
PROFILES = STATE / "profiles"
ACTIVE = STATE / "active_profile.json"
STOP = STATE / "stop.flag"
PID_FILE = STATE / "helper.pid"
STATUS_FILE = STATE / "helper.status"
LOG_FILE = STATE / "helper.log"
RUNTIME = HERE / "recoil_runtime.pyw"
EXAMPLES = HERE.parent / "examples" / "profiles"


def pid_alive(pid):
    if not pid or not kernel32:
        return False
    handle = kernel32.OpenProcess(0x1000, 0, int(pid))
    if not handle:
        return False
    kernel32.CloseHandle(handle)
    return True


def helper_pid():
    try:
        return int(PID_FILE.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def ensure_examples():
    PROFILES.mkdir(parents=True, exist_ok=True)
    if not EXAMPLES.exists():
        return
    for src in EXAMPLES.glob("*.json"):
        dst = PROFILES / src.name
        if not dst.exists():
            try:
                shutil.copy2(src, dst)
            except OSError:
                pass


class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Anti-Recoil")
        self.root.geometry("980x680")
        self.root.minsize(900, 600)
        ensure_examples()
        self.profile = None
        self.profile_path = None
        self.library_paths = []
        self.scale_x = 1.0
        self.scale_y = 1.0
        self._updating = False
        self._save_job = None
        self._build_ui()
        self.refresh_profiles(select_name=None)
        self._poll()

    def _build_ui(self):
        top = ttk.Frame(self.root, padding=8)
        top.pack(fill="x")
        self.helper_var = tk.StringVar(value="未运行")
        self.profile_var = tk.StringVar(value="未选择轨迹")
        ttk.Label(top, text="压枪轨迹控制", font=("Segoe UI", 16, "bold")).pack(side="left")
        ttk.Label(top, textvariable=self.helper_var, foreground="#555555").pack(side="right")
        self.toggle_btn = ttk.Button(top, text="启动压枪助手 (UAC)", command=self.toggle_helper)
        self.toggle_btn.pack(side="right", padx=8)

        body = ttk.Frame(self.root, padding=(8, 0, 8, 8))
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="y", padx=(0, 10))
        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True)

        ttk.Label(left, text="轨迹库").pack(anchor="w")
        self.listbox = tk.Listbox(left, width=30, height=18, exportselection=False)
        self.listbox.pack(fill="y", expand=False)
        self.listbox.bind("<<ListboxSelect>>", self.on_select)
        row = ttk.Frame(left)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="导入 JSON", command=self.import_profile).pack(side="left")
        ttk.Button(row, text="刷新", command=lambda: self.refresh_profiles(None)).pack(side="left", padx=6)

        info = ttk.Frame(right)
        info.pack(fill="x")
        ttk.Label(info, textvariable=self.profile_var, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.shot_var = tk.StringVar(value="")
        ttk.Label(info, textvariable=self.shot_var, foreground="#555555").pack(anchor="w", pady=(2, 8))

        scale_frame = ttk.LabelFrame(right, text="倍率 (总体 / X / Y 联动)", padding=10)
        scale_frame.pack(fill="x")
        self.overall_var = tk.DoubleVar(value=1.0)
        self.x_var = tk.DoubleVar(value=1.0)
        self.y_var = tk.DoubleVar(value=1.0)
        for row_idx, (label, var, callback) in enumerate([
            ("总体", self.overall_var, self.on_overall),
            ("X 水平", self.x_var, self.on_x),
            ("Y 垂直", self.y_var, self.on_y),
        ]):
            ttk.Label(scale_frame, text=label, width=8).grid(row=row_idx, column=0, sticky="w", pady=3)
            scale = ttk.Scale(
                scale_frame, from_=0.1, to=5.0, variable=var,
                command=callback, orient="horizontal", length=360,
            )
            scale.grid(row=row_idx, column=1, sticky="ew", padx=8, pady=3)
            ttk.Label(scale_frame, textvariable=var, width=7).grid(row=row_idx, column=2, sticky="w")
        scale_frame.columnconfigure(1, weight=1)
        ttk.Label(
            scale_frame, foreground="#666666",
            text="总体改变时按当前 X:Y 等比缩放；修改 X 或 Y 后总体会按几何均值自动更新。"
        ).grid(row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))

        preview_frame = ttk.LabelFrame(right, text="补偿轨迹预览", padding=8)
        preview_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.canvas = tk.Canvas(preview_frame, background="white", height=230, highlightthickness=1,
                                highlightbackground="#cccccc")
        self.canvas.pack(fill="both", expand=True)

        log_frame = ttk.LabelFrame(self.root, text="助手日志（末尾）", padding=6)
        log_frame.pack(fill="x", padx=8, pady=(0, 8))
        self.log = tk.Text(log_frame, height=8, state="disabled", wrap="none")
        self.log.pack(fill="x")

    def selected_index(self):
        sel = self.listbox.curselection()
        return int(sel[0]) if sel else None

    def refresh_profiles(self, select_name=None):
        paths = sorted(PROFILES.glob("*.json"))
        self.library_paths = paths
        self.listbox.delete(0, "end")
        chosen = None
        for idx, path in enumerate(paths):
            try:
                data = read_json(path)
                label = f"{data.get('name', path.stem)}  [{path.stem}]"
            except Exception:
                label = f"(invalid) {path.name}"
            self.listbox.insert("end", label)
            if select_name and (select_name == path.name or select_name == path.stem or select_name == label):
                chosen = idx
        current = self.profile_path
        if chosen is None and current:
            for idx, path in enumerate(paths):
                if path == current:
                    chosen = idx
                    break
        if chosen is None and paths:
            chosen = 0
        if chosen is not None:
            self.listbox.selection_set(chosen)
            self.listbox.activate(chosen)
            self.load_profile(paths[chosen])
        else:
            self.profile = None
            self.profile_path = None
            self.profile_var.set("未选择轨迹")
            self.shot_var.set("")
            self.canvas.delete("all")

    def load_profile(self, path):
        try:
            data = read_json(path)
            if "steps" not in data:
                raise ValueError("profile has no steps")
            sx = axis_scale(data, "x")
            sy = axis_scale(data, "y")
            set_axis_scales(data, sx, sy)
            self.profile = data
            self.profile_path = path
            self.scale_x, self.scale_y = sx, sy
            self._set_scale_vars()
            self.profile_var.set(f"{data.get('name', path.stem)}  ·  rev {data.get('revision', 0)}")
            self.shot_var.set(
                f"{shot_count(data)} 发  ·  {data.get('game', '未知游戏')}  ·  {path.name}"
            )
            write_json_atomic(ACTIVE, data)
            self.draw_preview()
        except Exception as exc:
            messagebox.showerror("轨迹加载失败", str(exc))

    def on_select(self, event=None):
        idx = self.selected_index()
        if idx is not None and idx < len(self.library_paths):
            path = self.library_paths[idx]
            if path != self.profile_path:
                self.load_profile(path)

    def import_profile(self):
        path = filedialog.askopenfilename(
            title="导入轨迹 JSON", filetypes=[("Recoil profile", "*.json"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            data = read_json(path)
            if "steps" not in data:
                raise ValueError("JSON 中没有 steps 字段")
            stem = Path(path).stem
            target = PROFILES / f"{stem}.json"
            n = 2
            while target.exists():
                if read_json(target) == data:
                    break
                target = PROFILES / f"{stem}_{n}.json"
                n += 1
            write_json_atomic(target, data)
            self.refresh_profiles(select_name=target.name)
        except Exception as exc:
            messagebox.showerror("导入失败", str(exc))

    def _set_scale_vars(self):
        self._updating = True
        self.x_var.set(round(self.scale_x, 3))
        self.y_var.set(round(self.scale_y, 3))
        self.overall_var.set(round(math.sqrt(max(self.scale_x * self.scale_y, 1e-12)), 3))
        self._updating = False

    def on_overall(self, value):
        if self._updating or not self.profile:
            return
        try:
            new_overall = clamp(float(value), 0.1, 5.0)
        except ValueError:
            return
        old_overall = math.sqrt(max(self.scale_x * self.scale_y, 1e-12))
        factor = new_overall / old_overall if old_overall > 0 else 1.0
        self.scale_x = clamp(self.scale_x * factor, 0.1, 5.0)
        self.scale_y = clamp(self.scale_y * factor, 0.1, 5.0)
        self._set_scale_vars()
        self.apply_scales_soon()

    def on_x(self, value):
        if self._updating or not self.profile:
            return
        try:
            self.scale_x = clamp(float(value), 0.1, 5.0)
        except ValueError:
            return
        self._set_scale_vars()
        self.apply_scales_soon()

    def on_y(self, value):
        if self._updating or not self.profile:
            return
        try:
            self.scale_y = clamp(float(value), 0.1, 5.0)
        except ValueError:
            return
        self._set_scale_vars()
        self.apply_scales_soon()

    def apply_scales_soon(self):
        if self._save_job is not None:
            self.root.after_cancel(self._save_job)
        self._save_job = self.root.after(120, self.apply_scales)

    def apply_scales(self):
        self._save_job = None
        if not self.profile or not self.profile_path:
            return
        set_axis_scales(self.profile, self.scale_x, self.scale_y)
        try:
            write_json_atomic(self.profile_path, self.profile)
            write_json_atomic(ACTIVE, self.profile)
            self.profile_var.set(
                f"{self.profile.get('name', self.profile_path.stem)}  ·  rev {self.profile.get('revision', 0)}"
            )
            self.draw_preview()
        except Exception as exc:
            messagebox.showerror("保存倍率失败", str(exc))

    def draw_preview(self):
        self.canvas.delete("all")
        if not self.profile:
            return
        bx = axis_base_counts(self.profile, "x")
        by = axis_base_counts(self.profile, "y")
        cx = axis_correction_counts(self.profile, "x")
        cy = axis_correction_counts(self.profile, "y")
        pts = [(float(bx[i] + cx[i]), float(by[i] + cy[i])) for i in range(len(bx))]
        if len(pts) < 2:
            return
        w = max(self.canvas.winfo_width(), 300)
        h = max(self.canvas.winfo_height(), 180)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        minx, maxx = min(xs), max(xs)
        miny, maxy = min(ys), max(ys)
        dx = max(maxx - minx, 1.0)
        dy = max(maxy - miny, 1.0)
        margin = 22
        coords = [
            (margin + (x - minx) / dx * (w - 2 * margin),
             margin + (y - miny) / dy * (h - 2 * margin))
            for x, y in pts
        ]
        self.canvas.create_line(
            [c for p in coords for c in p],
            fill="#2563eb", width=2, smooth=False,
        )
        if len(coords) <= 100:
            for i, (x, y) in enumerate(coords):
                self.canvas.create_oval(x - 2, y - 2, x + 2, y + 2, fill="#2563eb", outline="")
                if (i + 1) % 10 == 0 or i == len(coords) - 1:
                    self.canvas.create_text(x + 4, y - 4, text=str(i + 1), fill="#555555", anchor="sw")
        self.canvas.create_text(
            8, 8, text="compensation path: right ->  / down ->", anchor="nw", fill="#666666"
        )

    def toggle_helper(self):
        if pid_alive(helper_pid()):
            try:
                STOP.write_text("1", encoding="ascii")
            except OSError as exc:
                messagebox.showerror("停止失败", str(exc))
            self.helper_var.set("已发送停止")
            return
        self.start_helper()

    def start_helper(self):
        if not self.profile:
            messagebox.showwarning("未选择轨迹", "请先选择或导入一个轨迹。")
            return
        if not RUNTIME.exists():
            messagebox.showerror("缺少运行时", f"找不到 {RUNTIME}")
            return
        write_json_atomic(ACTIVE, self.profile)
        if not os.name == "nt":
            messagebox.showerror("平台限制", "鼠标运行时目前只支持 Windows。")
            return
        exe = Path(sys.executable)
        if self_frozen():
            candidate = shutil.which("pythonw") or shutil.which("python")
            if not candidate:
                messagebox.showerror("缺少 Python", "运行助手需要 pythonw；也可以先用 Python 启动本程序。")
                return
            exe = Path(candidate)
        else:
            if exe.name.lower() != "pythonw.exe":
                candidate = exe.with_name("pythonw.exe")
                if candidate.exists():
                    exe = candidate
        try:
            STOP.unlink()
        except OSError:
            pass
        rc = shell32.ShellExecuteW(
            None, "runas", str(exe), f'"{RUNTIME}"', str(HERE.parent), 1
        )
        if int(rc or 0) <= 32:
            messagebox.showerror("启动失败", f"UAC 启动失败或已取消（代码 {rc}）")
            self.helper_var.set("启动失败")
        else:
            self.helper_var.set("已请求管理员启动，请在 UAC 对话框点“是”")

    def _poll(self):
        pid = helper_pid()
        running = pid_alive(pid)
        if running:
            self.toggle_btn.configure(text="停止压枪助手")
            try:
                status = STATUS_FILE.read_text(encoding="utf-8")
            except OSError:
                status = ""
            lines = dict(
                line.split("=", 1) for line in status.splitlines() if "=" in line
            )
            state = lines.get("state", "?")
            elevated = lines.get("elevated", "?")
            self.helper_var.set(f"运行中 · {state} · elevated={elevated}")
            if state == "stopped":
                running = False
        else:
            self.toggle_btn.configure(text="启动压枪助手 (UAC)")
            if self.helper_var.get() not in ("启动失败",):
                self.helper_var.set("未运行")
        self._update_log()
        self.root.after(1000, self._poll)

    def _update_log(self):
        try:
            lines = LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]
        except OSError:
            lines = []
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.insert("end", "\n".join(lines))
        self.log.see("end")
        self.log.configure(state="disabled")


def self_frozen():
    return bool(getattr(sys, "frozen", False))


def main():
    root = tk.Tk()
    App(root)
    if "--selftest" in sys.argv:
        root.update_idletasks()
        root.update()
        root.after(100, root.destroy)
        root.mainloop()
        print("selftest OK")
        return
    root.mainloop()


if __name__ == "__main__":
    main()
