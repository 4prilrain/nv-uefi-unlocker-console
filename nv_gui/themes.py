"""Three switchable themes (dark hardware / light clean / geek terminal) rendered as Qt style sheets.

Token notes: hero_a/hero_b drive the painted banner gradient, accent2 is the gradient partner of
accent, track is the gauge background arc. Fonts are set programmatically (MainWindow.apply_theme)
so Qt can fall back to a real installed family.
"""
from __future__ import annotations

from typing import Dict

THEMES: Dict[str, Dict[str, str]] = {
    "dark": dict(name="暗色硬件风", bg="#101216", panel="#181b21", panel2="#14171c", border="#262b33",
                 text="#e8eaed", muted="#8b93a1", accent="#76b900", accent2="#b8f000", accent_text="#0f1205",
                 ok="#3ddc84", warn="#ffb020", err="#ff5d5d", log_bg="#0c0e11", log_text="#b8c0cc",
                 radius="12px", mono="0", hero_a="#12261a", hero_b="#0f1622", track="#2a2f38"),
    "light": dict(name="浅色简洁风", bg="#f2f4f7", panel="#ffffff", panel2="#f7f9fc", border="#dfe3e9",
                  text="#1d1d1f", muted="#6e6e73", accent="#0a84ff", accent2="#5ac8fa", accent_text="#ffffff",
                  ok="#1f9d4a", warn="#c97a00", err="#d70015", log_bg="#1d1d1f", log_text="#e8eaed",
                  radius="12px", mono="0", hero_a="#e2f0ff", hero_b="#f7fbff", track="#e3e6ea"),
    "geek": dict(name="极客终端风", bg="#0b0d0e", panel="#101314", panel2="#0e1112", border="#1f2a2c",
                 text="#d7e0dc", muted="#6f8a84", accent="#39ffb0", accent2="#9dffd8", accent_text="#06110c",
                 ok="#39ffb0", warn="#ffcc66", err="#ff6b6b", log_bg="#07090a", log_text="#9fb3ad",
                 radius="2px", mono="1", hero_a="#06140f", hero_b="#070b0c", track="#1f2a2c"),
}

ORDER = ["dark", "light", "geek", "system"]


def resolve(name: str, system_dark: bool) -> str:
    if name == "system":
        return "dark" if system_dark else "light"
    return name if name in THEMES else "dark"


def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{alpha})"


