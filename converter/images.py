"""Image converter supporting standard, vector (SVG), RAW (NEF, DNG, CR2, ARW…), and exotic formats."""

from __future__ import annotations

import base64
import gzip
import io
import math
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable, Optional, Tuple

from PIL import Image, ImageOps

from .formats import RAW_IMAGE_INPUTS
from .media import ConversionCancelled, convert_image_to_video
from .utils import (
    find_binary,
    get_subprocess_creationflags,
    get_subprocess_startupinfo,
    unique_output_path,
)

ProgressCallback = Callable[[int, str], None]

# Register HEIF / HEIC / AVIF support in Pillow if pillow-heif is installed
try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    if hasattr(pillow_heif, "register_avif_opener"):
        pillow_heif.register_avif_opener()
except Exception:
    pass


def _decode_with_ffmpeg(src: Path) -> Image.Image:
    """Fallback decoder using FFmpeg for exotic formats like EXR, HDR, QOI, etc."""
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(f"Не удалось открыть {src.name}: требуется FFmpeg для этого формата.")

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tmp_png = Path(tf.name)
    try:
        cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), str(tmp_png)]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            startupinfo=get_subprocess_startupinfo(),
            creationflags=get_subprocess_creationflags(),
        )
        if res.returncode != 0 or not tmp_png.exists():
            raise RuntimeError(f"FFmpeg не смог декодировать изображение: {res.stderr.strip()}")
        with Image.open(tmp_png) as im:
            im.load()
            return im.copy()
    finally:
        if tmp_png.exists():
            try:
                tmp_png.unlink()
            except OSError:
                pass


def _encode_with_ffmpeg(img: Image.Image, dst: Path) -> None:
    """Fallback encoder using FFmpeg for exotic outputs like EXR, HDR, DDS."""
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(f"Для сохранения в .{dst.suffix.lstrip('.')} требуется FFmpeg.")

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tmp_png = Path(tf.name)
    try:
        img.save(tmp_png, format="PNG")
        cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp_png), str(dst)]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            startupinfo=get_subprocess_startupinfo(),
            creationflags=get_subprocess_creationflags(),
        )
        if res.returncode != 0:
            raise RuntimeError(f"Ошибка кодирования {dst.suffix}: {res.stderr.strip()}")
    finally:
        if tmp_png.exists():
            try:
                tmp_png.unlink()
            except OSError:
                pass


def _decode_raw_image(src: Path) -> Image.Image:
    """Decode camera RAW formats (Nikon NEF, NRW, Canon CR2/CR3, Sony ARW, DNG, etc.) via LibRaw/rawpy."""
    import rawpy

    try:
        # Pass a Python file object so Cyrillic/Unicode Windows paths always work cleanly in LibRaw
        with src.open("rb") as f:
            with rawpy.imread(f) as raw:
                try:
                    rgb = raw.postprocess(
                        use_camera_wb=True,
                        no_auto_bright=False,
                        output_bps=8,
                    )
                    return Image.fromarray(rgb, mode="RGB")
                except Exception as post_err:
                    # Graceful fallback to embedded full-res preview thumbnail inside RAW (e.g. Nikon HE* NEF)
                    try:
                        thumb = raw.extract_thumb()
                        if thumb.format == rawpy.ThumbFormat.JPEG:
                            with Image.open(io.BytesIO(thumb.data)) as im:
                                im.load()
                                try:
                                    im = ImageOps.exif_transpose(im)
                                except Exception:
                                    pass
                                return im.copy()
                        if thumb.format == rawpy.ThumbFormat.BITMAP:
                            return Image.fromarray(thumb.data)
                    except Exception:
                        pass
                    raise post_err
    except Exception as exc:
        raise RuntimeError(f"Не удалось декодировать RAW-изображение {src.name}: {exc}") from exc


