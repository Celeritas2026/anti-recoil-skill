<p align="right">
  <a href="README.md"><img src="assets/lang-en.svg" alt="Read in English" height="34"></a>
  <a href="README.zh-CN.md"><img src="assets/lang-zh-active.svg" alt="简体中文（当前）" height="34"></a>
</p>

# Anti-Recoil Skill

从 FPS 原始连射录像中提取后坐力骨架，生成平滑的压枪 profile，再用自动压枪后的录像逐轮修正。整个工作流是一个 Agent Skill，包含确定性的本地分析脚本、Windows 鼠标运行时和一个小型桌面切换面板。

重计算都在本地完成：弹药变化检测、背景相机跟踪、曲线拟合和鼠标回放都由脚本执行。AI 只负责调用命令和读取简短的 JSON 摘要，因此即使用较小模型、较少额度也可以完成流程。

## 快速开始

1. 使用目标枪械开镜，站在空白墙面几米外，保持鼠标不动，按住开火直到弹匣打空；录制 **1–3** 段高码率、高帧率视频发给 AI。
2. AI 完成并启用方案后，打开随附的桌面面板，手动调整总体 / X / Y 倍率，直到游戏内接近无后坐。
3. **（可选）**保持当前方案启用，在相同枪械和开镜设置下，瞄准远处不动靶标，保持鼠标不动，按住开火直到弹匣打空；录制 **1–3** 段视频发给 AI 继续修正后坐骨架。

## 给 AI 的安装提示词

把下面这段提示词发给 AI：

```text
Download and install the anti-recoil skill from https://github.com/Celeritas2026/anti-recoil-skill: copy .agents/skills/anti-recoil into your skills directory, install its dependencies, run scripts/check_env.py, and tell me when it is ready.
```

AI 应完成：下载并安装 skill、阅读 `SKILL.md`、安装 `requirements.txt`、确认 `ffmpeg`/`ffprobe` 与 Python 依赖，然后在开始索要录像前报告准备结果。

## 功能

1. **初始标定**：输入 1–3 段完整 ADS 连射，脚本从 HUD 弹药变化定位每一发，通过背景特征跟踪估计相机后坐力，生成基础骨架。
2. **应用**：把 profile 加载到低开销的 Windows 运行时。它只发送相对鼠标位移，约 125 Hz 平滑微步，不安装全局鼠标钩子，松键后立即停止。
3. **迭代修正**：输入用当前 profile 录制的压枪后视频，自动拟合预压、逐发修正和 X/Y 倍率。低置信轴和单录像的比例修改会被质量门控拦下。
4. **桌面控制**：Tkinter 面板支持轨迹选择、总体/X/Y 联动倍率、轨迹预览、助手启停和最近日志。

## 运行要求

- 鼠标运行时需要 Windows；分析脚本基于 Python。
- Python 3.10+。
- `ffmpeg` 和 `ffprobe` 位于 `PATH`。
- 安装 `requirements.txt` 中的包（`numpy`、`opencv-python-headless`）。
- 向高完整性游戏注入鼠标位移时，运行时需要管理员权限，会弹出 UAC。

仓库目前包含一份可直接参考的 **Delta Force、2560×1600、75 发 ADS** 配置。其他游戏需要提供匹配的配置：HUD 裁剪区域、弹药颜色阈值、弹容量、跟踪遮罩、灵敏度换算和 profile 默认值。

## 手动设置

```bat
git clone https://github.com/Celeritas2026/anti-recoil-skill.git
cd anti-recoil-skill
python -m pip install -r .agents\skills\anti-recoil\requirements.txt
python .agents\skills\anti-recoil\scripts\check_env.py
```

把 `.agents\skills\anti-recoil\` 放到你的项目 `.agents\skills\` 目录，或对应宿主的 skills 目录，然后在 AI agent 中使用。

手动生成第一个 profile：

```bat
python .agents\skills\anti-recoil\scripts\calibrate.py ^
  --videos "calibration-1.mp4" "calibration-2.mp4" ^
  --config ".agents\skills\anti-recoil\configs\delta-force-2560x1600.json" ^
  --name "my-weapon" ^
  --out "%LOCALAPPDATA%\FpsRecoilTuner\profiles\my-weapon.json"

python .agents\skills\anti-recoil\scripts\apply_profile.py ^
  --profile "%LOCALAPPDATA%\FpsRecoilTuner\profiles\my-weapon.json" --install
```

完整流程、录制规范和故障排查在 skill 的 `SKILL.md` 与 `references/` 中。桌面面板可双击 `.agents\skills\anti-recoil\launch_gui.cmd` 打开。

## 录制要求

- 同一把枪、同一个瞄具、同一灵敏度、同一 ADS 设置、同一分辨率和 FOV。
- 使用完整 ADS 连射；测量期间不要手动跟枪或手动压枪。
- 初始标定用 1–3 段录像；2 段一致录像会显著提升修正置信度。
- 修正录像必须由当前实际应用的同一 profile 录制；不要拿旧 profile 的录像验证新 profile。

## 仓库结构

```text
.agents/skills/anti-recoil/
  SKILL.md                 AI 工作流与质量门控
  README.md                详细使用说明
  scripts/                 标定、修正、运行时、GUI 与工具脚本
  configs/                 游戏适配配置
  references/              录制规范、schema、故障排查、GUI 契约
  examples/profiles/       示例 profile
  launch_gui.cmd           点击打开桌面面板
```

## 文档

- [Agent 工作流](.agents/skills/anti-recoil/SKILL.md)
- [详细说明](.agents/skills/anti-recoil/README.md)
- [录制规范](.agents/skills/anti-recoil/references/recording-protocol.md)
- [故障排查](.agents/skills/anti-recoil/references/failure-modes.md)

## 范围说明

- 分析流程使用确定性的 OpenCV/NumPy 代码，不调用 LLM 或云端 API。
- 附带 profile 只是示例，不适用于其他枪械、瞄具、灵敏度或分辨率。
- 只有通过质量/相关性门控的轴才会调整比例；单段修正录像默认锁定 X/Y 倍率。
