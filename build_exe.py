"""Build script to compile De Converter into a standalone pinnable Windows .exe + shortcut."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from ui.icons import ensure_icon_files


def create_windows_shortcut(exe_path: Path, shortcut_path: Path, icon_path: Path) -> None:
    """Create a .lnk shortcut with icon so the user can launch or pin De Converter easily."""
    ps_script = f"""
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut('{str(shortcut_path)}')
$sc.TargetPath = '{str(exe_path)}'
$sc.WorkingDirectory = '{str(exe_path.parent)}'
$sc.IconLocation = '{str(icon_path)},0'
$sc.Description = 'De Converter — Умный офлайн-конвертер файлов'
$sc.Save()
"""
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        check=True,
    )


def main() -> int:
    root = Path(__file__).resolve().parent
    assets_dir = root / "assets"
    ico_path = ensure_icon_files(assets_dir)

    print(f"[1/3] Icon ready: {ico_path}")

    pyinstaller = root / ".venv" / "Scripts" / "pyinstaller.exe"
    if not pyinstaller.is_file():
        pyinstaller = Path(shutil.which("pyinstaller") or "pyinstaller")

    cmd = [
        str(pyinstaller),
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        "DeConverter",
        "--icon",
        str(ico_path),
        "--add-data",
        f"{assets_dir};assets",
        # Collect packages with dynamic plugins / data files
        "--collect-all",
        "pillow_heif",
        "--collect-all",
        "rawpy",
        "--collect-all",
        "resvg_py",
        "--collect-all",
        "pdf2docx",
        "--collect-all",
        "py7zr",
        "--collect-all",
        "odf",
        "--collect-submodules",
        "pymupdf",
        "--collect-submodules",
        "fitz",
        "--collect-submodules",
        "psd_tools",
        "--hidden-import",
        "PIL._tkinter_finder",
        "--hidden-import",
        "fontTools",
        "--hidden-import",
        "brotli",
        "--hidden-import",
        "striprtf.striprtf",
        "--hidden-import",
        "xmltodict",
        "--hidden-import",
        "tomli_w",
        "--hidden-import",
        "html2text",
        "--hidden-import",
        "xlrd",
        str(root / "main.py"),
    ]

    print("[2/3] Running PyInstaller…")
    res = subprocess.run(cmd, cwd=str(root))
    if res.returncode != 0:
        print("PyInstaller failed!", file=sys.stderr)
        return res.returncode

    exe_path = root / "dist" / "DeConverter" / "DeConverter.exe"
    if not exe_path.is_file():
        print(f"Expected EXE not found: {exe_path}", file=sys.stderr)
        return 1

    # Also copy assets icon next to exe
    shutil.copy2(ico_path, exe_path.parent / "app_icon.ico")

    shortcut_path = root / "De Converter.lnk"
    create_windows_shortcut(exe_path, shortcut_path, exe_path.parent / "app_icon.ico")
    print(f"[3/3] Build complete!\n  EXE: {exe_path}\n  Shortcut: {shortcut_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
