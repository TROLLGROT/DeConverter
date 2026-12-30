"""Programmatic high-res app icon generator (ICO + PNG + QIcon)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)


def render_app_pixmap(size: int = 256) -> QPixmap:
    """Render a crisp dark-indigo conversion badge icon."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)

    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    margin = size * 0.06
    rect = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    radius = size * 0.24

    # Background squircle gradient
    bg_grad = QLinearGradient(0, 0, size, size)
    bg_grad.setColorAt(0.0, QColor("#1E1B4B"))
    bg_grad.setColorAt(0.5, QColor("#4F46E5"))
    bg_grad.setColorAt(1.0, QColor("#7C3AED"))

    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    p.fillPath(path, bg_grad)

    # Subtle inner border highlight
    p.setPen(QPen(QColor(255, 255, 255, 45), max(1.5, size * 0.016)))
    p.drawPath(path)

    # Crisp double conversion arrows (⇄)
    stroke_w = max(2.0, size * 0.085)
    pen = QPen(QColor("#F8FAFC"), stroke_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)

    # Top arrow pointing right
    y1 = size * 0.38
    x_left = size * 0.24
    x_right = size * 0.72
    p.drawLine(QPointF(x_left, y1), QPointF(x_right, y1))

    head = size * 0.13
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#F8FAFC"))
    right_tri = QPolygonF([
        QPointF(x_right + head * 0.55, y1),
        QPointF(x_right - head * 0.55, y1 - head * 0.75),
        QPointF(x_right - head * 0.55, y1 + head * 0.75),
    ])
    p.drawPolygon(right_tri)

    # Bottom arrow pointing left (emerald-tinted accent)
    y2 = size * 0.62
    x_left2 = size * 0.28
    x_right2 = size * 0.76
    pen2 = QPen(QColor("#6EE7B7"), stroke_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen2)
    p.drawLine(QPointF(x_left2, y2), QPointF(x_right2, y2))

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#6EE7B7"))
    left_tri = QPolygonF([
        QPointF(x_left2 - head * 0.55, y2),
        QPointF(x_left2 + head * 0.55, y2 - head * 0.75),
        QPointF(x_left2 + head * 0.55, y2 + head * 0.75),
    ])
    p.drawPolygon(left_tri)

    p.end()
    return pix


def get_app_icon() -> QIcon:
    """Return a multi-resolution QIcon for window & taskbar."""
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(render_app_pixmap(sz))
    return icon


def ensure_icon_files(assets_dir: Path) -> Path:
    """Generate assets/app_icon.png and assets/app_icon.ico via Pillow if missing."""
    from PIL import Image, ImageDraw

    assets_dir.mkdir(parents=True, exist_ok=True)
    ico_path = assets_dir / "app_icon.ico"
    png_path = assets_dir / "app_icon.png"

    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Gradient squircle background
    for y in range(size):
        t = y / (size - 1)
        r = int(38 + (124 - 38) * t)
        g = int(34 + (58 - 34) * t)
        b = int(118 + (237 - 118) * t)
        draw.line([(0, y), (size, y)], fill=(r, g, b, 255))

    mask = Image.new("L", (size, size), 0)
    mdraw = ImageDraw.Draw(mask)
    m = 28
    mdraw.rounded_rectangle([m, m, size - m, size - m], radius=116, fill=255)
    bg = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bg.paste(img, (0, 0), mask)
    draw = ImageDraw.Draw(bg)

    # Subtle glossy border
    draw.rounded_rectangle([m, m, size - m, size - m], radius=116, outline=(255, 255, 255, 55), width=6)

    # Top arrow -> (white)
    y1 = 192
    draw.rounded_rectangle([120, y1 - 20, 355, y1 + 20], radius=20, fill=(248, 250, 252, 255))
    draw.polygon([(412, y1), (328, y1 - 58), (328, y1 + 58)], fill=(248, 250, 252, 255))

    # Bottom arrow <- (emerald)
    y2 = 320
    draw.rounded_rectangle([157, y2 - 20, 392, y2 + 20], radius=20, fill=(110, 231, 183, 255))
    draw.polygon([(100, y2), (184, y2 - 58), (184, y2 + 58)], fill=(110, 231, 183, 255))

    bg.save(png_path, format="PNG")
    bg.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )

    # Crisp 2x HiDPI checkmark PNG for dark checkboxes
    chk = Image.new("RGBA", (28, 28), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(chk)
    cdraw.line([(6, 14), (12, 20), (22, 8)], fill=(255, 255, 255, 255), width=4, joint="curve")
    chk.save(assets_dir / "check.png", format="PNG")

    # Crisp 2x HiDPI chevron-down PNG for dark comboboxes
    chv = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(chv)
    vdraw.line([(5, 9), (12, 16), (19, 9)], fill=(148, 163, 184, 255), width=3, joint="curve")
    chv.save(assets_dir / "chevron_down.png", format="PNG")

    return ico_path
