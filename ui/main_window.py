"""Main dark window for De Converter with drag-and-drop, output settings, and parallel worker queue."""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional, Set

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from converter.engine import ConversionCancelled, convert_file
from converter.formats import detect_file
from converter.utils import find_binary, get_desktop_dir, reveal_in_explorer

from .drop_zone import DropZoneWidget
from .file_row import FileRowWidget
from .icons import get_app_icon, render_app_pixmap


class WorkerSignals(QObject):
    progress = Signal(object, int, int, str)    # worker, job_id, percent, message
    finished = Signal(object, int, object)      # worker, job_id, Path
    cancelled = Signal(object, int)             # worker, job_id
    failed = Signal(object, int, str)           # worker, job_id, error


class ConversionWorker(QRunnable):
    """Background worker executing one file conversion (retained until GUI completion slot runs)."""

    def __init__(
        self,
        row: FileRowWidget,
        job_id: int,
        target_ext: str,
        output_dir: Path,
        max_size_mb: Optional[float] = None,
    ) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.row = row
        self.job_id = job_id
        self.target_ext = target_ext
        self.output_dir = output_dir
        self.max_size_mb = max_size_mb
        self.signals = WorkerSignals()

    def run(self) -> None:
        if self.row.cancel_event.is_set():
            self.signals.cancelled.emit(self, self.job_id)
            return
        try:
            out_path = convert_file(
                detected=self.row.detected,
                target_ext=self.target_ext,
                output_dir=self.output_dir,
                progress_cb=lambda pct, msg: self.signals.progress.emit(self, self.job_id, pct, msg),
                cancel_event=self.row.cancel_event,
                max_size_mb=self.max_size_mb,
            )
            self.signals.finished.emit(self, self.job_id, out_path)
        except ConversionCancelled:
            self.signals.cancelled.emit(self, self.job_id)
        except Exception as exc:
            self.signals.failed.emit(self, self.job_id, str(exc))


