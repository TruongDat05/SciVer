"""Build provider-neutral multimodal messages from local image files."""

from __future__ import annotations

import base64
from io import BytesIO
from os import PathLike
from pathlib import Path
from typing import Iterable

from PIL import Image, UnidentifiedImageError


_SUPPORTED_IMAGE_TYPES = {
    ".jpeg": ("JPEG", "image/jpeg"),
    ".jpg": ("JPEG", "image/jpeg"),
    ".png": ("PNG", "image/png"),
}


class EmptyImageError(ValueError):
    """Raised when an image file contains no data."""


class UnsupportedImageFormatError(ValueError):
    """Raised when an image is not a supported PNG or JPEG file."""


class UnreadableImageError(OSError):
    """Raised when an image cannot be read or validated."""


def _image_to_data_uri(image_path: str | PathLike[str]) -> str:
    path = Path(image_path)

    if not path.exists():
        raise FileNotFoundError(f"Image file does not exist: {path}")
    if not path.is_file():
        raise UnreadableImageError(f"Image path is not a readable file: {path}")

    expected_format_and_mime = _SUPPORTED_IMAGE_TYPES.get(path.suffix.lower())
    if expected_format_and_mime is None:
        supported_extensions = ", ".join(sorted(_SUPPORTED_IMAGE_TYPES))
        raise UnsupportedImageFormatError(
            f"Unsupported image format for {path}; supported extensions are "
            f"{supported_extensions}"
        )

    try:
        image_bytes = path.read_bytes()
    except OSError as exc:
        raise UnreadableImageError(f"Unable to read image file: {path}") from exc

    if not image_bytes:
        raise EmptyImageError(f"Image file is empty: {path}")

    expected_format, mime_type = expected_format_and_mime
    try:
        with Image.open(BytesIO(image_bytes)) as image:
            actual_format = image.format
            image.verify()
    except (OSError, SyntaxError, ValueError, UnidentifiedImageError) as exc:
        raise UnreadableImageError(f"Unable to decode image file: {path}") from exc

    if actual_format != expected_format:
        raise UnsupportedImageFormatError(
            f"Image content does not match its supported file extension: {path}"
        )

    encoded_image = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime_type};base64,{encoded_image}"


def _build_image_url_block(data_uri: str) -> dict[str, object]:
    # The image request format must be validated with a one-sample live smoke test.
    return {
        "type": "image_url",
        "image_url": {"url": data_uri},
    }


def build_remote_messages(
    user_prompt: str,
    image_paths: Iterable[str | PathLike[str]] = (),
    system_prompt: str | None = None,
) -> list[dict[str, object]]:
    """Build one request's messages without retaining dataset-level input."""
    messages: list[dict[str, object]] = []
    if system_prompt is not None:
        messages.append({"role": "system", "content": system_prompt})

    user_content = [
        _build_image_url_block(_image_to_data_uri(image_path))
        for image_path in image_paths
    ]
    user_content.append({"type": "text", "text": user_prompt})
    messages.append({"role": "user", "content": user_content})
    return messages
