# nv-uefi-unlocker-console · 老黄刀法回退器的桌面控制台

> **【社区非官方控制台】** 本仓库是上游 [physicsdolphin/nv-uefi-unlocker](https://github.com/physicsdolphin/nv-uefi-unlocker)（GPL-2.0-only）的**第三方桌面界面**，与原作者无关。解锁能力全部来自上游的 UEFI 引导链与 `ssdiag`；本项目只做界面、下载镜像与流程引导，**自己不碰任何一个显卡寄存器**。

[上游常见问题 FAQ](https://github.com/physicsdolphin/nv-uefi-unlocker/blob/main/docs/faq.md) · [上游兼容性矩阵](https://github.com/physicsdolphin/nv-uefi-unlocker/blob/main/docs/compatibility.md)

**你的 GeForce 正以半速跑 AI——这个控制台把「跑命令、看天书」变成一屏看懂、点两下重放。**

[![version](https://img.shields.io/badge/version-1.0.0-brightgreen)](https://gitee.com/shanyuduo/nv-uefi-unlocker-console)
[![platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011%20x64-blue)](https://gitee.com/shanyuduo/nv-uefi-unlocker-console)
[![download](https://img.shields.io/badge/download-Gitee%20%E9%95%9C%E5%83%8F-orange)](https://gitee.com/shanyuduo/nv-uefi-unlocker-console)
[![license](https://img.shields.io/badge/license-GPL--2.0-blue)](LICENSE)
[![stars](https://img.shields.io/github/stars/4prilrain/nv-uefi-unlocker-console?label=stars&color=yellow)](https://github.com/4prilrain/nv-uefi-unlocker-console/stargazers)

## 这是什么

一个 PySide6 写的 Windows 桌面程序，把上游的 `ssdiag` 命令行包装成仪表盘：

- **只读诊断 + 状态总览**：免管理员的硬件清单 + 提权的只读寄存器转储，一屏给出算力速率百分比、SM 启用数、GPC × TPC 核心矩阵与平台前置条件。
- **写操作（重放 SS / 开核）**：门控打开后，仪表下方的「算力解锁」「开核」亮起；先弹风险确认，再提权执行，结束后自动重跑只读诊断，**以读回结果为准**判定是否成功。
- **启动 U 盘制作向导**：下载并校验官方 release → 选盘 / 格式化 → 调用上游 `make-usbroot.ps1` → 校验安装结果，全程不写系统 ESP、不改 NVRAM 启动项。
- **诊断历史与报告导出**：每次诊断存 JSON + 原始日志，可导出 Markdown 报告。
- **三套主题**：暗色硬件风 / 浅色简洁风 / 极客终端风，可跟随系统。

## 兼容性速览

能力边界完全由上游 `ssdiag` 决定，本项目不做任何额外承诺：

| 操作 | 适用 | 说明 |
| --- | --- | --- |
| 只读诊断 | 任何 NVIDIA 显卡 | 免管理员清单 + 提权只读转储；不写显卡 |
| 算力解锁（重放 SS0/SS1） | RTX 20 / 30 / 40 系 | 解除 Tensor「FP32 累加」路径的出厂半速；需 FEAT 门控已开 |
| 开核（OVR 竞争） | 仅 40 系（ad10x）的 plain `[REC]` | 回收健康 TPC，每组 +2 SM；需 RECONFIG 门控已开；时序敏感 |
| 启动 U 盘向导 | 与上游制盘脚本一致 | 16 / 20 / 30 / 40 系按 `-Family` 选择 |

逐卡实测与已知限制以[上游兼容性矩阵](https://github.com/physicsdolphin/nv-uefi-unlocker/blob/main/docs/compatibility.md)为准。按钮置灰时把鼠标停上去会说明原因（例如「FEAT 门控未开：本次启动没有经过 U 盘引导解锁」），点它会直接跳到「启动 U 盘」页。

## 开始使用

### 1. 获取控制台

- **安装包**（推荐）：`nv-uefi-unlocker-console-setup-1.0.0.exe`，装到用户目录，带开始菜单与桌面快捷方式，并安装随附的官方 `ssdiag.exe`。
- **单程序 exe**：`nv-uefi-unlocker-console.exe`（约 47 MB），已内置 `ssdiag`，双击即用。

获取方式：仓库的发行版页面（[Gitee](https://gitee.com/shanyuduo/nv-uefi-unlocker-console) / [GitHub](https://github.com/4prilrain/nv-uefi-unlocker-console)）；如果页面还没有产物，按下文「从源码运行与构建」自行打包即可。

前置条件与上游一致：目标机器使用 UEFI 启动，关闭 Secure Boot（或为 EFI 自签并信任证书），准备一个可格式化的 FAT32 U 盘并先备份其中文件。

### 2. 只读体检（不写显卡）

1. 打开「概览」，点 **刷新基础信息（只读）**——免管理员，拿到显卡型号、驱动、VBIOS、家族准入与平台前置（Secure Boot / HVCI / 驱动黑名单 / RTD3）。
2. 点 **深度诊断（只读，需管理员）**——批准 UAC，程序提权运行 `ssdiag` 的只读寄存器转储（会临时加载项目自带的签名驱动，退出即删）。
3. 读结果：徽标（已解锁 / 未解锁 / 仅基础信息）、两个仪表盘（Tensor 算力速率、SM 核心启用）、GPC × TPC 矩阵（绿=已启用，橙=可回收，灰=熔丝屏蔽）。

### 3. 制作启动 U 盘（首次必须）

打开「启动 U 盘」页，按顺序走：

1. **下载并校验**——优先从 Gitee 镜像取官方 release，失败自动回退 GitHub；必须存在 `SHA256SUMS` 且校验通过，否则拒绝继续。
2. **选择 U 盘**——必须是 FAT32；格式化会清空数据，需要输入盘符确认；执行前会重新枚举并比对容量与卷标，防止换盘误操作。
3. **安装并校验**——在独立 PowerShell 窗口运行上游 `make-usbroot.ps1 -InstallTo X:\ -NoInstallPrompt`（脚本需要联网下载固件），跑完点「校验安装结果」。
4. 重启，从主板**一次性启动菜单**选择 U 盘；每次冷启动都要重放。

### 4. 系统内重放 / 开核

经过 U 盘引导后，FEAT / RECONFIG 门控才会打开，「算力解锁」「开核」随之亮起。点击 → 阅读风险确认 → 批准 UAC → 程序执行写操作并自动重跑只读诊断，**以读回结果为准**（SS0=`0x88888888`、SS1=`0x8` 即已解锁）。

## 安全边界（务必读）

- **薄壳**：界面只调用 `ssdiag`，不直接访问显卡寄存器；写操作只有「算力解锁」与「开核」两处，且都要先过风险确认。
- **易失**：解锁状态写在易失寄存器里，完全断电即恢复原状；不刷 VBIOS。
- **失败处理**：遇到 STOP / 黑屏 / 驱动崩溃，**同一会话不要重试**，完全断电后再开机。
- **不碰系统引导**：不写系统 ESP、不改 NVRAM 启动项；制盘脚本由上游提供，本项目只调用。
- **格式化会清空 U 盘**，且需要手动输入盘符确认。
- 多张同型号显卡时，`ssdiag --select` 会同时命中它们——操作前请先在设备管理器里禁用多余的一张。

## 下载源与镜像

`mirror/` 目录是上游官方 release 的镜像，内容逐个按官方 `SHA256SUMS` 校验：

| 通道 | 标签 | 内容 |
| --- | --- | --- |
| 稳定版 | `v2.2.1` | 官方 zip、`SHA256SUMS.2.2.1`、`ssdiag-x86_64-windows-0.8.24.exe` |
| 预发布 | `v2.3.0-rc7` | 官方 zip、`SHA256SUMS.2.3.0-rc7`、`ssdiag-x86_64-windows-0.9.14.exe`（与随包 ssdiag 一致） |

下载逻辑：**Gitee 镜像优先，GitHub 自动回退**，两个源都失败才报错并分别写明原因。镜像用纯仓库布局（`manifest.json` + `<tag>/<文件>` 的 raw 地址），不需要 API 与凭据。「设置」里可以改镜像地址与下载通道；「链接」卡片里有项目链接与上游链接。

## 从源码运行与构建

```powershell
pip install -r requirements.txt
python app.py                          # 正常运行（自带控制台时自动隐藏黑框）
python app.py --smoke shot.png         # 用示例数据跑一遍 7 个页面并截图
python -m pytest -q                    # 22 项测试
python -m PyInstaller nv-unlocker-console.spec    # 单文件 exe
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" installer.iss   # 安装包（需 Inno Setup 6）
```

## 目录结构

```text
app.py                 入口（参数、图标、隐藏自有控制台、冒烟模式）
nv_gui/ui.py           主窗口：侧栏 7 页 + 底部实时日志
nv_gui/widgets.py      自绘组件：横幅、仪表盘、核心矩阵
nv_gui/ssdiag.py       ssdiag 调用（免管理员 / UAC 提权）与路径发现
nv_gui/sources.py      下载源：Gitee 镜像优先，GitHub 回退
nv_gui/usb.py          启动 U 盘向导（下载校验、选盘、格式化、安装、校验）
nv_gui/parsers.py      ssdiag 输出解析（英文上游与中文本地化构建通用）
nv_gui/history.py      诊断历史与 Markdown 报告导出
nv_gui/themes.py       三套主题
mirror/                官方 release 镜像 + manifest.json
tools/ssdiag/          随包分发的官方 ssdiag.exe
tests/                 解析与下载源测试 + 真实输出样本
```

## 参考资料与仓库

- 上游项目：https://github.com/physicsdolphin/nv-uefi-unlocker （UEFI 引导链、`ssdiag`、制盘脚本、FAQ、兼容性矩阵都在这里）
- 本项目 Gitee：https://gitee.com/shanyuduo/nv-uefi-unlocker-console
- 本项目 GitHub：https://github.com/4prilrain/nv-uefi-unlocker-console

## 许可证

GPL-2.0-only，见 [LICENSE](LICENSE)。随包与镜像中的 `ssdiag`、官方 release 资产来自上游项目，同样适用 GPL-2.0。使用风险自负。
