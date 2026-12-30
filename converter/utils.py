"""Utility helpers for paths, FFmpeg discovery, and formatting."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional


def get_app_root() -> Path:
    """Return the root directory of the app (works both in dev and PyInstaller)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_desktop_dir() -> Path:
    """Return the real Windows Desktop folder (handles OneDrive / redirected Desktop)."""
    if sys.platform == "win32":
        try:
            # SHGetKnownFolderPath for FOLDERID_Desktop ({B4BFCC3A-DB2C-424C-B029-7FE99A87C641})
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [
                    ("Data1", wintypes.DWORD),
                    ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD),
                    ("Data4", wintypes.BYTE * 8),
                ]

            desktop_guid = GUID(
                0xB4BFCC3A,
                0xDB2C,
                0x424C,
                (wintypes.BYTE * 8)(0xB0, 0x29, 0x7F, 0xE9, 0x9A, 0x87, 0xC6, 0x41),
            )
            path_ptr = ctypes.c_wchar_p()
            res = ctypes.windll.shell32.SHGetKnownFolderPath(
                ctypes.byref(desktop_guid), 0, None, ctypes.byref(path_ptr)
            )
            if res == 0 and path_ptr.value:
                desktop = Path(path_ptr.value)
                ctypes.windll.ole32.CoTaskMemFree(path_ptr)
                if desktop.exists():
                    return desktop
        except Exception:
            pass
    fallback = Path.home() / "Desktop"
    return fallback if fallback.exists() else Path.home()


def find_binary(name: str) -> Optional[str]:
    """Locate ffmpeg / ffprobe in local bin/, PATH, or common Windows install locations."""
    exe_name = f"{name}.exe" if sys.platform == "win32" and not name.endswith(".exe") else name

    # 1. Next to executable / project bin folder
    app_root = get_app_root()
    candidates = [
        app_root / "bin" / exe_name,
        app_root / exe_name,
        app_root / "_internal" / "bin" / exe_name,
    ]
    for cand in candidates:
        if cand.is_file():
            return str(cand)

    # 2. System PATH
    found = shutil.which(name) or shutil.which(exe_name)
    if found:
        return found

    # 3. Common Windows locations (WinGet, Chocolatey, Scoop, Program Files)
    if sys.platform == "win32":
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        user_profile = Path(os.environ.get("USERPROFILE", ""))
        extra_paths = [
            local_app / "Microsoft" / "WinGet" / "Links" / exe_name,
            user_profile / "scoop" / "shims" / exe_name,
            Path("C:/ProgramData/chocolatey/bin") / exe_name,
            Path("C:/ffmpeg/bin") / exe_name,
            Path("C:/Program Files/ffmpeg/bin") / exe_name,
        ]
        for p in extra_paths:
            if p.is_file():
                return str(p)

    return None


def get_subprocess_startupinfo():
    """Return Windows STARTUPINFO to hide console flashes from child processes."""
    if sys.platform == "win32":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0  # SW_HIDE
        return si
    return None


def get_subprocess_creationflags() -> int:
    """Return Windows CREATE_NO_WINDOW flag."""
    if sys.platform == "win32":
        return subprocess.CREATE_NO_WINDOW
    return 0


def split_compound_stem_and_ext(path: Path) -> tuple[str, str]:
    """Return (stem, ext_without_dot_lowercase), handling .tar.gz / .tar.bz2 / .tar.xz."""
    name = path.name
    lower = name.lower()
    for compound in (".tar.gz", ".tar.bz2", ".tar.xz"):
        if lower.endswith(compound):
            return name[: -len(compound)], compound[1:]
    suffix = path.suffix.lower().lstrip(".")
    return path.stem, suffix


def unique_output_path(output_dir: Path, stem: str, target_ext: str) -> Path:
    """Build a non-colliding output file path inside output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ext = target_ext.lstrip(".").lower()
    candidate = output_dir / f"{stem}.{ext}"
    if not candidate.exists():
        return candidate
    idx = 1
    while True:
        candidate = output_dir / f"{stem} ({idx}).{ext}"
        if not candidate.exists():
            return candidate
        idx += 1


def unique_output_dir(parent_dir: Path, base_name: str) -> Path:
    """Build a non-colliding directory path (e.g. for multi-page PDF -> PNG)."""
    parent_dir.mkdir(parents=True, exist_ok=True)
    candidate = parent_dir / base_name
    if not candidate.exists():
        return candidate
    idx = 1
    while True:
        candidate = parent_dir / f"{base_name} ({idx})"
        if not candidate.exists():
            return candidate
        idx += 1


def format_file_size(num_bytes: int) -> str:
    """Format byte size into human-readable Russian string."""
    if num_bytes < 1024:
        return f"{num_bytes} Б"
    for unit in ("КБ", "МБ", "ГБ", "ТБ"):
        num_bytes /= 1024.0
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}"
    return f"{num_bytes:.1f} ПБ"


def reveal_in_explorer(target: Path) -> None:
    """Open Windows Explorer and select the output file or folder."""
    if not target.exists():
        return
    if sys.platform == "win32":
        if target.is_file():
            subprocess.Popen(["explorer", f"/select,{str(target)}"])
        else:
            subprocess.Popen(["explorer", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target if target.is_dir() else target.parent)])
