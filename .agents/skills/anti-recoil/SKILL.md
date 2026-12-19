---
name: anti-recoil
description: 从 FPS 原始连射/压枪录像中提取后坐力骨架，生成并逐轮修正可运行的压枪 profile；包含 Windows 鼠标运行时、视频分析脚本和桌面切换面板。用户提供射击视频、要求生成或优化压枪轨迹、调整 X/Y 倍率、切换轨迹或启动压枪助手时使用。
---

# Anti-Recoil

把“原始录像 → 后坐力骨架 → 可运行 profile → 实靶复测 → 逐轮修正”做成可重复的本地流程。**模型只负责编排和读取 JSON 摘要，视频分析、拟合和鼠标运行时全部由脚本完成。**

## 原则

- 不要逐帧“目测”视频，也不要让模型手算轨迹。运行 `scripts/` 下的确定性工具。
- 只向用户展示脚本输出的 **JSON 摘要**。长日志、完整视频分析数据和脚本源码不要整段粘贴到回答里。
- 脚本和桌面程序都在同一个 skill 目录中；`SKILL.md` 只负责路由，代码不要内嵌进正文。
- 不把开始时准星不在靶心的静态偏差烘焙进曲线；拟合以第 1 发为锚点。
- 任何覆盖 profile 的操作前都要保留历史版本。助手状态目录默认是 `%LOCALAPPDATA%\FpsRecoilTuner`。
- 当前运行流程不调用大模型、不联网。启动前检查环境，缺依赖时让用户安装或由你代为执行安装命令。

## 环境

技能目录内包含：

- `scripts/check_env.py`：检查 Python、ffmpeg、OpenCV、Tkinter。
- `scripts/calibrate.py`：从原始连射录像生成基础骨架。
- `scripts/refit.py`：从压枪后的实靶录像拟合预压、逐发修正和 X/Y 比例。
- `scripts/apply_profile.py`：把 profile 设为当前生效配置，可同时安装到轨迹库。
- `scripts/recoil_runtime.pyw`：Windows 管理员运行时（低开销轮询，无全局鼠标钩子）。
- `scripts/recoil_desktop.pyw` 和根目录 `launch_gui.cmd`：桌面切换/倍率/开关面板。
- `configs/delta-force-2560x1600.json`：当前可用的 Delta Force 示例配置。

检查环境：

```bat
python scripts\check_env.py
```

缺少 Python 包时：

```bat
python -m pip install -r requirements.txt
```

缺少 `ffmpeg`/`ffprobe` 时，使用系统已有的 winget、choco 或官方安装包后重新检查。**Windows 鼠标运行时需要管理员权限；启动时用户必须在 UAC 对话框点击“是”。**

## 输入约定

### 初始标定录像

- 1–3 段完整连射录像，优先 2–3 段；
- 同一把枪、同一瞄具、同一灵敏度和 ADS 设置、同一分辨率；
- 只做自动压枪基线：不要手动跟枪或手动压枪；
- 画面中应有足够稳定的墙面/场景特征；
- Delta Force 示例要求 75 发、2560×1600、ADS 全息镜。

### 修正录像

- 录制前先把当前 profile 应用到助手，并确认实际使用的 profile；
- 录像期间保持与标定相同的枪、镜、灵敏度和分辨率；
- 仅使用该 profile 自动压枪，不做手动修正；
- 至少 1 段；要自动调整 X/Y 倍率，建议提供 2 段以上。单段时脚本默认锁定 X/Y 整体比例，只修正骨架/逐发曲线。

详细录制规范见 `references/recording-protocol.md`。

## 工作流 A：从原始录像生成骨架并应用

1. 检查环境，确定录制配置。其他游戏先参照 `configs/delta-force-2560x1600.json` 创建自己的配置；HUD 区域、弹药颜色阈值、背景遮罩、灵敏度换算系数和默认倍率都必须与新游戏匹配。
2. 运行：

```bat
python scripts\calibrate.py ^
  --videos "<video1>" "<video2>" ^
  --config "configs\delta-force-2560x1600.json" ^
  --name "<profile-name>" ^
  --out "%LOCALAPPDATA%\FpsRecoilTuner\profiles\<profile-name>.json" ^
  --report "<report.json>"
```

3. 读取报告 JSON：
   - `ok` 必须为 `true`；
   - `shots` 必须等于配置中的弹容量（Delta Force 示例为 75）；
   - `warnings` 中有低内点或单段警告时，先告诉用户，再决定是否继续；
   - `total_counts` 是初始总位移，不是最终实战比例。
