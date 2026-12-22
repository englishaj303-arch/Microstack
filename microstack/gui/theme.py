"""Vzhled aplikace (QSS): střední šedá podle Helicon Focus, zelené tlačítko Render."""

BG = "#393939"          # pozadí oken a panelů
CONTENT = "#4d4d4d"     # pozadí pohledů a seznamů
TEXT = "#e5e5e5"
BORDER = "#5e5e5e"
ACCENT = "#5fbf5f"      # zelená (Render)
SOURCE = "#3d6a99"      # štítek „zdroj“
RESULT = "#3f7f4a"      # štítek „výsledek“

DARK_QSS = f"""
* {{ font-size: 12px; }}
QMainWindow, QWidget {{ background: {BG}; color: {TEXT}; }}
QMenuBar {{ background: #474747; color: {TEXT}; }}
QMenuBar::item {{ padding: 4px 10px; background: transparent; }}
QMenuBar::item:selected {{ background: #5a5a5a; }}
QMenu {{ background: #444444; color: {TEXT}; border: 1px solid #666; }}
QMenu::item {{ padding: 4px 22px; }}
QMenu::item:selected {{ background: #5f7fa3; }}
QMenu::separator {{ height: 1px; background: #666; margin: 3px 6px; }}
QToolBar {{ background: {BG}; border: 0; border-bottom: 1px solid #2e2e2e; spacing: 2px;
    padding: 3px 6px; }}
QToolBar::separator {{ width: 1px; background: #505050; margin: 4px 6px; }}
QToolButton {{ padding: 4px 8px; border: 1px solid transparent; border-radius: 2px;
    background: transparent; }}
QToolButton:hover {{ background: #474747; border-color: #5a5a5a; }}
QToolButton:checked {{ background: #555555; border-color: #6a6a6a; }}
QToolButton:disabled {{ color: #777; }}
QGraphicsView {{ background: {CONTENT}; border: 1px solid #333; }}
QFrame#viewPane {{ border: 0; }}
QWidget#paneHeader {{ background: #333333; border: 1px solid #2c2c2c; border-bottom: 0; }}
QLabel#paneBadge {{ color: white; font-weight: bold; padding: 1px 8px; border-radius: 3px;
    background: {SOURCE}; }}
QLabel#paneBadge[role="result"] {{ background: {RESULT}; }}
QLabel#paneDetail {{ color: #c4c4c4; background: transparent; }}
QLabel#listTitle {{ background: transparent; padding: 2px 0; }}
QTreeWidget, QListWidget {{ background: {CONTENT}; border: 1px solid {BORDER}; outline: 0; }}
QTreeWidget::item {{ padding: 2px 0; }}
QTreeWidget::item:selected, QListWidget::item:selected {{ background: #7a7a7a; color: white; }}
QTreeWidget::item:selected:!active {{ background: #6a6a6a; }}
QTreeWidget::branch {{ background: transparent; }}
QTreeWidget::branch:selected {{ background: #7a7a7a; }}
QTreeWidget::branch:selected:!active {{ background: #6a6a6a; }}
QToolButton#rollHeader {{ background: #444444; border: 1px solid #5e5e5e; border-radius: 2px;
    padding: 4px 6px; text-align: left; }}
QToolButton#rollHeader:hover {{ background: #4c4c4c; }}
QToolButton#rollHeader:checked {{ background: #484848; }}
QLabel#busyOverlay {{ background: rgba(35, 35, 35, 175); color: white; font-size: 16px;
    border: 0; }}
QHeaderView::section {{ background: #444; color: {TEXT}; border: 0; padding: 3px; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: #333333; border: 1px solid #6a6a6a; border-radius: 2px; padding: 2px 4px; }}
QComboBox QAbstractItemView {{ background: #3c3c3c; selection-background-color: #5f7fa3; }}
QPushButton {{ background: #505050; border: 1px solid #6a6a6a; border-radius: 2px;
    padding: 4px 14px; }}
QPushButton:hover {{ background: #5a5a5a; }}
QPushButton:pressed {{ background: #444444; }}
QPushButton:checked {{ background: #66707a; border-color: #8aa0b8; }}
QPushButton:disabled {{ color: #7a7a7a; background: #444444; border-color: #555; }}
QPushButton#renderButton {{ border-color: {ACCENT}; }}
QPushButton#renderButton:hover {{ background: #4f5f4f; }}
QToolButton#miniButton {{ padding: 2px 4px; }}
QTabBar::tab {{ background: #212121; color: #8f8f8f; padding: 6px 14px; margin-right: 1px;
    border: 1px solid #2c2c2c; border-bottom: 0; }}
QTabBar::tab:selected {{ background: #454545; color: #f2f2f2; }}
QTabBar::tab:hover:!selected {{ color: #d0d0d0; }}
QSlider::groove:horizontal {{ height: 2px; background: #777; }}
QSlider::sub-page:horizontal {{ background: #9a9a9a; }}
QSlider::handle:horizontal {{ background: #b0b0b0; width: 10px; margin: -6px 0;
    border-radius: 2px; }}
QProgressBar {{ border: 1px solid {BORDER}; border-radius: 2px; text-align: center;
    background: #333; }}
QProgressBar::chunk {{ background: #5f8fc0; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 3px; margin-top: 10px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; padding: 0 4px; }}
QStatusBar {{ background: {BG}; border-top: 1px solid #2e2e2e; }}
QStatusBar::item {{ border: 0; }}
QScrollBar:vertical {{ background: #404040; width: 12px; }}
QScrollBar:horizontal {{ background: #404040; height: 12px; }}
QScrollBar::handle {{ background: #6a6a6a; border-radius: 3px; min-height: 24px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QSplitter::handle {{ background: #2f2f2f; }}
QToolTip {{ background: #f2f2dc; color: #222; border: 1px solid #888; padding: 2px; }}
QScrollArea {{ border: 0; }}
QLabel#dropOverlay {{ background: rgba(30, 70, 110, 190); color: white; font-size: 20px;
    border: 3px dashed #9fc6ee; border-radius: 10px; }}
"""


def apply_theme(app) -> None:
    app.setStyle("Fusion")
    app.setStyleSheet(DARK_QSS)
