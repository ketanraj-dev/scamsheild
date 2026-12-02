"""Validate image files and verify image extraction feeds the ordinary text pipeline."""

import json
from io import BytesIO
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app, get_detector
from core.detector import Detector
from core.schemas import AnalyzeOptions
from core.vision import MAX_IMAGE_BYTES, extract_message, validate_image
from tests.conftest import KYC_TEXT, ScriptedProvider


def image_bytes(format: str = "PNG") -> bytes:
    """Create a tiny valid test upload; no visual editing or external images involved."""
    buffer = BytesIO()
    Image.new("RGB", (40, 40), color="white").save(buffer, format=format)
    return buffer.getvalue()


@pytest.mark.parametrize(
    "format,name,mime",
    [
        ("PNG", "test.png", "image/png"),
        ("JPEG", "test.JPG", "image/jpeg"),
        ("WEBP", "test.webp", "image/webp"),
    ],
)
def test_supported_still_images(format, name, mime) -> None:
    data = image_bytes(format)
    validated = validate_image(data, name, mime)
    assert validated.data == data and validated.mime_type == mime


@pytest.mark.parametrize(
    "data,name,mime",
    [
        (b"", "test.png", "image/png"),
        (b"not an image", "test.png", "image/png"),
        (image_bytes(), "test.jpg", "image/png"),
        (image_bytes(), "test.png", "image/jpeg"),
        (image_bytes("GIF"), "test.gif", "image/gif"),
        (image_bytes("JPEG")[:30], "truncated.jpg", "image/jpeg"),
    ],
)
def test_bad_files_rejected(data, name, mime) -> None:
    with pytest.raises(ValueError):
        validate_image(data, name, mime)


def test_size_limit_is_checked_before_decoding() -> None:
    with pytest.raises(ValueError, match="5 MB"):
        validate_image(b"x" * (MAX_IMAGE_BYTES + 1), "big.png", "image/png")


def test_pixel_limit_prevents_small_compressed_image_from_using_excess_memory(monkeypatch) -> None:
    monkeypatch.setattr("core.vision.MAX_IMAGE_PIXELS", 100)
    with pytest.raises(ValueError, match="megapixel"):
        validate_image(image_bytes(), "image.png", "image/png")


def test_animated_webp_rejected() -> None:
    buffer = BytesIO()
    Image.new("RGB", (20, 20), "white").save(
        buffer,
        format="WEBP",
        save_all=True,
        append_images=[Image.new("RGB", (20, 20), "black")],
        duration=100,
        loop=0,
    )
    with pytest.raises(ValueError, match="animated"):
        validate_image(buffer.getvalue(), "animation.webp", "image/webp")


def test_blank_extraction_is_not_analyzed() -> None:
    provider = Mock()
    provider.generate_json.return_value = '{"text":"","sender":null,"app_labels":[]}'
    image = validate_image(image_bytes(), "empty.png", "image/png")
    with pytest.raises(ValueError, match="No readable message"):
        extract_message(provider, image, 3)


def test_image_routes_to_same_detector_and_exact_quote_checks(store, model_answer) -> None:
    provider = ScriptedProvider([json.dumps({"text": KYC_TEXT}), json.dumps(model_answer)])
    detector = Detector(provider, store)
    image = validate_image(image_bytes(), "test.png", "image/png")
    result = detector.analyze_image(image, AnalyzeOptions())
    assert result.extracted_text == KYC_TEXT and result.input_type == "image"
    assert result.consistency_checked
    assert all(flag.quote in result.extracted_text for flag in result.red_flags)
    assert len(provider.guard_calls) == 2


def test_multipart_endpoint_and_json_contract_coexist(store, model_answer) -> None:
    provider = ScriptedProvider([json.dumps({"text": KYC_TEXT}), json.dumps(model_answer)])
    app.dependency_overrides[get_detector] = lambda: Detector(provider, store)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/analyze",
                data={"language": "en", "naive_mode": "false"},
                files={"image": ("test.png", image_bytes(), "image/png")},
            )
            assert response.status_code == 200, response.text
            assert response.json()["extracted_text"] == KYC_TEXT
            schema = client.get("/openapi.json").json()
            formats = schema["paths"]["/analyze"]["post"]["requestBody"]["content"]
            assert set(formats) == {"application/json", "multipart/form-data"}
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "data,status",
    [
        ({"text": KYC_TEXT}, 422),
        ({"language": "fr"}, 422),
        ({"naive_mode": "yes"}, 422),
        ({"unexpected": "x"}, 422),
    ],
)
def test_invalid_multipart_rejected_before_model_call(data, status) -> None:
    detector = Mock()
    app.dependency_overrides[get_detector] = lambda: detector
    try:
        with TestClient(app) as client:
            response = client.post(
                "/analyze", data=data, files={"image": ("test.png", image_bytes(), "image/png")}
            )
            assert response.status_code == status
        detector.analyze.assert_not_called()
        detector.analyze_image.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_large_body_and_large_file_are_both_rejected() -> None:
    detector = Mock()
    app.dependency_overrides[get_detector] = lambda: detector
    try:
        with TestClient(app) as client:
            for size in [MAX_IMAGE_BYTES + 1, MAX_IMAGE_BYTES + 100_000]:
                response = client.post(
                    "/analyze",
                    files={
                        "image": ("huge.png", b"x" * size, "image/png"),
                    },
                )
                assert response.status_code == 413
        detector.analyze_image.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_blank_screenshot_endpoint_returns_422(store) -> None:
    provider = ScriptedProvider(['{"text":""}'])
    app.dependency_overrides[get_detector] = lambda: Detector(provider, store)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/analyze",
                files={
                    "image": ("empty.png", image_bytes(), "image/png"),
                },
            )
        assert response.status_code == 422
        assert not provider.guard_calls
    finally:
        app.dependency_overrides.clear()