4. 如果失败：检查 `references/failure-modes.md`，调整 `hud`/`tracking` 配置后重试；HUD 识别和背景跟踪不通过时不要生成 profile，应让用户按录制规范重录。
5. 安装/应用：

```bat
python scripts\apply_profile.py --profile "<profile.json>" --install
```

6. 启动 `launch_gui.cmd`，在面板中选择刚安装的轨迹，点击“启动压枪助手 (UAC)”并确认 UAC。也可以用运行时自检先验证：

```bat
python scripts\recoil_runtime.pyw --selftest --profile "<profile.json>"
```

7. 让用户在桌面面板中手动调节总体 / X / Y 倍率，直到游戏内接近无后坐。用户确认效果后，如需继续校正，再进入工作流 B。

## 工作流 B：压枪后的实靶复测与自动修正

1. 确认用户提供的修正录像**确实是用当前 profile 的助手录制**。不要把旧 profile 的录像套到新 profile 上。
2. 建议一次给 2 段完整录像；逐发反弹残差会在脚本中计算跨录像相关性，相关性低的轴（通常是手动跟枪造成的 X 轴）会被跳过并写进报告。
3. 运行：

```bat
python scripts\refit.py ^
  --profile "%LOCALAPPDATA%\FpsRecoilTuner\active_profile.json" ^
  --videos "<corrected1>" "<corrected2>" ^
  --config "configs\delta-force-2560x1600.json" ^
  --out "<new-profile.json>" ^
  --report "<refit-report.json>"
```

4. 读取报告：
   - `x.updated` / `y.updated` 表示该轴是否通过门控并被修改；
   - `correlation` 低或 `updated=false` 时，说明证据不足，不要强行覆盖该轴；
   - 报告中的 `before_mean_abs_px` / `after_mean_abs_px` 是线性模型预测，不是实机验证；
   - `scale_after` 是新的一体化轴向倍率，`lead_after` 是该轴的预压比例。
5. 应用结果：

```bat
python scripts\apply_profile.py --profile "<new-profile.json>" --install
```

6. 用户要求多轮时，让用户用新 profile 再录一组修正录像，再执行工作流 B。每一轮都应使用新录像；旧录像不能继续用于验证新 profile。备份保存在 `%LOCALAPPDATA%\FpsRecoilTuner\history\`。

## 工作流 C：桌面小程序

用户双击：

```text
launch_gui.cmd
```

面板提供：

- 轨迹库选择/导入 JSON；
- 总体、X、Y 倍率联动：总体按当前 X:Y 等比缩放，X/Y 单独修改后总体按几何均值更新；
- 补偿轨迹预览；
- “启动/停止压枪助手”按钮（启动会请求 UAC）；
- 助手状态和最近日志。

如果 `scripts/recoil_desktop.pyw` 缺失、损坏或当前环境需要不同的 GUI 技术栈，按
`references/gui-contract.md` 生成一个实现同样功能的最小桌面面板；不要因为 UI 文件缺失而停下工作流。

倍率修改会写入当前 profile 和活动配置文件；助手在左键松开且不处于回放时约 0.2 秒热加载。改完倍率后必须让助手保持运行。

如果当前平台不是 Windows 或用户要求独立 `.exe`，可使用 PyInstaller 打包 `recoil_desktop.pyw` 和 `recoil_runtime.pyw`；运行时仍然需要独立的管理员进程，UI 与运行时通过状态目录通信。

## 质量门控

- 弹数不符合配置：停止，提示重录或调整 HUD；
- 背景/标记跟踪内点过低：停止，提示改善背景或调整跟踪遮罩；
- 多段修正录像的轴相关性低于 `refit.min_correlation`：跳过该轴，并说明这是手动瞄移动或录像不一致；
- 单段修正：只做骨架/预压/逐发修正，默认不改 X/Y 整体比例；
- 拟合预测没有改善：脚本返回 `ok:false`，不要应用；
- 改 profile 前有备份；应用新配置前告知用户当前生效的是哪一版。

## 参考

- `references/recording-protocol.md`：录像规范与示例问题。
- `references/profile-schema.md`：profile 字段和倍率语义。
- `references/failure-modes.md`：HUD、跟踪、游戏切换和运行时故障。
- `references/gui-contract.md`：桌面面板与运行时之间的状态契约。

## 脚本输出格式

所有命令都输出可读 JSON。回答用户时只摘取：是否成功、识别多少发、RPM、质量门控、X/Y 是否更新、修改前/后的规模和误差距、下一步命令。不要输出原始帧列表、完整 SIFT 内点表或长日志。
