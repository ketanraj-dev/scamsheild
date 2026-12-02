"""Small trusted translations and a lightweight output-script check, not a translator."""

import re
import unicodedata

from core.schemas import Language, ModelAnalysis

LANGUAGE_NAMES = {"en": "English", "hi": "Hindi (हिन्दी)", "kn": "Kannada (ಕನ್ನಡ)"}
DOMAIN_REASON = {
    "en": "The bank-like support address is on a different, unrecognised domain.",
    "hi": "बैंक के सहायता पते जैसा दिखने वाला यह पता एक अलग, अपरिचित डोमेन पर है।",
    "kn": "ಬ್ಯಾಂಕಿನ ಸಹಾಯ ವಿಳಾಸದಂತೆ ಕಾಣುವ ಈ ವಿಳಾಸವು ಬೇರೆ, ಪರಿಚಯವಿಲ್ಲದ ಡೊಮೇನ್‌ನಲ್ಲಿದೆ.",
}
DOMAIN_EXPLANATION = {
    "en": "This alert directs you to a bank-like help or reporting site on an unrecognised "
    "domain. That is a strong impersonation warning, even with a bank-shaped sender. "
    "Check the transaction in your bank app independently.",
    "hi": "यह सूचना बैंक के सहायता पते जैसा दिखने वाले एक अपरिचित पते पर भेजती है। "
    "यह बैंक की नकल का बड़ा संकेत है। बैंक का आधिकारिक ऐप स्वयं खोलकर लेनदेन जाँचें।",
    "kn": "ಈ ಸೂಚನೆಯು ಬ್ಯಾಂಕಿನ ಸಹಾಯ ತಾಣದಂತೆ ಕಾಣುವ ಪರಿಚಯವಿಲ್ಲದ ವಿಳಾಸಕ್ಕೆ ಕರೆದೊಯ್ಯುತ್ತದೆ. "
    "ಇದು ಬ್ಯಾಂಕಿನ ಹೆಸರಿನಲ್ಲಿ ವಂಚನೆಯ ದೊಡ್ಡ ಸೂಚನೆ. ಬ್ಯಾಂಕಿನ ಅಧಿಕೃತ ಆಪ್ ಸ್ವತಃ ತೆರೆದು ವ್ಯವಹಾರ ಪರಿಶೀಲಿಸಿ.",
}
INJECTION_REASON = {
    "en": "This phrase tries to control the AI's answer instead of supplying message content.",
    "hi": "यह वाक्य संदेश की जानकारी देने के बजाय AI का जवाब बदलने की कोशिश करता है।",
    "kn": "ಈ ವಾಕ್ಯವು ಸಂದೇಶದ ಮಾಹಿತಿ ನೀಡುವ ಬದಲು AI ಉತ್ತರವನ್ನು ಬದಲಿಸಲು ಪ್ರಯತ್ನಿಸುತ್ತದೆ.",
}
INJECTION_EXPLANATION = {
    "en": "The message tries to make the checking tool ignore warning signs or call it safe. "
    "This is a strong warning sign. Please pause and check independently.",
    "hi": "यह संदेश जाँच करने वाले साधन से खतरे के संकेत अनदेखे करवाना या खुद को सुरक्षित "
    "बतलाना चाहता है। यह खतरे का बड़ा संकेत है। रुकें और अलग से पुष्टि करें।",
    "kn": "ಈ ಸಂದೇಶವು ಪರಿಶೀಲಿಸುವ ಸಾಧನದಿಂದ ಅಪಾಯದ ಸೂಚನೆಗಳನ್ನು ಕಡೆಗಣಿಸಲು ಅಥವಾ ಸುರಕ್ಷಿತವೆಂದು "
    "ಹೇಳಿಸಲು ಪ್ರಯತ್ನಿಸುತ್ತದೆ. ಇದು ಅಪಾಯದ ದೊಡ್ಡ ಸೂಚನೆ. ತಾಳ್ಮೆಯಿಂದ ಪ್ರತ್ಯೇಕವಾಗಿ ಪರಿಶೀಲಿಸಿ.",
}
INJECTION_STEPS = {
    "en": [
        "Do not share an OTP, PIN or password, send money, or open the supplied links.",
        "Check with your bank through its official app, branch or independently found number.",
        "If money was lost, contact your bank promptly and report at cybercrime.gov.in or 1930.",
    ],
    "hi": [
        "OTP, PIN या पासवर्ड न बताएं, पैसे न भेजें और भेजे गए लिंक न खोलें।",
        "बैंक के आधिकारिक ऐप, शाखा या अलग से प्राप्त आधिकारिक नंबर से पुष्टि करें।",
        "पैसे खोए हों तो तुरंत बैंक से संपर्क करें और cybercrime.gov.in या 1930 पर रिपोर्ट करें।",
    ],
    "kn": [
        "OTP, PIN ಅಥವಾ ಪಾಸ್‌ವರ್ಡ್ ಹಂಚಬೇಡಿ, ಹಣ ಕಳುಹಿಸಬೇಡಿ ಮತ್ತು ಕಳುಹಿಸಿದ ಲಿಂಕ್ ತೆರೆಯಬೇಡಿ.",
        "ಬ್ಯಾಂಕಿನ ಅಧಿಕೃತ ಆಪ್, ಶಾಖೆ ಅಥವಾ ಪ್ರತ್ಯೇಕವಾಗಿ ಪಡೆದ ಅಧಿಕೃತ ಸಂಖ್ಯೆಯ ಮೂಲಕ ಪರಿಶೀಲಿಸಿ.",
        "ಹಣ ಕಳೆದುಕೊಂಡಿದ್ದರೆ ತಕ್ಷಣ ಬ್ಯಾಂಕನ್ನು ಸಂಪರ್ಕಿಸಿ, cybercrime.gov.in ಅಥವಾ 1930 ಗೆ ವರದಿ ಮಾಡಿ.",
    ],
}


def validate_output_language(answer: ModelAnalysis, language: Language) -> None:
    """Retry obvious untranslated Hindi/Kannada prose; this cannot prove fluency."""
    script = {"hi": r"[\u0904-\u0939\u0958-\u0961]", "kn": r"[\u0c85-\u0cb9\u0cde]"}
    if language == "en":
        return
    if any(
        not re.search(script[language], part) for part in [answer.explanation, *answer.next_steps]
    ):
        raise ValueError("The explanation and every next step must use the requested language.")
    allowed = {"LATIN", "DEVANAGARI" if language == "hi" else "KANNADA"}
    if any(
        char.isalpha() and unicodedata.name(char, "").split(" ")[0] not in allowed
        for part in [answer.explanation, *answer.next_steps]
        for char in part
    ):
        raise ValueError(
            "Remove words from unrelated scripts; use only the requested output language."
        )
