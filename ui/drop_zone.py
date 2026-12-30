"""Drag-and-drop zone and direct file-path input bar."""

from __future__ import annotations

from pathlib import Path
from typing import List

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class DropZoneWidget(QFrame):
    """Dark drag & drop hero / compact drop strip with file picker and manual path entry."""

    files_requested = Signal(list)  # list[Path]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setProperty("dragActive", False)
        self._compact = False

        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(20, 18, 20, 16)
        self._root_layout.setSpacing(10)

        # Hero content (centered when empty, compact row when files exist)
        self._hero_box = QWidget(self)
        hero_layout = QVBoxLayout(self._hero_box)
        hero_layout.setContentsMargins(0, 10, 0, 8)
        hero_layout.setSpacing(6)
        hero_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._icon_lbl = QLabel("⇪")
        self._icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_lbl.setStyleSheet("font-size: 36px; color: #818CF8; font-weight: 700;")

        self._title_lbl = QLabel("Перетащите файлы или папки сюда")
        self._title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title_lbl.setStyleSheet("font-size: 16px; font-weight: 700; color: #F8FAFC;")

        self._hint_lbl = QLabel(
            "Видео • Аудио • Изображения (WEBP, AVIF, HEIC, SVG, NEF, TIFF, PSD…) • PDF ↔ DOCX • Таблицы • Архивы • Шрифты"
        )
        self._hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint_lbl.setWordWrap(True)
        self._hint_lbl.setStyleSheet("font-size: 12px; color: #94A3B8;")

        hero_layout.addWidget(self._icon_lbl)
        hero_layout.addWidget(self._title_lbl)
        hero_layout.addWidget(self._hint_lbl)
        self._root_layout.addWidget(self._hero_box)

        # Compact hint (shown when files are already in queue)
        self._compact_lbl = QLabel("⇪  Перетащите сюда ещё файлы или укажите путь ниже")
        self._compact_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._compact_lbl.setStyleSheet("font-size: 12.5px; color: #94A3B8; font-weight: 600;")
        self._compact_lbl.hide()
        self._root_layout.addWidget(self._compact_lbl)

        # Path input + Add + Browse row
        input_row = QHBoxLayout()
        input_row.setSpacing(8)

        self.path_edit = QLineEdit(self)
        self.path_edit.setPlaceholderText('Вставьте путь к файлу (например, "C:\\Users\\...\\video.mp4") и нажмите Enter…')
        self.path_edit.returnPressed.connect(self._on_add_path)

        self.add_btn = QPushButton("Добавить", self)
        self.add_btn.clicked.connect(self._on_add_path)

        self.browse_btn = QPushButton("Выбрать файлы…", self)
        self.browse_btn.setObjectName("PrimaryBtn")
        self.browse_btn.clicked.connect(self._on_browse)

        input_row.addWidget(self.path_edit, 1)
        input_row.addWidget(self.add_btn)
        input_row.addWidget(self.browse_btn)
        self._root_layout.addLayout(input_row)

    def set_compact(self, compact: bool) -> None:
        if self._compact == compact:
            return
        self._compact = compact
        self._hero_box.setVisible(not compact)
        self._compact_lbl.setVisible(compact)
        if compact:
            self._root_layout.setContentsMargins(14, 10, 14, 10)
            self.setMinimumHeight(0)
        else:
            self._root_layout.setContentsMargins(24, 28, 24, 22)
            self.setMinimumHeight(280)

    def set_drag_active(self, active: bool) -> None:
        if self.property("dragActive") != active:
            self.setProperty("dragActive", active)
            self.style().unpolish(self)
            self.style().polish(self)

    def _on_add_path(self) -> None:
        raw = self.path_edit.text().strip()
        if not raw:
            return
        # Support multiple paths separated by newlines or semicolons, strip Windows quotes
        paths: List[Path] = []
        for token in raw.replace("\r\n", "\n").replace(";", "\n").splitlines():
            cleaned = token.strip().strip('"').strip("'")
            if cleaned:
                paths.append(Path(cleaned))
        if paths:
            self.files_requested.emit(paths)
            self.path_edit.clear()

    def _on_browse(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Выберите файлы для конвертации",
            "",
            "Все файлы (*.*)",
        )
        if files:
            self.files_requested.emit([Path(f) for f in files])
