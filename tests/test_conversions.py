"""Automated offline end-to-end test suite for De Converter engines & smart defaults."""

from __future__ import annotations

import gzip
import struct
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

from PIL import Image

# Ensure project root is importable
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from converter.engine import convert_file
from converter.formats import detect_file, group_targets_for_picker
from converter.utils import find_binary


def _make_sample_mp4(path: Path) -> None:
    ffmpeg = find_binary("ffmpeg")
    assert ffmpeg, "FFmpeg is required for media tests"
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=c=blue:s=160x120:d=1.5",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=1.5",
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        "-shortest",
        str(path),
    ]
    subprocess.run(cmd, check=True)


def _make_sample_wav(path: Path) -> None:
    ffmpeg = find_binary("ffmpeg")
    assert ffmpeg
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=523:duration=1.0",
        str(path),
    ]
    subprocess.run(cmd, check=True)


def _make_sample_nef(path: Path) -> None:
    """Create a minimal valid TIFF-EP/DNG Bayer RAW file saved with .NEF extension to test rawpy pipeline."""
    w, h = 64, 48
    raw_pixels = bytearray()
    for y in range(h):
        for x in range(w):
            val = 12000 if (y % 2 == 0 and x % 2 == 0) else (20000 if (y % 2 == 1 and x % 2 == 1) else 15000)
            raw_pixels += struct.pack("<H", val)

    make_bytes = b"NIKON CORPORATION\x00"
    model_bytes = b"NIKON D850\x00"
    dng_ver = bytes([1, 4, 0, 0])
    cfa_pat = bytes([0, 1, 1, 2])
    neutral_bytes = struct.pack("<IIIIII", 1, 1, 1, 1, 1, 1)
    cm_bytes = struct.pack(
        "<iiiiiiiiiiiiiiiiii",
        10000, 10000, 0, 10000, 0, 10000,
        0, 10000, 10000, 10000, 0, 10000,
        0, 10000, 0, 10000, 10000, 10000,
    )

    extra = bytearray()
    base_extra = 256

    def alloc(b: bytes) -> int:
        off = base_extra + len(extra)
        extra.extend(b)
        if len(extra) % 2:
            extra.append(0)
        return off

    make_off = alloc(make_bytes)
    model_off = alloc(model_bytes)
    neutral_off = alloc(neutral_bytes)
    cm_off = alloc(cm_bytes)
    strip_off = alloc(bytes(raw_pixels))

    ifd_items = [
        (254, 4, 1, struct.pack("<I", 0)),
        (256, 4, 1, struct.pack("<I", w)),
        (257, 4, 1, struct.pack("<I", h)),
        (258, 3, 1, struct.pack("<HH", 16, 0)),
        (259, 3, 1, struct.pack("<HH", 1, 0)),
        (262, 3, 1, struct.pack("<HH", 32803, 0)),
        (271, 2, len(make_bytes), struct.pack("<I", make_off)),
        (272, 2, len(model_bytes), struct.pack("<I", model_off)),
        (273, 4, 1, struct.pack("<I", strip_off)),
        (274, 3, 1, struct.pack("<HH", 1, 0)),
        (277, 3, 1, struct.pack("<HH", 1, 0)),
        (278, 4, 1, struct.pack("<I", h)),
        (279, 4, 1, struct.pack("<I", len(raw_pixels))),
        (33421, 3, 2, struct.pack("<HH", 2, 2)),
        (33422, 1, 4, cfa_pat),
        (50706, 1, 4, dng_ver),
        (50721, 10, 9, struct.pack("<I", cm_off)),
        (50728, 5, 3, struct.pack("<I", neutral_off)),
    ]
    ifd_items.sort(key=lambda x: x[0])

    buf = bytearray()
    buf += b"II" + struct.pack("<HI", 42, 8)
    buf += struct.pack("<H", len(ifd_items))
    for tag, typ, cnt, val in ifd_items:
        buf += struct.pack("<HHI", tag, typ, cnt) + val
    buf += struct.pack("<I", 0)
    buf += b"\x00" * (base_extra - len(buf))
    buf += extra
    path.write_bytes(bytes(buf))


def _make_sample_pdf(path: Path) -> None:
    from converter.documents import html_to_pdf_fitz

    html = (
        "<h1>Тестовый документ De Converter</h1>"
        "<p>Привет, мир! Это проверка офлайн-конвертации PDF в DOCX и изображения.</p>"
        "<table><tr><th>Формат</th><th>Статус</th></tr>"
        "<tr><td>PDF → DOCX</td><td>Работает</td></tr>"
        "<tr><td>AVIF / WEBP / TIFF</td><td>Работает</td></tr></table>"
    )
    html_to_pdf_fitz(html, path, title="Test PDF")


