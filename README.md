<p align="center">
  <img src="assets/ok-sp.png" width="160" height="160" alt="ok-sp 金色侦探图标">
</p>
<h1 align="center">ok-sp (Tofu-22 Fork)</h1>

<p align="center">
  基于上游 <a href="https://github.com/Xicheng-Z/ok-sp">Xicheng-Z/ok-sp</a>（当前基线 <code>v0.0.42+</code> / <code>cda46da</code>）与 <a href="https://github.com/ok-oldking/ok-script">ok-script</a> 的《白银之城》PC 日常助手个人增强分支<br>
  A personal fork of <a href="https://github.com/Xicheng-Z/ok-sp">Xicheng-Z/ok-sp</a> for Silver Palace on Windows, built with <a href="https://github.com/ok-oldking/ok-script">ok-script</a>.
</p>

<p align="center">
  <img alt="Windows x64" src="https://img.shields.io/badge/platform-Windows%20x64-3777af">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-76a9ce">
  <img alt="ok-script 3.0.26" src="https://img.shields.io/badge/ok--script-3.0.26-b56c26">
  <img alt="Upstream base v0.0.44+" src="https://img.shields.io/badge/upstream%20base-v0.0.44%2B-238636">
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
> 本仓库为 **个人增强 Fork 分支**（`Tofu-22/ok-sp`），当前基于上游 [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp) **`v0.0.44+`（`main` `a60f80a`）** 构建。
> - **已合入上游的贡献**：`#311`–`#314`、`#332` 及 `#840`（报告含空格路径正则）、`#841`（领奖弹层关闭 OCR 兜底）、`#842`（历练居中双倍角标识别）**均已合入上游主线**；上游 `#974` 也已将日常回执改为纯内存、取消磁盘待核验锁。
> - **旧版归档**：此前基于 `v0.0.34` 的全量调试分支已备份至 `archive/v0.0.34-fork` 分支。
> - **问题反馈**：Fork 相关问题请提交到 [Tofu-22/ok-sp Issues](https://github.com/Tofu-22/ok-sp/issues)，不要直接反馈到上游官方群或上游仓库。
> - **如需官方正式安装包、Mirror 酱下载或 OK 脚本管家内置更新**，请前往上游仓库 [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp/releases/latest)（上游 QQ 交流群 `698130590`）。

## Fork 专属增强内容

本分支完整继承上游 `v0.0.44+`（至 `a60f80a`）全部新能力（含 `#974` 纯内存回执、无磁盘待核验锁），并额外保留以下开箱即用增强：

1. **仅 `F10` 停止（自动抢焦点和鼠标，默认开启）**
   - 在「高级 → 窗口和输入」中提供 **「仅 F10 停止（自动抢焦点和鼠标）」**（默认 `True`）。
   - 开启后弹窗失焦、遮挡或误碰按键/鼠标不会停止任务，助手会等待松开并主动拉回游戏窗口、归位鼠标继续运行，**仅按 `F10` 急停**。
   - 后台 `PostMessage` 常驻战斗模式下仍跳过抢焦点逻辑，不影响你在其他窗口操作。
   - 如需恢复上游“手动键鼠即停”模式，关闭该开关即可。
2. **自动历练战后镜头死区绕行**
   - 宝箱位于角色与镜头之间近处、常规小幅转向无法拉向正前方时，自动加大转向至 `32°` 甩过死区（上限 `5` 次，仍受实测转角保护）。
3. **希尔伯特旅馆与一键日常修复**
   - 四层速刷暂停页「退出战斗」点击被吞时，按 2 秒间隔最多安全补点 3 次（同 `保留进度` 机制）。
   - 一键日常中旅馆战斗失败或住宿中止不再误标为已完成。

## 与上游版本的关系

| 对比项 | 本分支（`Tofu-22/ok-sp`） | 上游主线（`Xicheng-Z/ok-sp`） |
| --- | --- | --- |
| 仓库地址 | [Tofu-22/ok-sp](https://github.com/Tofu-22/ok-sp) | [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp) |
| 基线版本 | `upstream/main` `a60f80a`（`v0.0.44+`） | 持续迭代中（见 [Releases](https://github.com/Xicheng-Z/ok-sp/releases)） |
| 旧版归档 | `archive/v0.0.34-fork` 分支 | — |
| 反馈入口 | [Fork Issues](https://github.com/Tofu-22/ok-sp/issues) | [上游 Issues](https://github.com/Xicheng-Z/ok-sp/issues) |
| Mirror 酱 / OK 脚本管家 | 不适用（已移除 Mirror 酱源） | [Mirror 酱](https://mirrorchyan.com/zh/projects?rid=Xicheng-Z_ok-sp) · [管家说明](docs/ok-manager.md) |

> 原版英文说明保留在 [docs/README.en.md](docs/README.en.md)（对应上游官方版本说明）。

## 快速开始

### 从源码运行

1. 使用 Python 3.12 环境安装依赖（详见 [DEPENDENCIES.md](DEPENDENCIES.md) 与 `requirements.txt`）。
2. 简中 PC 客户端建议使用无黑边的 16:9 窗口（支持 1280×720 到 3840×2160）；非 16:9 窗口在「高级 → 分辨率不对时自动改」开启时会自动调整。
3. 运行 `python main.py` 打开助手，在「日常」「路线」「辅助」中选任务并运行。
4. **F10** 可随时停止当前任务（开启「F10 快捷开关常驻战斗」后，无前台任务时可一键切换常驻自动战斗）。

![ok-sp 一键日常任务页](docs/daily-ui.png)

## 功能概览（继承自上游 `v0.0.44+` 至 `a60f80a`）

- **v0.0.43–v0.0.44+ 新增**：日常纯内存回执取消磁盘待核验锁（`#974`）、一键日常支持拖动穿插与两步单跑（`#895`/`#897`）、新界面高级设置回归各任务页（`#973`）、自动战斗页精简（`#904`）、历练战后星芒接近领奖与费用回执区分（`#490`/`#888`/`#977`/`#949`）、国际服 Epic 客户端启动（`#881`）、旅馆地狱厨神/会员特权/末房退房修复（`#941`/`#942`/`#978`）、自动剧情跳过「剧情梗概」（`#955`）、破幕记录多账号切换（`#984`）。
- **日常与活动**：城市地产、地产协助、邮件、声望、成就、城中漫游/足迹、侦探行令、每日送礼、自动历练、自动重案回顾、咖啡工坊、速清空闲行程、红藤秘弈、自动刷狼人、自动悬赏、希尔伯特旅馆（实验）。
- **实时辅助与工坊**：常驻自动战斗（前台 / 后台 `PostMessage` / `WindowPos`）、打轴（实验）、自动剧情、地图快速传送、创意工坊路线/战斗轴/插件、手机远程监控页、Windows 子会话（默认关闭）。

> 本项目为非官方工具，通过截图、模板和本地 OCR 识别画面。自动化可能受游戏规则限制，请先核实使用授权。诊断截图会模糊左下 UID 区域，画面有留边时可能遮挡不全。反馈问题前请检查昵称和账号信息，不要公开个人配置或原始日志。

## 反馈与开发

- Fork 问题反馈：[Tofu-22/ok-sp Issues](https://github.com/Tofu-22/ok-sp/issues)
- 上游官方开发文档：[开发约定](AGENTS.md) · [测试记录](TEST-RESULT.txt) · [依赖清单](DEPENDENCIES.md)

## 支持作者

侦探，今天的日常就交给我吧！

如果觉得这位小助手还算称职，欢迎请我喝杯咖啡 ☕

<p align="center">
  <img src="docs/wechat-appreciation.jpg" width="400" alt="ok-sp 作者的微信赞赏码"><br>
  <sub>微信赞赏码</sub>
</p>

## ❤️ 致谢

- [Xicheng-Z/ok-sp](https://github.com/Xicheng-Z/ok-sp) —— 上游原仓库，提供完整的日常助手、旅馆/咖啡/红藤/悬赏/狼人/采集流程、实时辅助、识别模板与基础架构（上游 QQ 交流群 `698130590`）。
- [ok-oldking/ok-script](https://github.com/ok-oldking/ok-script) —— 任务调度、窗口捕获、画面识别与键鼠操作框架。
- [Gloaming02/silverpalace-auto](https://github.com/Gloaming02/silverpalace-auto) —— 红藤秘弈策略、识别与自动挑战流程，以及部分咖啡工坊逻辑。详见[移植说明](docs/silverpalace-auto.md)和[上游 MIT 许可证](licenses/silverpalace-auto-MIT.txt)。
- [PyAppify](https://github.com/ok-oldking/pyappify) —— Windows 打包、启动和更新。
- [OpenCV](https://opencv.org/) —— 图像处理与模板匹配。
- [onnxocr-ppocrv6](https://pypi.org/project/onnxocr-ppocrv6/) —— 本地文字识别模型。

## 📄 许可证

本项目自有且有权授权的代码采用 [AGPL-3.0](LICENSE) 许可证开源。第三方代码、依赖和游戏素材不因本项目的许可而改变授权范围，详见[版权与第三方声明](THIRD_PARTY.md)。
