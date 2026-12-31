# nv-uefi-unlocker-console · 老黄刀法回退器的桌面控制台

> 社区第三方控制台（非官方图形界面）：解锁能力来自上游 [physicsdolphin/nv-uefi-unlocker](https://github.com/physicsdolphin/nv-uefi-unlocker)（GPL-2.0-only）的 UEFI 引导链与 `ssdiag`；本项目只做界面、下载镜像与流程引导，本身不直接访问显卡寄存器。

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

能力边界由上游 `ssdiag` 决定：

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

## 安全边界（口径同上游 README 与 FAQ）

- **薄壳**：界面只调用 `ssdiag`，不直接访问显卡寄存器；写操作只有「算力解锁」与「开核」两处，且都要先过风险确认。
- **以读回为验收**：写入以读回为验收依据，状态码和“运行完成”提示不构成独立执行证明。
- **易失**：解锁状态写在易失寄存器里，完全断电即恢复原状；不刷 VBIOS。
- **不碰系统引导**：不写系统 ESP、不设置常驻 BootOrder；只从 U 盘 / 一次性启动菜单进入；制盘脚本由上游提供，本项目只调用。
- **先备份与校验**：替换 U 盘启动文件前先备份。Secure Boot 关闭或使用受信任的自签 EFI；**格式化会清空 U 盘**，需要手动输入盘符确认。
- **NVIDIA 固件本地再生**：NVIDIA 固件与 VBIOS 版权归 NVIDIA，按其原许可条款从钉版公开包本地再生，不在本仓库分发；校验失败即停止。
- **多张同型号显卡**：`ssdiag --select` 会同时命中它们——操作前请先在设备管理器里禁用多余的一张。

### 内核驱动披露（同上游 FAQ「pmxdrv.sys 的安全模型与权衡」）

`ssdiag` 在 Windows 下读取 PCI BAR0 / MMIO 寄存器需要 ring-0 物理内存通道，运行时会按需解压并调用 Intel 签名的 `pmxdrv.sys`（PCILeech 系谱）：SHA-256 内嵌钉死、按需解压到 `%TEMP%`、自有服务名 `SSDIAG_PMXDRV`、退出即停即删。请如实知悉：

- 该驱动的底层能力是**无界的任意物理内存读写**，映射窗口收窄在我们的上游 `ssdiag` 代码里，不在驱动里。
- 加载会在系统留下 SCM 事件 7045 审计记录；EDR / 安全软件可能告警；易受攻击驱动策略或 HVCI 环境可能影响加载。
- **你有拒绝权**：不运行 `ssdiag` 也不影响 U 盘 UEFI 解锁本体（可用 loader EFI 读回、GEMM 哈希对照或 `nvidia-smi` 验证）。完整披露见[上游 FAQ「pmxdrv.sys 的安全模型与权衡」](https://github.com/physicsdolphin/nv-uefi-unlocker/blob/v2.3.0-rc7/docs/faq.md)。

### 杀软误报说明（同上游 FAQ「杀毒软件报毒怎么办？」）

上游自 v2.1.10 起不再把 `ssdiag` 打进官方主包 zip，是因为 `ssdiag` 为**未签名的 Rust 宿主且内嵌内核驱动映像**，最容易触发启发式引擎泛化名误报（上游实测如 `Trojan:Script/Sabsik.EN.A!ml`、`Trojan:Script/Wacatac.H!ml`、`Trojan.GenericKD...`）。本控制台为点两下即用而随包附带了未修改的官方 `ssdiag.exe`：

1. 先核对哈希：本仓库随附二进制 SHA-256 已与上游 `SHA256SUMS` 核对一致，见下方「许可证」中的校验值。
2. 确认哈希一致后，`!ml` / `Generic` 泛化名告警可按上游 FAQ 口径作误报处理并加白放行；报出具体木马家族名才需复查。
3. 不放心也可以不用随包 `ssdiag`——只走「启动 U 盘」页的 UEFI 解锁流程即可。

### 异常恢复（同上游 FAQ 原文）

遇到黑屏、STOP 或驱动异常后**同会话不要重试**（固件可能仍在运行，DMA 缓冲可能仍被占用）：

1. 完全关机断电；笔记本按厂商流程执行 EC 放电。
2. 拔出 U 盘，走原系统引导项正常启动（工具不需要写 ESP 或修改永久启动顺序）。
3. 检查设备管理器错误码与系统事件日志；保留 `loader.log`，再按具体症状排障（见[上游恢复说明](https://github.com/physicsdolphin/nv-uefi-unlocker/blob/v2.3.0-rc7/docs/faq.md#recovery)）。
4. 若驱动仍异常，完成另一次彻底断电后再检查；必要时用 DDU 重装驱动。

解锁效果会随断电清除。黑屏、事务失败或驱动错误本身不能证明硬件永久损坏，也不能代替恢复后的设备检查。

## 下载源与镜像

`mirror/` 目录是上游官方 release 的镜像，内容逐个按官方 `SHA256SUMS` 校验：

| 通道 | 标签 | 内容 |
| --- | --- | --- |
| 稳定版 | `v2.2.1` | 官方 zip、`SHA256SUMS.2.2.1`、`ssdiag-x86_64-windows-0.8.24.exe` |
| 预发布 | `v2.3.0-rc7` | 官方 zip、`SHA256SUMS.2.3.0-rc7`、`ssdiag-x86_64-windows-0.9.14.exe`（与随包 ssdiag 一致） |

下载逻辑：**Gitee 镜像优先，GitHub 自动回退**，两个源都失败才报错并分别写明原因。镜像用纯仓库布局（`manifest.json` + `<tag>/<文件>` 的 raw 地址），不需要 API 与凭据。「设置」里可以改镜像地址与下载通道；「链接」卡片里有项目链接（Gitee 与 GitHub）和上游链接。

## 从源码运行与构建

```powershell
pip install -r requirements.txt
python app.py                          # 正常运行（自带控制台时自动隐藏黑框）
python app.py --smoke shot.png         # 用示例数据跑一遍 7 个页面并截图
python -m pytest -q                    # 56 项测试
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

## 许可证、源码与第三方声明

许可：**GPL-2.0-only**（见 [LICENSE](LICENSE) 与 [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt)）。Copyright (C) 2026 4prilrain。NVIDIA 固件与 VBIOS 版权归 NVIDIA，按其原许可条款从钉版公开包本地再生，不在本仓库分发。

**本程序不提供任何担保（NO WARRANTY）**：在法律允许的最大范围内，软件按“原样”提供，不附带任何明示或默示担保（包括适销性或特定用途适用性）；因使用或无法使用本软件产生的任何后果由使用者自行承担。

上游 `nv-uefi-unlocker`（作者 `physicsdolphin` 及上游贡献者）同样按 **GPL-2.0-only** 发布（对应上游 `Cargo.toml` 的 `license = "GPL-2.0-only"`），原作者保留其版权与署名。本界面为第三方社区项目，与 NVIDIA 及上游作者无隶属关系。

### 对应源代码获取（GPL-2.0 第 3 条）

随包与镜像中的二进制均为**未修改的上游官方 release**，已与上游 `SHA256SUMS` 核对一致。其完整对应源码（含 `tools/ssdiag` 与锁定的 `Cargo.lock`）：

| 分发的二进制 | 对应上游 tag | SHA-256 | 完整源码下载（固定版本） |
| --- | --- | --- | --- |
| 随包 `tools/ssdiag/ssdiag.exe` / 镜像 `ssdiag-x86_64-windows-0.9.14.exe` | `v2.3.0-rc7`（`ssdiag 0.9.14`） | `28173cceedc35a68b2794d0096aad07b82b058e2dc90e999d8de49c0429a7c0c` | [上游源码 zip](https://github.com/physicsdolphin/nv-uefi-unlocker/archive/refs/tags/v2.3.0-rc7.zip) · [本仓库 Release 同步源码包](https://github.com/4prilrain/nv-uefi-unlocker-console/releases/download/v1.0.0/upstream-source-v2.3.0-rc7.zip) |
| 镜像 `ssdiag-x86_64-windows-0.8.24.exe` | `v2.2.1`（`ssdiag 0.8.24`） | `38efa4da231ebbd38c39fd0c4a79857f1b1a3b18f0484a58ec39ddb69ccd32de` | [上游源码 zip](https://github.com/physicsdolphin/nv-uefi-unlocker/archive/refs/tags/v2.2.1.zip) · [本仓库 Release 同步源码包](https://github.com/4prilrain/nv-uefi-unlocker-console/releases/download/v1.0.0/upstream-source-v2.2.1.zip) |

本控制台自身源码（GPL-2.0-only）：[GitHub `v1.0.0` 源码归档](https://github.com/4prilrain/nv-uefi-unlocker-console/archive/refs/tags/v1.0.0.zip) · [Gitee `v1.0.0` 源码归档](https://gitee.com/shanyuduo/nv-uefi-unlocker-console/repository/archive/v1.0.0.zip)。安装包与单文件 exe 内均已附带 `LICENSE` 与 `THIRD_PARTY_NOTICES.txt`。

### GUI 框架 PySide6 / Qt 6

本项目使用 PySide6 6.12.1 / Qt 6.12.1（仅 `QtCore` / `QtGui` / `QtWidgets`，Copyright (C) The Qt Company Ltd. 及贡献者）。PySide6 与上述 Qt 模块多许可为 `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`，本作品选用其中的 **GPL-2.0-only** 分支，整体按 GPL-2.0-only 发布。对应源码：[PySide6 6.12.1 sdist](https://pypi.org/project/PySide6/6.12.1/#files)、[Qt 6.12.1 官方源码](https://download.qt.io/archive/qt/6.12/6.12.1/)。

### 书面源码提供承诺（有效期三年，GPL-2.0 第 3(b) 条）

若上述链接失效，任何持有本软件所分发二进制副本的人，均可通过 GitHub / Gitee Issues（或 Email：mmg114514@outlook.com）联系分发方 4prilrain。本分发方承诺自首次分发之日起至少三年内，免费提供上述二进制的完整对应机器可读源码网络下载（如需物理介质寄送，仅收取不超过物理复制与寄送成本的费用）。本承诺同样覆盖随附的 `ssdiag`、UEFI 二进制、本控制台源码及 PySide6 / Qt 6.12.1 对应源码。
