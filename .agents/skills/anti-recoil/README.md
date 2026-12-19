# Anti-Recoil Skill

一个面向 AI-agent 用户的 FPS 压枪工作流 skill：用户提供原始射击录像，本地脚本提取后坐力骨架；再提供自动压枪后的录像，脚本逐轮修正预压、逐发轨迹和 X/Y 比例。鼠标运行时和桌面控制面板都包含在同一个 skill 目录中。

## 功能

- 录像 → 弹药变化检测 → 背景 SIFT/RANSAC 相机运动 → 75 发中心线；
- 支持 1–3 段标定录像，按第 1 发锚定，不把初始瞄准偏差写入曲线；
- 支持压枪后视频的迭代拟合：
  - 逐轴与当前补偿状态的残差回归，得到 X/Y 比例修正；
  - 预压比例与逐发修正曲线；
  - 双录像相关性门控，低置信轴自动跳过；
- 生成 JSON profile，不生成任意可执行脚本；
- Windows 低开销运行时：125 Hz 平滑微步、无全局鼠标钩子、松键立即停止、松开后短暂 UP 清理；
- Tkinter 桌面面板：轨迹库、总体/X/Y 联动倍率、预览、助手开关、日志；
- 所有分析/拟合都在本地脚本中完成，运行时不调用模型或联网。

## 安装

把整个 `anti-recoil` 目录放到宿主 agent 的 skills 根目录。当前 DSH、GitHub Copilot 和其他支持
Agent Skills 的宿主都识别项目级 `.agents/skills/`：

```text
<project>/.agents/skills/anti-recoil/
```

GitHub Copilot 也识别 `.github/skills/`、`.claude/skills/` 和 `.agents/skills/`。DSH 也识别
`.dsh/skills/` 和 `.agents/skills/`。如果要兼容 Copilot、DSH 和其他使用 `.agents` 约定的宿主，
保持 `.agents/skills/anti-recoil/` 即可。

注意：GitHub 没有单独的“agent skill 商店”分区。GitHub 的
[Agent Skills 文档](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/add-skills)
规定的只是仓库内的技能目录约定。`github.com/skills` 是 GitHub 的交互式教程项目，和这里的
Agent Skills 不是同一个功能。GitHub 仓库可以用 topic（如 `agent-skills`、`copilot`）帮助搜索，
但 skill 本身仍然是一个带 `SKILL.md` 的目录。

## GitHub 发布建议

- GitHub 仓库名：`anti-recoil-skill`；
- skill 内部 `name`：`anti-recoil`；文件名 `anti-recoil-skill.zip` 只是发布包名；
- 建议 topics：`agent-skills`、`github-copilot`、`deepseek-harness`、`dsh`、
  `fps`、`anti-recoil`、`opencv`、`python`。

GitHub topics 方便人在 GitHub 搜索，但 DSH 不会因为远程仓库挂了 `dsh` topic 就自动加载它。
用户仍需要把 `anti-recoil/` 目录放到自己的 skills 根目录，然后由宿主 agent 发现。

环境要求：

- Windows（鼠标运行时）；
- Python 3.10+；
- ffmpeg 和 ffprobe 在 PATH；
- Python 包：`python -m pip install -r requirements.txt`。

检查：

```bat
python scripts\check_env.py
```

## 快速开始

在 AI agent 中载入 skill 后，先给原始录像，再给压枪后的录像。也可以手动运行：

```bat
python scripts\calibrate.py --videos "run1.mp4" "run2.mp4" ^
  --config "configs\delta-force-2560x1600.json" ^
  --name "my-weapon" --out "%LOCALAPPDATA%\FpsRecoilTuner\profiles\my-weapon.json"

python scripts\apply_profile.py --profile "%LOCALAPPDATA%\FpsRecoilTuner\profiles\my-weapon.json" --install

python scripts\refit.py --profile "%LOCALAPPDATA%\FpsRecoilTuner\active_profile.json" ^
  --videos "corrected1.mp4" "corrected2.mp4" ^
  --config "configs\delta-force-2560x1600.json" ^
  --out "%LOCALAPPDATA%\FpsRecoilTuner\profiles\my-weapon-v2.json"

python scripts\apply_profile.py --profile "%LOCALAPPDATA%\FpsRecoilTuner\profiles\my-weapon-v2.json" --install
```

之后双击 `launch_gui.cmd`。

## 当前支持范围

- 附带的游戏配置为 **Delta Force / 2560×1600 / 75 发 / ADS 全息镜**；其他游戏需要创建自己的 `configs/*.json`，至少包含 HUD 裁剪、弹药颜色阈值、弹容量、跟踪遮罩和灵敏度换算。配置见 `configs/delta-force-2560x1600.json` 与 `references/failure-modes.md`。
- 只支持 Windows 鼠标运行时；视频分析脚本是跨平台 Python。
- 单段修正录像只修正骨架/预压/逐发曲线，默认锁定 X/Y 比例；要自动改比例，请给至少两段条件一致、没有手动跟枪的修正录像。
- 视频分析质量取决于 HUD 可见性、背景纹理和录制条件。质量门控不通过时，应重录或调配置，不要强行生成。
- 示例 profile（`examples/profiles/`）只对应一组历史枪械/瞄具/灵敏度设置，不能直接用于其他设置。

## 文件

- `SKILL.md`：给 AI agent 的工作流和门控说明；
- `scripts/`：分析、拟合、运行时和桌面面板；
- `configs/`：游戏适配配置；
- `references/`：录制规范、profile schema、故障排查、GUI/运行时契约；
- `examples/profiles/`：示例骨架。
