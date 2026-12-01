"""Supported input formats, shared by inventory, readers and path validation."""

PLAIN_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".rst",
    ".csv",
    ".tsv",
    ".json",
    ".jsonl",
    ".log",
    ".yaml",
    ".yml",
    ".ini",
    ".cfg",
    ".toml",
}
OFFICE_EXTENSIONS = {".docx", ".xlsx", ".pptx", ".odt"}
MARKUP_EXTENSIONS = {".html", ".htm", ".xml"}
IMAGE_FORMATS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
    ".bmp": "BMP",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".gif": "GIF",
}
IMAGE_EXTENSIONS = set(IMAGE_FORMATS)
TEXT_EXTENSIONS = PLAIN_EXTENSIONS | OFFICE_EXTENSIONS | MARKUP_EXTENSIONS | {".pdf"}
EXTENSIONS = TEXT_EXTENSIONS | IMAGE_EXTENSIONS
