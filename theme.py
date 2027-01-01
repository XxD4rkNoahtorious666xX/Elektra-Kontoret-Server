"""Felles Qt-stil. Rediger fargene i palett.json og start programmet på nytt."""
import json
import re
from string import Template
from eks_config import APP_DIR, RESOURCE_DIR


def read_palette(path):
    values=json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(values,dict):
        raise ValueError(f"{path} må inneholde en fargetabell.")
    for key,value in values.items():
        if not isinstance(value,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",value):
            raise ValueError(f"Ugyldig farge for {key} i {path}. Bruk #RRGGBB.")
    return values


def load_palette(app_dir,resource_dir):
    colors=read_palette(resource_dir/"palett.json")
    if app_dir!=resource_dir:
        # Installert server og klient har hver sin undermappe i samme installasjon.
        folder=app_dir.parent if app_dir.name.lower() in ("server","client") else app_dir
        external=folder/"palett.json"
        if external.is_file():
            try:
                colors.update(read_palette(external))
            except (OSError,ValueError) as exc:
                return colors, f"Kunne ikke lese {external}. Bruker innebygde farger. {exc}"
    return colors,""


COLORS, PALETTE_WARNING=load_palette(APP_DIR,RESOURCE_DIR)
COLORS.setdefault("NAV_BUTTON",COLORS["CANVAS"])
STYLE=Template("""* { font-family: 'Segoe UI', sans-serif; font-size: 13px; color: $TEXT; }
QMainWindow, QDialog { background: $BACKGROUND; }
QWidget#Page { background: transparent; }
QLabel#Subtitle { color: $SUBTITLE; font-size: 12px; }
QLabel#PageTitle { font-size: 30px; font-weight: 700; }
QLabel#Section { font-size: 17px; font-weight: 650; }
QLabel#Metric { font-size: 23px; font-weight: 700; }
QLabel#Muted { color: $MUTED; }
QFrame#Card, QGroupBox { background: $CARD; border: 1px solid $CARD_BORDER; border-radius: 11px; }
QGroupBox { margin-top: 12px; padding: 13px 10px 10px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 13px; padding: 0 6px; color: $GROUP_TITLE; }
QPushButton { background: $BUTTON; border: 1px solid $BUTTON_BORDER; border-radius: 7px; padding: 9px 13px; min-height: 20px; font-weight: 600; }
QToolButton {background:$BUTTON; border:1px solid $BUTTON_BORDER; border-radius:6px; padding:8px; color:$TEXT;}
QToolButton:hover {background:$BUTTON_HOVER;}
QPushButton:hover { background: $BUTTON_HOVER; border-color: $BUTTON_HOVER_BORDER; }
QPushButton:pressed { background: $BUTTON_PRESSED; }
QPushButton:disabled { background: $DISABLED; color: $DISABLED_TEXT; border-color: $DISABLED_BORDER; }
QPushButton#Primary { background: $PRIMARY; border-color: $PRIMARY_BORDER; color: $ON_COLOR; }
QPushButton#Primary:hover { background: $PRIMARY_HOVER; }
QPushButton#Danger { background: $DANGER; border-color: $DANGER_BORDER; }
QPushButton#Primary:disabled, QPushButton#Danger:disabled { background:$DISABLED; color:$DISABLED_TEXT; border-color:$DISABLED_BORDER; }
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTableWidget, QListWidget {
  background: $INPUT; border: 1px solid $INPUT_BORDER; border-radius: 6px; padding: 7px; selection-background-color: $SELECTION;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: $FOCUS; }
QComboBox QAbstractItemView { background: $DROPDOWN; color: $TEXT; selection-background-color: $SELECTION; }
QHeaderView::section { background: $HEADER; border: none; border-bottom: 1px solid $HEADER_BORDER; padding: 8px; font-weight: 600; }
QTableWidget { gridline-color: $GRID; alternate-background-color: $ROW_ALTERNATE; }
QTabWidget::pane { border: 1px solid $CARD_BORDER; background:$TAB_BACKGROUND; border-radius:9px; }
QTabBar::tab { background: $CARD; padding: 10px 17px; color: $TAB_TEXT; }
QTabBar::tab:selected { color:$ON_COLOR; background:$TAB_ACTIVE; }
QCheckBox { spacing: 9px; padding: 4px; }
QCheckBox::indicator { width: 16px; height: 16px; }
QProgressBar { background: $PROGRESS_BACKGROUND; border: 1px solid $PROGRESS_BORDER; border-radius: 6px; height: 14px; text-align:center; }
QProgressBar::chunk { background: $PROGRESS; border-radius: 5px; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { width: 10px; background: $BACKGROUND; }
QScrollBar::handle:vertical { background: $SCROLL_HANDLE; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { color:$TEXT; background:$PANEL; border:1px solid $TOOLTIP_BORDER; }

QWidget#Sidebar, QFrame#Strip {background:$PANEL; border:none; border-radius:9px;}
QFrame#Strip {border-radius:6px;}
QLabel#Brand {font: bold 24px Arial; color:$NAV_TEXT;}
QLabel#Group {font:bold 10px Arial; color:$NAV_MUTED;}
QPushButton#Nav {text-align:left; min-height:35px; font:bold 13px Arial; padding:0 10px; background:$NAV_BUTTON; color:$NAV_MUTED; border:1px solid $NAV_BUTTON;}
QPushButton#Nav:hover {background:$NAV_HOVER; color:$NAV_TEXT;}
QPushButton#Nav:checked {background:$NAV_ACTIVE; border-color:$NAV_ACTIVE; color:$NAV_TEXT;}
QPushButton#Nav:focus {border-color:$STATUS_BORDER;}
QListWidget#TileList {background:transparent;border:0;padding:0;}
QListWidget#EventList {background:$CANVAS;border:1px solid $CARD_BORDER;padding:2px;}
QPushButton#StopAudio {min-height:46px; padding:0; font:bold 16px Arial; background:$STOP; color:$ON_COLOR; border:none;}
QPushButton#StopAudio:hover {background:$STOP_HOVER;}
QPushButton#StopAudio:disabled {background:$STOP_DISABLED; color:$STOP_DISABLED_TEXT;}
""").substitute(COLORS)
