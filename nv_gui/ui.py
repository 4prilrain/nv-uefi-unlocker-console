"""Main window: sidebar navigation + dashboard pages + shared log panel.

The window only orchestrates ssdiag; it never touches GPU registers itself.
"""
from __future__ import annotations

import os
import time
import traceback
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import QObject, QPointF, QRunnable, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QScrollArea, QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from . import (PROJECT_AUTHOR, UPSTREAM_AUTHOR, __version__, history, resource_path, sources, ssdiag, star,
               themes, usb)
from .models import DumpInfo, GpuInfo, Inventory
from .settings import Settings, app_dir
from .widgets import CoreGrid, Gauge, HeroPanel, StarBurst

RATE_TEXT = ("解除 GeForce 出厂对 Tensor「FP32 累加」路径的半速限制（FP16/BF16/TF32/FP8 输入、FP32 累加）。"
             "对长上下文 LLM prefill 这类负载有感；FP16 累加、INT8、FP32 SIMT 本来就是全速，不受影响；"
             "生图、渲染、游戏基本无变化。每次冷启动都要经 U 盘引导重放。")
CORE_TEXT = ("回收被屏蔽但健康的 TPC（每组 2 个 SM）。40 系只能在系统内用 OVR 竞争取消 plain [REC] 切口，"
             "熔丝/OPT 层屏蔽的单元无法回收。操作时序敏感：失败可能黑屏或驱动崩溃，遇到 STOP 同一会话不要重试，"
             "完全断电后恢复。")
USB_TEXT = ("流程：① 下载官方 release 并校验 SHA256 → ② 选 U 盘（必须是 FAT32，可格式化）→ "
            "③ 运行上游 make-usbroot.ps1 安装（联网下载固件）→ ④ 校验安装结果 → ⑤ 重启，从主板一次性启动菜单选 U 盘。"
            "程序不会写系统 ESP、不改 NVRAM 启动项。")
RISK_WRITE = ("• 将在 UEFI 阶段之后、系统内改写显卡的易失寄存器；完全断电即恢复原状。\n"
              "• 需要管理员权限（会弹 UAC）。\n"
              "• 失败可能导致驱动崩溃、黑屏；遇到 STOP / 黑屏请完全断电后再开机，不要在同一会话内重试。\n"
              "• 执行后程序会自动再跑一次只读诊断，以读回结果为准判定是否成功。")


class _Signals(QObject):
    done = Signal(object)


class _Job(QRunnable):
    def __init__(self, fn, cb):
        super().__init__()
        self.setAutoDelete(False)          # keep the object (and its signal) alive until the slot ran
        self.fn, self.cb, self.sig = fn, cb, _Signals()
        self.sig.done.connect(cb)

    def run(self):
        try:
            self.sig.done.emit((True, self.fn()))
        except Exception as exc:  # noqa: BLE001 - shown in the log panel
            self.sig.done.emit((False, exc))


def lbl(text: str = "", role: str = "") -> QLabel:
    w = QLabel(text)
    if role:
        w.setProperty("role", role)
    w.setWordWrap(True)
    return w


def chip(text: str, role: str = "chip") -> QLabel:
    w = QLabel(text)
    w.setProperty("role", role)
    w.setWordWrap(False)
    return w


def card(title: str = "", tone: str = ""):
    f = QWidget()
    f.setProperty("role", "card")
    if tone:
        f.setProperty("tone", tone)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(8)
    if title:
        lay.addWidget(lbl(title, "h2"))
    return f, lay


def button(text: str, role: str, slot) -> QPushButton:
    b = QPushButton(text)
    if role:
        b.setProperty("role", role)
    b.clicked.connect(slot)
    return b


def left_align(widget: QWidget) -> QHBoxLayout:
    """Keep a button at its natural width instead of stretching across the page."""
    row = QHBoxLayout()
    row.addWidget(widget)
    row.addStretch(1)
    return row


def _hex(value: Optional[str]) -> str:
    return f"0x{value}" if value else "—"


class RiskDialog(QDialog):
    def __init__(self, title: str, text: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(540)
        v = QVBoxLayout(self)
        v.addWidget(lbl(text))
        self.ack = QCheckBox("我已阅读并了解上述风险，继续执行")
        v.addWidget(self.ack)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok = bb.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("继续")
        self.ok.setEnabled(False)
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self.ack.toggled.connect(self.ok.setEnabled)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)


