"""Convertio-style searchable dark format tile picker popup + trigger button."""

from __future__ import annotations

from typing import List, Tuple

from PySide6.QtCore import QEvent, QPoint, Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from converter.formats import format_target_label, group_targets_for_picker


class _CategoryItem(QPushButton):
    """Left sidebar category button that activates on hover or click."""

    hovered = Signal(str)

    def __init__(self, name: str, count: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.category_name = name
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(36)

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 0, 8, 0)
        row.setSpacing(4)

        self._name_lbl = QLabel(name, self)
        self._name_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._arrow_lbl = QLabel("›", self)
        self._arrow_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._arrow_lbl.setStyleSheet("font-size: 16px; font-weight: 700;")

        row.addWidget(self._name_lbl, 1)
        row.addWidget(self._arrow_lbl)
        self.set_active(False)

    def set_active(self, active: bool) -> None:
        if active:
            self.setStyleSheet(
                "QPushButton { background-color: #1F293D; border: none; border-bottom: 1px solid #28334A; border-radius: 6px; text-align: left; }"
            )
            self._name_lbl.setStyleSheet("color: #F8FAFC; font-weight: 700; font-size: 12.5px; background: transparent;")
            self._arrow_lbl.setStyleSheet("color: #38BDF8; font-size: 16px; font-weight: 700; background: transparent;")
            self._arrow_lbl.show()
        else:
            self.setStyleSheet(
                "QPushButton { background-color: transparent; border: none; border-bottom: 1px solid #1E2534; border-radius: 0px; text-align: left; }"
                "QPushButton:hover { background-color: #1A2233; border-radius: 6px; }"
            )
            self._name_lbl.setStyleSheet("color: #94A3B8; font-weight: 500; font-size: 12.5px; background: transparent;")
            self._arrow_lbl.hide()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.hovered.emit(self.category_name)
        super().enterEvent(event)


class _FormatTile(QPushButton):
    """Dark rounded tile for a single target format (bright blue highlight on hover)."""

    tile_hovered = Signal(str)

    def __init__(self, ext: str, selected: bool, parent: QWidget | None = None) -> None:
        super().__init__(ext.upper(), parent)
        self.ext = ext
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(38)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(format_target_label(ext))

        if selected:
            self.setStyleSheet(
                "QPushButton {"
                "  background-color: #273452; color: #FFFFFF; border: 1.5px solid #38BDF8;"
                "  border-radius: 7px; font-size: 12.5px; font-weight: 700; padding: 4px 6px;"
                "}"
                "QPushButton:hover {"
                "  background-color: #0EA5E9; color: #FFFFFF; border-color: #38BDF8;"
                "}"
            )
        else:
            self.setStyleSheet(
                "QPushButton {"
                "  background-color: #232938; color: #E2E8F0; border: 1px solid #2E374D;"
                "  border-radius: 7px; font-size: 12.5px; font-weight: 700; padding: 4px 6px;"
                "}"
                "QPushButton:hover {"
                "  background-color: #0EA5E9; color: #FFFFFF; border-color: #38BDF8;"
                "}"
                "QPushButton:pressed {"
                "  background-color: #0284C7; color: #FFFFFF;"
                "}"
            )

    def enterEvent(self, event) -> None:  # noqa: N802
        self.tile_hovered.emit(self.ext)
        super().enterEvent(event)


