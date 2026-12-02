"""Validate screenshot bytes, then extract text with the selected vision provider."""

import warnings
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from core.schemas import ScreenshotText
from llm.provider import LLMProvider, generate_validated, read_prompt

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
FORMATS = {
    "PNG": ("image/png", {".png"}),
    "JPEG": ("image/jpeg", {".jpg", ".jpeg"}),
    "WEBP": ("image/webp", {".webp"}),
}


@dataclass(frozen=True)
class ValidatedImage:
    """Original validated bytes are sent to vision; no image is saved to disk."""

    data: bytes
    mime_type: str


def validate_image(data: bytes, filename: str, content_type: str) -> ValidatedImage:
    """Reject oversize, corrupt, animated, spoofed or impractically large images."""
    if not data:
        raise ValueError("The image is empty.")
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Image must be at most 5 MB (5 MiB).")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                if image.format not in FORMATS:
                    raise ValueError("Only PNG, JPEG and WebP screenshots are supported.")
                mime, suffixes = FORMATS[image.format]
                if content_type != mime or Path(filename).suffix.lower() not in suffixes:
                    raise ValueError("Filename, media type and actual image format must agree.")
                if image.width * image.height > MAX_IMAGE_PIXELS:
                    raise ValueError("Image exceeds the 20 megapixel limit. Crop the screenshot.")
                if getattr(image, "n_frames", 1) != 1:
                    raise ValueError("Use a still screenshot, not an animated image.")
                image.verify()
            # verify() checks structure; decoding also detects truncated/corrupt pixels.
            with Image.open(BytesIO(data)) as image:
                image.load()
    except (
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ValueError(
            "Cannot read this image. Upload a valid PNG, JPEG or WebP screenshot."
        ) from exc
    return ValidatedImage(data=data, mime_type=mime)


def extract_message(
    provider: LLMProvider, image: ValidatedImage, max_attempts: int
) -> ScreenshotText:
    """Extract only; the ordinary text detector makes the eventual scam decision."""
    result = generate_validated(
        provider,
        read_prompt("vision_extract_v2.md"),
        read_prompt("vision_payload_v1.md"),
        ScreenshotText,
        max_attempts,
        image=image.data,
        mime_type=image.mime_type,
    )
    if not result.text.strip():
        raise ValueError(
            "No readable message of at most 8000 characters was found. Paste the text."
        )
    if any(len(label) > 200 for label in result.app_labels):
        raise ValueError("Extracted app labels exceed the supported length.")
    return result
