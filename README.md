<p align="center">
  <img src="assets/ok-sp.png" width="160" height="160" alt="ok-sp 金色侦探图标">
</p>
<h1 align="center">ok-sp (Tofu-22 Fork)</h1>

<p align="center">
  基于上游 <a href="https://github.com/Xicheng-Z/ok-sp">Xicheng-Z/ok-sp</a>（当前基线 <code>v0.0.38+</code> / <code>31aad27</code>）与 <a href="https://github.com/ok-oldking/ok-script">ok-script</a> 的《白银之城》PC 日常助手个人增强分支<br>
  A personal fork of <a href="https://github.com/Xicheng-Z/ok-sp">Xicheng-Z/ok-sp</a> for Silver Palace on Windows, built with <a href="https://github.com/ok-oldking/ok-script">ok-script</a>.
</p>

<p align="center">
  <img alt="Windows x64" src="https://img.shields.io/badge/platform-Windows%20x64-3777af">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-76a9ce">
  <img alt="ok-script 3.0.26" src="https://img.shields.io/badge/ok--script-3.0.26-b56c26">
  <img alt="Upstream base v0.0.38+" src="https://img.shields.io/badge/upstream%20base-v0.0.38%2B-238636">
</p>

<p align="center">
  <a href="#fork-专属增强内容">Fork 专属增强内容</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#与上游版本的关系">与上游版本的关系</a> ·
  <a href="https://github.com/Tofu-22/ok-sp/issues">Fork Issues</a> ·
  <a href="https://github.com/Xicheng-Z/ok-sp/releases/latest">上游官方正式版</a> ·
  <a href="THIRD_PARTY.md">版权与许可</a>
</p>