def _parse_svg_intrinsic_size(svg_text: str) -> Optional[Tuple[float, float]]:
    """Best-effort parse of <svg> width/height or viewBox in CSS px to pick crisp rasterization scale."""
    m = re.search(r"<svg\b[^>]*>", svg_text, flags=re.IGNORECASE | re.DOTALL)
    if not m:
        return None
    tag = m.group(0)

    def _num_attr(name: str) -> Optional[float]:
        am = re.search(rf'\b{name}\s*=\s*["\']\s*([0-9]+(?:\.[0-9]+)?)\s*(px|pt)?\s*["\']', tag, flags=re.IGNORECASE)
        if not am:
            return None
        val = float(am.group(1))
        if (am.group(2) or "").lower() == "pt":
            val *= 96.0 / 72.0
        return val if val > 0 else None

    w = _num_attr("width")
    h = _num_attr("height")
    if w and h:
        return w, h

    vb = re.search(r'\bviewBox\s*=\s*["\']\s*([\-0-9.eE+\s,]+)["\']', tag, flags=re.IGNORECASE)
    if vb:
        parts = [p for p in re.split(r"[\s,]+", vb.group(1).strip()) if p]
        if len(parts) == 4:
            try:
                vw, vh = float(parts[2]), float(parts[3])
                if vw > 0 and vh > 0:
                    return vw, vh
            except ValueError:
                pass
    return None


def _decode_svg_image(src: Path) -> Image.Image:
    """Rasterize SVG / SVGZ with resvg (full CSS/filter/gradient support) and PyMuPDF fallback."""
    raw_bytes = src.read_bytes()
    if raw_bytes.startswith(b"\x1f\x8b") or src.suffix.lower() == ".svgz":
        raw_bytes = gzip.decompress(raw_bytes)

    try:
        svg_text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        svg_text = raw_bytes.decode("latin-1", errors="replace")

    # Primary: resvg_py (spec-compliant Rust SVG renderer)
    try:
        import resvg_py

        render_kwargs: dict = {"svg_string": svg_text, "resources_dir": str(src.parent)}
        dims = _parse_svg_intrinsic_size(svg_text)
        if dims is not None:
            w, h = dims
            max_dim = max(w, h)
            if max_dim <= 128:
                if w >= h:
                    render_kwargs["width"] = 512
                else:
                    render_kwargs["height"] = 512
            elif max_dim <= 2400:
                render_kwargs["zoom"] = 2
            else:
                render_kwargs["zoom"] = 1
        else:
            render_kwargs["zoom"] = 2

        png_bytes = resvg_py.svg_to_bytes(**render_kwargs)
        with Image.open(io.BytesIO(png_bytes)) as im:
            im.load()
            return im.copy()
    except Exception:
        pass

    # Fallback: PyMuPDF SVG renderer
    import pymupdf as fitz

    doc = fitz.open(stream=svg_text.encode("utf-8"), filetype="svg")
    try:
        page = doc[0]
        rect = page.rect
        max_dim = max(rect.width, rect.height, 1.0)
        scale = 2.0
        if max_dim <= 128:
            scale = max(2.0, min(16.0, 512.0 / max_dim))
        elif max_dim > 2400:
            scale = 1.0
        mat = fitz.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat, alpha=True)
        return Image.frombytes("RGBA", (pix.width, pix.height), pix.samples)
    finally:
        doc.close()


def _load_image(src: Path, src_ext: str) -> Image.Image:
    """Open any supported raster/vector/RAW/PSD image as a Pillow Image."""
    ext = src_ext.lower().lstrip(".")

    if ext == "psd":
        from psd_tools import PSDImage

        psd = PSDImage.open(src)
        return psd.composite()

    if ext in ("svg", "svgz"):
        return _decode_svg_image(src)

    if ext in RAW_IMAGE_INPUTS:
        return _decode_raw_image(src)

    try:
        with Image.open(src) as im:
            im.load()
            # Respect EXIF orientation tags
            try:
                im = ImageOps.exif_transpose(im)
            except Exception:
                pass
            return im.copy()
    except Exception:
        # Try LibRaw/rawpy fallback (e.g., extensionless NEF sniffed as TIFF)
        try:
            return _decode_raw_image(src)
        except Exception:
            pass
        # Try FFmpeg fallback for EXR/HDR/QOI/exotic formats
        return _decode_with_ffmpeg(src)


