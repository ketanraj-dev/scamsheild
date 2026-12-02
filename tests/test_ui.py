"""Check the rendered Analyze form and response using Streamlit's own test runner."""

from pathlib import Path
from unittest.mock import Mock

import httpx
from streamlit.testing.v1 import AppTest

from core.detector import Detector
from core.schemas import AnalyzeRequest
from tests.conftest import KYC_TEXT

UI = Path(__file__).resolve().parents[1] / "ui/streamlit_app.py"


def test_analyze_form_renders_without_credentials() -> None:
    page = AppTest.from_file(str(UI)).run()
    assert not page.exception
    assert page.tabs[0].label == "Analyze"
    page.button[0].click().run()
    assert page.warning[0].value == "Please paste a message first."


def test_ui_displays_validated_api_result(monkeypatch, store, provider) -> None:
    result = Detector(provider, store).analyze(AnalyzeRequest(text=KYC_TEXT))
    response = httpx.Response(
        200,
        json=result.model_dump(mode="json"),
        request=httpx.Request("POST", "http://test/analyze"),
    )
    post = Mock(return_value=response)
    monkeypatch.setattr(httpx, "post", post)
    page = AppTest.from_file(str(UI)).run()
    page.text_area[0].input(KYC_TEXT)
    page.button[0].click().run()
    assert not page.exception
    assert page.metric[0].value == "95/100"
    assert any(heading.value == "SCAM" for heading in page.subheader)
    assert any(code.value == "share your OTP" for code in page.code)
    assert post.call_args.kwargs["json"]["text"] == KYC_TEXT


def test_ui_language_selector_and_hidden_demo_toggle_are_sent(monkeypatch, store, provider) -> None:
    result = Detector(provider, store).analyze(AnalyzeRequest(text=KYC_TEXT))
    response = httpx.Response(
        200,
        json=result.model_dump(mode="json"),
        request=httpx.Request("POST", "http://test/analyze"),
    )
    post = Mock(return_value=response)
    monkeypatch.setattr(httpx, "post", post)
    page = AppTest.from_file(str(UI)).run()
    page.selectbox[0].select("ಕನ್ನಡ")
    page.checkbox[0].check()
    page.text_area[0].input(KYC_TEXT)
    page.button[0].click().run()
    assert not page.exception
    payload = post.call_args.kwargs["json"]
    assert payload["language"] == "kn" and payload["naive_mode"] is True


def test_screenshot_mode_requires_a_file() -> None:
    page = AppTest.from_file(str(UI)).run()
    page.radio[0].set_value("Upload screenshot").run()
    page.button[0].click().run()
    assert not page.exception
    assert page.warning[0].value == "Please upload a screenshot first."


def test_extracted_text_is_visible_above_the_result(monkeypatch, store, provider) -> None:
    result = Detector(provider, store).analyze(AnalyzeRequest(text=KYC_TEXT))
    result = result.model_copy(update={"extracted_text": KYC_TEXT, "input_type": "image"})
    response = httpx.Response(
        200,
        json=result.model_dump(mode="json"),
        request=httpx.Request("POST", "http://test/analyze"),
    )
    monkeypatch.setattr(httpx, "post", Mock(return_value=response))
    page = AppTest.from_file(str(UI)).run()
    page.text_area[0].input(KYC_TEXT)
    page.button[0].click().run()
    assert not page.exception
    assert page.subheader[0].value == "Text read from your screenshot"
    assert page.code[1].value == KYC_TEXT


def test_ui_sends_sender_and_displays_deterministic_evidence(monkeypatch, store, provider) -> None:
    result = Detector(provider, store).analyze(AnalyzeRequest(text=KYC_TEXT, sender="VM-SAMPLE-S"))
    response = httpx.Response(
        200,
        json=result.model_dump(mode="json"),
        request=httpx.Request("POST", "http://test/analyze"),
    )
    post = Mock(return_value=response)
    monkeypatch.setattr(httpx, "post", post)
    page = AppTest.from_file(str(UI)).run()
    page.text_area[0].input(KYC_TEXT)
    page.text_input[0].input("VM-SAMPLE-S")
    page.button[0].click().run()
    assert not page.exception
    assert post.call_args.kwargs["json"]["sender"] == "VM-SAMPLE-S"
    assert any(code.value == "VM-SAMPLE-S" for code in page.code)
    assert any(expander.label == "Supporting and risk evidence" for expander in page.expander)
