"""Main conversion dispatcher routing every detected file to the right offline engine."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable, Optional

from .archives import convert_archive
from .data_tables import convert_data_or_table
from .documents import convert_document
from .fonts import convert_font
from .formats import DetectedFile
from .images import convert_image
from .media import ConversionCancelled, convert_media

ProgressCallback = Callable[[int, str], None]

__all__ = ["convert_file", "ConversionCancelled"]


def convert_file(
    detected: DetectedFile,
    target_ext: str,
    output_dir: Path,
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
    max_size_mb: Optional[float] = None,
) -> Path:
    """Dispatch conversion based on detected category and target format."""
    if not detected.path.is_file():
        raise FileNotFoundError(f"Файл не найден: {detected.path}")

    cat = detected.category
    tgt = target_ext.lower().lstrip(".")

    if cat in ("video", "audio"):
        return convert_media(
            src=detected.path,
            output_dir=output_dir,
            stem=detected.stem,
            target_ext=tgt,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
            max_size_mb=max_size_mb,
        )

    if cat == "image":
        return convert_image(
            src=detected.path,
            src_ext=detected.ext,
            output_dir=output_dir,
            stem=detected.stem,
            target_ext=tgt,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
            max_size_mb=max_size_mb,
        )

    if cat in ("document", "ebook"):
        return convert_document(
            src=detected.path,
            src_ext=detected.ext,
            output_dir=output_dir,
            stem=detected.stem,
            target_ext=tgt,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )

    if cat in ("spreadsheet", "data"):
        return convert_data_or_table(
            src=detected.path,
            src_ext=detected.ext,
            category=cat,
            output_dir=output_dir,
            stem=detected.stem,
            target_ext=tgt,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )

    if cat == "archive":
        return convert_archive(
            src=detected.path,
            src_ext=detected.ext,
            output_dir=output_dir,
            stem=detected.stem,
            target_ext=tgt,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )

    if cat == "font":
        return convert_font(
            src=detected.path,
            output_dir=output_dir,
            stem=detected.stem,
            target_ext=tgt,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )

    # Unknown fallback: wrap in archive or read as text
    if tgt in ("zip", "7z", "tar", "tar.gz", "tar.bz2", "tar.xz"):
        return convert_archive(
            src=detected.path,
            src_ext=detected.ext,
            output_dir=output_dir,
            stem=detected.stem,
            target_ext=tgt,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )
    return convert_document(
        src=detected.path,
        src_ext="txt",
        output_dir=output_dir,
        stem=detected.stem,
        target_ext=tgt,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
    )