> [!NOTE]
> 本仓库为 **个人增强 Fork 分支**（`Tofu-22/ok-sp`），当前基于上游 [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp) **`v0.0.38+`（`main` `31aad27`）** 构建。
> - **已合入上游的贡献**：本分支先前提交的 `#311`（后台 `PostMessage` 常驻战斗）、`#312`（全局 `F10` 快捷开关常驻战斗）、`#314`（旅馆礼宾卡/暖金 `IV`/选门提示）、`#332`（红藤 4K/动态背景 OCR 兜底与商店阈值）均已合并进上游 `v0.0.38`。
> - **旧版归档**：此前基于 `v0.0.34` 的全量调试分支已备份至 `archive/v0.0.34-fork` 分支。
> - **问题反馈**：Fork 相关问题请提交到 [Tofu-22/ok-sp Issues](https://github.com/Tofu-22/ok-sp/issues)，不要直接反馈到上游官方群或上游仓库。
> - **如需官方正式安装包、Mirror 酱下载或 OK 脚本管家内置更新**，请前往上游仓库 [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp/releases/latest)（上游 QQ 交流群 `698130590`）。

## Fork 专属增强内容

本分支完整继承上游 `v0.0.38+` 全部新能力（详见下方功能概览），并额外保留以下去防御化默认体验（**开箱即用，减少打断**）：

1. **启动前自动清理待核验记录（默认开启）**
   - 在「高级」设置中提供 **「启动前自动清理待核验记录」**（默认 `True`）。
   - 关闭待核验锁与归档弹窗：不再因未核验记录拦截任务或锁住红藤局内商店，失败或中断后直接重新点开始即可。
   - 如需恢复上游严格核账模式，在「高级」设置中关闭该开关即可。
2. **仅 `F10` 停止（自动抢焦点和鼠标，默认开启）**
   - 在「高级」设置中提供 **「仅 F10 停止（自动抢焦点和鼠标）」**（默认 `True`）。
   - 开启后弹窗失焦、遮挡或误碰按键/鼠标不会停止任务，助手会等待松开并主动拉回游戏窗口、归位鼠标继续运行，**仅按 `F10` 急停**。
   - 后台 `PostMessage` 常驻战斗模式下仍跳过抢焦点逻辑，不影响你在其他窗口操作。
   - 如需恢复上游“手动键鼠即停”模式，在「高级」设置中关闭该开关即可。
3. **4K 兼容小修复**
   - 领奖弹层 `点击空白区域关闭` OCR 兜底（复用上游 `blank_hint`）。
   - 支持本地路径含空格的 `report.py` 待核文件名正则解析。

## 与上游版本的关系

| 对比项 | 本分支（`Tofu-22/ok-sp`） | 上游主线（`Xicheng-Z/ok-sp`） |
| --- | --- | --- |
| 仓库地址 | [Tofu-22/ok-sp](https://github.com/Tofu-22/ok-sp) | [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp) |
| 基线版本 | `upstream/main` `31aad27`（`v0.0.38+`） | 持续迭代中（见 [Releases](https://github.com/Xicheng-Z/ok-sp/releases)） |
| 旧版归档 | `archive/v0.0.34-fork` 分支 | — |
| 反馈入口 | [Fork Issues](https://github.com/Tofu-22/ok-sp/issues) | [上游 Issues](https://github.com/Xicheng-Z/ok-sp/issues) |
| Mirror 酱 / OK 脚本管家 | 不适用（已移除 Mirror 酱源） | [Mirror 酱](https://mirrorchyan.com/zh/projects?rid=Xicheng-Z_ok-sp) · [管家说明](docs/ok-manager.md) |

> 原版英文说明保留在 [docs/README.en.md](docs/README.en.md)（对应上游官方版本说明）。

## 快速开始

### 从源码运行

1. 使用 Python 3.12 环境安装依赖（详见 [DEPENDENCIES.md](DEPENDENCIES.md) 与 `requirements.txt`）。
2. 简中 PC 客户端建议使用无黑边的 16:9 窗口（支持 1280×720 到 3840×2160）；非 16:9 窗口在「高级 → 分辨率不对时自动改」开启时会自动调整。
3. 运行 `python main.py` 打开助手，在「任务 → 手动」选任务并点击运行；常驻辅助（自动战斗、打轴、自动剧情、地图快速传送）位于「实时辅助」分类。
4. 按住 **F10** 可急停当前任务（开启「F10 快捷开关常驻战斗」后，无前台任务时可一键切换常驻自动战斗）。

![ok-sp 一键日常任务页](docs/daily-ui.png)

## 功能概览（继承自上游 `v0.0.38+`）

- **一键日常（`#366` 扩展）**：城市地产、地产协助、邮件、城中漫游与足迹，可选侦探行令、每日送礼、历练，以及勾选旅馆、咖啡、速清空闲行程、红藤、刷狼人和自动悬赏在日常后接着跑。
- **独立任务**：[自动战斗、历练](docs/combat.md)、[咖啡工坊、红藤秘弈](docs/activities.md)、速清空闲行程（`#322`）、[自动悬赏](docs/bounty.md)、自动刷狼人。
- **实时辅助**：常驻自动战斗（含已合入的后台 `PostMessage` 模式 `#311` 与全局 `F10` 开关 `#312`）、打轴（实验，`#303`）、常驻自动剧情（含 F 圆盘 QTE）、地图快速传送、模式切换弹窗自动取消（`#373`）、游戏左侧日志悬浮小窗。
- **新界面与扩展**：四种外观与可拖动一键日常清单（`#354`、`#383`）、启动提示先行（`#384`）、抽卡总结长图（`#304`、`#368`、`#381`）、创意工坊（`#348`）。
- **实验与可选**：[希尔伯特旅馆（实验）](docs/combat.md)（直选难度 `I~V` `#335`、支持多层级 `#365`、转视角实际角度核对 `#340`/`#364`、礼宾卡与暖金 `IV` 修复 `#314`、断点接手与续订 `#325`/`#371`），[Windows 子会话](docs/child-session.md)（默认关闭）。

> 本项目为非官方工具，通过截图、模板和本地 OCR 识别画面。自动化可能受游戏规则限制，请先核实使用授权。诊断截图会模糊左下 UID 区域。反馈问题前请检查昵称和账号信息，不要公开个人配置或原始日志。

## 反馈与开发

- Fork 问题反馈：[Tofu-22/ok-sp Issues](https://github.com/Tofu-22/ok-sp/issues)
- 上游官方开发文档：[开发约定](AGENTS.md) · [测试记录](TEST-RESULT.txt) · [依赖清单](DEPENDENCIES.md)

## ❤️ 致谢

- [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp) —— 上游原仓库，提供完整的日常助手、旅馆/咖啡/红藤/悬赏/狼人流程、实时辅助、识别模板与基础架构（上游 QQ 交流群 `698130590`）。
- [ok-oldking/ok-script](https://github.com/ok-oldking/ok-script) —— 任务调度、窗口捕获、画面识别与键鼠操作框架。
- [Gloaming02/silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto) —— 红藤秘弈策略、识别与自动挑战流程，以及部分咖啡工坊逻辑。详见[移植说明](docs/silverpalace-auto.md)和[上游 MIT 许可证](licenses/silverpalace-auto-MIT.txt)。
- [PyAppify](https://github.com/ok-oldking/pyappify) —— Windows 打包、启动和更新。
- [OpenCV](https://opencv.org/) —— 图像处理与模板匹配。
- [onnxocr-ppocrv6](https://pypi.org/project/onnxocr-ppocrv6/) —— 本地文字识别模型。

## 📄 许可证

本项目自有且有权授权的代码采用 [AGPL-3.0](LICENSE) 许可证开源。第三方代码、依赖和游戏素材不因本项目的许可而改变授权范围，详见[版权与第三方声明](THIRD_PARTY.md)。
