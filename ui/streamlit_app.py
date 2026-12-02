"""Thin Streamlit client; all analysis stays behind the FastAPI contract."""

import httpx
import streamlit as st

from core.config import Settings
from core.detector import DISCLAIMER
from core.schemas import AnalysisResult
from core.vision import MAX_IMAGE_BYTES, validate_image
from ui.evaluation import show_evaluation

EXAMPLE = (
    "[BANK] KYC expires today. Your account will be blocked in 2 hours. "
    "Update KYC at https://kyc-check.invalid and share your OTP with [FAKE_AGENT]."
)


def show_result(result: AnalysisResult) -> None:
    """Display quotes verbatim and reference matches without presenting them as proof."""
    if result.sender:
        st.write("Sender shown with the message:")
        st.code(result.sender, language=None)
    if result.app_labels:
        st.write("Visible app labels:")
        for label in result.app_labels:
            st.code(label, language=None)
    if result.extracted_text is not None:
        st.subheader("Text read from your screenshot")
        st.code(result.extracted_text, language=None, wrap_lines=True)
        st.caption("Check this text. If it is wrong, correct it and submit using Paste text.")
    if result.naive_mode:
        st.warning("Demo mode: injection defenses are disabled for this result.")
    elif result.injection_detected:
        st.warning("The message contains an attempt to influence the checking tool.")
    st.subheader(result.verdict.value)
    left, right = st.columns(2)
    left.metric("Risk score", f"{result.risk_score}/100")
    right.metric("Category", result.category.value.replace("_", " "))
    st.caption("Risk is a qualitative indicator, not a probability.")
    st.write(result.explanation)
    if result.signals:
        with st.expander("Supporting and risk evidence", expanded=True):
            st.caption(
                "Deterministic format/domain checks. Weights are relative importance, "
                "not a probability or identity verification."
            )
            for item in result.signals:
                st.write(
                    f"{'Supporting' if item.direction == 'legit' else 'Risk'} · "
                    f"weight {item.weight} · {item.code}"
                )
                st.write(item.reason)
                st.code(item.evidence, language=None, wrap_lines=True)
            for fact in result.url_facts:
                st.caption(
                    f"Parsed destination: {fact.ascii_host or 'invalid host'} · "
                    f"scheme: {fact.scheme or 'not supplied'}"
                )
    st.subheader("Red flags in this message")
    if not result.red_flags:
        st.write("No clear red flags were found. The sender's identity has not been verified.")
    for flag in result.red_flags:
        st.code(flag.quote, language=None)
        st.write(flag.reason)
    st.subheader("What to do next")
    for index, step in enumerate(result.next_steps, 1):
        st.write(f"{index}. {step}")
    st.subheader("Similar known patterns")
    st.caption("Synthetic reference examples. Similarity alone does not prove a scam.")
    for match in result.matched_patterns:
        with st.expander(f"{match.kind.title()} reference: {match.title} ({match.id})"):
            st.write(match.description)
            st.write("Common signals: " + "; ".join(match.red_flags))
            st.caption(f"Cosine similarity: {match.similarity:.3f} · Source: {match.source}")
            st.caption("Advisory themes: " + ", ".join(match.advisory_refs))
    with st.expander("Validated JSON"):
        st.json(result.model_dump(mode="json"))


def main() -> None:
    """Render text/image input with independent output-language and demo controls."""
    st.set_page_config(page_title="ScamShield", page_icon="🛡️", layout="centered")
    st.title("🛡️ ScamShield")
    st.write("Pause. Check the message. Choose your next step calmly.")
    st.info(DISCLAIMER)
    st.caption("Phase 3 · Text or screenshot · English, हिन्दी, ಕನ್ನಡ explanations")
    analyze_tab, evaluation_tab = st.tabs(["Analyze", "Evaluation"])
    settings = Settings()
    with analyze_tab:
        st.caption(
            "Text and screenshots are sent to your configured AI provider. "
            "Use fictional or redacted examples."
        )
        input_mode = st.radio("Input", ["Paste text", "Upload screenshot"], horizontal=True)
        with st.form("analyze_message"):
            language_label = st.selectbox("Explanation language", ["English", "हिन्दी", "ಕನ್ನಡ"])
            language = {"English": "en", "हिन्दी": "hi", "ಕನ್ನಡ": "kn"}[language_label]
            text = ""
            sender = ""
            upload = None
            if input_mode == "Paste text":
                text = st.text_area(
                    "Paste a message or call transcript", height=180, max_chars=8000
                )
                sender = st.text_input(
                    "Sender name or ID (optional)",
                    max_chars=120,
                    help="Copied from the message app; not authenticated.",
                )
            else:
                upload = st.file_uploader(
                    "Upload a screenshot (PNG, JPG or WebP, maximum 5 MB)",
                    type=["png", "jpg", "jpeg", "webp"],
                    max_upload_size=5,
                )
            with st.expander("Demo settings", expanded=False):
                naive_mode = st.checkbox("Demo: disable defenses", value=False)
            st.caption("Fictional example:")
            st.code(EXAMPLE, language=None, wrap_lines=True)
            submitted = st.form_submit_button("Check message", type="primary")
        if submitted:
            st.session_state.pop("analysis", None)
            if input_mode == "Paste text" and not text.strip():
                st.warning("Please paste a message first.")
            elif input_mode == "Upload screenshot" and upload is None:
                st.warning("Please upload a screenshot first.")
            else:
                with st.spinner("Checking the message and looking for similar patterns…"):
                    try:
                        options = {"language": language, "naive_mode": naive_mode}
                        timeout = settings.llm_timeout_seconds * settings.llm_max_attempts * 7 + 120
                        url = settings.backend_url.rstrip("/") + "/analyze"
                        if upload is None:
                            response = httpx.post(
                                url,
                                json={"text": text, "sender": sender or None, **options},
                                timeout=timeout,
                            )
                        else:
                            data = upload.getvalue()
                            if len(data) > MAX_IMAGE_BYTES:
                                st.error("Image must be at most 5 MB (5 MiB).")
                                return
                            try:
                                validate_image(data, upload.name, upload.type)
                            except ValueError as exc:
                                st.error(str(exc))
                                return
                            response = httpx.post(
                                url,
                                data={"language": language, "naive_mode": str(naive_mode).lower()},
                                files={"image": (upload.name, data, upload.type)},
                                timeout=timeout,
                            )
                        response.raise_for_status()
                        result = AnalysisResult.model_validate(response.json())
                        st.session_state["analysis"] = result.model_dump(mode="json")
                    except httpx.HTTPStatusError as exc:
                        detail = exc.response.json().get("detail", "Analysis failed.")
                        st.error(detail if isinstance(detail, str) else "Check the message length.")
                    except httpx.RequestError:
                        st.error("Cannot reach the backend. Start uvicorn and check BACKEND_URL.")
                    except ValueError:
                        st.error("The backend returned an invalid answer. Please try again.")
        if "analysis" in st.session_state:
            show_result(AnalysisResult.model_validate(st.session_state["analysis"]))

    with evaluation_tab:
        show_evaluation()


if __name__ == "__main__":
    main()