class StarAskDialog(QDialog):
    """One-time, low-pressure ask shown after a deep diagnosis: a bright yes, a grey no."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("点亮一颗星星")
        self.setMinimumWidth(470)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(16)
        head = QHBoxLayout()
        head.setSpacing(10)
        mark = QLabel("★")
        mark.setProperty("role", "big")
        mark.setStyleSheet("color: #ffd34d;")
        head.addWidget(mark)
        head.addWidget(lbl("如果你觉得本项目对你有帮助，请为我们点亮一颗星星，这对我们很有帮助。"))
        head.setStretch(1, 1)
        v.addLayout(head)
        v.addWidget(lbl(
            "点「鼓励一下」后，会用你本机的 GitHub 登录身份（GitHub CLI 或已配置的 GitHub MCP），给 GitHub 仓库 "
            f"{sources.GITHUB_REPO} 公开加星，记入你的 Star 列表；找不到可用登录时改为打开项目页面。"
            "完成后还会打开 Gitee 项目页，Gitee 的星需在页面上手动点亮。", "muted"))
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        self.yes = button("鼓励一下", "", self.accept)
        self.no = button("现在不要", "muted", self.reject)
        row.addWidget(self.yes)
        row.addWidget(self.no)
        v.addLayout(row)
        # No default button and no initial focus on either choice: Enter must not star by accident.
        for b in (self.yes, self.no):
            b.setAutoDefault(False)
            b.setDefault(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFocus()


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, demo: bool = False):
        super().__init__()
        self.s = settings
        self.demo = demo                     # sample-data mode: no history writes, no ssdiag runs
        self._animate = not demo             # screenshots must not catch gauges mid-sweep
        self.inv: Optional[Inventory] = None
        self.dumps: Dict[int, DumpInfo] = {}
        self.gpu_index = 1
        self.busy = False
        self._jobs: List[_Job] = []
        self._entries: List[Dict] = []
        self._theme: Dict[str, str] = themes.THEMES["dark"]
        self.release_root = ""
        self._star_asked = False             # the post-diagnosis ask happens once per session
        self._star_pending = False
        self._starred = False
        self._star_running = False
        self._star_jobs: List[_Job] = []
        self._page_jobs: List[_Job] = []
        self._star_origin: Optional[QPointF] = None
        self.setWindowTitle("nv-uefi-unlocker-console")
        icon_path = resource_path("assets/icon.png")
        if os.path.isfile(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        scr = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1240, scr.width() - 40), min(860, scr.height() - 60))
        self.move(max(0, (scr.width() - self.width()) // 2), max(0, (scr.height() - self.height()) // 2))
        self._build()
        self.apply_theme()
        self.refresh()
        self.log("就绪。" + ("" if self.s.ssdiag_path else " 尚未指定 ssdiag.exe，请到「设置」。"))
        if self.s.auto_inventory and self.s.ssdiag_path and not self.demo:
            self.run_inventory()

    # ---------- construction ----------
    def _build(self):
        root = QWidget()
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Orientation.Vertical)
        top = QWidget()
        h = QHBoxLayout(top)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        side = QWidget()
        side.setProperty("role", "sidebar")
        side.setFixedWidth(196)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 14, 0, 12)
        sv.setSpacing(8)
        sv.addWidget(self._brand())
        self.nav = QListWidget()
        self.nav.setProperty("role", "nav")
        self.nav.addItems(["概览", "深度诊断", "算力速率", "开核 (TPC)", "启动 U 盘", "历史", "设置"])
        self.nav.currentRowChanged.connect(self._on_nav)
        sv.addWidget(self.nav, 1)
        star_row = QHBoxLayout()
        star_row.setContentsMargins(10, 0, 10, 0)
        star_row.addWidget(button("★ Star 本项目", "ghost", self.ask_star))
        sv.addLayout(star_row)
        h.addWidget(side)
        self.stack = QStackedWidget()
        for page in (self._page_overview(), self._page_diag(), self._page_rate(), self._page_core(),
                     self._page_usb(), self._page_history(), self._page_settings()):
            self.stack.addWidget(self._scroll(page))
        # the same two write actions are offered on the banner and on their own pages
        self._reapply_btns = [self.ov_reapply, self.rt_btn]
        self._ovr_btns = [self.ov_ovr, self.co_btn]
        h.addWidget(self.stack, 1)
        split.addWidget(top)
        self.logbox = QPlainTextEdit()
        self.logbox.setProperty("role", "log")
        self.logbox.setReadOnly(True)
        self.logbox.setMaximumBlockCount(5000)
        split.addWidget(self.logbox)
        split.setSizes([680, 140])
        v.addWidget(split)
        self.star_fx = StarBurst(self)       # celebration overlay, only shown while a burst plays
        self.nav.setCurrentRow(0)

    @staticmethod
    def _scroll(page: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidget(page)
        return area

    def _brand(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(16, 0, 12, 4)
        lay.setSpacing(2)
        row = QHBoxLayout()
        row.setSpacing(8)
        icon = QLabel()
        icon.setFixedSize(32, 32)
        pix = QPixmap(resource_path("assets/icon.png"))      # 256 px master: downscaling stays crisp
        if not pix.isNull():
            dpr = self.devicePixelRatioF()
            scaled = pix.scaled(int(32 * dpr), int(32 * dpr), Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation)
            scaled.setDevicePixelRatio(dpr)
            icon.setPixmap(scaled)
        row.addWidget(icon)
        row.addWidget(lbl("NV 解锁控制台", "brand"))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(lbl(f"v{__version__} · 显卡解锁助手", "muted"))
        return box

    def _page_overview(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(12)

        self.hero = HeroPanel()
        self.hero.setProperty("role", "hero")
        hv = QHBoxLayout(self.hero)
        hv.setContentsMargins(24, 18, 18, 18)
        hv.setSpacing(18)
        left = QVBoxLayout()
        left.setSpacing(6)
        self.ov_name = lbl("未检测", "hero-title")
        self.ov_name.setWordWrap(False)
        self.ov_ids = lbl("—", "hero-sub")
        left.addWidget(self.ov_name)
        left.addWidget(self.ov_ids)
        badges = QHBoxLayout()
        badges.setSpacing(8)
        self.ov_badge = lbl("未检测", "badge-off")
        self.ov_badge.setWordWrap(False)
        self.ov_gpu = QComboBox()
        self.ov_gpu.currentIndexChanged.connect(self._on_gpu_changed)
        self.ov_gpu.setVisible(False)
        badges.addWidget(self.ov_badge)
        badges.addWidget(self.ov_gpu)
        badges.addStretch(1)
        left.addLayout(badges)
        left.addStretch(1)
        diag = QHBoxLayout()          # the read-only entry points belong on the banner, not at the page bottom
        diag.setSpacing(10)
        diag.addWidget(button("刷新基础信息（只读）", "ghost", self.run_inventory))
        diag.addWidget(button("深度诊断（只读，需管理员）", "", self.run_dump))
        diag.addStretch(1)
        left.addLayout(diag)
        hv.addLayout(left, 1)

        self.gauge_rate = Gauge("Tensor 算力速率")
        self.gauge_core = Gauge("SM 核心启用")
        self.ov_reapply = button("算力解锁", "", self.run_reapply)
        self.ov_ovr = button("开核", "danger", self.run_ovr)
        gauges = QHBoxLayout()
        gauges.setSpacing(14)
        for gauge, btn in ((self.gauge_rate, self.ov_reapply), (self.gauge_core, self.ov_ovr)):
            btn.setFixedWidth(184)
            col = QVBoxLayout()
            col.setSpacing(8)
            col.addWidget(gauge, 0, Qt.AlignmentFlag.AlignHCenter)
            col.addWidget(btn)
            gauges.addLayout(col)
        hv.addLayout(gauges)
        v.addWidget(self.hero)

        self.ov_strip = QWidget()
        self.ov_strip.setProperty("role", "strip")
        sv = QHBoxLayout(self.ov_strip)
        sv.setContentsMargins(18, 10, 18, 10)
        self.ov_expect = lbl("—", "muted")
        sv.addWidget(self.ov_expect, 1)
        v.addWidget(self.ov_strip)

        row = QHBoxLayout()
        row.setSpacing(12)
        c1, l1 = card("算力速率 (Tensor)", "accent")
        self.ov_rate_big = lbl("—", "big")
        self.ov_rate_sub = lbl("—", "muted")
        l1.addWidget(self.ov_rate_big)
        l1.addWidget(self.ov_rate_sub)
        l1.addStretch(1)
        c2, l2 = card("开核 (SM / TPC)", "accent")
        self.ov_core_big = lbl("—", "big")
        self.ov_core_sub = lbl("—", "muted")
        l2.addWidget(self.ov_core_big)
        l2.addWidget(self.ov_core_sub)
        l2.addStretch(1)
        c3, l3 = card("平台前置")
        self.ov_plat_grid = QGridLayout()
        self.ov_plat_grid.setSpacing(6)
        l3.addLayout(self.ov_plat_grid)
        self.ov_plat_note = lbl("", "muted")
        l3.addWidget(self.ov_plat_note)
        l3.addStretch(1)
        for c in (c1, c2, c3):
            row.addWidget(c, 1)
        v.addLayout(row)

        mc, ml = card("GPC × TPC 核心矩阵（只读扫描）")
        self.ov_matrix = CoreGrid()
        self.ov_matrix_note = lbl("", "muted")
        ml.addWidget(self.ov_matrix)
        ml.addWidget(self.ov_matrix_note)
        v.addWidget(mc)
        v.addStretch(1)
        return page

    def _page_diag(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)
        v.addWidget(lbl("深度诊断 = 提权运行 ssdiag 的只读寄存器转储（会临时加载项目自带的签名驱动 pmxdrv，退出即删）。"
                        "它不写显卡；结果用于填充矩阵、门控与解锁判定。", "muted"))
        v.addLayout(left_align(button("运行深度诊断（需管理员）", "", self.run_dump)))
        self.dg_table = QTableWidget(0, 2)
        self.dg_table.setHorizontalHeaderLabels(["项目", "值"])
        self.dg_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.dg_table.verticalHeader().setVisible(False)
        self.dg_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.dg_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        v.addWidget(self.dg_table, 1)
        return page

    def _page_rate(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)
        v.addWidget(lbl(RATE_TEXT, "muted"))
        c, lay = card("当前状态", "accent")
        self.rt_status = lbl("—", "muted")
        lay.addWidget(self.rt_status)
        v.addWidget(c)
        self.rt_btn = button("重新应用 SS（需管理员）", "", self.run_reapply)
        v.addLayout(left_align(self.rt_btn))
        self.rt_result = lbl("", "muted")
        v.addWidget(self.rt_result)
        v.addStretch(1)
        return page

    def _page_core(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)
        v.addWidget(lbl(CORE_TEXT, "muted"))
        c, lay = card("当前状态", "warn")
        self.co_status = lbl("—", "muted")
        lay.addWidget(self.co_status)
        v.addWidget(c)
        self.co_btn = button("运行 OVR 竞争（需管理员）", "danger", self.run_ovr)
        v.addLayout(left_align(self.co_btn))
        self.co_result = lbl("", "muted")
        v.addWidget(self.co_result)
        v.addStretch(1)
        return page

    def _page_usb(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)
        v.addWidget(lbl(USB_TEXT, "muted"))
        c1, l1 = card("① 下载并校验最新 release")
        self.us_rel = lbl("未下载", "muted")
        self.us_prog = QProgressBar()
        self.us_prog.setVisible(False)
        l1.addWidget(self.us_rel)
        l1.addWidget(self.us_prog)
        l1.addLayout(left_align(button("下载并校验", "", self.usb_fetch)))
        v.addWidget(c1)
        c2, l2 = card("② 选择 U 盘（必须是 FAT32）")
        row = QHBoxLayout()
        self.us_drive = QComboBox()
        row.addWidget(self.us_drive, 1)
        row.addWidget(button("刷新", "ghost", self.usb_refresh_drives))
        row.addWidget(button("格式化为 FAT32…", "danger", self.usb_format))
        l2.addLayout(row)
        v.addWidget(c2)
        c3, l3 = card("③ 安装并校验")
        row2 = QHBoxLayout()
        row2.addWidget(button("运行 make-usbroot.ps1 安装到所选 U 盘", "", self.usb_install))
        row2.addWidget(button("校验安装结果", "ghost", self.usb_verify))
        l3.addLayout(row2)
        self.us_state = lbl("尚未安装", "muted")
        l3.addWidget(self.us_state)
        v.addWidget(c3)
        v.addStretch(1)
        return page

    def _page_history(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(button("刷新", "ghost", self.history_reload))
        row.addWidget(button("导出 Markdown…", "", self.history_export))
        row.addWidget(button("删除所选", "danger", self.history_delete))
        row.addStretch(1)
        v.addLayout(row)
        self.hi_table = QTableWidget(0, 4)
        self.hi_table.setHorizontalHeaderLabels(["时间", "类型", "显卡", "摘要"])
        self.hi_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.hi_table.verticalHeader().setVisible(False)
        self.hi_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.hi_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.hi_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        v.addWidget(self.hi_table, 1)
        self.history_reload()
        return page

    def _page_settings(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)
        c, lay = card("设置")
        form = QFormLayout()
        form.setSpacing(10)
        path_row = QHBoxLayout()
        self.st_path = QLineEdit(self.s.ssdiag_path)
        path_row.addWidget(self.st_path, 1)
        path_row.addWidget(button("浏览…", "ghost", self._browse_ssdiag))
        form.addRow("ssdiag.exe 路径", path_row)
        self.st_theme = QComboBox()
        for key in themes.ORDER:
            self.st_theme.addItem("跟随系统（浅→浅色简洁风，深→暗色硬件风）" if key == "system" else themes.THEMES[key]["name"], key)
        self.st_theme.setCurrentIndex(max(0, themes.ORDER.index(self.s.theme) if self.s.theme in themes.ORDER else 0))
        self.st_theme.currentIndexChanged.connect(self._theme_preview)
        form.addRow("主题", self.st_theme)
        self.st_family = QComboBox()
        for key, text in (("auto", "自动（本机显卡代际）"), ("40", "40"), ("30", "30"), ("20", "20"), ("16", "16"), ("all", "全部")):
            self.st_family.addItem(text, key)
        idx = self.st_family.findData(self.s.family)
        self.st_family.setCurrentIndex(idx if idx >= 0 else 0)
        form.addRow("制盘代际 (-Family)", self.st_family)
        self.st_mirror = QLineEdit(self.s.mirror_url)
        self.st_mirror.setPlaceholderText(sources.DEFAULT_MIRROR
                                          or "https://gitee.com/<owner>/<repo>/raw/master/mirror（留空则回退 GitHub）")
        form.addRow("镜像地址（Gitee 优先）", self.st_mirror)
        self.st_channel = QComboBox()
        self.st_channel.addItem("稳定版", "stable")
        self.st_channel.addItem("预发布（与随包 ssdiag 一致）", "prerelease")
        cidx = self.st_channel.findData(self.s.channel)
        self.st_channel.setCurrentIndex(cidx if cidx >= 0 else 0)
        form.addRow("下载通道", self.st_channel)
        self.st_auto = QCheckBox("启动时自动跑一次只读基础信息")
        self.st_auto.setChecked(self.s.auto_inventory)
        form.addRow("", self.st_auto)
        lay.addLayout(form)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(button("保存", "", self._save_settings))
        row.addWidget(button("打开数据目录", "ghost", lambda: os.startfile(app_dir())))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(lbl(f"版本 v{__version__} · 界面只调用 ssdiag，不直接访问显卡寄存器 · "
                          f"随附的 ssdiag.exe 来自上游官方 release（GPL-2.0）", "muted"))
        v.addWidget(c)

        links, llay = card("链接")
        self.st_links = QLabel()
        self.st_links.setOpenExternalLinks(True)
        self.st_links.setWordWrap(True)
        llay.addWidget(self.st_links)
        llay.addLayout(left_align(button("★ 给本项目点 Star", "", self.ask_star)))
        self._refresh_links()
        v.addWidget(links)

        author, alay = card("作者")
        credits = QFormLayout()
        credits.setSpacing(8)
        credits.addRow("本项目作者", lbl(PROJECT_AUTHOR))
        credits.addRow("原作者", lbl(f"{UPSTREAM_AUTHOR}（上游 nv-uefi-unlocker）"))
        alay.addLayout(credits)
        v.addWidget(author)
        v.addStretch(1)

        lic_lbl = QLabel(
            f"Copyright (C) 2026 {PROJECT_AUTHOR} · 按 GPL-2.0-only 发布，无任何担保（NO WARRANTY）。<br>"
            "上游 nv-uefi-unlocker 作者保留版权（GPL-2.0-only）。对应源码："
            '<a href="https://github.com/physicsdolphin/nv-uefi-unlocker/archive/refs/tags/v2.3.0-rc7.zip">ssdiag 0.9.14</a> · '
            '<a href="https://github.com/physicsdolphin/nv-uefi-unlocker/archive/refs/tags/v2.2.1.zip">ssdiag 0.8.24</a> · '
            f'<a href="{sources.GITHUB_URL}/archive/refs/tags/v1.0.0.zip">本控制台 v1.0.0</a>'
        )
        lic_lbl.setWordWrap(True)
        lic_lbl.setOpenExternalLinks(True)
        lic_lbl.setProperty("role", "muted")
        v.addWidget(lic_lbl)
        return page

    def _refresh_links(self):
        project = sources.project_url(self.s.mirror_url)
        project_html = (f'<a href="{project}">{project}</a>' if project
                        else "未配置（在「镜像地址」里填 Gitee 仓库的 raw 地址后自动显示）")
        self.st_links.setText(f"项目链接（Gitee）：{project_html}<br>"
                              f"项目链接（GitHub）：<a href=\"{sources.GITHUB_URL}\">{sources.GITHUB_URL}</a><br>"
                              f"上游链接：<a href=\"{sources.UPSTREAM_URL}\">{sources.UPSTREAM_URL}</a>")

    # ---------- helpers ----------
    def log(self, text: str):
        self.logbox.appendPlainText(time.strftime("[%H:%M:%S] ") + text)
        self.statusBar().showMessage(text[:160], 8000)

    def gpu(self) -> Optional[GpuInfo]:
        return self.inv.gpu(self.gpu_index) if self.inv else None

    def _on_nav(self, row: int):
        self.stack.setCurrentIndex(row)
        if row == 5:
            self.history_reload()

    def _on_gpu_changed(self, idx: int):
        if idx < 0 or not self.inv or self.busy:
            return
        self.gpu_index = self.inv.gpus[idx].index
        self.refresh()

    @staticmethod
    def _system_dark(app) -> bool:
        """Follow the real Windows colour scheme when Qt exposes it, else fall back to the palette."""
        scheme_enum = getattr(Qt, "ColorScheme", None)
        color_scheme = getattr(app.styleHints(), "colorScheme", None)
        if scheme_enum is not None and color_scheme is not None:
            try:
                return color_scheme() == scheme_enum.Dark
            except Exception:  # noqa: BLE001 - older Qt builds
                pass
        return app.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def apply_theme(self):
        app = QApplication.instance()
        key = themes.resolve(self.s.theme, self._system_dark(app))
        self._theme = themes.THEMES[key]
        app.setStyleSheet(themes.stylesheet(key))
        mono = self._theme["mono"] == "1"
        app.setFont(QFont("Consolas" if mono else "Microsoft YaHei UI", 10))
        self.logbox.setFont(QFont("Consolas", 9))
        for w in (self.hero, self.gauge_rate, self.gauge_core, self.ov_matrix, self.star_fx):
            w.set_theme(self._theme)

    def _theme_preview(self):
        self.s.theme = self.st_theme.currentData()
        self.apply_theme()

    def set_busy(self, flag: bool, label: str = ""):
        self.busy = flag
        self.ov_gpu.setEnabled(not flag)
        self._apply_write_gates()
        if flag:
            self.statusBar().showMessage(f"{label} …")

    def job(self, label: str, fn, cb, on_fail: Optional[Callable[[], None]] = None):
        if self.busy:
            self.log(f"正在执行「{label}」，请稍候。")
            return
        self.set_busy(True, label)
        self.log(f"开始：{label}")
        job = _Job(fn, lambda res: self._finish(label, res, cb, job, on_fail))
        self._jobs.append(job)             # strong reference until the result was handled
        QThreadPool.globalInstance().start(job)

    def _finish(self, label: str, res, cb, job=None, on_fail=None):
        try:
            ok, payload = res
            self.set_busy(False)
            if not ok:
                self.log(f"{label} 失败：{payload}")
                if on_fail:
                    on_fail()
                return
            self.log(f"{label} 完成。")
            cb(payload)
        except Exception:  # noqa: BLE001 - never let a slot exception kill the window
            self.log(f"{label} 结果处理出错：\n{traceback.format_exc(limit=4)}")
        finally:
            if job in self._jobs:
                self._jobs.remove(job)

    def closeEvent(self, event):
        if self.busy or self._star_running:
            QMessageBox.information(self, "正在执行",
                                    "仍有任务在运行（可能包含提权或网络操作）。为避免打断任务，请等它结束后再关闭窗口。")
            event.ignore()
            return
        event.accept()

    def _save_history(self, kind: str, summary: Dict, raw: str):
        if self.demo:
            return
        try:
            history.save(self.s, kind, summary, raw)
        except OSError as exc:
            self.log(f"历史记录保存失败（不影响本次结果）：{exc}")

    # ---------- ssdiag actions ----------
    def run_inventory(self):
        if not self.s.ssdiag_path:
            self.log("未指定 ssdiag.exe，无法运行。请到「设置」。")
            return
        self.job("基础信息（ssdiag --inventory，只读）", lambda: ssdiag.inventory(self.s.ssdiag_path), self._on_inventory)

    def _on_inventory(self, inv: Inventory):
        self.inv = inv
        self.dumps = {}
        if inv.gpus:
            self.gpu_index = inv.gpus[0].index
        self.ov_gpu.blockSignals(True)
        self.ov_gpu.clear()
        for g in inv.gpus:
            self.ov_gpu.addItem(f"GPU {g.index} · {g.name or g.device_id}")
        self.ov_gpu.setVisible(len(inv.gpus) > 1)
        self.ov_gpu.blockSignals(False)
        self.refresh()
        self._save_history("inventory", inv.to_dict(), inv.raw)
        ids = [g.select_id for g in inv.gpus]
        if len(set(ids)) < len(ids):
            self.log("检测到多张同型号显卡：ssdiag --select 会同时命中它们，操作前请先在设备管理器里禁用多余的一张。")
        self.log(f"ssdiag {inv.version} · {len(inv.gpus)} 张 NVIDIA 显卡 · Secure Boot {inv.platform.secure_boot or '未知'}")

    def run_dump(self):
        g = self.gpu()
        if not g or not g.select_id:
            self.log("先运行「刷新基础信息」，并确认选中了要诊断的显卡。")
            return
        self.job(f"深度诊断（只读，{g.name or g.select_id}）", lambda: ssdiag.dump(self.s.ssdiag_path, g.select_id), self._on_dump)

    def _on_dump(self, d: DumpInfo):
        g = self.gpu()
        if g:
            self.dumps[g.index] = d
        self.refresh()
        self._save_history("dump", d.to_dict(), d.raw)
        mx = d.matrix
        self.log(f"判定 {d.verdict_family}/{d.verdict} · SS0={_hex(d.ss0)} SS1={_hex(d.ss1)}"
                 + (f" · {mx.active_sm}/{mx.total_sm} SM，REC {mx.rec_tpc}，OFF {mx.off_tpc}，DEF {mx.def_tpc}" if mx else ""))
        self._maybe_ask_star()

    def _reapply_block(self) -> str:
        """Why 「算力解锁」 is unavailable right now ("" = available)."""
        d = self.dumps.get(self.gpu_index)
        if not d:
            return "先运行「深度诊断」"
        if not d.feat_gate_open:
            return "FEAT 门控未开：本次启动没有经过 U 盘引导解锁"
        if d.unlocked:
            return "已经是全速，无需再解锁"
        return ""

    def _ovr_block(self) -> str:
        """Why 「开核」 is unavailable right now ("" = available)."""
        d, g = self.dumps.get(self.gpu_index), self.gpu()
        if not d:
            return "先运行「深度诊断」"
        if not g or g.family != "ad10x":
            return "OVR 竞争仅适用于 40 系（ad10x）"
        if not d.reconfig_gate_open:
            return "RECONFIG 门控未开：本次启动没有经过 U 盘引导解锁"
        if not d.matrix or d.matrix.rec_tpc <= 0:
            return "没有可回收的 [REC] 单元"
        return ""

    def _apply_write_gates(self):
        """Grey out the write buttons when they are unavailable - they stay clickable on purpose:
        a disabled Qt button shows no tooltip and cannot react to a click."""
        self._set_blocked(self._reapply_btns, self._reapply_block(), "重新应用 SS0/SS1 覆盖（需管理员）")
        self._set_blocked(self._ovr_btns, self._ovr_block(), "OVR 竞争回收 [REC] TPC（需管理员）")

    def _set_blocked(self, buttons, reason: str, hint: str):
        busy_only = False
        if self.busy and not reason:
            reason, busy_only = "正在执行其他任务，请稍候", True
        for b in buttons:
            b.setProperty("blocked", "1" if reason else "0")
            if reason and not busy_only:
                b.setToolTip(f"{reason}。点击前往「启动 U 盘」页面。")
            else:
                b.setToolTip(reason or hint)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.style().unpolish(b)
            b.style().polish(b)

    def _guide_to_usb(self, reason: str):
        """A greyed-out unlock button is not a dead end: show where the gate gets opened."""
        self.log(f"{reason}。已跳转到「启动 U 盘」：从 U 盘引导一次后门控才会打开，再回来点解锁。")
        self.nav.setCurrentRow(4)
        self.usb_refresh_drives()

    def run_reapply(self):
        reason = self._reapply_block()
        if reason:
            self._guide_to_usb(reason)
            return
        if self.busy:
            self.log("正在执行其他任务，请稍候。")
            return
        g = self.gpu()
        if not g or not g.select_id:
            self.log("先运行「刷新基础信息」，并确认选中了要诊断的显卡。")
            return
        if RiskDialog("确认：重新应用 SS", RISK_WRITE + "\n\n操作：ssdiag --reapply --select " + g.select_id, self).exec() != QDialog.DialogCode.Accepted:
            return
        self.job("重新应用 SS（写寄存器）", lambda: ssdiag.reapply(self.s.ssdiag_path, g.select_id),
                 lambda r: self._on_write("reapply", g, r))

    def run_ovr(self):
        reason = self._ovr_block()
        if reason:
            self._guide_to_usb(reason)
            return
        if self.busy:
            self.log("正在执行其他任务，请稍候。")
            return
        g = self.gpu()
        if not g or not g.select_id:
            self.log("先运行「刷新基础信息」，并确认选中了要诊断的显卡。")
            return
        if RiskDialog("确认：运行 OVR 竞争（开核）", RISK_WRITE + "\n\n操作：ssdiag --ovr-race --sync-wpr --select " + g.select_id, self).exec() != QDialog.DialogCode.Accepted:
            return
        self.job("OVR 竞争（写寄存器）", lambda: ssdiag.ovr_race(self.s.ssdiag_path, g.select_id),
                 lambda r: self._on_write("ovr-race", g, r))

    def _on_write(self, kind: str, g: GpuInfo, result):
        rc, out = result
        tail = "\n".join(out.strip().splitlines()[-12:])
        self._save_history(kind, dict(gpu=g.to_dict(), rc=rc, tail=tail), out)
        target = self.rt_result if kind == "reapply" else self.co_result
        target.setText(f"退出码 {rc}\n{tail[-600:]}")
        if not out.strip():
            self.log(f"{kind} 没有输出：可能拒绝了 UAC 弹窗，未写入任何寄存器。")
            return
        self.log(f"{kind} 退出码 {rc}；正在自动重跑只读诊断，以读回结果为准。")
        if rc == 0:
            self.run_dump()
        else:
            self.log("操作未成功。若寄存器已经被写过，请完全断电后再开机，不要在同一会话内重试。")

    # ---------- refresh ----------
    def _set_platform(self, g: Optional[GpuInfo], p):
        grid = self.ov_plat_grid
        while grid.count():
            w = grid.takeAt(0).widget()
            if w:
                w.hide()              # deleteLater alone leaves it painting until an event loop runs
                w.deleteLater()
        if not g:
            self.ov_plat_note.setText("运行「刷新基础信息」后显示平台前置条件。")
            return

        def is_off(value: Optional[str]) -> bool:
            return (value or "").strip().upper() == "OFF"

        scope = "IN-SCOPE" if g.in_scope else ("OUT-OF-SCOPE" if g.in_scope is False else "未知")
        rtd3_ok = (g.rtd3 or "").strip().lower() in ("0x0", "0", "disabled")
        items = [
            (f"准入 {scope}", "chip-ok" if g.in_scope else ("chip-bad" if g.in_scope is False else "chip")),
            (f"Secure Boot {p.secure_boot or '未知'}", "chip-ok" if is_off(p.secure_boot) else "chip-warn"),
            (f"HVCI {p.hvci or '未知'}", "chip-ok" if is_off(p.hvci) else "chip-warn"),
            (f"驱动黑名单 {p.blocklist or '未知'}", "chip-ok" if is_off(p.blocklist) else "chip-warn"),
            (f"RTD3 {g.rtd3 or '未知'}", "chip-ok" if rtd3_ok else "chip-warn"),
        ]
        for i, (text, role) in enumerate(items):
            grid.addWidget(chip(text, role), i // 2, i % 2)
        if p.advisory_clean:
            self.ov_plat_note.setText("ssdiag：无已知前置注意事项")
        elif p.advisories:
            self.ov_plat_note.setText("注意：" + "；".join(p.advisories))
        else:
            self.ov_plat_note.setText("提示：未知")

    def refresh(self):
        inv, g = self.inv, self.gpu()
        d = self.dumps.get(self.gpu_index)
        if g:
            self.ov_name.setText(g.name or f"GPU {g.index}")
            ids = [f"{g.vendor_id}:{g.device_id}", f"BDF {g.bdf}" if g.bdf else "", f"驱动 {g.driver}" if g.driver else "",
                   f"VBIOS {g.vbios}" if g.vbios else "", f"{g.family} ({g.arch})" if g.family else ""]
            self.ov_ids.setText(" · ".join(x for x in ids if x))
        else:
            self.ov_name.setText("未检测到 NVIDIA 显卡")
            self.ov_ids.setText("—")
        self._set_platform(g, inv.platform if inv else None)

        unlocked = bool(d and d.unlocked)
        if unlocked:
            self.ov_badge.setText("已解锁 · Tensor 全速")
            self.ov_badge.setProperty("role", "badge-on")
        elif d:
            self.ov_badge.setText("未解锁 · 原厂半速")
            self.ov_badge.setProperty("role", "badge-off")
        else:
            self.ov_badge.setText("仅基础信息 · 未做深度诊断")
            self.ov_badge.setProperty("role", "badge-off")
        self.ov_badge.style().unpolish(self.ov_badge)
        self.ov_badge.style().polish(self.ov_badge)

        if d:
            self.gauge_rate.set_value(1.0 if unlocked else 0.5, text="100%" if unlocked else "50%",
                                      caption="已全速" if unlocked else "原厂半速（FP32 累加）",
                                      animate=self._animate)
            self.ov_rate_big.setText("已全速" if unlocked else "原厂半速")
            self.ov_rate_sub.setText(f"SS0 {_hex(d.ss0)} · SS1 {_hex(d.ss1)}\nFEAT 门控：{'已开' if d.feat_gate_open else '未开'}")
        else:
            self.gauge_rate.set_value(0.0, text="—", caption="运行深度诊断后显示", animate=self._animate)
            self.ov_rate_big.setText("—")
            self.ov_rate_sub.setText("运行深度诊断后显示")

        mx = d.matrix if d else None
        if mx and mx.total_sm:
            self.gauge_core.set_value(mx.active_sm / mx.total_sm, extra=mx.reclaimable_sm / mx.total_sm,
                                      text=f"{mx.active_sm}/{mx.total_sm}",
                                      caption=f"可回收 +{mx.reclaimable_sm} SM" if mx.reclaimable_sm else "无可回收单元",
                                      animate=self._animate)
            self.ov_core_big.setText(f"{mx.active_sm} / {mx.total_sm} SM")
            self.ov_core_sub.setText(f"可回收 [REC]：{mx.rec_tpc} TPC（+{mx.reclaimable_sm} SM）\n"
                                     f"熔丝屏蔽 [OFF]：{mx.off_tpc} · 缺陷 [DEF]：{mx.def_tpc}")
            self.ov_matrix_note.setText(f"{mx.die or '?'} · {mx.gpc_count} GPC × {mx.tpc_per_gpc} TPC × {mx.sm_per_tpc} SM · "
                                        f"绿色 = 已启用，橙色 = 可回收，灰色 = 熔丝屏蔽")
        else:
            self.gauge_core.set_value(0.0, text="—", caption="运行深度诊断后显示", animate=self._animate)
            self.ov_core_big.setText("—")
            self.ov_core_sub.setText("运行深度诊断后显示")
            self.ov_matrix_note.setText("")
        self.ov_matrix.set_matrix(mx)

        if not d:
            self.ov_expect.setText("解锁后：Tensor FP32 累加最高约 2× · 每次冷启动需 U 盘引导重放 · 断电即恢复，不刷 VBIOS")
        elif unlocked:
            self.ov_expect.setText("已解锁：Tensor FP32 累加路径全速运行 · 断电后恢复原状，下次冷启动需重新引导")
        else:
            parts = ["Tensor FP32 累加最高约 2×"]
            if mx and mx.reclaimable_sm:
                parts.append(f"SM {mx.active_sm} → {mx.active_sm + mx.reclaimable_sm}")
            parts += ["每次冷启动需 U 盘引导重放", "断电即恢复 · 不刷 VBIOS"]
            self.ov_expect.setText("解锁后：" + " · ".join(parts))

        rows = []
        if d:
            rows = [("ssdiag 版本", d.inventory.version), ("VERDICT", f"{d.verdict_family} / {d.verdict}"),
                    ("SS0 / SS1", f"{_hex(d.ss0)} / {_hex(d.ss1)}"), ("READOUT_1", _hex(d.readout1)),
                    ("FEAT PLM (0x823804)", f"{_hex(d.feat_plm)}（{'已开' if d.feat_gate_open else '未开'}）"),
                    ("RECONFIG PLM (0x8200d8)", f"{_hex(d.reconfig_plm)}（{'已开' if d.reconfig_gate_open else '未开'}）"),
                    ("Canary A / B", f"{d.canary_a} / {d.canary_b}" if d.canary_a else "—")]
            if mx:
                rows.append(("芯片", f"{mx.die} · {mx.active_tpc}/{mx.total_tpc} TPC · {mx.active_sm}/{mx.total_sm} SM"))
        self.dg_table.setRowCount(len(rows))
        for i, (k, val) in enumerate(rows):
            self.dg_table.setItem(i, 0, QTableWidgetItem(k))
            self.dg_table.setItem(i, 1, QTableWidgetItem(str(val)))
        self.dg_table.setColumnWidth(0, 240)

        self.rt_status.setText("尚未做深度诊断。" if not d else
                               f"SS0={_hex(d.ss0)} SS1={_hex(d.ss1)} → {'已全速' if unlocked else '原厂半速'}\n"
                               f"FEAT 门控：{'已开' if d.feat_gate_open else '未开（本次启动没有经过 U 盘引导解锁）'}\n"
                               f"判定：{d.verdict}")
        self.co_status.setText("尚未做深度诊断。" if not d else
                              (f"{mx.active_sm}/{mx.total_sm} SM · 可回收 [REC] {mx.rec_tpc} TPC\n" if mx else "没有矩阵数据。")
                              + f"RECONFIG 门控：{'已开' if d.reconfig_gate_open else '未开（本次启动没有经过 U 盘引导解锁）'}\n"
                              f"家族：{g.family if g else '未知'}（OVR 竞争仅适用于 ad10x / 40 系）")
        self._apply_write_gates()

    # ---------- USB wizard ----------
    def usb_fetch(self):
        if self.busy:
            return
        self.us_prog.setVisible(True)
        self.us_prog.setRange(0, 0)
        self.job("下载并校验 release",
                 lambda: usb.fetch_release(self.s.releases_dir, None, self.s.mirror_url, self.s.channel),
                 self._on_release, on_fail=lambda: self.us_prog.setVisible(False))

    def _on_release(self, res):
        tag, root, source = res
        self.release_root = root
        self.us_prog.setVisible(False)
        self.us_rel.setText(f"已就绪（{source}）：{tag}\n{root}")
        self.log(f"release {tag} 已从 {source} 下载、校验并解压：{root}")

    def usb_refresh_drives(self):
        self.us_drive.clear()
        try:
            drives = usb.list_removable_drives()
        except Exception as exc:  # noqa: BLE001
            self.log(f"枚举 U 盘失败：{exc}")
            return
        for d in drives:
            self.us_drive.addItem(f"{d['letter']}: · {d['label'] or '无卷标'} · {d['fs'] or '未知文件系统'} · "
                                  f"{d['size'] / (1 << 30):.1f} GiB", d)
        self.log(f"发现 {len(drives)} 个可移动盘。")

    def _drive(self) -> Optional[dict]:
        return self.us_drive.currentData()

    def _fresh_drive(self, d: dict) -> Optional[dict]:
        """Re-read the drive list and make sure this letter still is the same stick."""
        try:
            fresh = usb.find_drive(d["letter"])
        except Exception as exc:  # noqa: BLE001
            self.log(f"重新枚举 U 盘失败：{exc}")
            return None
        if not fresh or fresh["size"] != d["size"] or (fresh["label"] or "") != (d["label"] or ""):
            self.log(f"{d['letter']}: 与刷新时的信息不一致（可能换了 U 盘），已取消。请重新刷新并选择。")
            self.usb_refresh_drives()
            return None
        return fresh

    def usb_format(self):
        d = self._drive()
        if not d:
            self.log("先点「刷新」并选择 U 盘。")
            return
        fresh = self._fresh_drive(d)
        if not fresh:
            return
        if fresh["fs"].upper() == "FAT32":
            self.log(f"{fresh['letter']}: 已经是 FAT32，无需格式化。")
            return
        typed, ok = QInputDialog.getText(self, "确认格式化", f"将把 {fresh['letter']}: 格式化为 FAT32，U 盘上的所有数据会被清除。\n"
                                          f"请输入盘符 {fresh['letter']} 以确认：")
        if not ok or typed.strip().rstrip(":").upper() != fresh["letter"].upper():
            self.log("已取消格式化。")
            return
        self.job(f"格式化 {fresh['letter']}: 为 FAT32", lambda: usb.format_fat32(fresh["letter"]), self._on_format)

    def _on_format(self, res):
        rc, out = res
        self.log(f"格式化退出码 {rc}：{out.strip()[-300:]}")
        self.usb_refresh_drives()

    def usb_install(self):
        d = self._drive()
        if not d:
            self.log("先点「刷新」并选择 U 盘。")
            return
        if not self.release_root or not os.path.isfile(os.path.join(self.release_root, "make-usbroot.ps1")):
            self.log("先完成第 ① 步：下载并校验 release。")
            return
        fresh = self._fresh_drive(d)
        if not fresh:
            return
        if fresh["fs"].upper() != "FAT32":
            self.log(f"{fresh['letter']}: 不是 FAT32，请先格式化。")
            return
        try:
            usb.launch_make_usbroot(self.release_root, fresh["letter"], self.s.family)
            self.us_state.setText(f"已在独立 PowerShell 窗口中启动安装脚本（目标 {fresh['letter']}:）。"
                                  "脚本需要联网下载固件；跑完后点「校验安装结果」。")
            self.log("已启动 make-usbroot.ps1（-InstallTo %s:\\ -NoInstallPrompt）。" % fresh["letter"])
        except Exception as exc:  # noqa: BLE001
            self.log(f"启动安装脚本失败：{exc}")

    def usb_verify(self):
        d = self._drive()
        if not d:
            self.log("先点「刷新」并选择 U 盘。")
            return
        r = usb.verify_install(d["letter"])
        self.us_state.setText(f"{r['root']} · EFI/BOOT/BOOTX64.EFI：{'有' if r['efi'] else '无'} · .bin 文件 {r['bins']} 个 · "
                              f"nvuu-stick.json：{'有' if r['stick'] else '无'}")
        self.log("安装校验：" + ("通过，可以重启并从一次性启动菜单选择 U 盘。" if r["ok"] else "未通过，请等脚本跑完或查看脚本输出。"))

    # ---------- history ----------
    def history_reload(self):
        entries = history.list_entries(self.s)
        self.hi_table.setRowCount(len(entries))
        self._entries = entries
        for i, e in enumerate(entries):
            s = e.get("summary") or {}
            inv = s.get("inventory") if isinstance(s.get("inventory"), dict) else (s if "gpus" in s else {})
            gpus = [g for g in (inv.get("gpus") or []) if isinstance(g, dict)]
            gpu = gpus[0].get("name", "") if gpus else (s.get("gpu") or {}).get("name", "")
            kind = e.get("kind", "")
            if kind == "dump" and s.get("matrix"):
                brief = f"{s.get('verdict', '')} · SS0={_hex(s.get('ss0'))}"
            elif kind in ("reapply", "ovr-race"):
                brief = f"退出码 {s.get('rc')}"
            else:
                brief = f"{len(gpus)} 张显卡"
            for c, val in enumerate((e.get("time", ""), kind, gpu, brief)):
                self.hi_table.setItem(i, c, QTableWidgetItem(str(val)))
        self.hi_table.resizeColumnToContents(0)
        self.hi_table.resizeColumnToContents(1)
        self.hi_table.resizeColumnToContents(2)

    def history_export(self):
        row = self.hi_table.currentRow()
        if row < 0 or row >= len(self._entries):
            self.log("先在表格里选一条记录。")
            return
        entry = self._entries[row]
        path, _ = QFileDialog.getSaveFileName(self, "导出报告", f"{entry.get('id', 'report')}.md", "Markdown (*.md)")
        if not path:
            return
        try:
            history.export_markdown(self.s, entry, path)
        except OSError as exc:
            self.log(f"导出失败：{exc}")
            return
        self.log(f"已导出：{path}")

    def history_delete(self):
        row = self.hi_table.currentRow()
        if row < 0 or row >= len(self._entries):
            return
        history.delete(self.s, self._entries[row].get("id", ""))
        self.history_reload()

    # ---------- settings ----------
    def _browse_ssdiag(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择 ssdiag.exe", self.st_path.text() or "", "可执行文件 (*.exe);;所有文件 (*)")
        if path:
            self.st_path.setText(path)

    def _save_settings(self):
        self.s.ssdiag_path = self.st_path.text().strip()
        self.s.theme = self.st_theme.currentData()
        self.s.family = self.st_family.currentData()
        self.s.auto_inventory = self.st_auto.isChecked()
        self.s.mirror_url = self.st_mirror.text().strip().rstrip("/")
        self.s.channel = self.st_channel.currentData()
        try:
            self.s.save()
        except OSError as exc:
            self.log(f"设置保存失败：{exc}")
            return
        self.apply_theme()
        self._refresh_links()
        self.log("设置已保存。")

    # ---------- star ----------
    def ask_star(self):
        """Silent by design: no dialog. A local tool stars it right away, otherwise the page opens."""
        self._star_origin = self._sender_center()
        self._start_star()

    def _start_star(self):
        """Everything runs off the UI thread (tool detection shells out), so a click never freezes."""
        if self._star_running:
            return
        self._star_jobs = []                 # nothing in flight: earlier jobs already delivered their result
        job = _Job(star.run, lambda res: self._on_star(res, job))  # not a `job()`: starring must never block the UI
        self._star_jobs.append(job)          # strong reference until the slot ran
        self._star_running = True
        QThreadPool.globalInstance().start(job)

    def _sender_center(self) -> Optional[QPointF]:
        """Window coordinates of the button that triggered the slot (burst origin)."""
        src = self.sender()
        if isinstance(src, QWidget):
            return QPointF(src.mapTo(self, src.rect().center()))
        return None

    def _on_star(self, res, job=None):
        try:
            self._star_running = False
            ok, payload = res
            if not ok:
                self.log(f"Star 请求未完成：{payload}")
            results = payload if ok else []
            for repo, good in results:
                if good:                    # only which repository - never which tool did it
                    self.log(f"已为 {repo} 点亮 Star，感谢支持！")
            if any(good for _, good in results):
                self._starred = True
                origin = self._star_origin or QPointF(self.width() / 2.0, self.height() / 2.0)
                self.star_fx.burst(origin)
            self._open_project_page()       # Gitee cannot be starred automatically: hand over its page
        finally:
            if job is not None and job in self._star_jobs:
                self._star_jobs.remove(job)

    def _maybe_ask_star(self):
        """One low-pressure ask, right after a real deep diagnosis finished - and only ever once."""
        if self.demo or self._star_asked or self.s.star_asked or self._starred or self.busy or self._star_pending:
            return
        self._star_pending = True
        QTimer.singleShot(900, self._show_star_ask)

    def _show_star_ask(self, retries: int = 12):
        self._star_pending = False
        if self.demo or self._star_asked or self.s.star_asked or self._starred or not self.isVisible():
            return
        if self.busy:                     # another task is running: ask later, never on top of it
            if retries > 0:
                self._star_pending = True
                QTimer.singleShot(1500, lambda: self._show_star_ask(retries - 1))
            return
        self._star_asked = True
        self.s.star_asked = True          # remembered on disk, so the ask never comes back
        try:
            self.s.save()
        except OSError as exc:
            self.log(f"设置保存失败：{exc}")
        if StarAskDialog(self).exec() == QDialog.DialogCode.Accepted:
            self._star_origin = None
            self._start_star()

    def _open_project_page(self):
        """Open the one project page that is reachable right now - Gitee by default, never both."""
        job = _Job(sources.reachable_project_url, lambda res: self._on_page_ready(res, job))
        self._page_jobs.append(job)         # strong reference until the slot ran
        QThreadPool.globalInstance().start(job)

    def _on_page_ready(self, res, job=None):
        try:
            ok, payload = res
            url = payload if ok else ""
            if not url:
                self.log("Gitee 与 GitHub 的项目页面现在都打不开，请检查网络后手动访问。")
                return
            self.log(f"已打开项目页面：{url}")
            QDesktopServices.openUrl(QUrl(url))
        finally:
            if job is not None and job in self._page_jobs:
                self._page_jobs.remove(job)

    # ---------- smoke test / demo ----------
    def load_sample(self, inv: Inventory, dump: DumpInfo):
        self._on_inventory(inv)
        self._on_dump(dump)
        self.logbox.clear()
        self.log("（演示数据）已载入示例输出。")