def _flatten_alpha(img: Image.Image, bg=(255, 255, 255)) -> Image.Image:
    """Composite alpha channel over a solid background and return RGB."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (*bg, 255))
        return Image.alpha_composite(background, rgba).convert("RGB")
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def _encode_image_bytes(
    img: Image.Image,
    ext: str,
    quality: Optional[int] = None,
    quantize_png: bool = False,
) -> bytes:
    """Encode a Pillow image into in-memory bytes for size-targeted compression."""
    buf = io.BytesIO()
    q = 90 if quality is None else max(10, min(98, int(quality)))

    if ext in ("jpg", "jpeg"):
        _flatten_alpha(img).save(buf, format="JPEG", quality=q, optimize=True, progressive=True)
    elif ext == "webp":
        im = img if img.mode in ("RGB", "RGBA") else img.convert("RGBA")
        im.save(buf, format="WEBP", quality=q, method=6)
    elif ext == "avif":
        im = img if img.mode in ("RGB", "RGBA") else img.convert("RGBA")
        im.save(buf, format="AVIF", quality=q)
    elif ext in ("heic", "heif"):
        im = img if img.mode in ("RGB", "RGBA") else img.convert("RGBA")
        im.save(buf, format="HEIF", quality=q)
    elif ext == "png":
        im = img
        if quantize_png:
            if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                im = im.convert("RGBA").quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG)
            else:
                im = im.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG)
        elif im.mode not in ("RGB", "RGBA", "L", "LA", "P", "1"):
            im = im.convert("RGBA")
        im.save(buf, format="PNG", optimize=True, compress_level=9)
    elif ext in ("tiff", "tif"):
        im = img.convert("RGBA") if img.mode == "P" else img
        im.save(buf, format="TIFF", compression="tiff_deflate")
    elif ext == "gif":
        im = img.convert("RGBA").convert("P", palette=Image.ADAPTIVE, colors=256)
        im.save(buf, format="GIF", optimize=True)
    elif ext in ("bmp", "dib"):
        _flatten_alpha(img).save(buf, format="BMP")
    else:
        img.save(buf, format="PNG")
    return buf.getvalue()


def _compress_image_to_limit(
    img: Image.Image,
    ext: str,
    target_bytes: int,
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
) -> bytes:
    """Compress image to <= target_bytes while preserving maximum visual quality."""
    lossy_exts = {"jpg", "jpeg", "webp", "avif", "heic", "heif"}

    if ext in lossy_exts:
        progress_cb(50, "Подбор оптимального качества…")
        # 1. Try near-lossless quality at full resolution first
        best_data = _encode_image_bytes(img, ext, quality=94)
        if len(best_data) <= target_bytes:
            return best_data

        # 2. Binary search highest perceptual quality (54..93) without resizing
        lo, hi = 54, 93
        fitting_data: Optional[bytes] = None
        for step in range(7):
            if cancel_event.is_set():
                raise ConversionCancelled("Конвертация отменена.")
            mid = (lo + hi) // 2
            progress_cb(52 + step * 4, f"Сжатие (качество {mid}%)…")
            candidate = _encode_image_bytes(img, ext, quality=mid)
            if len(candidate) <= target_bytes:
                fitting_data = candidate
                lo = mid + 1
            else:
                hi = mid - 1
            if lo > hi:
                break

        if fitting_data is not None:
            return fitting_data

        # 3. Gently scale down resolution only if needed, keeping crisp quality (80%)
        cur_img = img
        cur_data = _encode_image_bytes(cur_img, ext, quality=80)
        for step in range(8):
            if cancel_event.is_set():
                raise ConversionCancelled("Конвертация отменена.")
            if len(cur_data) <= target_bytes:
                return cur_data
            ratio = math.sqrt(target_bytes / max(1, len(cur_data))) * 0.95
            scale = max(0.35, min(0.90, ratio))
            new_w = max(64, int(cur_img.width * scale))
            new_h = max(64, int(cur_img.height * scale))
            if new_w == cur_img.width and new_h == cur_img.height:
                break
            progress_cb(80 + step * 2, f"Масштабирование {new_w}×{new_h}…")
            cur_img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
            cur_data = _encode_image_bytes(cur_img, ext, quality=80)

        # Final quality fallback at reduced size if still slightly over
        if len(cur_data) > target_bytes:
            for q in (72, 62, 50, 40):
                cand = _encode_image_bytes(cur_img, ext, quality=q)
                cur_data = cand
                if len(cand) <= target_bytes:
                    break
        return cur_data

    # PNG / TIFF / BMP / GIF target compression
    progress_cb(50, f"Оптимизация {ext.upper()}…")
    data = _encode_image_bytes(img, ext, quantize_png=False)
    if len(data) <= target_bytes:
        return data

    use_quant = False
    if ext == "png":
        progress_cb(62, "Сжатие палитры PNG (без видимых потерь)…")
        q_data = _encode_image_bytes(img, ext, quantize_png=True)
        if len(q_data) < len(data):
            data = q_data
            use_quant = True
        if len(data) <= target_bytes:
            return data

    # Gentle downscale only if still larger than target_bytes
    cur_img = img
    for step in range(8):
        if cancel_event.is_set():
            raise ConversionCancelled("Конвертация отменена.")
        if len(data) <= target_bytes:
            return data
        ratio = math.sqrt(target_bytes / max(1, len(data))) * 0.94
        scale = max(0.35, min(0.90, ratio))
        new_w = max(64, int(cur_img.width * scale))
        new_h = max(64, int(cur_img.height * scale))
        if new_w == cur_img.width and new_h == cur_img.height:
            break
        progress_cb(68 + step * 3, f"Сжатие {new_w}×{new_h}…")
        cur_img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        data = _encode_image_bytes(cur_img, ext, quantize_png=use_quant)

    return data


def convert_image(
    src: Path,
    src_ext: str,
    output_dir: Path,
    stem: str,
    target_ext: str,
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
    max_size_mb: Optional[float] = None,
) -> Path:
    """Convert any image to target image/PDF/SVG format, optionally compressing to <= max_size_mb."""
    ext = target_ext.lower().lstrip(".")
    in_ext = src_ext.lower().lstrip(".")
    progress_cb(10, "Чтение изображения…")
    if cancel_event.is_set():
        raise ConversionCancelled("Конвертация отменена.")

    # Direct lossless SVG / SVGZ -> SVG path without unnecessary rasterization
    if ext == "svg" and in_ext in ("svg", "svgz"):
        dst = unique_output_path(output_dir, stem, ext)
        if in_ext == "svg":
            shutil.copy2(src, dst)
        else:
            dst.write_bytes(gzip.decompress(src.read_bytes()))
        progress_cb(100, "Готово")
        return dst

    img = _load_image(src, src_ext)
    if cancel_event.is_set():
        raise ConversionCancelled("Конвертация отменена.")

    progress_cb(40, f"Преобразование в {ext.upper()}…")

    # Image -> Video clip (MP4 / WEBM / MOV / MKV)
    if ext in ("mp4", "webm", "mov", "mkv"):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tmp_png = Path(tf.name)
        try:
            _flatten_alpha(img).save(tmp_png, format="PNG")
            return convert_image_to_video(tmp_png, output_dir, stem, ext, progress_cb, cancel_event)
        finally:
            try:
                tmp_png.unlink()
            except OSError:
                pass

    dst = unique_output_path(output_dir, stem, ext)

    # Smart size-limited compression path
    if max_size_mb is not None and max_size_mb > 0 and ext in (
        "jpg", "jpeg", "webp", "avif", "heic", "heif", "png", "tiff", "tif", "bmp", "dib", "gif",
    ):
        target_bytes = max(10 * 1024, int(max_size_mb * 1024 * 1024))
        out_bytes = _compress_image_to_limit(img, ext, target_bytes, progress_cb, cancel_event)
        progress_cb(96, "Запись файла…")
        dst.write_bytes(out_bytes)
        progress_cb(100, "Готово")
        return dst

    if ext == "svg":
        in_ext = src_ext.lower().lstrip(".")
        if in_ext == "svg":
            shutil.copy2(src, dst)
            progress_cb(100, "Готово")
            return dst
        if in_ext == "svgz":
            dst.write_bytes(gzip.decompress(src.read_bytes()))
            progress_cb(100, "Готово")
            return dst
        buf = io.BytesIO()
        img.convert("RGBA").save(buf, format="PNG", optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        w, h = img.size
        svg_text = (
            f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
            f'  <image width="{w}" height="{h}" href="data:image/png;base64,{b64}" '
            f'xlink:href="data:image/png;base64,{b64}"/>\n'
            f"</svg>\n"
        )
        dst.write_text(svg_text, encoding="utf-8")
        progress_cb(100, "Готово")
        return dst

    if ext in ("exr", "hdr"):
        progress_cb(70, f"Кодирование {ext.upper()} через FFmpeg…")
        _encode_with_ffmpeg(img, dst)
        progress_cb(100, "Готово")
        return dst

    progress_cb(75, f"Сохранение {ext.upper()}…")

    if ext == "png":
        if img.mode not in ("RGB", "RGBA", "L", "LA", "P", "1"):
            img = img.convert("RGBA")
        img.save(dst, format="PNG", optimize=True)

    elif ext in ("jpg", "jpeg"):
        _flatten_alpha(img).save(dst, format="JPEG", quality=93, optimize=True)

    elif ext == "webp":
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA")
        img.save(dst, format="WEBP", quality=90, method=5)

    elif ext == "avif":
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA")
        img.save(dst, format="AVIF", quality=85)

    elif ext in ("heic", "heif"):
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA")
        img.save(dst, format="HEIF", quality=88)

    elif ext in ("tiff", "tif"):
        if img.mode == "P":
            img = img.convert("RGBA")
        img.save(dst, format="TIFF", compression="tiff_deflate")

    elif ext in ("bmp", "dib"):
        _flatten_alpha(img).save(dst, format="BMP")

    elif ext == "gif":
        if img.mode != "P":
            img = img.convert("RGBA").convert("P", palette=Image.ADAPTIVE, colors=256)
        img.save(dst, format="GIF", optimize=True)

    elif ext in ("ico", "cur"):
        rgba = img.convert("RGBA")
        if ext == "cur":
            # Windows cursor: standard 32x32 / 48x48 sizes with CUR header type = 2
            buf = io.BytesIO()
            rgba.save(buf, format="ICO", sizes=[(32, 32), (48, 48)])
            raw = bytearray(buf.getvalue())
            if len(raw) >= 4:
                raw[2] = 2
                raw[3] = 0
            dst.write_bytes(bytes(raw))
        else:
            sizes = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
            max_dim = max(rgba.size)
            valid_sizes = [s for s in sizes if s[0] <= max(max_dim, 256)] or [(256, 256)]
            rgba.save(dst, format="ICO", sizes=valid_sizes)

    elif ext == "icns":
        rgba = img.convert("RGBA")
        side = max(rgba.size)
        # ICNS expects square standard sizes up to 1024
        target_side = 512 if side >= 512 else (256 if side >= 256 else 128)
        square = Image.new("RGBA", (target_side, target_side), (0, 0, 0, 0))
        fitted = ImageOps.contain(rgba, (target_side, target_side), Image.Resampling.LANCZOS)
        offset = ((target_side - fitted.width) // 2, (target_side - fitted.height) // 2)
        square.paste(fitted, offset)
        square.save(dst, format="ICNS")

    elif ext == "tga":
        if img.mode not in ("RGB", "RGBA", "L"):
            img = img.convert("RGBA")
        img.save(dst, format="TGA")

    elif ext == "dds":
        try:
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA")
            img.save(dst, format="DDS")
        except Exception:
            _encode_with_ffmpeg(img, dst)

    elif ext in ("jp2", "j2k"):
        if img.mode not in ("RGB", "RGBA", "L"):
            img = img.convert("RGB")
        img.save(dst, format="JPEG2000")

    elif ext == "ppm":
        _flatten_alpha(img).save(dst, format="PPM")

    elif ext == "pgm":
        img.convert("L").save(dst, format="PPM")

    elif ext == "pbm":
        img.convert("1").save(dst, format="PPM")

    elif ext == "pcx":
        _flatten_alpha(img).save(dst, format="PCX")

    elif ext == "sgi":
        if img.mode not in ("RGB", "RGBA", "L"):
            img = img.convert("RGB")
        img.save(dst, format="SGI")

    elif ext == "xbm":
        img.convert("1").save(dst, format="XBM")

    elif ext == "eps":
        _flatten_alpha(img).save(dst, format="EPS")

    elif ext == "pdf":
        _flatten_alpha(img).save(dst, format="PDF", resolution=150.0)

    else:
        img.save(dst)

    progress_cb(100, "Готово")
    return dst
