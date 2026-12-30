"""Per-file queue card widget with tile format picker, MB-limit compression controls, and reliable progress bar."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from converter.formats import DetectedFile, supports_size_limit
from converter.utils import format_file_size, reveal_in_explorer

from .format_picker import FormatPickerButton


class ElidedLabel(QLabel):
    """Single-line label that cleanly elides overflowing text with '…'."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._full_text = text
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(80)

    def setText(self, text: str) -> None:  # noqa: N802
        self._full_text = text
        self._update_elided()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_elided()

    def _update_elided(self) -> None:
        fm = QFontMetrics(self.font())
        elided = fm.elidedText(self._full_text, Qt.TextElideMode.ElideMiddle, max(40, self.width() - 4))
        super().setText(elided)


class FileRowWidget(QFrame):
    """Card representing one file in the conversion queue."""

    remove_requested = Signal(object)   # self
    convert_requested = Signal(object)  # self

    def __init__(self, detected: DetectedFile, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.detected = detected
        self.cancel_event = threading.Event()
        self.output_path: Optional[Path] = None
        self.state: str = "idle"  # idle | queued | running | done | error | cancelled
        self.job_id: int = 0
        self._syncing_slider = False

        self.setObjectName("FileRowCard")
        self.setProperty("state", "idle")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 11, 14, 11)
        outer.setSpacing(8)

        # --- Top row: badges + filename + arrow + Convertio tile format picker + action buttons ---
        top_row = QHBoxLayout()
        top_row.setSpacing(9)

        cat = detected.category_info
        self.cat_badge = QLabel(cat.label_ru, self)
        self.cat_badge.setStyleSheet(
            f"background-color: {cat.badge_bg}; color: {cat.badge_fg}; "
            "border-radius: 6px; padding: 3px 8px; font-size: 11px; font-weight: 700;"
        )
        self.cat_badge.setFixedHeight(24)

        ext_text = f".{detected.ext.upper()}" if detected.ext != "?" else "???"
        self.ext_badge = QLabel(ext_text, self)
        self.ext_badge.setStyleSheet(
            "background-color: #1E293B; color: #F8FAFC; border: 1px solid #334155; "
            "border-radius: 6px; padding: 2px 8px; font-size: 11px; font-weight: 700;"
        )
        self.ext_badge.setFixedHeight(24)

        # Name + size container
        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(1)

        self.name_lbl = ElidedLabel(detected.path.name, self)
        self.name_lbl.setStyleSheet("font-size: 13.5px; font-weight: 600; color: #F8FAFC;")
        self.name_lbl.setToolTip(str(detected.path))

        magic_note = " • определено по заголовку" if detected.detected_by_magic else ""
        meta_text = f"{format_file_size(detected.size_bytes)} • {detected.path.parent.name or str(detected.path.parent)}{magic_note}"
        self.meta_lbl = ElidedLabel(meta_text, self)
        self.meta_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
        self.meta_lbl.setToolTip(str(detected.path))

        info_col.addWidget(self.name_lbl)
        info_col.addWidget(self.meta_lbl)

        arrow_lbl = QLabel("→", self)
        arrow_lbl.setStyleSheet("font-size: 16px; font-weight: 700; color: #818CF8; padding: 0 2px;")

        # Convertio-style searchable format tile picker button
        self.format_picker = FormatPickerButton(
            targets=detected.available_targets,
            source_category=detected.category,
            default_ext=detected.default_target,
            parent=self,
        )
        self.format_picker.format_changed.connect(self._on_target_changed)

        # Action buttons
        self.action_btn = QPushButton("▶", self)
        self.action_btn.setObjectName("IconBtn")
        self.action_btn.setToolTip("Конвертировать этот файл")
        self.action_btn.clicked.connect(self._on_action_clicked)

        self.open_btn = QPushButton("📂", self)
        self.open_btn.setObjectName("IconBtn")
        self.open_btn.setToolTip("Показать готовый файл в проводнике")
        self.open_btn.clicked.connect(self._on_open_output)
        self.open_btn.hide()

        self.remove_btn = QPushButton("✕", self)
        self.remove_btn.setObjectName("DangerIconBtn")
        self.remove_btn.setToolTip("Удалить из списка")
        self.remove_btn.clicked.connect(self._on_remove_clicked)

        top_row.addWidget(self.cat_badge)
        top_row.addWidget(self.ext_badge)
        top_row.addLayout(info_col, 1)
        top_row.addWidget(arrow_lbl)
        top_row.addWidget(self.format_picker)
        top_row.addWidget(self.open_btn)
        top_row.addWidget(self.action_btn)
        top_row.addWidget(self.remove_btn)
        outer.addLayout(top_row)

        # --- Middle optional row: Smart MB-limit compression controls (for photos, videos, lossy audio) ---
        self.compress_bar = QWidget(self)
        self.compress_bar.setStyleSheet("background: transparent;")
        comp_layout = QHBoxLayout(self.compress_bar)
        comp_layout.setContentsMargins(2, 0, 2, 0)
        comp_layout.setSpacing(10)

        self.chk_compress = QCheckBox("Сжать до:", self.compress_bar)
        self.chk_compress.setStyleSheet("font-size: 12px; color: #CBD5E1; font-weight: 600;")
        self.chk_compress.setToolTip("Сжать фото или видео до указанного лимита в МБ с минимальной потерей качества")
        self.chk_compress.toggled.connect(self._on_compress_toggled)

        # Calibrate smart range based on original file size
        orig_mb = max(0.05, detected.size_bytes / (1024.0 * 1024.0))
        slider_max_mb = max(2.0, round(orig_mb, 2))
        default_mb = round(max(0.1, min(slider_max_mb * 0.9, orig_mb * 0.4)), 2)
        if orig_mb >= 4.0 and detected.category == "image":
            default_mb = min(2.0, round(orig_mb * 0.5, 2))
        elif orig_mb < 0.2:
            default_mb = round(max(0.05, orig_mb * 0.6), 2)

        self._slider_min_mb = 0.05
        self._slider_max_mb = slider_max_mb

        self.compress_slider = QSlider(Qt.Orientation.Horizontal, self.compress_bar)
        self.compress_slider.setRange(0, 1000)
        self.compress_slider.setEnabled(False)
        self.compress_slider.valueChanged.connect(self._on_slider_changed)

        self.compress_spin = QDoubleSpinBox(self.compress_bar)
        self.compress_spin.setRange(0.05, 4096.0)
        self.compress_spin.setDecimals(2)
        self.compress_spin.setSingleStep(0.25 if orig_mb >= 2.0 else 0.05)
        self.compress_spin.setSuffix(" МБ")
        self.compress_spin.setFixedWidth(98)
        self.compress_spin.setEnabled(False)
        self.compress_spin.valueChanged.connect(self._on_spin_changed)

        self.compress_hint_lbl = QLabel("", self.compress_bar)
        self.compress_hint_lbl.setStyleSheet("font-size: 11px; color: #64748B;")

        comp_layout.addWidget(self.chk_compress)
        comp_layout.addWidget(self.compress_slider, 1)
        comp_layout.addWidget(self.compress_spin)
        comp_layout.addWidget(self.compress_hint_lbl)
        outer.addWidget(self.compress_bar)

        self.compress_spin.setValue(default_mb)
        self._sync_slider_from_spin(default_mb)
        self._refresh_compress_visibility()

        # --- Bottom row: real progress bar + status text ---
        prog_row = QHBoxLayout()
        prog_row.setSpacing(10)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setProperty("state", "idle")

        self.status_lbl = QLabel(self._idle_hint(), self)
        self.status_lbl.setStyleSheet("font-size: 11.5px; color: #94A3B8;")
        self.status_lbl.setMinimumWidth(210)
        self.status_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        prog_row.addWidget(self.progress_bar, 1)
        prog_row.addWidget(self.status_lbl)
        outer.addLayout(prog_row)

    def selected_target(self) -> str:
        return self.format_picker.current_format()

    def target_max_size_mb(self) -> Optional[float]:
        """Return target size limit in MB if compression is enabled & supported, else None."""
        if not self.compress_bar.isVisible() or not self.chk_compress.isChecked():
            return None
        return float(self.compress_spin.value())

    def _mb_to_slider(self, mb: float) -> int:
        span = max(0.01, self._slider_max_mb - self._slider_min_mb)
        frac = max(0.0, min(1.0, (mb - self._slider_min_mb) / span))
        return int(round(frac * 1000))

    def _slider_to_mb(self, val: int) -> float:
        span = max(0.01, self._slider_max_mb - self._slider_min_mb)
        return round(self._slider_min_mb + (val / 1000.0) * span, 2)

    def _sync_slider_from_spin(self, mb: float) -> None:
        self._syncing_slider = True
        try:
            self.compress_slider.setValue(self._mb_to_slider(mb))
        finally:
            self._syncing_slider = False

    def _on_slider_changed(self, val: int) -> None:
        if self._syncing_slider:
            return
        self._syncing_slider = True
        try:
            mb = self._slider_to_mb(val)
            self.compress_spin.setValue(mb)
        finally:
            self._syncing_slider = False
        self._update_compress_hint()
        if self.state in ("done", "error", "cancelled"):
            self.set_state("idle", 0, self._idle_hint())

    def _on_spin_changed(self, val: float) -> None:
        if not self._syncing_slider:
            self._sync_slider_from_spin(val)
        self._update_compress_hint()
        if self.state in ("done", "error", "cancelled"):
            self.set_state("idle", 0, self._idle_hint())

    def _on_compress_toggled(self, checked: bool) -> None:
        self.compress_slider.setEnabled(checked)
        self.compress_spin.setEnabled(checked)
        self._update_compress_hint()
        if self.state in ("idle", "done", "error", "cancelled"):
            self.set_state("idle", 0, self._idle_hint())

    def _update_compress_hint(self) -> None:
        orig_mb = self.detected.size_bytes / (1024.0 * 1024.0)
        if not self.chk_compress.isChecked():
            self.compress_hint_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
            self.compress_hint_lbl.setText("без ограничения размера")
            return
        tgt_mb = self.compress_spin.value()
        self.compress_hint_lbl.setStyleSheet("font-size: 11px; color: #38BDF8; font-weight: 600;")
        if orig_mb >= 0.05:
            self.compress_hint_lbl.setText(f"{orig_mb:.2f} МБ → ≤ {tgt_mb:.2f} МБ")
        else:
            self.compress_hint_lbl.setText(f"лимит ≤ {tgt_mb:.2f} МБ")

    def _refresh_compress_visibility(self) -> None:
        can_compress = supports_size_limit(self.detected.category, self.selected_target())
        self.compress_bar.setVisible(can_compress)
        if can_compress:
            self._update_compress_hint()

    def _idle_hint(self) -> str:
        limit = self.target_max_size_mb()
        if limit is not None:
            return f"Готов ({self.detected.ext} → {self.selected_target()}, ≤ {limit:g} МБ)"
        return f"Готов ({self.detected.ext} → {self.selected_target()})"

    def _on_target_changed(self, _ext: str) -> None:
        self._refresh_compress_visibility()
        if self.state in ("idle", "done", "error", "cancelled"):
            self.set_state("idle", 0, self._idle_hint())

    def _apply_style_state(self, st: str) -> None:
        self.setProperty("state", st)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

        self.progress_bar.setProperty("state", st)
        self.progress_bar.style().unpolish(self.progress_bar)
        self.progress_bar.style().polish(self.progress_bar)
        self.progress_bar.update()

    def _set_controls_enabled(self, enabled: bool) -> None:
        self.format_picker.setEnabled(enabled)
        self.chk_compress.setEnabled(enabled)
        comp_on = enabled and self.chk_compress.isChecked()
        self.compress_slider.setEnabled(comp_on)
        self.compress_spin.setEnabled(comp_on)

    def set_state(self, state: str, percent: int = 0, message: str = "", output_path: Optional[Path] = None) -> None:
        self.state = state
        self.progress_bar.setValue(max(0, min(100, percent)))
        self._apply_style_state(state)

        if output_path is not None:
            self.output_path = output_path

        if state == "idle":
            self._set_controls_enabled(True)
            self.action_btn.setText("▶")
            self.action_btn.setToolTip("Конвертировать этот файл")
            self.action_btn.setEnabled(True)
            self.open_btn.hide()
            self.status_lbl.setStyleSheet("font-size: 11.5px; color: #94A3B8;")
            self.status_lbl.setText(message or self._idle_hint())

        elif state == "queued":
            self._set_controls_enabled(False)
            self.action_btn.setText("■")
            self.action_btn.setToolTip("Отменить")
            self.open_btn.hide()
            self.status_lbl.setStyleSheet("font-size: 11.5px; color: #A5B4FC;")
            self.status_lbl.setText(message or "В очереди…")

        elif state == "running":
            self._set_controls_enabled(False)
            self.action_btn.setText("■")
            self.action_btn.setToolTip("Отменить конвертацию")
            self.open_btn.hide()
            self.status_lbl.setStyleSheet("font-size: 11.5px; color: #818CF8; font-weight: 600;")
            self.status_lbl.setText(message or f"{percent}%")

        elif state == "done":
            self._set_controls_enabled(True)
            self.action_btn.setText("↻")
            self.action_btn.setToolTip("Конвертировать снова")
            self.open_btn.setVisible(self.output_path is not None and self.output_path.exists())
            self.status_lbl.setStyleSheet("font-size: 11.5px; color: #34D399; font-weight: 600;")
            size_info = ""
            if self.output_path and self.output_path.is_file():
                try:
                    size_info = f" • {format_file_size(self.output_path.stat().st_size)}"
                except OSError:
                    pass
            elif self.output_path and self.output_path.is_dir():
                size_info = " • папка"
            self.status_lbl.setText(f"✓ {message or 'Готово'}{size_info}")
            if self.output_path:
                self.status_lbl.setToolTip(str(self.output_path))

        elif state == "error":
            self._set_controls_enabled(True)
            self.action_btn.setText("↻")
            self.action_btn.setToolTip("Повторить конвертацию")
            self.open_btn.hide()
            self.status_lbl.setStyleSheet("font-size: 11.5px; color: #F87171; font-weight: 600;")
            short = message.splitlines()[0][:65] if message else "Ошибка"
            self.status_lbl.setText(f"✕ {short}")
            self.status_lbl.setToolTip(message)

        elif state == "cancelled":
            self._set_controls_enabled(True)
            self.action_btn.setText("▶")
            self.action_btn.setToolTip("Запустить снова")
            self.open_btn.hide()
            self.status_lbl.setStyleSheet("font-size: 11.5px; color: #FBBF24;")
            self.status_lbl.setText("Отменено")

    def update_progress(self, percent: int, message: str) -> None:
        """Update running progress; never overwrite terminal states (done/error/cancelled)."""
        if self.state not in ("queued", "running"):
            return
        # Cap progress at 99% while running — only set_state('done') moves to 100% green
        clamped = max(1, min(99, percent))
        if self.state != "running":
            self.set_state("running", clamped, message)
        else:
            self.progress_bar.setValue(clamped)
            self.status_lbl.setText(message or f"{clamped}%")

    def _on_action_clicked(self) -> None:
        if self.state in ("running", "queued"):
            self.cancel_event.set()
            self.status_lbl.setText("Отмена…")
        else:
            self.cancel_event.clear()
            self.convert_requested.emit(self)

    def _on_open_output(self) -> None:
        if self.output_path and self.output_path.exists():
            reveal_in_explorer(self.output_path)

    def _on_remove_clicked(self) -> None:
        self.cancel_event.set()
        self.remove_requested.emit(self)
