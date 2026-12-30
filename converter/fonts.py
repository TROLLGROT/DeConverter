"""Font converter supporting TTF, OTF, WOFF, and WOFF2 via fontTools + brotli."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from .media import ConversionCancelled
from .utils import unique_output_path

ProgressCallback = Callable[[int, str], None]


def convert_font(
    src: Path,
    output_dir: Path,
    stem: str,
    target_ext: str,
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
) -> Path:
    """Convert font files between TTF, OTF, WOFF, and WOFF2."""
    from fontTools.ttLib import TTFont

    ext = target_ext.lower().lstrip(".")
    progress_cb(15, "Чтение шрифта…")
    if cancel_event.is_set():
        raise ConversionCancelled("Конвертация отменена.")

    font = TTFont(str(src))
    try:
        progress_cb(50, f"Преобразование в {ext.upper()}…")
        dst = unique_output_path(output_dir, stem, ext)
        if ext == "woff":
            font.flavor = "woff"
        elif ext == "woff2":
            font.flavor = "woff2"
        else:
            font.flavor = None
        if cancel_event.is_set():
            raise ConversionCancelled("Конвертация отменена.")
        progress_cb(80, "Сохранение шрифта…")
        font.save(str(dst))
    finally:
        font.close()

    progress_cb(100, "Готово")
    return dst
