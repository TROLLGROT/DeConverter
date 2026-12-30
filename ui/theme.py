"""Modern dark Qt StyleSheet (QSS) theme for De Converter."""

from __future__ import annotations

from converter.utils import get_app_root


def build_dark_qss() -> str:
    """Return dark QSS with resolved asset paths for checkmarks and dropdown arrows."""
    app_root = get_app_root()
    assets_candidates = [
        app_root / "assets",
        app_root / "_internal" / "assets",
    ]
    assets_dir = next((p for p in assets_candidates if p.is_dir()), app_root / "assets")
    check_icon = assets_dir / "check.png"
    chevron_icon = assets_dir / "chevron_down.png"
    if not check_icon.is_file() or not chevron_icon.is_file():
        try:
            from .icons import ensure_icon_files

            ensure_icon_files(assets_dir)
        except Exception:
            pass
    check_url = check_icon.as_posix()
    chevron_url = chevron_icon.as_posix()

    return DARK_QSS_TEMPLATE.replace("__CHECK_SVG__", check_url).replace("__CHEVRON_SVG__", chevron_url)


DARK_QSS_TEMPLATE = """
QMainWindow, QWidget#RootWidget {
    background-color: #0C0F16;
    color: #F1F5F9;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QLabel {
    color: #E2E8F0;
    background: transparent;
}

QLabel#AppTitle {
    font-size: 20px;
    font-weight: 700;
    color: #F8FAFC;
    letter-spacing: -0.3px;
}

QLabel#AppSubtitle {
    font-size: 12px;
    color: #94A3B8;
}

QLabel#StatusPillOk {
    background-color: #064E3B;
    color: #6EE7B7;
    border: 1px solid #047857;
    border-radius: 12px;
    padding: 4px 12px;
    font-size: 11.5px;
    font-weight: 600;
}

QLabel#StatusPillWarn {
    background-color: #78350F;
    color: #FCD34D;
    border: 1px solid #B45309;
    border-radius: 12px;
    padding: 4px 12px;
    font-size: 11.5px;
    font-weight: 600;
}

QFrame#Card, QFrame#OutputCard {
    background-color: #141925;
    border: 1px solid #232B3D;
    border-radius: 12px;
}

QFrame#FileRowCard {
    background-color: #141925;
    border: 1px solid #232B3D;
    border-radius: 11px;
}

QFrame#FileRowCard:hover {
    border-color: #36415C;
    background-color: #171D2B;
}

QFrame#FileRowCard[state="done"] {
    border-color: #065F46;
}

QFrame#FileRowCard[state="error"] {
    border-color: #7F1D1D;
}

QFrame#FileRowCard[state="running"] {
    border-color: #4F46E5;
}

QFrame#DropZone {
    background-color: #111622;
    border: 2px dashed #2E3A54;
    border-radius: 14px;
}

QFrame#DropZone[dragActive="true"] {
    background-color: #181F36;
    border: 2px dashed #6366F1;
}

QLineEdit {
    background-color: #0F131D;
    color: #F1F5F9;
    border: 1px solid #283248;
    border-radius: 8px;
    padding: 7px 11px;
    selection-background-color: #6366F1;
}

QLineEdit:focus {
    border: 1px solid #6366F1;
    background-color: #121726;
}

QLineEdit:disabled {
    color: #64748B;
    background-color: #0D1018;
    border-color: #1E2536;
}

QCheckBox {
    color: #E2E8F0;
    spacing: 7px;
    font-size: 13px;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1.5px solid #475569;
    background-color: #0F131D;
}

QCheckBox::indicator:hover {
    border-color: #818CF8;
}

QCheckBox::indicator:checked {
    background-color: #6366F1;
    border-color: #6366F1;
    image: url("__CHECK_SVG__");
}

QPushButton {
    background-color: #1E2538;
    color: #E2E8F0;
    border: 1px solid #2E3852;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #28324A;
    border-color: #475569;
}

QPushButton:pressed {
    background-color: #1A2030;
}

QPushButton:disabled {
    background-color: #131722;
    color: #475569;
    border-color: #1E2433;
}

QPushButton#PrimaryBtn {
    background-color: #6366F1;
    color: #FFFFFF;
    border: 1px solid #818CF8;
    border-radius: 9px;
    padding: 9px 20px;
    font-size: 13px;
    font-weight: 700;
}

QPushButton#PrimaryBtn:hover {
    background-color: #7477F7;
}

QPushButton#PrimaryBtn:pressed {
    background-color: #4F46E5;
}

QPushButton#PrimaryBtn:disabled {
    background-color: #272D45;
    color: #64748B;
    border-color: #2F3652;
}

QPushButton#IconBtn {
    background-color: #1A2133;
    border: 1px solid #2B354D;
    border-radius: 7px;
    padding: 4px 8px;
    min-width: 30px;
    min-height: 28px;
    font-size: 13px;
}

QPushButton#IconBtn:hover {
    background-color: #252E47;
    border-color: #6366F1;
}

QPushButton#DangerIconBtn {
    background-color: #1A2133;
    border: 1px solid #2B354D;
    border-radius: 7px;
    padding: 4px 8px;
    min-width: 30px;
    min-height: 28px;
    color: #94A3B8;
}

QPushButton#DangerIconBtn:hover {
    background-color: #3B1822;
    border-color: #EF4444;
    color: #FCA5A5;
}

QComboBox {
    background-color: #0F131D;
    color: #F8FAFC;
    border: 1px solid #2E3A54;
    border-radius: 8px;
    padding: 5px 10px;
    min-height: 26px;
    font-weight: 600;
}

QComboBox:hover {
    border-color: #6366F1;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 26px;
    border: none;
}

QComboBox::down-arrow {
    image: url("__CHEVRON_SVG__");
    width: 12px;
    height: 12px;
}

QComboBox QAbstractItemView {
    background-color: #141925;
    color: #F1F5F9;
    border: 1px solid #3B4866;
    border-radius: 8px;
    selection-background-color: #4F46E5;
    selection-color: #FFFFFF;
    outline: 0;
    padding: 4px;
}

QProgressBar {
    background-color: #0D111A;
    border: 1px solid #232B3D;
    border-radius: 5px;
    height: 10px;
    text-align: center;
    color: transparent;
}

QProgressBar::chunk {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366F1, stop:1 #8B5CF6);
    border-radius: 4px;
}

QProgressBar[state="done"]::chunk {
    background-color: #10B981;
}

QProgressBar[state="error"]::chunk {
    background-color: #EF4444;
}

QProgressBar[state="cancelled"]::chunk {
    background-color: #F59E0B;
}

QScrollArea {
    background: transparent;
    border: none;
}

QScrollBar:vertical {
    background: #0C0F16;
    width: 10px;
    margin: 2px;
    border-radius: 5px;
}

QScrollBar::handle:vertical {
    background: #2B354D;
    min-height: 30px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background: #475569;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QSlider::groove:horizontal {
    background: #0D111A;
    border: 1px solid #263047;
    height: 6px;
    border-radius: 3px;
}

QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366F1, stop:1 #38BDF8);
    border-radius: 3px;
}

QSlider::sub-page:horizontal:disabled {
    background: #283248;
}

QSlider::handle:horizontal {
    background: #F8FAFC;
    border: 2px solid #38BDF8;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 8px;
}

QSlider::handle:horizontal:hover {
    background: #FFFFFF;
    border-color: #818CF8;
}

QSlider::handle:horizontal:disabled {
    background: #475569;
    border-color: #334155;
}

QDoubleSpinBox {
    background-color: #0F131D;
    color: #F8FAFC;
    border: 1px solid #2E3A54;
    border-radius: 7px;
    padding: 3px 8px;
    font-size: 12px;
    font-weight: 600;
}

QDoubleSpinBox:focus {
    border-color: #38BDF8;
}

QDoubleSpinBox:disabled {
    color: #64748B;
    background-color: #0C1018;
    border-color: #1E2536;
}

QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    width: 16px;
    border: none;
    background: transparent;
}
"""
