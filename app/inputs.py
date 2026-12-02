"""Bounded JSON/multipart parsing for one backwards-compatible /analyze route."""

from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import HTTPException, Request
from pydantic import ValidationError
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from core.schemas import AnalyzeOptions, AnalyzeRequest
from core.vision import MAX_IMAGE_BYTES, ValidatedImage, validate_image

MAX_BODY_BYTES = MAX_IMAGE_BYTES + 64 * 1024  # Allow bounded multipart framing overhead.


@dataclass(frozen=True)
class AnalysisInput:
    """Exactly one validated text request or screenshot plus output preferences."""

    options: AnalyzeOptions
    text: AnalyzeRequest | None = None
    image: ValidatedImage | None = None


async def one_chunk(body: bytes) -> AsyncIterator[bytes]:
    """Feed the bounded body to Starlette's public multipart parser."""
    yield body


async def bounded_body(request: Request) -> bytes:
    """Stop reading oversized uploads even when Content-Length is missing or untrusted."""
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BODY_BYTES:
            raise HTTPException(413, "Upload exceeds the 5 MB image limit and framing allowance.")
        data.extend(chunk)
    return bytes(data)


async def parse_multipart(request: Request, body: bytes) -> AnalysisInput:
    """Reject duplicate/unknown fields, validate bytes and close temporary uploads."""
    parser = MultiPartParser(
        request.headers, one_chunk(body), max_files=1, max_fields=4, max_part_size=MAX_IMAGE_BYTES
    )
    try:
        form = await parser.parse()
    except (MultiPartException, ValueError) as exc:
        raise HTTPException(422, "Malformed multipart request or too many fields/files.") from exc
    try:
        fields = form.multi_items()
        keys = [key for key, _ in fields]
        if len(keys) != len(set(keys)) or set(keys) - {
            "image",
            "text",
            "language",
            "naive_mode",
            "sender",
        }:
            raise ValueError("Duplicate or unknown form fields.")
        raw_mode = form.get("naive_mode", "false")
        if raw_mode not in ("true", "false"):
            raise ValueError("naive_mode must be true or false.")
        options = AnalyzeOptions(language=form.get("language", "en"), naive_mode=raw_mode == "true")
        image = form.get("image")
        text = form.get("text", "")
        if not isinstance(text, str):
            raise ValueError("text must be a string.")
        if image is not None:
            if form.get("sender"):
                raise ValueError(
                    "Screenshot sender is extracted from the image; use text mode to edit it."
                )
            if text.strip():
                raise ValueError("Supply either text or an image, not both.")
            if not isinstance(image, UploadFile):
                raise ValueError("image must be a file upload.")
            data = await image.read(MAX_IMAGE_BYTES + 1)
            if len(data) > MAX_IMAGE_BYTES:
                raise HTTPException(413, "Image must be at most 5 MB (5 MiB).")
            validated = validate_image(data, image.filename or "", image.content_type or "")
            return AnalysisInput(options=options, image=validated)
        return AnalysisInput(
            options=options,
            text=AnalyzeRequest(text=text, sender=form.get("sender"), **options.model_dump()),
        )
    finally:
        await form.close()


async def parse_analyze_request(request: Request) -> AnalysisInput:
    """Preserve Phase 1 JSON and add multipart image/form requests at the same URL."""
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type not in {"application/json", "multipart/form-data"}:
        raise HTTPException(
            415, "Use application/json for text or multipart/form-data for an image."
        )
    body = await bounded_body(request)
    try:
        if media_type == "application/json":
            text = AnalyzeRequest.model_validate_json(body)
            return AnalysisInput(
                options=AnalyzeOptions(
                    language=text.language,
                    naive_mode=text.naive_mode,
                ),
                text=text,
            )
        return await parse_multipart(request, body)
    except ValidationError as exc:
        # Never echo the pasted text, image bytes or model output in validation errors.
        errors = [
            {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]
        raise HTTPException(422, detail=errors) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


ANALYZE_OPENAPI = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {"schema": AnalyzeRequest.model_json_schema()},
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "image": {
                            "type": "string",
                            "format": "binary",
                            "description": "PNG/JPEG/WebP, at most 5 MiB. Supply image OR text.",
                        },
                        "text": {"type": "string", "maxLength": 8000},
                        "sender": {
                            "type": "string",
                            "maxLength": 120,
                            "description": "Optional for text only; image sender is extracted.",
                        },
                        "language": {"type": "string", "enum": ["en", "hi", "kn"], "default": "en"},
                        "naive_mode": {"type": "boolean", "default": False},
                    },
                    "oneOf": [{"required": ["image"]}, {"required": ["text"]}],
                }
            },
        },
    },
}
