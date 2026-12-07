"""Tema visual industrial (oscuro)."""

BG, PANEL, BORDER, TEXT, MUTED = "#12161C", "#1B2129", "#2B3440", "#E6EAF0", "#8A96A6"
ACCENT, GREEN, RED, AMBER = "#2F80ED", "#3CA050", "#D9402F", "#F2B600"
STATE_HEX = {"BUENA": GREEN, "DEFECTUOSA": RED, "INCIERTO": AMBER}

STYLESHEET = f"""
QWidget {{ background: {BG}; color: {TEXT}; font-family: 'Segoe UI', 'Arial'; font-size: 13px; }}
QMainWindow, QDialog {{ background: {BG}; }}
QGroupBox {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 6px; margin-top: 16px; padding: 10px 8px 8px 8px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 6px; color: {ACCENT}; letter-spacing: 1px; }}
QLabel {{ background: transparent; }}
QLabel#value {{ font-weight: 600; }}
QLabel#bigstate {{ font-size: 20px; font-weight: 700; padding: 6px; border-radius: 4px; background: {BORDER}; }}
QLabel#video {{ background: #000; border: 1px solid {BORDER}; border-radius: 4px; color: {MUTED}; }}
QPushButton {{ background: {BORDER}; border: 1px solid #3A4656; border-radius: 4px; padding: 7px 12px; }}
QPushButton:hover {{ background: #364252; }}
QPushButton:disabled {{ color: #5A6574; background: #1E252E; }}
QPushButton#start {{ background: #2A7F3E; border-color: #36A04E; font-weight: 700; }}
QPushButton#start:hover {{ background: #33994B; }}
QPushButton#stop {{ background: #A5302A; border-color: #C8413A; font-weight: 700; }}
QPushButton#stop:hover {{ background: #C23A33; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 4px; top: -1px; }}
QTabBar::tab {{ background: {PANEL}; padding: 8px 18px; border: 1px solid {BORDER}; border-bottom: none; border-top-left-radius: 4px; border-top-right-radius: 4px; margin-right: 2px; color: {MUTED}; }}
QTabBar::tab:selected {{ background: {BG}; color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTableWidget {{ background: {PANEL}; gridline-color: {BORDER}; border: 1px solid {BORDER}; selection-background-color: #29456E; }}
QHeaderView::section {{ background: #243142; padding: 5px; border: none; border-right: 1px solid {BORDER}; font-weight: 600; }}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{ background: #222B36; border: 1px solid #3A4656; border-radius: 3px; padding: 4px 6px; min-height: 20px; }}
QComboBox QAbstractItemView {{ background: #222B36; selection-background-color: {ACCENT}; }}
QSlider::groove:horizontal {{ height: 6px; background: {BORDER}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {ACCENT}; width: 16px; margin: -6px 0; border-radius: 8px; }}
QCheckBox {{ spacing: 8px; }}
QScrollArea {{ border: none; }}
QStatusBar {{ background: {PANEL}; color: {MUTED}; }}
QMenuBar {{ background: {PANEL}; }} QMenuBar::item:selected {{ background: {BORDER}; }}
QMenu {{ background: {PANEL}; border: 1px solid {BORDER}; }} QMenu::item:selected {{ background: {ACCENT}; }}
QToolTip {{ background: {PANEL}; color: {TEXT}; border: 1px solid {BORDER}; }}
"""