def run_all_tests() -> None:
    results = []
    with tempfile.TemporaryDirectory(prefix="deconv_test_") as tmp:
        src_dir = Path(tmp) / "src"
        out_dir = Path(tmp) / "out"
        src_dir.mkdir()
        out_dir.mkdir()

        def run_case(label: str, src_path: Path, target_ext: str | None = None, expected_default: str | None = None):
            det = detect_file(src_path)
            if expected_default is not None:
                assert det.default_target == expected_default, (
                    f"{label}: expected default '{expected_default}', got '{det.default_target}'"
                )
            tgt = target_ext or det.default_target
            progress_vals = []
            cancel = threading.Event()
            out = convert_file(
                detected=det,
                target_ext=tgt,
                output_dir=out_dir,
                progress_cb=lambda p, m: progress_vals.append(p),
                cancel_event=cancel,
            )
            assert out.exists(), f"{label}: output missing at {out}"
            if out.is_file():
                assert out.stat().st_size > 0, f"{label}: output file is empty"
            assert progress_vals and progress_vals[-1] == 100, f"{label}: did not reach 100% ({progress_vals})"
            results.append((label, f"{det.ext} → {tgt}", out.name, "OK"))
            return out

        # 1. Video mp4 -> mp3 (default!) + mp4 -> gif + mp4 -> webm
        sample_mp4 = src_dir / "sample_video.mp4"
        _make_sample_mp4(sample_mp4)
        run_case("MP4 default audio extraction", sample_mp4, expected_default="mp3")
        run_case("MP4 -> GIF", sample_mp4, target_ext="gif")
        run_case("MP4 -> MKV", sample_mp4, target_ext="mkv")

        # 2. Audio wav -> mp3 (default!) + wav -> flac + wav -> opus
        sample_wav = src_dir / "tone.wav"
        _make_sample_wav(sample_wav)
        mp3_out = run_case("WAV default -> MP3", sample_wav, expected_default="mp3")
        run_case("WAV -> FLAC", sample_wav, target_ext="flac")
        run_case("WAV -> OPUS", sample_wav, target_ext="opus")
        run_case("MP3 default -> WAV", mp3_out, expected_default="wav")

        # 3. Images: JPG -> PNG (default!), PNG -> WEBP, AVIF, HEIC, TIFF, ICO, TGA, BMP, PDF, SVG, EXR
        sample_jpg = src_dir / "photo.jpg"
        Image.new("RGB", (128, 96), color=(99, 102, 241)).save(sample_jpg, format="JPEG")
        png_out = run_case("JPG default -> PNG", sample_jpg, expected_default="png")
        webp_out = run_case("PNG -> WEBP", png_out, target_ext="webp")
        avif_out = run_case("PNG -> AVIF", png_out, target_ext="avif")
        heic_out = run_case("PNG -> HEIC", png_out, target_ext="heic")
        tiff_out = run_case("PNG -> TIFF", png_out, target_ext="tiff")
        run_case("PNG -> ICO", png_out, target_ext="ico")
        run_case("PNG -> TGA", png_out, target_ext="tga")
        run_case("PNG -> PDF", png_out, target_ext="pdf")
        run_case("PNG -> SVG", png_out, target_ext="svg")
        run_case("PNG -> EXR", png_out, target_ext="exr")
        # Exotic inputs back to PNG (default!)
        run_case("WEBP default -> PNG", webp_out, expected_default="png")
        run_case("AVIF default -> PNG", avif_out, expected_default="png")
        run_case("HEIC default -> PNG", heic_out, expected_default="png")
        run_case("TIFF default -> PNG", tiff_out, expected_default="png")

        # 3b. SVG & SVGZ (including Cyrillic filename, CSS styles, small icon scaling, and picker group)
        sample_svg = src_dir / "иконка_вектор.svg"
        sample_svg.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            '<style>.s{fill:#38bdf8;stroke:#0f172a;stroke-width:1.5;}</style>'
            '<circle class="s" cx="12" cy="12" r="9"/></svg>',
            encoding="utf-8",
        )
        svg_png = run_case("SVG default -> PNG", sample_svg, expected_default="png")
        with Image.open(svg_png) as im_svg:
            assert im_svg.width >= 256 and im_svg.height >= 256, f"Small SVG icon should upscale crisply, got {im_svg.size}"
        run_case("SVG -> JPG", sample_svg, target_ext="jpg")
        run_case("SVG -> WEBP", sample_svg, target_ext="webp")
        run_case("SVG -> ICO", sample_svg, target_ext="ico")

        sample_svgz = src_dir / "vector.svgz"
        sample_svgz.write_bytes(gzip.compress(sample_svg.read_bytes()))
        run_case("SVGZ default -> PNG", sample_svgz, expected_default="png")
        run_case("SVGZ -> SVG", sample_svgz, target_ext="svg")

        # Verify SVG is inside the "Изображение" group in the UI format picker
        jpg_det = detect_file(sample_jpg)
        picker_groups = dict(group_targets_for_picker(jpg_det.available_targets, jpg_det.category))
        assert "svg" in picker_groups.get("Изображение", []), "SVG must appear in Изображение picker group"

        # 3c. Nikon NEF RAW (uppercase .NEF + Cyrillic path -> PNG default, JPG, WEBP, SVG)
        sample_nef = src_dir / "Фото_Nikon.NEF"
        _make_sample_nef(sample_nef)
        nef_det = detect_file(sample_nef)
        assert nef_det.category == "image", f"NEF must be detected as image, got {nef_det.category}"
        nef_png = run_case("NEF default -> PNG", sample_nef, expected_default="png")
        with Image.open(nef_png) as im_nef:
            assert im_nef.size == (64, 48), f"Unexpected NEF output size: {im_nef.size}"
        run_case("NEF -> JPG", sample_nef, target_ext="jpg")
        run_case("NEF -> WEBP", sample_nef, target_ext="webp")
        run_case("NEF -> SVG", sample_nef, target_ext="svg")

        # 4. Documents: PDF -> DOCX (default!), PDF -> PNG, PDF -> TXT, DOCX -> PDF (default!), DOCX -> RTF, DOCX -> ODT, MD -> PDF
        sample_pdf = src_dir / "report.pdf"
        _make_sample_pdf(sample_pdf)
        docx_out = run_case("PDF default -> DOCX", sample_pdf, expected_default="docx")
        run_case("PDF -> PNG", sample_pdf, target_ext="png")
        run_case("PDF -> TIFF", sample_pdf, target_ext="tiff")
        run_case("PDF -> TXT", sample_pdf, target_ext="txt")
        run_case("DOCX default -> PDF", docx_out, expected_default="pdf")
        run_case("DOCX -> MD", docx_out, target_ext="md")
        run_case("DOCX -> RTF", docx_out, target_ext="rtf")
        odt_out = run_case("DOCX -> ODT", docx_out, target_ext="odt")
        run_case("ODT default -> DOCX", odt_out, expected_default="docx")

        sample_md = src_dir / "notes.md"
        sample_md.write_text("# Заголовок\n\nПривет из **Markdown**!\n\n- Пункт 1\n- Пункт 2\n", encoding="utf-8")
        run_case("MD default -> PDF", sample_md, expected_default="pdf")
        run_case("MD -> DOCX", sample_md, target_ext="docx")

        # 5. Spreadsheets & Data: CSV -> XLSX -> JSON -> YAML -> XML -> TOML -> PDF
        sample_csv = src_dir / "data.csv"
        sample_csv.write_text("Имя,Возраст,Город\nАнна,28,Москва\nИван,34,Казань\n", encoding="utf-8")
        xlsx_out = run_case("CSV default -> XLSX", sample_csv, expected_default="xlsx")
        json_out = run_case("XLSX -> JSON", xlsx_out, target_ext="json")
        yaml_out = run_case("JSON default -> YAML", json_out, expected_default="yaml")
        run_case("YAML -> XML", yaml_out, target_ext="xml")
        run_case("YAML -> TOML", yaml_out, target_ext="toml")
        run_case("XLSX -> PDF", xlsx_out, target_ext="pdf")

        # 6. Archives: ZIP -> 7Z -> TAR.GZ -> ZIP
        sample_zip = src_dir / "bundle.zip"
        with zipfile.ZipFile(sample_zip, "w") as zf:
            zf.writestr("hello.txt", "Привет архив!")
            zf.writestr("sub/a.txt", "Файл 2")
        arc_7z = run_case("ZIP default -> 7Z", sample_zip, expected_default="7z")
        arc_tgz = run_case("7Z -> TAR.GZ", arc_7z, target_ext="tar.gz")
        run_case("TAR.GZ default -> ZIP", arc_tgz, expected_default="zip")

        # 7. Fonts: Windows Arial TTF -> WOFF2 -> TTF
        arial = Path(r"C:\Windows\Fonts\arial.ttf")
        if arial.is_file():
            woff2_out = run_case("TTF default -> WOFF2", arial, expected_default="woff2")
            run_case("WOFF2 default -> TTF", woff2_out, expected_default="ttf")

    print(f"\nALL {len(results)} CONVERSION TESTS PASSED:")
    for label, pair, fname, status in results:
        print(f"  [{status}] {label:28s} | {pair:15s} -> {fname}")


if __name__ == "__main__":
    run_all_tests()
