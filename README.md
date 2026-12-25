<p align="center">
  <img src="assets/ok-sp.png" width="160" height="160" alt="ok-sp 金色侦探图标">
</p>
<h1 align="center">ok-sp (Tofu-22 Fork)</h1>

<p align="center">
  基于 <a href="https://github.com/Xicheng-Z/ok-sp">Xicheng-Z/ok-sp</a>（基线 <code>v0.0.34</code>）与 <a href="https://github.com/ok-oldking/ok-script">ok-script</a> 的《白银之城》国服 PC 日常助手个人增强分支<br>
  A personal fork of <a href="https://github.com/Xicheng-Z/ok-sp">Xicheng-Z/ok-sp</a> for Silver Palace on Windows, built with <a href="https://github.com/ok-oldking/ok-script">ok-script</a>.
</p>

<p align="center">
  <img alt="Windows x64" src="https://img.shields.io/badge/platform-Windows%20x64-3777af">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-76a9ce">
  <img alt="ok-script 3.0.26" src="https://img.shields.io/badge/ok--script-3.0.26-b56c26">
  <img alt="Upstream base v0.0.34" src="https://img.shields.io/badge/upstream%20base-v0.0.34-238636">
</p>

<p align="center">
  <a href="#本分支增强内容">本分支增强内容</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#与上游版本的关系">与上游版本的关系</a> ·
  <a href="https://github.com/Tofu-22/ok-sp/issues">Fork Issues</a> ·
  <a href="https://github.com/Xicheng-Z/ok-sp/releases/latest">上游官方正式版</a> ·
  <a href="THIRD_PARTY.md">版权与许可</a>
</p>

