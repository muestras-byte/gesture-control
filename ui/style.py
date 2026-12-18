"""Estilo visual: sobrio, claro y coherente con Windows 11."""

ACCENT = "#0f6cbd"
DANGER = "#c42b1c"
OK = "#0f7b0f"
WARN = "#9d5d00"
MUTED = "#616161"

STYLESHEET = f"""
QWidget {{ font-family: 'Segoe UI', sans-serif; font-size: 10pt; color: #1b1b1b; }}
QMainWindow, QWidget#page {{ background: #f7f7f7; }}
QListWidget#nav {{ background: #eeeeee; border: none; outline: 0; padding: 8px 4px; font-size: 10.5pt; }}
QListWidget#nav::item {{ padding: 9px 12px; border-radius: 6px; margin: 1px 4px; }}
QListWidget#nav::item:selected {{ background: #ffffff; color: {ACCENT}; font-weight: 600; }}
QLabel#title {{ font-size: 17pt; font-weight: 600; }}
QLabel#subtitle {{ color: {MUTED}; }}
QFrame#card {{ background: #ffffff; border: 1px solid #e3e3e3; border-radius: 8px; }}
QLabel#cardLabel {{ color: {MUTED}; font-size: 9pt; }}
QLabel#cardValue {{ font-size: 13pt; font-weight: 600; }}
QGroupBox {{ background: #ffffff; border: 1px solid #e3e3e3; border-radius: 8px;
             margin-top: 14px; padding: 10px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; }}
QPushButton {{ padding: 6px 14px; border: 1px solid #d1d1d1; border-radius: 5px; background: #ffffff; }}
QPushButton:hover {{ background: #f3f3f3; }}
QPushButton:disabled {{ color: #a0a0a0; }}
QPushButton#primary {{ background: {ACCENT}; color: white; border: 1px solid {ACCENT}; }}
QPushButton#primary:hover {{ background: #115ea3; }}
QPushButton#danger {{ background: {DANGER}; color: white; border: 1px solid {DANGER}; }}
QPushButton#activeMode {{ background: #fde7e9; color: {DANGER}; border: 1px solid {DANGER}; font-weight: 600; }}
QTableWidget {{ background: #ffffff; border: 1px solid #e3e3e3; border-radius: 6px; gridline-color: #f0f0f0; }}
QHeaderView::section {{ background: #fafafa; border: none; border-bottom: 1px solid #e3e3e3; padding: 6px; font-weight: 600; }}
QLabel#video {{ background: #1f1f1f; color: #c8c8c8; border-radius: 8px; }}
"""