class MainWindow(QMainWindow):
    """De Converter primary dark desktop window."""

    def __init__(self, initial_files: Optional[List[Path]] = None) -> None:
        super().__init__()
        self.setWindowTitle("De Converter — Умный конвертер файлов")
        self.setWindowIcon(get_app_icon())
        self.resize(1020, 700)
        self.setMinimumSize(840, 540)
        self.setAcceptDrops(True)

        self._desktop_dir = get_desktop_dir()
        self._rows: List[FileRowWidget] = []
        self._running_workers: Set[ConversionWorker] = set()
        self._thread_pool = QThreadPool.globalInstance()
        self._thread_pool.setMaxThreadCount(max(2, min(4, os.cpu_count() or 2)))

        self._build_ui()
        self._setup_shortcuts()
        self._apply_windows_dark_titlebar()

        if initial_files:
            self.add_paths(initial_files)

    def _apply_windows_dark_titlebar(self) -> None:
        """Enable Windows 10/11 native dark title bar via DWM."""
        import ctypes
        import sys

        if sys.platform != "win32":
            return
        try:
            hwnd = int(self.winId())
            value = ctypes.c_int(1)
            # DWMWA_USE_IMMERSIVE_DARK_MODE (20 on Win11/Win10 2004+, 19 on older Win10)
            for attr in (20, 19):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
                )
        except Exception:
            pass

    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("RootWidget")
        self.setCentralWidget(root)

        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(20, 16, 20, 16)
        main_layout.setSpacing(12)

        # --- 1. Header ---
        header = QHBoxLayout()
        header.setSpacing(12)

        logo_lbl = QLabel(self)
        logo_lbl.setPixmap(render_app_pixmap(40))
        logo_lbl.setFixedSize(40, 40)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(1)

        title_lbl = QLabel("De Converter", self)
        title_lbl.setObjectName("AppTitle")
        sub_lbl = QLabel("Умный офлайн-конвертер файлов • без интернета", self)
        sub_lbl.setObjectName("AppSubtitle")
        title_col.addWidget(title_lbl)
        title_col.addWidget(sub_lbl)

        ffmpeg_ok = bool(find_binary("ffmpeg"))
        self.ffmpeg_pill = QLabel("● FFmpeg готов" if ffmpeg_ok else "● FFmpeg не найден", self)
        self.ffmpeg_pill.setObjectName("StatusPillOk" if ffmpeg_ok else "StatusPillWarn")
        self.ffmpeg_pill.setToolTip(
            f"FFmpeg: {find_binary('ffmpeg')}" if ffmpeg_ok else "Установите FFmpeg для конвертации видео и аудио"
        )

        header.addWidget(logo_lbl)
        header.addLayout(title_col, 1)
        header.addWidget(self.ffmpeg_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        main_layout.addLayout(header)

        # --- 2. Output destination bar (top settings card) ---
        out_card = QFrame(self)
        out_card.setObjectName("OutputCard")
        out_vbox = QVBoxLayout(out_card)
        out_vbox.setContentsMargins(14, 10, 14, 10)
        out_vbox.setSpacing(7)

        out_top = QHBoxLayout()
        out_top.setSpacing(14)

        out_lbl = QLabel("Куда сохранять:", self)
        out_lbl.setStyleSheet("font-weight: 700; color: #CBD5E1;")

        self.chk_same_dir = QCheckBox("Рядом с оригиналом", self)
        self.chk_same_dir.setToolTip("По умолчанию файлы сохраняются на Рабочий стол. Включите галочку, чтобы сохранять рядом с исходным файлом.")
        self.chk_same_dir.toggled.connect(self._on_same_dir_toggled)

        self.chk_custom_dir = QCheckBox("Свой путь:", self)
        self.chk_custom_dir.toggled.connect(self._on_custom_dir_toggled)

        self.custom_dir_edit = QLineEdit(self)
        self.custom_dir_edit.setMinimumWidth(200)
        self.custom_dir_edit.setPlaceholderText("Выберите или вставьте папку…")
        self.custom_dir_edit.setEnabled(False)
        self.custom_dir_edit.textChanged.connect(self._update_output_summary)

        self.custom_dir_btn = QPushButton("Обзор…", self)
        self.custom_dir_btn.clicked.connect(self._on_choose_custom_dir)

        self.open_dest_btn = QPushButton("📂", self)
        self.open_dest_btn.setObjectName("IconBtn")
        self.open_dest_btn.setToolTip("Открыть текущую папку вывода")
        self.open_dest_btn.clicked.connect(self._on_open_dest_dir)

        out_top.addWidget(out_lbl)
        out_top.addWidget(self.chk_same_dir)
        out_top.addWidget(self.chk_custom_dir)
        out_top.addWidget(self.custom_dir_edit, 1)
        out_top.addWidget(self.custom_dir_btn)
        out_top.addWidget(self.open_dest_btn)
        out_vbox.addLayout(out_top)

        self.dest_summary_lbl = QLabel("", self)
        self.dest_summary_lbl.setStyleSheet("font-size: 11.5px; color: #818CF8;")
        out_vbox.addWidget(self.dest_summary_lbl)
        self._update_output_summary()

        main_layout.addWidget(out_card)

        # --- 3. Drop zone + manual path input ---
        self.drop_zone = DropZoneWidget(self)
        self.drop_zone.setMinimumHeight(300)
        self.drop_zone.files_requested.connect(self.add_paths)
        main_layout.addWidget(self.drop_zone, 1)

        # --- 4. Scrollable file queue ---
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.hide()

        self.queue_container = QWidget(self)
        self.queue_container.setStyleSheet("background: transparent;")
        self.queue_layout = QVBoxLayout(self.queue_container)
        self.queue_layout.setContentsMargins(0, 2, 4, 2)
        self.queue_layout.setSpacing(8)
        self.queue_layout.addStretch(1)

        self.scroll_area.setWidget(self.queue_container)
        main_layout.addWidget(self.scroll_area, 1)

        # --- 5. Bottom action bar ---
        bottom_bar = QHBoxLayout()
        bottom_bar.setSpacing(10)

        self.summary_lbl = QLabel("Добавьте файлы перетаскиванием или укажите путь", self)
        self.summary_lbl.setStyleSheet("color: #94A3B8; font-size: 12.5px;")

        self.clear_done_btn = QPushButton("Очистить готовые", self)
        self.clear_done_btn.clicked.connect(self._clear_done)
        self.clear_done_btn.setEnabled(False)

        self.clear_all_btn = QPushButton("Очистить всё", self)
        self.clear_all_btn.clicked.connect(self._clear_all)
        self.clear_all_btn.setEnabled(False)

        self.convert_all_btn = QPushButton("Конвертировать все", self)
        self.convert_all_btn.setObjectName("PrimaryBtn")
        self.convert_all_btn.clicked.connect(self._convert_all)
        self.convert_all_btn.setEnabled(False)

        bottom_bar.addWidget(self.summary_lbl, 1)
        bottom_bar.addWidget(self.clear_done_btn)
        bottom_bar.addWidget(self.clear_all_btn)
        bottom_bar.addWidget(self.convert_all_btn)
        main_layout.addLayout(bottom_bar)

    def _setup_shortcuts(self) -> None:
        paste_sc = QShortcut(QKeySequence.StandardKey.Paste, self)
        paste_sc.activated.connect(self._on_paste_shortcut)

    def _on_paste_shortcut(self) -> None:
        focused = QApplication.focusWidget()
        if isinstance(focused, QLineEdit):
            return
        cb = QApplication.clipboard()
        if not cb:
            return
        mime = cb.mimeData()
        if mime and mime.hasUrls():
            paths = [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile()]
            if paths:
                self.add_paths(paths)
                return
        text = cb.text().strip()
        if text:
            paths = []
            for line in text.splitlines():
                p = Path(line.strip().strip('"').strip("'"))
                if p.exists():
                    paths.append(p)
            if paths:
                self.add_paths(paths)

    # --- Output destination logic ---

    def _on_same_dir_toggled(self, checked: bool) -> None:
        if checked and self.chk_custom_dir.isChecked():
            self.chk_custom_dir.setChecked(False)
        self._update_output_summary()

    def _on_custom_dir_toggled(self, checked: bool) -> None:
        self.custom_dir_edit.setEnabled(checked)
        if checked and self.chk_same_dir.isChecked():
            self.chk_same_dir.setChecked(False)
        self._update_output_summary()

    def _on_choose_custom_dir(self) -> None:
        start_dir = self.custom_dir_edit.text().strip() or str(self._desktop_dir)
        folder = QFileDialog.getExistingDirectory(self, "Выберите папку для сохранения", start_dir)
        if folder:
            self.custom_dir_edit.setText(folder)
            self.chk_custom_dir.setChecked(True)
            self._update_output_summary()

    def _on_open_dest_dir(self) -> None:
        if self.chk_custom_dir.isChecked():
            custom = Path(self.custom_dir_edit.text().strip().strip('"'))
            if custom.exists():
                reveal_in_explorer(custom)
                return
        reveal_in_explorer(self._desktop_dir)

    def _update_output_summary(self) -> None:
        if self.chk_same_dir.isChecked():
            self.dest_summary_lbl.setText("↳ По умолчанию сейчас: сохранять рядом с каждым исходным файлом")
        elif self.chk_custom_dir.isChecked():
            raw = self.custom_dir_edit.text().strip().strip('"')
            if raw:
                self.dest_summary_lbl.setText(f"↳ Своя папка: {raw}")
            else:
                self.dest_summary_lbl.setText(
                    f"↳ Свой путь не указан — будет использован Рабочий стол ({self._desktop_dir})"
                )
        else:
            self.dest_summary_lbl.setText(f"↳ По умолчанию: Рабочий стол ({self._desktop_dir})")

    def resolve_output_dir(self, source_file: Path) -> Path:
        if self.chk_same_dir.isChecked():
            return source_file.parent
        if self.chk_custom_dir.isChecked():
            raw = self.custom_dir_edit.text().strip().strip('"')
            if raw:
                p = Path(raw)
                p.mkdir(parents=True, exist_ok=True)
                return p
        return self._desktop_dir

    # --- Drag & Drop ---

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.drop_zone.set_drag_active(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self.drop_zone.set_drag_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self.drop_zone.set_drag_active(False)
        urls = event.mimeData().urls()
        paths = [Path(u.toLocalFile()) for u in urls if u.isLocalFile()]
        if paths:
            self.add_paths(paths)
            event.acceptProposedAction()

    # --- Queue management ---

    def add_paths(self, paths: List[Path]) -> None:
        missing: List[str] = []
        expanded: List[Path] = []
        for p in paths:
            if p.is_file():
                expanded.append(p)
            elif p.is_dir():
                for child in sorted(p.iterdir()):
                    if child.is_file():
                        expanded.append(child)
            else:
                missing.append(str(p))

        existing_paths = {r.detected.path.resolve() for r in self._rows}
        added_any = False

        for file_path in expanded:
            resolved = file_path.resolve()
            if resolved in existing_paths:
                continue
            existing_paths.add(resolved)
            detected = detect_file(resolved)
            row = FileRowWidget(detected, self.queue_container)
            row.remove_requested.connect(self._remove_row)
            row.convert_requested.connect(self._start_row_conversion)
            # Insert before the bottom stretch
            self.queue_layout.insertWidget(self.queue_layout.count() - 1, row)
            self._rows.append(row)
            added_any = True

        if added_any:
            self._refresh_layout_state()

        if missing:
            QMessageBox.warning(
                self,
                "Файл не найден",
                "Не удалось найти следующие пути:\n" + "\n".join(missing[:6]),
            )

    def _remove_row(self, row: FileRowWidget) -> None:
        if row in self._rows:
            self._rows.remove(row)
        self.queue_layout.removeWidget(row)
        row.hide()
        row.setParent(None)
        row.deleteLater()
        self._refresh_layout_state()

    def _clear_done(self) -> None:
        for row in list(self._rows):
            if row.state == "done":
                self._remove_row(row)

    def _clear_all(self) -> None:
        for row in list(self._rows):
            row.cancel_event.set()
            self._remove_row(row)

    def _refresh_layout_state(self) -> None:
        has_files = len(self._rows) > 0
        self.drop_zone.set_compact(has_files)
        self.scroll_area.setVisible(has_files)
        # Let DropZone fill space when empty, and scroll_area fill space when populated
        root_layout = self.centralWidget().layout()
        if root_layout is not None:
            root_layout.setStretchFactor(self.drop_zone, 0 if has_files else 1)
            root_layout.setStretchFactor(self.scroll_area, 1 if has_files else 0)

        total = len(self._rows)
        done = sum(1 for r in self._rows if r.state == "done")
        running = sum(1 for r in self._rows if r.state in ("running", "queued"))
        pending = sum(1 for r in self._rows if r.state in ("idle", "error", "cancelled"))

        if total == 0:
            self.summary_lbl.setText("Добавьте файлы перетаскиванием или укажите путь")
        elif running > 0:
            self.summary_lbl.setText(f"Конвертация: в работе {running} из {total} • Готово: {done}")
        else:
            self.summary_lbl.setText(f"Файлов: {total} • Готово: {done}")

        self.clear_all_btn.setEnabled(total > 0)
        self.clear_done_btn.setEnabled(done > 0)
        self.convert_all_btn.setEnabled(pending > 0)
        if pending > 0:
            self.convert_all_btn.setText(f"Конвертировать все ({pending})")
        elif running > 0:
            self.convert_all_btn.setText("Идёт конвертация…")
        else:
            self.convert_all_btn.setText("Конвертировать все")

    # --- Execution ---

    def _convert_all(self) -> None:
        for row in self._rows:
            if row.state in ("idle", "error", "cancelled"):
                self._start_row_conversion(row)

    def _start_row_conversion(self, row: FileRowWidget) -> None:
        if row.state in ("running", "queued"):
            return
        row.cancel_event.clear()
        row.job_id += 1
        job_id = row.job_id
        target_ext = row.selected_target()
        max_size_mb = row.target_max_size_mb()
        try:
            out_dir = self.resolve_output_dir(row.detected.path)
        except Exception as exc:
            row.set_state("error", 0, f"Неверная папка вывода: {exc}")
            self._refresh_layout_state()
            return

        row.set_state("queued", 1, "Запуск…")
        worker = ConversionWorker(row, job_id, target_ext, out_dir, max_size_mb=max_size_mb)
        self._running_workers.add(worker)
        self._refresh_layout_state()

        worker.signals.progress.connect(self._on_worker_progress, Qt.ConnectionType.QueuedConnection)
        worker.signals.finished.connect(self._on_worker_finished, Qt.ConnectionType.QueuedConnection)
        worker.signals.cancelled.connect(self._on_worker_cancelled, Qt.ConnectionType.QueuedConnection)
        worker.signals.failed.connect(self._on_worker_failed, Qt.ConnectionType.QueuedConnection)
        self._thread_pool.start(worker)

    @Slot(object, int, int, str)
    def _on_worker_progress(self, worker: ConversionWorker, job_id: int, pct: int, msg: str) -> None:
        row = worker.row
        if row in self._rows and row.job_id == job_id:
            row.update_progress(pct, msg)

    @Slot(object, int, object)
    def _on_worker_finished(self, worker: ConversionWorker, job_id: int, out_path: Path) -> None:
        self._running_workers.discard(worker)
        row = worker.row
        if row in self._rows and row.job_id == job_id:
            row.set_state("done", 100, f"Готово → {out_path.name}", output_path=out_path)
        self._refresh_layout_state()

    @Slot(object, int)
    def _on_worker_cancelled(self, worker: ConversionWorker, job_id: int) -> None:
        self._running_workers.discard(worker)
        row = worker.row
        if row in self._rows and row.job_id == job_id:
            row.set_state("cancelled", 0, "Отменено")
        self._refresh_layout_state()

    @Slot(object, int, str)
    def _on_worker_failed(self, worker: ConversionWorker, job_id: int, err: str) -> None:
        self._running_workers.discard(worker)
        row = worker.row
        if row in self._rows and row.job_id == job_id:
            row.set_state("error", 0, err)
        self._refresh_layout_state()

    def closeEvent(self, event) -> None:
        for row in self._rows:
            row.cancel_event.set()
        self._thread_pool.waitForDone(3000)
        super().closeEvent(event)