> [!NOTE]
> 本仓库为 **个人增强 Fork 分支**（`Tofu-22/ok-sp`），当前基于上游 [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp) **`v0.0.34`**。
> - **Fork 相关问题或建议**请提交到 [Tofu-22/ok-sp Issues](https://github.com/Tofu-22/ok-sp/issues)，不要直接反馈到上游官方群或上游仓库。
> - **如需官方正式安装包、Mirror 酱下载或 OK 脚本管家内置更新**，请前往上游仓库 [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp/releases/latest)（上游 QQ 交流群 `698130590`）。

## 本分支增强内容

在保留上游 `v0.0.34` 全部安全护栏与本地识别流程的前提下，本分支重点增加了以下改动：

- **4K（3840×2160）适配**
  - 适配历练、咖啡工坊、红藤秘弈、希尔伯特旅馆、战斗模式的 4K 画面识别阈值。
  - 修复高分辨率与亮天空场景下的化解/闪避、目标行、简化模式及关卡/门标 OCR 误判。
- **常驻自动战斗 + 后台 `PostMessage` 输入（实验）**
  - 新增触发任务 `AutoCombatTriggerTask`，支持无倒计时的大世界、剧情与任务战斗在松手后自动接管。
  - 开启「优先后台输入（PostMessage，实验）」后，普攻、化解、闪避全程通过 `PostMessage` 派发，不抢占鼠标与前台焦点。
- **全局 `F10` 快捷键**（`src/hotkey.py`）
  - 当有前台手动任务运行时，按 `F10` 优先急停当前任务并松开按键。
  - 当无前台任务运行时，按 `F10` 一键开启/关闭「常驻自动战斗」并弹出 UI 提示。
- **弹性输入与前台焦点恢复**
  - 手动任务支持自动抢回前台焦点与光标、吞点击重试及异常状态下安全释放按键，减少偶发失焦中断。
- **希尔伯特旅馆（实验）深度修复**
  - 支持 `续订客房` 恢复进度，以及中途启动后直接打完剩余层数而不因难度复核中断。
  - 优化暖金 `IV` 字形隔离识别、多 UI 通关提示交叉判定、选卡光环/超时重试、单卡 `Bonus Lv3` 展示关闭与 `催化剂重塑` 免费确认。
  - 修复第二组礼宾卡被 `old=[None]` 污染跳过、门洞与视角过冲、赌场天窗误判以及 `12/12` 退房离店卡滞。
  - 新增「图标 + 门洞主定位」与门顶图标跟踪兜底（抗 3D 门楣穿模遮字），保留对 `战斗·困难`、`住宿激励` 与无门洞商人 NPC 的严格排除。
  - 新增默认关闭的可选开关 `领取住宿激励（消耗精力）`（单倍/双倍、单次防重锁、弹窗右上角 `✕` 关闭，绝不点击 `放弃`）。
- **更新源与仓库配置调整**
  - `pyappify.yml` 与 `src/config.py` 已指向 `Tofu-22/ok-sp`，并禁用上游 Mirror 酱更新源（`MIRRORCHYAN_RID = ''`）。

## 与上游版本的关系

| 项目 | 本 Fork（`Tofu-22/ok-sp`） | 上游官方（`Xicheng-Z/ok-sp`） |
| --- | --- | --- |
| 仓库地址 | [Tofu-22/ok-sp](https://github.com/Tofu-22/ok-sp) | [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp) |
| 基线版本 | `v0.0.34` | 持续迭代中（见 [Releases](https://github.com/Xicheng-Z/ok-sp/releases)） |
| 反馈入口 | [Fork Issues](https://github.com/Tofu-22/ok-sp/issues) | [上游 Issues](https://github.com/Xicheng-Z/ok-sp/issues) |
| Mirror 酱 / OK 脚本管家 | 不适用（已移除 Mirror 酱源） | [Mirror 酱](https://mirrorchyan.com/zh/projects?rid=Xicheng-Z_ok-sp) · [管家说明](docs/ok-manager.md) |

> 原版英文说明保留在 [docs/README.en.md](docs/README.en.md)（对应上游官方版本说明）。

## 快速开始

### 从源码运行

1. 使用 Python 3.12 环境安装依赖（详见 [DEPENDENCIES.md](DEPENDENCIES.md) 与 `requirements.txt`）。
2. 简中 PC 客户端建议使用无黑边的 16:9 窗口（支持 1920×1080 及 4K 3840×2160）。
3. 运行 `python main.py` 打开助手，在「任务 → 手动」选任务并点击运行；如需使用常驻自动战斗，可在触发任务中启用 `AutoCombatTriggerTask` 或按全局 `F10` 快捷切换。
4. 运行前台手动任务时请勿遮挡游戏窗口；按住或按下 **F10** 可急停任务（无前台任务时切换常驻自动战斗）。

![ok-sp 一键日常任务页](docs/daily-ui.png)

### 命令行自动启动

任务页的手动任务按一键日常、自动战斗、自动历练、咖啡工坊、红藤秘弈、希尔伯特旅馆排列，顺序不代表命令行编号。命令行沿用 `v0.0.34` 编号：`-t 1` 一键日常，`-t 3`、`-t 4` 咖啡工坊和红藤秘弈，`-t 6`、`-t 7`、`-t 8` 自动战斗、自动历练和希尔伯特旅馆。新建计划也可直接使用任务类名，例如 `-t TrainingTask`。

普通桌面运行 `python main.py -t 1` 时，若当前权限不足，Windows 会先请求管理员授权。确认后，助手会连接已有游戏，或通过官方启动器启动游戏，再运行一键日常，可搭配 `--combat` 或 `--activities`。

助手优先使用已打开的启动器；未运行时会自动查询官方 `SilverPalaceLauncherCN` 注册表卸载项与缓存 `configs/official_launcher.txt`，并通过数字签名、发布者和产品名核验。如需手动指定，可设置环境变量 `OK_SP_LAUNCHER_PATH` 为官方 `SilverPalaceLauncherCN.exe` 或 `Launcher.exe` 的完整路径。账号认证、验证码和更新需手动完成。

## 功能概览

- **一键日常**：城市地产、邮件、城中漫游与足迹，可选侦探行令及历练。
- **独立任务**：[自动战斗、历练](docs/combat.md)，以及[咖啡工坊、红藤秘弈](docs/activities.md)。
- **常驻触发**：`AutoCombatTriggerTask`（可选后台 `PostMessage` 模式，搭配全局 `F10` 快捷开关）。
- **实验与可选**：[希尔伯特旅馆（实验）](docs/combat.md)（支持从大厅或中途恢复，奖励领取默认关闭）、[Windows 子会话](docs/child-session.md)（默认关闭）。

> 本项目为非官方工具，通过截图、模板和本地 OCR 识别画面。自动化可能受游戏规则限制，请先核实使用授权。诊断截图仅遮挡左下 UID 区域。反馈问题前请检查昵称和账号信息，不要公开个人配置或原始日志。

## 反馈与开发

- Fork 问题反馈：[Tofu-22/ok-sp Issues](https://github.com/Tofu-22/ok-sp/issues)
- 上游官方开发文档：[开发约定](AGENTS.md) · [测试记录](TEST-RESULT.txt) · [依赖清单](DEPENDENCIES.md)

## ❤️ 致谢

- [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp) —— 上游原仓库，提供完整的日常助手、安全账本、识别模板与基础架构（上游 QQ 交流群 `698130590`）。
- [ok-oldking/ok-script](https://github.com/ok-oldking/ok-script) —— 任务调度、窗口捕获、画面识别与键鼠操作框架。
- [Gloaming02/silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto) —— 红藤秘弈策略、识别与自动挑战流程，以及部分咖啡工坊逻辑。详见[移植说明](docs/silverpalace-auto.md)和[上游 MIT 许可证](licenses/silverpalace-auto-MIT.txt)。
- [PyAppify](https://github.com/ok-oldking/pyappify) —— Windows 打包、启动和更新。
- [OpenCV](https://opencv.org/) —— 图像处理与模板匹配。
- [onnxocr-ppocrv6](https://pypi.org/project/onnxocr-ppocrv6/) —— 本地文字识别模型。

## 📄 许可证

本项目自有且有权授权的代码采用 [AGPL-3.0](LICENSE) 许可证开源。第三方代码、依赖和游戏素材不因本项目的许可而改变授权范围，详见[版权与第三方声明](THIRD_PARTY.md)。