def stylesheet(key: str) -> str:
    t = THEMES[key]
    r = t["radius"]
    a, a2 = t["accent"], t["accent2"]
    ok, warn, err = t["ok"], t["warn"], t["err"]
    return f"""
QWidget {{ background: {t['bg']}; color: {t['text']}; }}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}
QWidget[role="sidebar"] {{ background: {t['panel2']}; border-right: 1px solid {t['border']}; }}
QWidget[role="hero"] {{ background: transparent; border: none; }}
QWidget[role="fx"] {{ background: transparent; border: none; }}
QListWidget[role="nav"] {{ background: transparent; border: none; outline: none; }}
QListWidget[role="nav"]::item {{ padding: 10px 14px; border-radius: {r}; color: {t['muted']}; margin: 3px 8px; font-size: 13px; }}
QListWidget[role="nav"]::item:hover {{ background: {_rgba(a, 0.12)}; color: {t['text']}; }}
QListWidget[role="nav"]::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {a}, stop:1 {a2});
    color: {t['accent_text']}; font-weight: 700; }}
QWidget[role="card"] {{ background: {t['panel']}; border: 1px solid {t['border']}; border-radius: {r}; }}
QWidget[role="card"][tone="accent"] {{ border-top: 3px solid {a}; }}
QWidget[role="card"][tone="warn"] {{ border-top: 3px solid {t['warn']}; }}
QWidget[role="strip"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {_rgba(a, 0.20)}, stop:1 {_rgba(a, 0.04)});
    border: 1px solid {_rgba(a, 0.38)}; border-radius: {r}; }}
QLabel[role="h1"] {{ font-size: 22px; font-weight: 700; }}
QLabel[role="h2"] {{ font-size: 15px; font-weight: 700; }}
QLabel[role="hero-title"] {{ font-size: 27px; font-weight: 700; }}
QLabel[role="hero-sub"] {{ color: {t['muted']}; font-size: 12px; }}
QLabel[role="big"] {{ font-size: 26px; font-weight: 700; }}
QLabel[role="brand"] {{ font-size: 14px; font-weight: 700; }}
QLabel[role="muted"] {{ color: {t['muted']}; }}
QLabel[role="badge-off"] {{ background: {_rgba(warn, 0.18)}; color: {warn}; border: 1px solid {_rgba(warn, 0.45)};
    border-radius: 999px; padding: 6px 16px; font-size: 13px; font-weight: 700; }}
QLabel[role="badge-on"] {{ background: {_rgba(ok, 0.18)}; color: {ok}; border: 1px solid {_rgba(ok, 0.5)};
    border-radius: 999px; padding: 6px 16px; font-size: 13px; font-weight: 700; }}
QLabel[role="chip-ok"] {{ background: {_rgba(ok, 0.16)}; color: {ok}; border-radius: 999px; padding: 3px 11px; font-size: 12px; }}
QLabel[role="chip-warn"] {{ background: {_rgba(warn, 0.18)}; color: {warn}; border-radius: 999px; padding: 3px 11px; font-size: 12px; }}
QLabel[role="chip-bad"] {{ background: {_rgba(err, 0.18)}; color: {err}; border-radius: 999px; padding: 3px 11px; font-size: 12px; }}
QLabel[role="chip"] {{ background: {t['panel2']}; color: {t['muted']}; border: 1px solid {t['border']}; border-radius: 999px; padding: 3px 11px; font-size: 12px; }}
QPushButton {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {a2}, stop:1 {a});
    color: {t['accent_text']}; border: none; border-radius: {r}; padding: 8px 18px; font-size: 13px; font-weight: 700; }}
QPushButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {a2}, stop:0.6 {a2}); }}
QPushButton:pressed {{ background: {a}; }}
QPushButton:disabled {{ background: {t['panel2']}; color: {t['muted']}; border: 1px solid {t['border']}; }}
QPushButton[role="ghost"] {{ background: transparent; color: {a}; border: 1px solid {a}; }}
QPushButton[role="ghost"]:hover {{ background: {_rgba(a, 0.14)}; }}
QPushButton[role="ghost"]:pressed {{ background: {_rgba(a, 0.24)}; }}
QPushButton[role="danger"] {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ff8a8a, stop:1 {err}); color: #ffffff; }}
QPushButton[role="danger"]:hover {{ background: {err}; }}
QPushButton[role="muted"] {{ background: {t['panel2']}; color: {t['muted']}; border: 1px solid {t['border']}; }}
QPushButton[role="muted"]:hover {{ color: {t['text']}; border: 1px solid {t['muted']}; }}
QPushButton[role="muted"]:pressed {{ background: {t['border']}; }}
QPushButton[role="ghost"]:disabled, QPushButton[role="danger"]:disabled {{
    background: {t['panel2']}; color: {t['muted']}; border: 1px solid {t['border']}; }}
QPushButton[blocked="1"], QPushButton[blocked="1"]:hover, QPushButton[blocked="1"]:pressed {{
    background: {t['panel2']}; color: {t['muted']}; border: 1px solid {t['border']}; }}
QLineEdit, QComboBox, QPlainTextEdit, QTableWidget, QTextBrowser {{
    background: {t['panel']}; border: 1px solid {t['border']}; border-radius: {r}; padding: 5px 8px;
    color: {t['text']}; selection-background-color: {a}; selection-color: {t['accent_text']}; }}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border: 1px solid {a}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{ background: {t['panel']}; border: 1px solid {t['border']};
    selection-background-color: {a}; selection-color: {t['accent_text']}; }}
QPlainTextEdit[role="log"] {{ background: {t['log_bg']}; color: {t['log_text']}; border-radius: {r}; }}
QHeaderView::section {{ background: {t['panel2']}; color: {t['muted']}; border: none; border-bottom: 1px solid {t['border']}; padding: 6px 8px; }}
QTableWidget {{ gridline-color: {t['border']}; }}
QTableWidget::item {{ padding: 6px 8px; }}
QTableWidget::item:selected {{ background: {_rgba(a, 0.20)}; color: {t['text']}; }}
QCheckBox, QRadioButton {{ spacing: 6px; }}
QProgressBar {{ background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: {r}; text-align: center; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {a}, stop:1 {a2}); border-radius: {r}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['border']}; border-radius: 5px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: {t['muted']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t['border']}; border-radius: 5px; min-width: 32px; }}
QScrollBar::handle:horizontal:hover {{ background: {t['muted']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: {t['border']}; }}
QStatusBar {{ background: {t['panel2']}; color: {t['muted']}; border-top: 1px solid {t['border']}; }}
QToolTip {{ background: {t['panel']}; color: {t['text']}; border: 1px solid {a}; padding: 4px 8px; }}
"""
