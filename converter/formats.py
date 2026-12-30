"""Comprehensive format registry, smart file detection, and default target selection."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .utils import split_compound_stem_and_ext


@dataclass(frozen=True)
class CategoryInfo:
    key: str
    label_ru: str
    badge_bg: str
    badge_fg: str


CATEGORIES: Dict[str, CategoryInfo] = {
    "video": CategoryInfo("video", "Видео", "#312E81", "#A5B4FC"),
    "audio": CategoryInfo("audio", "Аудио", "#1E3A5F", "#7DD3FC"),
    "image": CategoryInfo("image", "Изображение", "#064E3B", "#6EE7B7"),
    "document": CategoryInfo("document", "Документ", "#4C1D95", "#DDD6FE"),
    "ebook": CategoryInfo("ebook", "Эл. книга", "#701A75", "#F0ABFC"),
    "spreadsheet": CategoryInfo("spreadsheet", "Таблица", "#14532D", "#86EFAC"),
    "data": CategoryInfo("data", "Данные / Код", "#78350F", "#FCD34D"),
    "archive": CategoryInfo("archive", "Архив", "#7C2D12", "#FDBA74"),
    "font": CategoryInfo("font", "Шрифт", "#3F3F46", "#E4E4E7"),
    "unknown": CategoryInfo("unknown", "Неизвестный", "#334155", "#CBD5E1"),
}

# Human-readable short Russian descriptions for target format dropdowns
FORMAT_DESCRIPTIONS: Dict[str, str] = {
    # Images
    "png": "PNG — Картинка без потерь",
    "jpg": "JPG — Сжатое фото (JPEG)",
    "jpeg": "JPEG — Сжатое фото",
    "webp": "WEBP — Современный веб-формат",
    "avif": "AVIF — Экзот. ультра-сжатие AV1",
    "heic": "HEIC — Формат Apple (HEIF)",
    "heif": "HEIF — Высокоэффективное фото",
    "tiff": "TIFF — Растр без сжатия (полиграфия)",
    "tif": "TIF — Растр TIFF",
    "bmp": "BMP — Несжатый растр Windows",
    "gif": "GIF — Анимация / 256 цветов",
    "ico": "ICO — Иконка Windows (мультиразмер)",
    "icns": "ICNS — Иконка macOS",
    "tga": "TGA — Truevision Targa (3D/игры)",
    "dds": "DDS — Текстура DirectDraw Surface",
    "jp2": "JP2 — JPEG 2000",
    "j2k": "J2K — JPEG 2000 Codestream",
    "ppm": "PPM — Netpbm цветной растр",
    "pgm": "PGM — Netpbm оттенки серого",
    "pbm": "PBM — Netpbm ч/б растр",
    "pcx": "PCX — ZSoft Paintbrush",
    "sgi": "SGI — Silicon Graphics Image",
    "xbm": "XBM — X11 Bitmap",
    "dib": "DIB — Device Independent Bitmap",
    "qoi": "QOI — Quite OK Image",
    "eps": "EPS — Encapsulated PostScript",
    "exr": "EXR — OpenEXR HDR (VFX)",
    "hdr": "HDR — Radiance RGBE HDR",
    "psd": "PSD — Adobe Photoshop",
    "svg": "SVG — Векторная графика",
    "svgz": "SVGZ — Сжатая векторная графика SVG",
    "nef": "NEF — Nikon RAW фото",
    "nrw": "NRW — Nikon RAW фото",
    "cr2": "CR2 — Canon RAW фото",
    "cr3": "CR3 — Canon RAW фото",
    "arw": "ARW — Sony RAW фото",
    "dng": "DNG — Adobe DNG RAW фото",
    "orf": "ORF — Olympus RAW фото",
    "rw2": "RW2 — Panasonic RAW фото",
    "raf": "RAF — Fujifilm RAW фото",
    "pef": "PEF — Pentax RAW фото",
    "srw": "SRW — Samsung RAW фото",
    "cur": "CUR — Курсор Windows",
    "apng": "APNG — Анимированный PNG",
    # Video
    "mp4": "MP4 — Универсальное видео (H.264)",
    "hevc": "HEVC — Видео H.265 (высокое сжатие, MP4)",
    "av1": "AV1 — Современный кодек AV1 (MP4)",
    "prores": "PRORES — Apple ProRes для монтажа (MOV)",
    "mkv": "MKV — Matroska контейнер",
    "webm": "WEBM — Веб-видео (VP9/Opus)",
    "avi": "AVI — Классический видеоконтейнер",
    "mov": "MOV — Apple QuickTime",
    "flv": "FLV — Flash Video",
    "f4v": "F4V — Adobe Flash MP4 видео",
    "wmv": "WMV — Windows Media Video",
    "m4v": "M4V — Apple MPEG-4 видео",
    "mpeg": "MPEG — MPEG-2 видео",
    "mpg": "MPG — MPEG видео",
    "ts": "TS — MPEG Transport Stream",
    "mts": "MTS — AVCHD видео (камеры)",
    "m2ts": "M2TS — Blu-ray BDAV",
    "3gp": "3GP — Мобильное видео",
    "3g2": "3G2 — Мобильное видео 3GPP2",
    "ogv": "OGV — Ogg Theora видео",
    "vob": "VOB — DVD Video Object",
    "mxf": "MXF — Профессиональный вещательный",
    "asf": "ASF — Advanced Systems Format",
    "nut": "NUT — Открытый контейнер FFmpeg",
    "dv": "DV — Digital Video (кассеты/монтаж)",
    "ivf": "IVF — Сырой поток AV1/VP9",
    "y4m": "Y4M — Несжатое YUV4MPEG2 видео",
    "swf": "SWF — Shockwave Flash видео",
    # Audio
    "mp3": "MP3 — Аудио (универсальный)",
    "wav": "WAV — Аудио без сжатия (PCM)",
    "flac": "FLAC — Аудио без потерь (Lossless)",
    "ogg": "OGG — Ogg Vorbis аудио",
    "oga": "OGA — Ogg Audio контейнер",
    "opus": "OPUS — Современный кодек Opus",
    "aac": "AAC — Advanced Audio Coding",
    "m4a": "M4A — MPEG-4 аудио (AAC)",
    "m4r": "M4R — Рингтон iPhone (AAC)",
    "m4b": "M4B — Аудиокнига MPEG-4",
    "wma": "WMA — Windows Media Audio",
    "aiff": "AIFF — Apple аудио без сжатия",
    "aif": "AIF — Audio Interchange",
    "aifc": "AIFC — Сжатый AIFF-C",
    "alac": "ALAC — Apple Lossless (M4A)",
    "mp2": "MP2 — MPEG Audio Layer II",
    "ac3": "AC3 — Dolby Digital 5.1",
    "eac3": "EAC3 — Dolby Digital Plus",
    "dts": "DTS — DTS Surround аудио",
    "amr": "AMR — Голосовое сжатие (AMR-NB)",
    "awb": "AWB — Широкополосный голос (AMR-WB)",
    "gsm": "GSM — Телефонное аудио GSM",
    "spx": "SPX — Голосовой кодек Speex",
    "tta": "TTA — True Audio (Lossless)",
    "mka": "MKA — Matroska аудио",
    "caf": "CAF — Apple Core Audio",
    "au": "AU — Sun/NeXT аудио",
    "snd": "SND — Классическое аудио SND",
    "w64": "W64 — Sony Wave64 (без лимита 4 ГБ)",
    "voc": "VOC — Creative Voice аудио",
    "sbc": "SBC — Bluetooth аудио кодек",
    "wv": "WV — WavPack Lossless",
    # Documents & Ebooks
    "pdf": "PDF — Документ PDF",
    "docx": "DOCX — Документ Microsoft Word",
    "doc": "DOC — Word 97-2003",
    "odt": "ODT — OpenDocument Текст",
    "rtf": "RTF — Rich Text Format",
    "pptx": "PPTX — Презентация PowerPoint",
    "txt": "TXT — Простой текст (UTF-8)",
    "md": "MD — Markdown разметка",
    "html": "HTML — Веб-страница",
    "htm": "HTM — Веб-страница",
    "epub": "EPUB — Электронная книга",
    "fb2": "FB2 — FictionBook книга",
    "mobi": "MOBI — Kindle книга",
    "xps": "XPS — XML Paper Specification",
    "cbz": "CBZ — Архив комиксов",
    # Spreadsheets & Data
    "xlsx": "XLSX — Таблица Microsoft Excel",
    "xls": "XLS — Excel 97-2003",
    "ods": "ODS — OpenDocument Таблица",
    "csv": "CSV — Таблица (разделитель запятая)",
    "tsv": "TSV — Таблица (разделитель таб)",
    "json": "JSON — Структурированные данные",
    "yaml": "YAML — Конфигурация YAML",
    "yml": "YML — Конфигурация YAML",
    "xml": "XML — Разметка XML",
    "toml": "TOML — Конфигурация TOML",
    "ini": "INI — Файл настроек INI",
    # Archives
    "zip": "ZIP — Универсальный архив",
    "7z": "7Z — Архив 7-Zip (высокое сжатие)",
    "tar": "TAR — Архив без сжатия",
    "tar.gz": "TAR.GZ — Gzip Tarball",
    "tgz": "TGZ — Gzip Tarball",
    "tar.bz2": "TAR.BZ2 — Bzip2 Tarball",
    "tbz2": "TBZ2 — Bzip2 Tarball",
    "tar.xz": "TAR.XZ — XZ/LZMA Tarball",
    "txz": "TXZ — XZ/LZMA Tarball",
    # Fonts
    "ttf": "TTF — Шрифт TrueType",
    "otf": "OTF — Шрифт OpenType",
    "woff": "WOFF — Веб-шрифт WOFF",
    "woff2": "WOFF2 — Веб-шрифт WOFF2 (Brotli)",
}

# Input extension -> Category mapping
VIDEO_INPUTS = {
    "mp4", "mkv", "avi", "mov", "webm", "flv", "wmv", "m4v", "mpeg", "mpg",
    "ts", "mts", "m2ts", "3gp", "3g2", "ogv", "vob", "asf", "rm", "rmvb",
    "divx", "f4v", "mxf", "nut", "wtv", "dv", "ivf", "y4m", "swf", "hevc",
    "h264", "h265", "m2v",
}

AUDIO_INPUTS = {
    "mp3", "wav", "flac", "ogg", "oga", "opus", "aac", "m4a", "m4b", "m4r",
    "wma", "aiff", "aif", "aifc", "alac", "mp2", "ac3", "eac3", "dts", "amr",
    "awb", "ape", "wv", "mpc", "mka", "caf", "au", "snd", "ra", "spx", "gsm",
    "voc", "tta", "w64", "sbc", "mlp", "dsf", "dff",
}

RAW_IMAGE_INPUTS = {
    "nef", "nrw", "cr2", "cr3", "arw", "dng", "orf", "rw2", "raf", "pef", "srw",
}

IMAGE_INPUTS = {
    "png", "jpg", "jpeg", "webp", "avif", "heic", "heif", "tiff", "tif",
    "bmp", "gif", "ico", "icns", "tga", "dds", "jp2", "j2k", "ppm", "pgm",
    "pbm", "pnm", "pcx", "sgi", "xbm", "dib", "qoi", "psd", "svg", "svgz", "eps",
    "exr", "hdr", "cur", "mpo", "apng", "jfif",
    *RAW_IMAGE_INPUTS,
}

DOCUMENT_INPUTS = {
    "pdf", "docx", "doc", "odt", "rtf", "pptx", "txt", "log", "md", "markdown",
    "html", "htm", "xhtml",
}

EBOOK_INPUTS = {"epub", "fb2", "mobi", "xps", "cbz"}

SPREADSHEET_INPUTS = {"xlsx", "xls", "ods", "csv", "tsv"}

DATA_INPUTS = {"json", "yaml", "yml", "xml", "toml", "ini", "cfg"}

ARCHIVE_INPUTS = {
    "zip", "7z", "tar", "tar.gz", "tgz", "tar.bz2", "tbz2", "tar.xz", "txz",
}

FONT_INPUTS = {"ttf", "otf", "woff", "woff2"}

# Target lists per output domain
IMAGE_TARGETS = [
    "png", "jpg", "jpeg", "webp", "svg", "avif", "heic", "tiff", "bmp", "gif", "ico",
    "cur", "icns", "tga", "dds", "jp2", "ppm", "pgm", "pbm", "pcx", "sgi", "xbm",
    "dib", "eps", "exr", "hdr", "pdf", "mp4", "webm", "mov", "mkv",
]

AUDIO_TARGETS = [
    "mp3", "wav", "flac", "ogg", "oga", "opus", "aac", "m4a", "m4r", "m4b",
    "wma", "aiff", "aifc", "alac", "mp2", "ac3", "eac3", "dts", "amr", "awb",
    "gsm", "spx", "tta", "mka", "caf", "au", "snd", "w64", "voc", "sbc", "wv",
    # Audio -> Video (waveform visualizer video!)
    "mp4", "mkv", "webm", "mov", "avi",
]

VIDEO_TARGETS = [
    # Audio extraction (mp3 default for mp4!)
    "mp3", "wav", "flac", "aac", "m4a", "m4r", "m4b", "ogg", "oga", "opus",
    "wma", "aiff", "alac", "mp2", "ac3", "eac3", "dts", "amr", "awb", "gsm",
    "spx", "tta", "mka", "caf", "au", "w64", "voc", "sbc", "wv",
    # Video containers & codecs
    "mp4", "hevc", "av1", "prores", "mkv", "webm", "avi", "mov", "flv", "f4v",
    "wmv", "m4v", "mpeg", "mpg", "ts", "mts", "m2ts", "3gp", "3g2", "ogv",
    "vob", "asf", "mxf", "nut", "dv", "ivf", "y4m", "swf",
    # Animation & Frame snapshot
    "gif", "webp", "apng", "png", "jpg",
]

ARCHIVE_TARGETS = ["zip", "7z", "tar", "tar.gz", "tar.bz2", "tar.xz"]

FONT_TARGETS = ["ttf", "otf", "woff", "woff2"]

SPREADSHEET_TARGETS = [
    "xlsx", "csv", "tsv", "ods", "json", "yaml", "xml", "html", "md", "pdf", "txt",
]

DATA_TARGETS = [
    "json", "yaml", "xml", "toml", "ini", "csv", "tsv", "xlsx", "html", "md", "txt", "pdf",
]


@dataclass
class DetectedFile:
    path: Path
    stem: str
    ext: str
    category: str
    category_info: CategoryInfo
    size_bytes: int
    available_targets: List[str]
    default_target: str
    detected_by_magic: bool = False


def sniff_magic_ext(path: Path) -> Optional[str]:
    """Detect common formats from file header bytes when extension is missing/unknown."""
    try:
        with path.open("rb") as f:
            head = f.read(512)
    except OSError:
        return None

    if not head:
        return None
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if head.startswith(b"RIFF") and len(head) >= 12:
        tag = head[8:12]
        if tag == b"WEBP":
            return "webp"
        if tag == b"WAVE":
            return "wav"
        if tag == b"AVI ":
            return "avi"
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"8BPS"):
        return "psd"
    if head.startswith((b"II*\x00", b"MM\x00*")):
        return "tiff"
    if head.startswith(b"BM"):
        return "bmp"
    if head.startswith(b"\x00\x00\x01\x00"):
        return "ico"
    if head.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "7z"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    if head.startswith(b"\x1f\x8b"):
        return "tar.gz"
    if head.startswith(b"fLaC"):
        return "flac"
    if head.startswith(b"OggS"):
        return "ogg"
    if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
        return "mp3"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "mkv"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"avif", b"avis"):
            return "avif"
        if brand in (b"heic", b"heix", b"hevc", b"mif1", b"msf1"):
            return "heic"
        if brand in (b"M4A ", b"M4B "):
            return "m4a"
        return "mp4"
    if head.startswith(b"wOF2"):
        return "woff2"
    if head.startswith(b"wOFF"):
        return "woff"
    if head.startswith(b"OTTO"):
        return "otf"
    if head.startswith(b"{\\rtf"):
        return "rtf"
    # Check if valid UTF-8 plain text
    try:
        text = head.decode("utf-8")
        stripped = text.lstrip()
        if stripped.startswith("<svg") or b"<svg" in head.lower():
            return "svg"
        if stripped.startswith(("{", "[")):
            return "json"
        if stripped.lower().startswith(("<!doctype html", "<html")):
            return "html"
        if stripped.startswith("<?xml"):
            return "xml"
        if all(ch.isprintable() or ch in "\r\n\t" for ch in text):
            return "txt"
    except UnicodeDecodeError:
        pass
    return None


def classify_extension(ext: str) -> str:
    ext = ext.lower().lstrip(".")
    if ext in VIDEO_INPUTS:
        return "video"
    if ext in AUDIO_INPUTS:
        return "audio"
    if ext in IMAGE_INPUTS:
        return "image"
    if ext in DOCUMENT_INPUTS:
        return "document"
    if ext in EBOOK_INPUTS:
        return "ebook"
    if ext in SPREADSHEET_INPUTS:
        return "spreadsheet"
    if ext in DATA_INPUTS:
        return "data"
    if ext in ARCHIVE_INPUTS:
        return "archive"
    if ext in FONT_INPUTS:
        return "font"
    return "unknown"


def get_targets_and_default(ext: str, category: str) -> Tuple[List[str], str]:
    """Return (ordered list of supported target formats, smart default target)."""
    ext = ext.lower().lstrip(".")

    if category == "video":
        # User requirement: mp4 defaults to mp3 (audio extraction)!
        if ext == "mp4":
            default = "mp3"
        else:
            default = "mp4"
        targets = _prioritize(VIDEO_TARGETS, default, ext)
        return targets, default

    if category == "audio":
        # User requirement: any audio defaults to mp3 (if already mp3 -> wav)
        default = "wav" if ext == "mp3" else "mp3"
        targets = _prioritize(AUDIO_TARGETS, default, ext)
        return targets, default

    if category == "image":
        # User requirement: any image defaults to png (if already png -> jpg)
        default = "jpg" if ext == "png" else "png"
        targets = _prioritize(IMAGE_TARGETS, default, ext)
        return targets, default

    if category == "document":
        if ext == "pdf":
            targets = ["docx", "txt", "html", "md", "png", "jpg", "webp", "tiff", "bmp", "avif", "svg"]
            return targets, "docx"
        if ext == "docx":
            targets = ["pdf", "txt", "html", "md", "rtf", "odt"]
            return targets, "pdf"
        if ext == "doc":
            targets = ["docx", "pdf", "txt", "html", "rtf"]
            return targets, "docx"
        if ext == "odt":
            targets = ["docx", "pdf", "txt", "html", "md", "rtf"]
            return targets, "docx"
        if ext == "rtf":
            targets = ["docx", "pdf", "txt", "html", "md"]
            return targets, "docx"
        if ext == "pptx":
            targets = ["pdf", "docx", "txt", "html", "md"]
            return targets, "pdf"
        if ext in ("md", "markdown"):
            targets = ["pdf", "html", "docx", "txt", "rtf"]
            return targets, "pdf"
        if ext in ("html", "htm", "xhtml"):
            targets = ["pdf", "docx", "md", "txt"]
            return targets, "pdf"
        # txt / log
        targets = ["pdf", "docx", "html", "md", "rtf"]
        return targets, "pdf"

    if category == "ebook":
        targets = ["pdf", "docx", "txt", "html", "png", "jpg", "webp"]
        return targets, "pdf"

    if category == "spreadsheet":
        default = "csv" if ext == "xlsx" else "xlsx"
        targets = _prioritize(SPREADSHEET_TARGETS, default, ext)
        return targets, default

    if category == "data":
        norm_ext = "yaml" if ext == "yml" else ("ini" if ext == "cfg" else ext)
        default = "yaml" if norm_ext == "json" else "json"
        targets = _prioritize(DATA_TARGETS, default, norm_ext)
        return targets, default

    if category == "archive":
        norm_ext = {"tgz": "tar.gz", "tbz2": "tar.bz2", "txz": "tar.xz"}.get(ext, ext)
        default = "7z" if norm_ext == "zip" else "zip"
        targets = _prioritize(ARCHIVE_TARGETS, default, norm_ext)
        return targets, default

    if category == "font":
        default = "ttf" if ext in ("woff", "woff2") else "woff2"
        targets = _prioritize(FONT_TARGETS, default, ext)
        return targets, default

    # Unknown file fallback: offer text/archive wrapping
    return ["zip", "7z", "txt", "pdf"], "zip"


def _prioritize(targets: List[str], default: str, source_ext: str) -> List[str]:
    """Put default first, keep others in order, and put source_ext at the end if present."""
    result: List[str] = []
    if default in targets:
        result.append(default)
    for t in targets:
        if t != default and t != source_ext:
            result.append(t)
    if source_ext in targets and source_ext != default:
        result.append(source_ext)
    return result


def detect_file(path: Path) -> DetectedFile:
    """Inspect a file path and return full detection metadata and conversion targets."""
    stem, ext = split_compound_stem_and_ext(path)
    category = classify_extension(ext)
    detected_by_magic = False

    if category == "unknown":
        sniffed = sniff_magic_ext(path)
        if sniffed:
            ext = sniffed
            category = classify_extension(ext)
            detected_by_magic = True

    size_bytes = 0
    try:
        if path.is_file():
            size_bytes = path.stat().st_size
    except OSError:
        pass

    targets, default_target = get_targets_and_default(ext, category)
    return DetectedFile(
        path=path,
        stem=stem,
        ext=ext or "?",
        category=category,
        category_info=CATEGORIES.get(category, CATEGORIES["unknown"]),
        size_bytes=size_bytes,
        available_targets=targets,
        default_target=default_target,
        detected_by_magic=detected_by_magic,
    )


def format_target_label(ext: str) -> str:
    """Format an extension for display in tooltips and pickers."""
    ext_l = ext.lower()
    if ext_l in FORMAT_DESCRIPTIONS:
        return FORMAT_DESCRIPTIONS[ext_l]
    return ext_l.upper()


# Target format -> Picker sidebar group (Russian)
TARGET_PICKER_GROUP: Dict[str, str] = {
    # Images
    **{e: "Изображение" for e in (
        "png", "jpg", "jpeg", "webp", "svg", "avif", "heic", "heif", "tiff", "tif",
        "bmp", "gif", "ico", "cur", "icns", "tga", "dds", "jp2", "j2k",
        "ppm", "pgm", "pbm", "pcx", "sgi", "xbm", "dib", "exr", "hdr",
    )},
    # Vector
    **{e: "Вектор" for e in ("eps",)},
    # Animation (when coming from video)
    "apng": "Анимация",
    # Video
    **{e: "Видео" for e in (
        "mp4", "hevc", "av1", "prores", "mkv", "webm", "avi", "mov", "flv", "f4v",
        "wmv", "m4v", "mpeg", "mpg", "ts", "mts", "m2ts", "3gp", "3g2", "ogv",
        "vob", "asf", "mxf", "nut", "dv", "ivf", "y4m", "swf",
    )},
    # Audio
    **{e: "Аудио" for e in (
        "mp3", "wav", "flac", "ogg", "oga", "opus", "aac", "m4a", "m4r", "m4b",
        "wma", "aiff", "aif", "aifc", "alac", "mp2", "ac3", "eac3", "dts",
        "amr", "awb", "gsm", "spx", "tta", "mka", "caf", "au", "snd", "w64",
        "voc", "sbc", "wv",
    )},
    # Documents
    **{e: "Документ" for e in ("pdf", "docx", "doc", "odt", "rtf", "pptx", "txt", "md", "html", "htm")},
    # Spreadsheets
    **{e: "Таблица" for e in ("xlsx", "xls", "ods", "csv", "tsv")},
    # Data
    **{e: "Данные" for e in ("json", "yaml", "yml", "xml", "toml", "ini")},
    # Archives
    **{e: "Архив" for e in ("zip", "7z", "tar", "tar.gz", "tar.bz2", "tar.xz")},
    # Fonts
    **{e: "Шрифт" for e in ("ttf", "otf", "woff", "woff2")},
}


def group_targets_for_picker(targets: List[str], source_category: str = "") -> List[Tuple[str, List[str]]]:
    """Group available target extensions into ordered sidebar categories for the tile picker."""
    grouped: Dict[str, List[str]] = {}
    order: List[str] = []

    for ext in targets:
        ext_l = ext.lower()
        if source_category == "video" and ext_l in ("gif", "webp", "apng"):
            grp = "Анимация"
        else:
            grp = TARGET_PICKER_GROUP.get(ext_l, "Другое")
        if grp not in grouped:
            grouped[grp] = []
            order.append(grp)
        grouped[grp].append(ext_l)

    return [(grp, grouped[grp]) for grp in order]


COMPRESSIBLE_IMAGE_TARGETS = {
    "jpg", "jpeg", "webp", "avif", "heic", "heif", "png", "tiff", "tif", "bmp", "gif",
}
COMPRESSIBLE_VIDEO_TARGETS = {
    "mp4", "hevc", "av1", "mkv", "webm", "avi", "mov", "flv", "f4v", "wmv",
    "m4v", "mpeg", "mpg", "ts", "mts", "m2ts", "3gp", "3g2", "ogv", "vob", "asf",
}
COMPRESSIBLE_AUDIO_TARGETS = {
    "mp3", "aac", "m4a", "m4r", "m4b", "ogg", "oga", "opus", "wma", "mp2", "ac3", "eac3",
}


def supports_size_limit(source_category: str, target_ext: str) -> bool:
    """Return True if target-MB compression is supported for this source/target pair."""
    tgt = target_ext.lower().lstrip(".")
    if source_category == "image":
        return tgt in COMPRESSIBLE_IMAGE_TARGETS
    if source_category == "video":
        return tgt in COMPRESSIBLE_VIDEO_TARGETS or tgt in COMPRESSIBLE_AUDIO_TARGETS
    if source_category == "audio":
        return tgt in COMPRESSIBLE_AUDIO_TARGETS or tgt in ("mp4", "mkv", "webm", "mov", "avi")
    return False