class FormatPickerPopup(QFrame):
    """Floating dark popup with instant search, category filter sidebar, and 3-col tile grid."""

    format_selected = Signal(str)

    def __init__(
        self,
        targets: List[str],
        source_category: str,
        current_ext: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._targets = [t.lower() for t in targets]
        self._groups: List[Tuple[str, List[str]]] = group_targets_for_picker(self._targets, source_category)
        self._current_ext = current_ext.lower()
        self._active_group: str = self._find_group_for_ext(self._current_ext)
        self._cat_buttons: List[_CategoryItem] = []
        self._visible_exts: List[str] = []

        self.setFixedSize(486, 368)
        self.setStyleSheet(
            "FormatPickerPopup {"
            "  background-color: #141822;"
            "  border: 1px solid #334155;"
            "  border-radius: 12px;"
            "}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 10)
        root.setSpacing(10)

        # --- Top search bar ---
        search_frame = QFrame(self)
        search_frame.setStyleSheet(
            "QFrame { background-color: #0E121B; border: 1px solid #2B364D; border-radius: 8px; }"
        )
        search_row = QHBoxLayout(search_frame)
        search_row.setContentsMargins(10, 4, 8, 4)
        search_row.setSpacing(6)

        search_icon = QLabel("🔍", search_frame)
        search_icon.setStyleSheet("color: #64748B; font-size: 13px; border: none; background: transparent;")

        self.search_edit = QLineEdit(search_frame)
        self.search_edit.setPlaceholderText("Поиск формата (svg, avif, tiff, mp3, docx…)…")
        self.search_edit.setStyleSheet(
            "QLineEdit { background: transparent; border: none; color: #F8FAFC; font-size: 13px; padding: 3px 2px; }"
        )
        self.search_edit.textChanged.connect(self._on_search_changed)
        self.search_edit.returnPressed.connect(self._on_search_enter)

        search_row.addWidget(search_icon)
        search_row.addWidget(self.search_edit, 1)
        root.addWidget(search_frame)

        # Divider
        div = QFrame(self)
        div.setFrameShape(QFrame.Shape.HLine)
        div.setStyleSheet("background-color: #232C3F; max-height: 1px; border: none;")
        root.addWidget(div)

        # --- Body: left category sidebar + right tile grid ---
        body = QHBoxLayout()
        body.setSpacing(10)

        # Left sidebar
        sidebar_scroll = QScrollArea(self)
        sidebar_scroll.setWidgetResizable(True)
        sidebar_scroll.setFixedWidth(148)
        sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sidebar_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        sidebar_widget = QWidget(sidebar_scroll)
        sidebar_widget.setStyleSheet("background: transparent;")
        sidebar_layout = QVBoxLayout(sidebar_widget)
        sidebar_layout.setContentsMargins(0, 0, 4, 0)
        sidebar_layout.setSpacing(2)

        # Add "Все" option when more than 1 category exists
        sidebar_entries: List[Tuple[str, int]] = []
        if len(self._groups) > 1:
            sidebar_entries.append(("Все", len(self._targets)))
        for grp_name, items in self._groups:
            sidebar_entries.append((grp_name, len(items)))

        for grp_name, cnt in sidebar_entries:
            btn = _CategoryItem(grp_name, cnt, sidebar_widget)
            btn.clicked.connect(lambda _=False, g=grp_name: self._select_group(g))
            btn.hovered.connect(self._on_group_hovered)
            sidebar_layout.addWidget(btn)
            self._cat_buttons.append(btn)

        sidebar_layout.addStretch(1)
        sidebar_scroll.setWidget(sidebar_widget)
        body.addWidget(sidebar_scroll)

        # Vertical divider
        vdiv = QFrame(self)
        vdiv.setFrameShape(QFrame.Shape.VLine)
        vdiv.setStyleSheet("background-color: #232C3F; max-width: 1px; border: none;")
        body.addWidget(vdiv)

        # Right tile grid inside scroll area
        self.grid_scroll = QScrollArea(self)
        self.grid_scroll.setWidgetResizable(True)
        self.grid_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.grid_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        self.grid_container = QWidget(self.grid_scroll)
        self.grid_container.setStyleSheet("background: transparent;")
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(2, 2, 6, 4)
        self.grid_layout.setSpacing(8)
        self.grid_scroll.setWidget(self.grid_container)
        body.addWidget(self.grid_scroll, 1)

        root.addLayout(body, 1)

        # --- Footer description bar ---
        self.footer_lbl = QLabel(format_target_label(self._current_ext), self)
        self.footer_lbl.setStyleSheet(
            "background-color: #0E121B; color: #94A3B8; border: 1px solid #222B3E; "
            "border-radius: 6px; padding: 4px 10px; font-size: 11.5px;"
        )
        root.addWidget(self.footer_lbl)

        self._select_group(self._active_group)

    def _find_group_for_ext(self, ext: str) -> str:
        for grp_name, items in self._groups:
            if ext in items:
                return grp_name
        return self._groups[0][0] if self._groups else "Все"

    def _on_group_hovered(self, grp_name: str) -> None:
        if not self.search_edit.text().strip():
            self._select_group(grp_name)

    def _select_group(self, grp_name: str) -> None:
        self._active_group = grp_name
        for btn in self._cat_buttons:
            btn.set_active(btn.category_name == grp_name)
        if not self.search_edit.text().strip():
            if grp_name == "Все":
                exts = list(self._targets)
            else:
                exts = next((items for g, items in self._groups if g == grp_name), [])
            self._populate_tiles(exts)

    def _on_search_changed(self, text: str) -> None:
        query = text.strip().lower()
        if not query:
            self._select_group(self._active_group)
            return
        matched: List[str] = []
        for ext in self._targets:
            desc = format_target_label(ext).lower()
            if query in ext or query in desc:
                matched.append(ext)
        # Highlight "Все" while searching across categories
        for btn in self._cat_buttons:
            btn.set_active(btn.category_name == "Все")
        self._populate_tiles(matched)

    def _on_search_enter(self) -> None:
        if self._visible_exts:
            self._choose(self._visible_exts[0])

    def _populate_tiles(self, exts: List[str]) -> None:
        self._visible_exts = list(exts)
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        if not exts:
            empty = QLabel("Ничего не найдено", self.grid_container)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("color: #64748B; padding: 36px 8px; font-size: 13px;")
            self.grid_layout.addWidget(empty, 0, 0, 1, 3)
            return

        cols = 3
        for idx, ext in enumerate(exts):
            r, c = divmod(idx, cols)
            tile = _FormatTile(ext, selected=(ext == self._current_ext), parent=self.grid_container)
            tile.clicked.connect(lambda _=False, e=ext: self._choose(e))
            tile.tile_hovered.connect(lambda e: self.footer_lbl.setText(format_target_label(e)))
            self.grid_layout.addWidget(tile, r, c)

        # Push tiles cleanly to the top
        self.grid_layout.setRowStretch(len(exts) // cols + 1, 1)
        for c in range(cols):
            self.grid_layout.setColumnStretch(c, 1)

    def _choose(self, ext: str) -> None:
        self.format_selected.emit(ext)
        self.close()

    def show_below(self, anchor: QWidget) -> None:
        """Position popup cleanly below (or above if near bottom edge) the trigger button."""
        global_pos = anchor.mapToGlobal(QPoint(0, anchor.height() + 5))
        screen = QGuiApplication.screenAt(global_pos) or QGuiApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            x = min(global_pos.x(), avail.right() - self.width() - 8)
            x = max(avail.left() + 8, x)
            y = global_pos.y()
            if y + self.height() > avail.bottom() - 8:
                y = anchor.mapToGlobal(QPoint(0, 0)).y() - self.height() - 5
            y = max(avail.top() + 8, y)
            self.move(x, y)
        else:
            self.move(global_pos)

        self.show()
        self.search_edit.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)


class FormatPickerButton(QPushButton):
    """Compact sleek trigger button that opens the Convertio-style tile picker popup."""

    format_changed = Signal(str)

    def __init__(
        self,
        targets: List[str],
        source_category: str,
        default_ext: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._targets = [t.lower() for t in targets]
        self._source_category = source_category
        self._current_ext = default_ext.lower()
        self._popup: FormatPickerPopup | None = None

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(215)
        self.setMaximumWidth(260)
        self.setFixedHeight(34)
        self.setStyleSheet(
            "QPushButton {"
            "  background-color: #0F131D; color: #F8FAFC; border: 1px solid #2E3A54;"
            "  border-radius: 8px; padding: 4px 10px; text-align: left;"
            "}"
            "QPushButton:hover {"
            "  border-color: #38BDF8; background-color: #141B2B;"
            "}"
            "QPushButton:disabled {"
            "  background-color: #0C1018; color: #64748B; border-color: #1E2536;"
            "}"
        )

        row = QHBoxLayout(self)
        row.setContentsMargins(9, 0, 9, 0)
        row.setSpacing(7)

        self._ext_pill = QLabel("", self)
        self._ext_pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._ext_pill.setStyleSheet(
            "background-color: #1E293B; color: #38BDF8; border-radius: 5px; "
            "padding: 2px 7px; font-size: 11.5px; font-weight: 800;"
        )

        self._desc_lbl = QLabel("", self)
        self._desc_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._desc_lbl.setStyleSheet("color: #CBD5E1; font-size: 12px; font-weight: 500; background: transparent;")

        self._chev_lbl = QLabel("▾", self)
        self._chev_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._chev_lbl.setStyleSheet("color: #94A3B8; font-size: 12px; background: transparent;")

        row.addWidget(self._ext_pill)
        row.addWidget(self._desc_lbl, 1)
        row.addWidget(self._chev_lbl)

        self.clicked.connect(self._open_popup)
        self.set_format(self._current_ext, emit_signal=False)

    def current_format(self) -> str:
        return self._current_ext

    def set_format(self, ext: str, emit_signal: bool = True) -> None:
        ext_l = ext.lower()
        changed = ext_l != self._current_ext
        self._current_ext = ext_l
        self._ext_pill.setText(ext_l.upper())
        full = format_target_label(ext_l)
        short = full.split("—", 1)[1].strip() if "—" in full else full
        if len(short) > 18:
            short = short[:17].rstrip() + "…"
        self._desc_lbl.setText(short)
        self.setToolTip(f"{full}\nНажмите, чтобы выбрать другой формат")
        if emit_signal and changed:
            self.format_changed.emit(ext_l)

    def _open_popup(self) -> None:
        if not self.isEnabled():
            return
        popup = FormatPickerPopup(
            targets=self._targets,
            source_category=self._source_category,
            current_ext=self._current_ext,
            parent=self.window(),
        )
        popup.format_selected.connect(self.set_format)
        self._popup = popup
        popup.show_below(self)
