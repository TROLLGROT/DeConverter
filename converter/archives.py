"""Archive converter supporting ZIP, 7Z, TAR, TAR.GZ, TAR.BZ2, TAR.XZ with real file-by-file progress."""

from __future__ import annotations

import shutil
import tarfile
import tempfile
import threading
import zipfile
from pathlib import Path
from typing import Callable, List

from .media import ConversionCancelled
from .utils import unique_output_path

ProgressCallback = Callable[[int, str], None]


def _extract_archive(src: Path, src_ext: str, dest_dir: Path, progress_cb: ProgressCallback) -> None:
    ext = src_ext.lower().lstrip(".")
    progress_cb(10, f"Распаковка {ext.upper()}…")

    if ext == "zip":
        with zipfile.ZipFile(src, "r") as zf:
            members = zf.infolist()
            total = max(1, len(members))
            for idx, m in enumerate(members):
                zf.extract(m, dest_dir)
                pct = 10 + int((idx + 1) / total * 35)
                progress_cb(pct, f"Распаковка {idx + 1}/{total}…")
    elif ext == "7z":
        import py7zr

        with py7zr.SevenZipFile(src, mode="r") as z:
            z.extractall(path=dest_dir)
        progress_cb(45, "Распаковано…")
    elif ext in ("tar", "tar.gz", "tgz", "tar.bz2", "tbz2", "tar.xz", "txz"):
        with tarfile.open(src, "r:*") as tf:
            members = tf.getmembers()
            total = max(1, len(members))
            for idx, m in enumerate(members):
                tf.extract(m, dest_dir, filter="data")
                pct = 10 + int((idx + 1) / total * 35)
                progress_cb(pct, f"Распаковка {idx + 1}/{total}…")
    else:
        # Unknown non-archive file being wrapped into an archive
        shutil.copy2(src, dest_dir / src.name)
        progress_cb(40, "Подготовка файла…")


def _pack_directory(
    src_dir: Path,
    dst: Path,
    target_ext: str,
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
) -> None:
    ext = target_ext.lower().lstrip(".")
    all_files: List[Path] = [p for p in src_dir.rglob("*") if p.is_file()]
    total = max(1, len(all_files))

    if ext == "zip":
        with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for idx, fpath in enumerate(all_files):
                if cancel_event.is_set():
                    raise ConversionCancelled("Конвертация отменена.")
                rel = fpath.relative_to(src_dir)
                zf.write(fpath, arcname=str(rel))
                pct = 45 + int((idx + 1) / total * 53)
                progress_cb(pct, f"Упаковка ZIP {idx + 1}/{total}…")

    elif ext == "7z":
        import py7zr

        progress_cb(55, "Сжатие в 7Z…")
        with py7zr.SevenZipFile(dst, mode="w") as z:
            for idx, fpath in enumerate(all_files):
                if cancel_event.is_set():
                    raise ConversionCancelled("Конвертация отменена.")
                rel = fpath.relative_to(src_dir)
                z.write(fpath, arcname=str(rel))
                pct = 55 + int((idx + 1) / total * 43)
                progress_cb(pct, f"Упаковка 7Z {idx + 1}/{total}…")

    elif ext in ("tar", "tar.gz", "tgz", "tar.bz2", "tbz2", "tar.xz", "txz"):
        mode_map = {
            "tar": "w",
            "tar.gz": "w:gz",
            "tgz": "w:gz",
            "tar.bz2": "w:bz2",
            "tbz2": "w:bz2",
            "tar.xz": "w:xz",
            "txz": "w:xz",
        }
        with tarfile.open(dst, mode_map[ext]) as tf:
            for idx, fpath in enumerate(all_files):
                if cancel_event.is_set():
                    raise ConversionCancelled("Конвертация отменена.")
                rel = fpath.relative_to(src_dir)
                tf.add(fpath, arcname=str(rel))
                pct = 45 + int((idx + 1) / total * 53)
                progress_cb(pct, f"Упаковка {ext.upper()} {idx + 1}/{total}…")
    else:
        raise RuntimeError(f"Неподдерживаемый целевой формат архива: {ext}")


def convert_archive(
    src: Path,
    src_ext: str,
    output_dir: Path,
    stem: str,
    target_ext: str,
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
) -> Path:
    """Repack an archive (or wrap any file) into target archive format."""
    dst = unique_output_path(output_dir, stem, target_ext)
    with tempfile.TemporaryDirectory(prefix="deconv_arc_") as tmp:
        tmp_dir = Path(tmp)
        _extract_archive(src, src_ext, tmp_dir, progress_cb)
        if cancel_event.is_set():
            raise ConversionCancelled("Конвертация отменена.")
        try:
            _pack_directory(tmp_dir, dst, target_ext, progress_cb, cancel_event)
        except Exception:
            if dst.exists():
                try:
                    dst.unlink()
                except OSError:
                    pass
            raise
    progress_cb(100, "Готово")
    return dst
