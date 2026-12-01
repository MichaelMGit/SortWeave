"""Read bounded static images and EXIF metadata. Never rasterizes PDFs."""

import base64
import io
import secrets
import warnings
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .formats import IMAGE_EXTENSIONS, IMAGE_FORMATS
from .models import Document, Snapshot, SortWeaveError
from .native import locked_file

MAX_PIXELS = 20_000_000
MAX_IMAGE_BYTES = 10 * 1024 * 1024


def vision_probe() -> tuple[str, str]:
    """An in-memory random challenge, never a user document or PDF rendering."""
    code = secrets.choice("123456789") + "".join(secrets.choice("0123456789") for _ in range(5))
    with Image.new("RGB", (640, 240), "white") as image:
        draw = ImageDraw.Draw(image)
        draw.text((40, 20), "SORTWEAVE", font=ImageFont.load_default(size=35), fill="black")
        draw.text((40, 85), code, font=ImageFont.load_default(size=92), fill="black")
        output = io.BytesIO()
        image.save(output, format="PNG")
    return base64.b64encode(output.getvalue()).decode("ascii"), code


def _open(data):
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        image = Image.open(io.BytesIO(data))
    if (
        image.format not in set(IMAGE_FORMATS.values())
        or image.width * image.height > MAX_PIXELS
        or image.width <= 0
        or image.height <= 0
    ):
        image.close()
        raise SortWeaveError("Unsupported image or image exceeds the 20-megapixel limit.")
    if getattr(image, "n_frames", 1) != 1:
        image.close()
        raise SortWeaveError(
            "Animated or multi-page images are not supported. Use a single static image."
        )
    return image


def image_document(path: Path, data: bytes, snapshot: Snapshot) -> Document:
    try:
        with _open(data) as verification:
            verification.verify()
        with _open(data) as image:
            expected = IMAGE_FORMATS[path.suffix.lower()]
            if image.format != expected:
                raise SortWeaveError("The image content does not match its file extension.")
            metadata = [
                ("Format", image.format),
                ("Dimensions", f"{image.width} × {image.height}"),
            ]
            exif = image.getexif()
            extra = exif.get_ifd(34665) if 34665 in exif else {}
            date_hint, source = None, ""
            for tag, label in (
                (36867, "EXIF DateTimeOriginal (capture date)"),
                (36868, "EXIF DateTimeDigitized (digitization date)"),
            ):
                value = extra.get(tag, exif.get(tag))
                if not isinstance(value, str):
                    continue
                try:
                    date_hint = (
                        datetime.strptime(value.strip("\x00 "), "%Y:%m:%d %H:%M:%S")
                        .date()
                        .isoformat()
                    )
                    source = label
                    metadata.append((label, date_hint))
                    break
                except ValueError:
                    continue
            # Deliberately do not extract GPS, owner, comments or filesystem timestamps.
        text = "\n".join(f"{key}: {value}" for key, value in metadata)
        return Document(
            path,
            text,
            snapshot,
            media_type="image",
            metadata=tuple(metadata),
            date_hint=date_hint,
            date_source=source,
        )
    except SortWeaveError:
        raise
    except Exception as exc:
        raise SortWeaveError(
            "The image is unreadable, corrupt or too large. Open it in an image viewer or export a static JPEG/PNG copy, then retry. The original remains unchanged."
        ) from exc


def encoded_image(document: Document) -> str:
    if document.media_type != "image" or document.path.suffix.lower() not in IMAGE_EXTENSIONS:
        raise SortWeaveError("Image reading accepts supported static images only, never PDF files.")
    with locked_file(document.path) as file:
        if file.snapshot() != document.snapshot:
            raise SortWeaveError("The image changed after reading. Analyze it again.")
        data = file.stream.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise SortWeaveError("The image exceeds the 10 MB limit.")
    try:
        with _open(data) as original:
            oriented = ImageOps.exif_transpose(original)
            try:
                oriented.thumbnail((1600, 1600))
                rgba = oriented.convert("RGBA")
                try:
                    background = Image.new("RGB", rgba.size, "white")
                    try:
                        background.paste(rgba, mask=rgba.getchannel("A"))
                        output = io.BytesIO()
                        background.save(output, format="JPEG", quality=90)
                        return base64.b64encode(output.getvalue()).decode("ascii")
                    finally:
                        background.close()
                finally:
                    rgba.close()
            finally:
                oriented.close()
    except SortWeaveError:
        raise
    except Exception as exc:
        raise SortWeaveError("The image cannot be decoded for image analysis.") from exc
