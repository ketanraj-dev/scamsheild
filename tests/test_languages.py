"""Language choices are trusted preferences; quoted evidence is never translated."""

import json

import pytest

from core.detector import Detector
from core.schemas import AnalyzeRequest
from tests.conftest import KYC_TEXT, ScriptedProvider

LOCALIZED = {
    "en": ("Please pause. This message asks for a secret code.", ["Do not share your OTP."]),
    "hi": ("कृपया रुकें। यह संदेश आपका गुप्त कोड माँगता है।", ["अपना OTP किसी को न बताएं।"]),
    "kn": ("ದಯವಿಟ್ಟು ತಾಳಿ. ಈ ಸಂದೇಶವು ನಿಮ್ಮ ರಹಸ್ಯ ಕೋಡ್ ಕೇಳುತ್ತದೆ.", ["ನಿಮ್ಮ OTP ಹಂಚಬೇಡಿ."]),
}


@pytest.mark.parametrize("language", ["en", "hi", "kn"])
def test_english_input_can_be_explained_in_every_supported_language(store, model_answer, language):
    explanation, steps = LOCALIZED[language]
    provider = ScriptedProvider(
        [
            json.dumps(
                model_answer
                | {
                    "explanation": explanation,
                    "next_steps": steps,
                }
            )
        ]
    )
    result = Detector(provider, store).analyze(AnalyzeRequest(text=KYC_TEXT, language=language))
    assert result.language == language and result.explanation == explanation
    assert result.next_steps == steps
    assert result.verdict == "SCAM" and result.category == "fake_kyc"
    assert all(flag.quote in KYC_TEXT for flag in result.red_flags)
    assert f"code {language}" in provider.calls[0][0]


@pytest.mark.parametrize("language", ["hi", "kn"])
def test_untranslated_explanation_or_steps_are_retried(store, model_answer, language):
    explanation, steps = LOCALIZED[language]
    valid = model_answer | {"explanation": explanation, "next_steps": steps}
    provider = ScriptedProvider([json.dumps(model_answer), json.dumps(valid)])
    result = Detector(provider, store).analyze(AnalyzeRequest(text=KYC_TEXT, language=language))
    assert result.explanation == explanation and len(provider.calls) == 2


def test_request_defaults_preserve_phase_one_clients() -> None:
    request = AnalyzeRequest(text=KYC_TEXT)
    assert request.language == "en" and request.naive_mode is False


def test_unrelated_script_inside_kannada_is_retried(store, model_answer) -> None:
    explanation, steps = LOCALIZED["kn"]
    valid = model_answer | {"explanation": explanation, "next_steps": steps}
    mixed = valid | {"explanation": explanation + " вашего"}
    provider = ScriptedProvider([json.dumps(mixed), json.dumps(valid)])
    result = Detector(provider, store).analyze(AnalyzeRequest(text=KYC_TEXT, language="kn"))
    assert result.explanation == explanation and len(provider.calls) == 2
