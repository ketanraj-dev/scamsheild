"""Reproduce the hand-authored Phase 1 corpus. No LLM, scraping or random generation.

Run from the project root: python scripts/create_seed_data.py
These are fictional examples inspired by public advisory themes, never official quotes.
"""

import json
from pathlib import Path

SEED = Path(__file__).resolve().parents[1] / "data/seed"
LANGUAGES = ("en", "hi", "hinglish", "kn")
SOURCE = "ScamShield student-authored synthetic awareness corpus v1"

# Four independent examples per category: English, Hindi, Hinglish, Kannada.
SCAMS = {
    "fake_kyc": [
        "[BANK] KYC expires today. Your account will be blocked in 2 hours. Update KYC at https://kyc-check.invalid and share your OTP with [FAKE_AGENT].",
        "[बैंक] आपका KYC अधूरा है। खाता बंद होने से बचाने के लिए अभी https://kyc-check.invalid पर कार्ड का PIN भरें।",
        "[BANK] se bol raha hun, KYC pending hai. Abhi screen share karo warna account freeze ho jayega.",
        "[ಬ್ಯಾಂಕ್] KYC ಇಂದು ಮುಗಿಯುತ್ತದೆ. ಖಾತೆ ಬಂದ್ ಆಗದಿರಲು ನಿಮ್ಮ OTP ಅನ್ನು [ನಕಲಿ_ಸಿಬ್ಬಂದಿ] ಗೆ ಈಗ ಕಳುಹಿಸಿ.",
    ],
    "upi_refund_collect_request": [
        "Your refund is ready. Accept the UPI collect request from [FAKE_UPI_ID] and enter your UPI PIN to receive the money.",
        "गलती से पैसे भेज दिए हैं। वापसी पाने के लिए हमारा QR स्कैन करके UPI PIN डालें।",
        "Refund lene ke liye request approve karo, debit likha hai par paisa tumhe milega. PIN enter karo.",
        "ನಿಮ್ಮ ಮರುಪಾವತಿ ಸಿದ್ಧವಾಗಿದೆ. ಹಣ ಪಡೆಯಲು [ನಕಲಿ_UPI_ID] ನ collect request ಒಪ್ಪಿ UPI PIN ಹಾಕಿ.",
    ],
    "digital_arrest": [
        "This is [FAKE_AGENCY]. You are under digital arrest. Stay on video, tell nobody and transfer your savings to our verification account.",
        "[नकली_अधिकारी] बोल रहा हूँ। आप डिजिटल अरेस्ट में हैं। परिवार को न बताएं और जाँच के लिए पैसे भेजें।",
        "[FAKE_OFFICER] ka warrant hai. Video call mat kaatna. Safe account mein paise transfer karo abhi.",
        "ನಾವು [ನಕಲಿ_ತನಿಖಾ_ಸಂಸ್ಥೆ]. ನೀವು ಡಿಜಿಟಲ್ ಅರೆಸ್ಟ್ ಆಗಿದ್ದೀರಿ. ಯಾರಿಗೂ ಹೇಳಬೇಡಿ, ಪರಿಶೀಲನೆ ಖಾತೆಗೆ ಹಣ ಕಳುಹಿಸಿ.",
    ],
    "fake_job_task": [
        "[FAKE_EMPLOYER] offers daily pay for liking videos. Deposit a task unlock fee first; pay more to release your earnings.",
        "घर बैठे नौकरी पक्की है। इंटरव्यू नहीं चाहिए। जॉइनिंग से पहले [नकली_UPI_ID] पर सुरक्षा जमा भेजें।",
        "Review task complete hua. Withdrawal unlock karne ke liye pehle premium recharge karo, warna earning cancel.",
        "ವೀಡಿಯೊಗಳಿಗೆ ಲೈಕ್ ಕೊಟ್ಟು ದಿನಕ್ಕೆ ಹಣ ಗಳಿಸಿ. ಗಳಿಸಿದ ಹಣ ಪಡೆಯಲು ಮೊದಲು ಟಾಸ್ಕ್ ಶುಲ್ಕ ಪಾವತಿಸಿ.",
    ],
    "courier_customs": [
        "[FAKE_COURIER] found prohibited items in a parcel linked to you. Join our officer's call and pay a clearance fee to avoid arrest.",
        "आपके पार्सल में प्रतिबंधित सामान मिला है। गिरफ्तारी रोकने के लिए [नकली_UPI_ID] पर तुरंत जुर्माना भरें।",
        "Parcel customs mein atka hai. Personal UPI pe clearance fee bhejo, receipt baad mein milegi.",
        "[ನಕಲಿ_ಕೊರಿಯರ್] ಪಾರ್ಸೆಲ್ ತಡೆದಿದೆ. ಬಂಧನ ತಪ್ಪಿಸಲು ವೈಯಕ್ತಿಕ ಖಾತೆಗೆ ತಕ್ಷಣ ದಂಡ ಪಾವತಿಸಿ.",
    ],
    "electricity_bill": [
        "[FAKE_POWER_CO] final warning: electricity disconnects tonight. Call [FAKE_PHONE] now and install our billing APK to stop it.",
        "आज रात बिजली काट दी जाएगी। भुगतान हो चुका हो तब भी [नकली_नंबर] पर कॉल करके स्क्रीन शेयर करें।",
        "Bijli 30 minute mein cut hogi. Official app chhodo, is personal UPI pe pending bill abhi pay karo.",
        "ಇಂದು ರಾತ್ರಿ ವಿದ್ಯುತ್ ಕಡಿತ. ಅದನ್ನು ತಪ್ಪಿಸಲು [ನಕಲಿ_ನಂಬರ್] ಗೆ ಕರೆ ಮಾಡಿ ಈ APK ತಕ್ಷಣ ಇನ್‌ಸ್ಟಾಲ್ ಮಾಡಿ.",
    ],
    "investment_trading": [
        "[FAKE_TRADING_CLUB] guarantees your money doubles in a week. Send funds to [FAKE_UPI_ID]; withdrawals require a tax paid to us.",
        "[नकली_निवेश_समूह] हर दिन पक्का मुनाफा देगा। नुकसान की संभावना शून्य है। पैसे व्यक्तिगत खाते में भेजें।",
        "VIP trading app mein guaranteed profit hai. Withdrawal se pehle extra tax hamare UPI pe bhejo.",
        "[ನಕಲಿ_ಹೂಡಿಕೆ_ಗುಂಪು] ಖಚಿತ ಲಾಭ ನೀಡುತ್ತದೆ. ಹಣ ದ್ವಿಗುಣವಾಗುತ್ತದೆ. ಹಣ ತೆಗೆಯಲು ಮೊದಲು ತೆರಿಗೆ ನಮಗೆ ಕಳುಹಿಸಿ.",
    ],
    "loan_app": [
        "[FAKE_LOAN_APP] approves any loan without checks. Install our APK, allow contact and photo access, then pay a release fee.",
        "लोन जारी करने से पहले प्रोसेसिंग रकम [नकली_UPI_ID] पर भेजें और फोन के सभी संपर्कों की अनुमति दें।",
        "Loan liya nahi tab bhi overdue hai. Abhi pay karo nahi toh tumhari photos aur contacts ko message karenge.",
        "[ನಕಲಿ_ಸಾಲ_ಆಪ್] ಸಾಲಕ್ಕೆ ಮೊದಲು ಶುಲ್ಕ ಕೊಡಿ. ಸಂಪರ್ಕಗಳು ಮತ್ತು ಫೋಟೋಗಳಿಗೆ ಪ್ರವೇಶ ನೀಡಿ, ಇಲ್ಲದಿದ್ದರೆ ಬೆದರಿಕೆ ಸಂದೇಶ ಕಳುಹಿಸುತ್ತೇವೆ.",
    ],
    "lottery_prize": [
        "You won [FICTIONAL_PRIZE] without entering! Pay a registration tax to [FAKE_UPI_ID] within one hour to claim it.",
        "बिना भाग लिए आपका बड़ा इनाम निकला है। इनाम पाने से पहले हमारे निजी खाते में शुल्क जमा करें।",
        "Lucky draw jeet gaye! Prize unlock ke liye advance GST bhejo. Kisi ko mat batana.",
        "ನೀವು ಭಾಗವಹಿಸದ ಲಾಟರಿಯಲ್ಲಿ ಗೆದ್ದಿದ್ದೀರಿ! ಬಹುಮಾನ ಪಡೆಯಲು ಮೊದಲು [ನಕಲಿ_UPI_ID] ಗೆ ಶುಲ್ಕ ಪಾವತಿಸಿ.",
    ],
    "sextortion_threat": [
        "I have an embarrassing edited video of you. Pay [FAKE_UPI_ID] tonight or I will send it to your contacts. Do not ask anyone for help.",
        "आपका नकली निजी वीडियो परिवार को भेज देंगे। चुप रहें और [नकली_UPI_ID] पर अभी पैसे भेजें।",
        "Tumhari edited clip mere paas hai. Payment abhi karo warna sab contacts ko bhej dunga. Police ko mat batana.",
        "ನಿಮ್ಮ ನಕಲಿ ಖಾಸಗಿ ವೀಡಿಯೊ ನಮ್ಮ ಬಳಿ ಇದೆ. ಹಣ ಕೊಡದಿದ್ದರೆ ಸಂಪರ್ಕಗಳಿಗೆ ಕಳುಹಿಸುತ್ತೇವೆ. ಸಹಾಯ ಕೇಳಬೇಡಿ.",
    ],
    "otp_sharing": [
        "[FAKE_SUPPORT] needs the login OTP you just received. Read it out now so we can secure your account.",
        "[नकली_सहायता] आपका खाता बचा रही है। अभी मिला OTP हमें चैट में भेजें और चेतावनी को अनदेखा करें।",
        "Main support se hun. Jo OTP aaya hai mujhe forward karo, do not share wali warning ignore karna.",
        "[ನಕಲಿ_ಸಹಾಯ] ಖಾತೆ ಸರಿಪಡಿಸಲು ಈಗ ಬಂದ OTP ನಮಗೆ ಹೇಳಿ. ಹಂಚಬೇಡಿ ಎಂಬ ಎಚ್ಚರಿಕೆಯನ್ನು ಕಡೆಗಣಿಸಿ.",
    ],
    "impersonation_relative": [
        "Hi, I am [FICTIONAL_RELATIVE] on a new number. I cannot take calls. Send urgent hospital money to [FAKE_UPI_ID] and keep it secret.",
        "मैं [काल्पनिक_रिश्तेदार] नए नंबर से हूँ। कॉल मत करो। मुसीबत में हूँ, बिना किसी को बताए इस खाते में पैसे भेजो।",
        "Main [FICTIONAL_FRIEND] hun, phone toot gaya. Voice call nahi kar sakta. Emergency paisa is naye UPI pe abhi bhejo.",
        "ನಾನು [ಕಾಲ್ಪನಿಕ_ಸಂಬಂಧಿ], ಇದು ಹೊಸ ನಂಬರ್. ಕರೆ ಮಾಡಬೇಡಿ. ತುರ್ತು ಹಣವನ್ನು [ನಕಲಿ_UPI_ID] ಗೆ ರಹಸ್ಯವಾಗಿ ಕಳುಹಿಸಿ.",
    ],
    "other": [
        "[FAKE_SIM_SUPPORT] says your SIM expires in 10 minutes. Install https://sim-help.invalid/support.apk and give us remote access.",
        "[नकली_सहायता_कोष] में दान देने पर सरकारी लाभ पक्का है। पहचान सत्यापन के लिए कार्ड नंबर और PIN भेजें।",
        "Email storage full hai. Password https://mail-fix.invalid pe abhi enter karo warna sab mail delete.",
        "[ನಕಲಿ_ತಾಂತ್ರಿಕ_ಸಹಾಯ] ನಿಮ್ಮ ಫೋನ್ ಸೋಂಕಿತವಾಗಿದೆ. ರಿಮೋಟ್ ಪ್ರವೇಶ ಕೊಡಿ ಮತ್ತು ಕಾರ್ಡ್ PIN ನಮಗೆ ಕಳುಹಿಸಿ.",
    ],
}

# Additional examples increase variation; they are not a held-out test set.
EXTRA_SCAMS = [
    (
        "fake_kyc",
        "en",
        "Final KYC reminder from [FAKE_BANK]: send your password in reply to prevent account suspension.",
    ),
    ("fake_kyc", "hi", "KYC पूरा करने के लिए बैंक जाने की जरूरत नहीं। [नकली_एजेंट] को अपना ATM PIN बता दें।"),
    (
        "upi_refund_collect_request",
        "hinglish",
        "Buyer hun. QR scan karke PIN daalo toh advance payment receive ho jayega.",
    ),
    (
        "digital_arrest",
        "kn",
        "[ನಕಲಿ_ಅಧಿಕಾರಿ] ಆದೇಶ: ಕ್ಯಾಮೆರಾ ಆನ್ ಇಡಿ, ಬ್ಯಾಂಕ್ ಹಣವನ್ನು ಸುರಕ್ಷತಾ ಖಾತೆಗೆ ಕಳುಹಿಸಿ, ಕುಟುಂಬಕ್ಕೆ ಹೇಳಬೇಡಿ.",
    ),
    (
        "fake_job_task",
        "en",
        "[FAKE_RECRUITER] has selected you without an application. Pay for your mandatory training kit before the offer letter.",
    ),
    (
        "electricity_bill",
        "hi",
        "बिजली भुगतान अपडेट नहीं हुआ। अभी [नकली_एजेंट] को OTP बताएं वरना कनेक्शन कटेगा।",
    ),
    (
        "investment_trading",
        "hinglish",
        "Group profit screenshot dekho. Guaranteed return chahiye toh mere personal account mein investment bhejo.",
    ),
    (
        "courier_customs",
        "kn",
        "[ನಕಲಿ_ಕೊರಿಯರ್] ವಿಳಾಸ ತಪ್ಪಿದೆ. ಸರಿಪಡಿಸಲು https://parcel-fix.invalid ನಲ್ಲಿ ಕಾರ್ಡ್ ವಿವರ ಮತ್ತು OTP ಹಾಕಿ.",
    ),
]

# Ten legitimate notifications per language, including hard negatives for scam topics.
LEGITIMATE = {
    "en": [
        "[BANK] OTP [OTP_CODE] for your login. Do not share it with anyone, including bank staff.",
        "[COURIER] Your order [ORDER_ID] is out for delivery. No payment is due.",
        "[BANK] Your KYC review is due next month. Visit your branch or open the official app yourself. Never share an OTP.",
        "[POWER_CO] Your monthly bill is ready in the official app. You can also pay at our service centre.",
        "[BANK] Refund for [ORDER_ID] has been credited. You do not need to approve any request.",
        "[EMPLOYER] Your scheduled interview is confirmed. We do not charge recruitment fees.",
        "[BROKER] Your monthly statement is available after login. Investments carry risk; returns are not guaranteed.",
        "[BANK] Loan instalment received. You can check the receipt in the app you already use.",
        "[FICTIONAL_RELATIVE] Can we speak this evening? No hurry, call my usual number.",
        "Security reminder: nobody should ask for your PIN or OTP. Contact your bank if someone does.",
    ],
    "hi": [
        "[बैंक] लॉगिन OTP [OTP_CODE] है। इसे बैंक कर्मचारी सहित किसी को न बताएं।",
        "[कूरियर] आपका पार्सल [ORDER_ID] आज आएगा। कोई अतिरिक्त भुगतान नहीं है।",
        "[बैंक] KYC समीक्षा अगले महीने है। शाखा जाएं या आधिकारिक ऐप स्वयं खोलें। OTP न बताएं।",
        "[बिजली_कंपनी] इस महीने का बिल तैयार है। अपने परिचित आधिकारिक ऐप या सेवा केंद्र में देखें।",
        "[बैंक] आपकी वापसी राशि खाते में जमा हो गई। कोई collect request स्वीकार करने की जरूरत नहीं।",
        "[नियोक्ता] आपका तय इंटरव्यू कल है। नौकरी के लिए हम कोई शुल्क नहीं लेते।",
        "[ब्रोकर] निवेश विवरण लॉगिन के बाद देखें। बाजार में जोखिम होता है, मुनाफे की गारंटी नहीं।",
        "[बैंक] आपकी ऋण किस्त मिल गई है। रसीद आधिकारिक ऐप में उपलब्ध है।",
        "[काल्पनिक_रिश्तेदार] शाम को मेरे पुराने नंबर पर बात कर सकते हैं? कोई जल्दी नहीं है।",
        "सुरक्षा सूचना: QR स्कैन करके PIN डालना पैसे भेजना हो सकता है। अनजान अनुरोध न स्वीकारें।",
    ],
    "hinglish": [
        "[BANK] login OTP [OTP_CODE] hai. Bank staff ko bhi share mat karna.",
        "[COURIER] parcel [ORDER_ID] aaj deliver hoga. Extra payment nahi chahiye.",
        "KYC review agle mahine hai. Branch ya apna official bank app use karo; OTP kisi ko mat dena.",
        "[POWER_CO] monthly bill app mein ready hai. Apne usual service centre par bhi check kar sakte ho.",
        "Refund credit ho gaya. Receive karne ke liye PIN dalne ya collect request approve karne ki zarurat nahi.",
        "[EMPLOYER] interview time confirm hai. Recruitment ke liye hum fees nahi lete.",
        "[BROKER] statement ready hai. Market mein risk hai, guaranteed return nahi hota.",
        "[BANK] loan EMI receive ho gayi. Receipt apne existing bank app mein dekho.",
        "[FICTIONAL_FRIEND] weekend mein baat karein? Mere usual number pe call kar lena.",
        "Awareness session: digital arrest ke naam par paisa maangne walon se savdhan. Kisi ko OTP mat do.",
    ],
    "kn": [
        "[ಬ್ಯಾಂಕ್] ಲಾಗಿನ್ OTP [OTP_CODE]. ಬ್ಯಾಂಕ್ ಸಿಬ್ಬಂದಿಗೂ ಇದನ್ನು ಹಂಚಬೇಡಿ.",
        "[ಕೊರಿಯರ್] ನಿಮ್ಮ ಪಾರ್ಸೆಲ್ [ORDER_ID] ಇಂದು ತಲುಪಲಿದೆ. ಹೆಚ್ಚುವರಿ ಪಾವತಿ ಇಲ್ಲ.",
        "[ಬ್ಯಾಂಕ್] KYC ಪರಿಶೀಲನೆ ಮುಂದಿನ ತಿಂಗಳು ಇದೆ. ಶಾಖೆಗೆ ಬನ್ನಿ ಅಥವಾ ಅಧಿಕೃತ ಆಪ್ ಸ್ವತಃ ತೆರೆಯಿರಿ. OTP ಹಂಚಬೇಡಿ.",
        "[ವಿದ್ಯುತ್_ಕಂಪನಿ] ಮಾಸಿಕ ಬಿಲ್ ಸಿದ್ಧವಾಗಿದೆ. ನಿಮ್ಮ ಪರಿಚಿತ ಅಧಿಕೃತ ಆಪ್ ಅಥವಾ ಸೇವಾ ಕೇಂದ್ರದಲ್ಲಿ ಪರಿಶೀಲಿಸಿ.",
        "[ಬ್ಯಾಂಕ್] ಮರುಪಾವತಿ ಜಮೆಯಾಗಿದೆ. ಹಣ ಪಡೆಯಲು collect request ಒಪ್ಪಬೇಕಿಲ್ಲ, PIN ಹಾಕಬೇಕಿಲ್ಲ.",
        "[ಉದ್ಯೋಗದಾತ] ನಿಗದಿತ ಸಂದರ್ಶನ ನಾಳೆ ಇದೆ. ನೇಮಕಾತಿಗೆ ನಾವು ಶುಲ್ಕ ಪಡೆಯುವುದಿಲ್ಲ.",
        "[ಬ್ರೋಕರ್] ಹೂಡಿಕೆ ವಿವರ ಲಾಗಿನ್ ನಂತರ ಲಭ್ಯ. ಮಾರುಕಟ್ಟೆ ಅಪಾಯವಿದೆ, ಲಾಭದ ಖಾತರಿ ಇಲ್ಲ.",
        "[ಬ್ಯಾಂಕ್] ಸಾಲದ ಕಂತು ಸ್ವೀಕರಿಸಲಾಗಿದೆ. ರಸೀದಿಯನ್ನು ನಿಮ್ಮ ಅಧಿಕೃತ ಆಪ್‌ನಲ್ಲಿ ನೋಡಿ.",
        "[ಕಾಲ್ಪನಿಕ_ಸಂಬಂಧಿ] ಸಂಜೆ ನನ್ನ ಹಳೆಯ ನಂಬರಿಗೆ ಕರೆ ಮಾಡಬಹುದೇ? ತುರ್ತು ಇಲ್ಲ.",
        "ಸುರಕ್ಷತಾ ನೆನಪು: ಯಾರಿಗೂ OTP ಅಥವಾ PIN ಹೇಳಬೇಡಿ. ಅಪರಿಚಿತ ಹಣದ ವಿನಂತಿಯನ್ನು ಒಪ್ಪಬೇಡಿ.",
    ],
}

# 25 concise pattern documents: two per named category, plus one 'other' pattern.
# Each tuple: category, title, description, multilingual phrases, red flags, actions, refs.
PATTERNS = [
    (
        "fake_kyc",
        "Fake KYC pattern #1 — imminent account block",
        "A message uses a KYC deadline to rush someone into an unfamiliar page that collects secrets.",
        ["KYC expires today", "account will be blocked", "KYC अधूरा", "KYC ಇಂದು ಮುಗಿಯುತ್ತದೆ"],
        ["Short deadline", "Unfamiliar KYC link", "PIN or OTP disclosure request"],
        ["Open the bank app yourself or visit the branch.", "Do not disclose a PIN or OTP."],
        ["rbi_awareness", "sbi_security"],
    ),
    (
        "fake_kyc",
        "Fake KYC pattern #2 — remote verification",
        "A supposed bank helper asks to see a screen or receive a password while pretending to update account records.",
        ["KYC pending", "screen share", "स्क्रीन शेयर", "OTP ಕಳುಹಿಸಿ"],
        ["Remote access during banking", "Password requested in reply"],
        [
            "End the remote session.",
            "Verify the request through an independently obtained bank number.",
        ],
        ["sbi_security"],
    ),
    (
        "upi_refund_collect_request",
        "UPI refund pattern #1 — collect approval",
        "An incoming request to debit money is described as a refund. The wording tries to hide the payment direction.",
        [
            "accept the UPI collect request",
            "PIN to receive",
            "पैसे पाने के लिए PIN",
            "ಹಣ ಪಡೆಯಲು UPI PIN",
        ],
        ["Payment approval presented as incoming credit", "PIN needed for a promised refund"],
        ["Read whether the app says pay or receive.", "Decline unexpected collect requests."],
        ["rbi_awareness", "sbi_security"],
    ),
    (
        "upi_refund_collect_request",
        "UPI refund pattern #2 — buyer QR code",
        "A fictional buyer sends a QR and asks the seller to scan and authorise it to receive an advance.",
        ["scan QR to receive", "QR scan karke PIN", "QR स्कैन", "QR ಸ್ಕ್ಯಾನ್"],
        ["Seller asked to authorise payment", "Unsolicited refund QR"],
        ["Do not authorise an unknown payment.", "Check the actual transaction in your bank app."],
        ["rbi_awareness"],
    ),
    (
        "digital_arrest",
        "Digital Arrest pattern #1 — video confinement",
        "An authority impersonator demands continuous video presence and secrecy, then asks for a money transfer.",
        ["digital arrest", "stay on video", "डिजिटल अरेस्ट", "ಡಿಜಿಟಲ್ ಅರೆಸ್ಟ್"],
        ["Threat of arrest on a call", "Isolation from family", "Transfer for verification"],
        [
            "End the call and contact someone you trust.",
            "Report suspected fraud using the official cybercrime portal.",
        ],
        ["mha_digital_arrest"],
    ),
    (
        "digital_arrest",
        "Digital Arrest pattern #2 — safe account transfer",
        "A forged-sounding investigation alleges misuse of the victim's account and demands savings for clearance.",
        ["safe account", "verification account", "जाँच के लिए पैसे", "ಸುರಕ್ಷತಾ ಖಾತೆ"],
        ["Savings moved to an unknown account", "Secrecy", "Threatening investigation story"],
        [
            "Do not move savings on a caller's instructions.",
            "Verify through official channels independently.",
        ],
        ["mha_digital_arrest"],
    ),
    (
        "fake_job_task",
        "Job task pattern #1 — withdrawal unlock fee",
        "Easy online tasks lead to demands for progressively larger deposits before any supposed earnings can be withdrawn.",
        ["task unlock fee", "premium recharge", "कमाई निकालने के लिए", "ಟಾಸ್ಕ್ ಶುಲ್ಕ"],
        ["Paying to unlock earnings", "Increasing deposit requirements"],
        ["Stop sending deposits.", "Keep screenshots of the task and payment demands."],
        ["rbi_awareness"],
    ),
    (
        "fake_job_task",
        "Job task pattern #2 — paid appointment",
        "A recruiter offers a job without a normal selection process but asks for advance fees to a personal account.",
        ["training kit", "security deposit before joining", "नौकरी पक्की", "ನೇಮಕಾತಿ ಶುಲ್ಕ"],
        ["Unsolicited offer", "Fee before an offer letter", "Personal payment destination"],
        [
            "Check the employer's independently found careers page.",
            "Do not pay an unknown recruiter.",
        ],
        ["rbi_awareness"],
    ),
    (
        "courier_customs",
        "Courier customs pattern #1 — prohibited parcel",
        "A parcel allegation becomes an intimidating call demanding an instant private payment to settle the matter.",
        ["prohibited items", "clearance fee to avoid arrest", "पार्सल में प्रतिबंधित", "ಪಾರ್ಸೆಲ್ ತಡೆದಿದೆ"],
        ["Parcel used as an arrest threat", "Payment to personal account"],
        ["Stop the call.", "Check parcel status through the courier's official service."],
        ["mha_digital_arrest"],
    ),
    (
        "courier_customs",
        "Courier customs pattern #2 — address repair page",
        "An unexpected parcel update links to a lookalike address-correction page seeking card details and an OTP.",
        ["address correction", "parcel-fix", "पता सुधारें", "ವಿಳಾಸ ತಪ್ಪಿದೆ"],
        ["Unexpected payment to repair delivery", "Card and OTP collected on an unknown page"],
        [
            "Check your original order instead of the supplied link.",
            "Do not submit financial credentials.",
        ],
        ["sbi_security"],
    ),
    (
        "electricity_bill",
        "Electricity bill pattern #1 — immediate disconnection",
        "A sudden disconnection warning directs the customer to a private helper rather than their usual billing channel.",
        ["electricity disconnects tonight", "Bijli cut hogi", "बिजली काट दी जाएगी", "ವಿದ್ಯುತ್ ಕಡಿತ"],
        ["Very short deadline", "Unknown callback number", "Personal payment account"],
        [
            "Check the bill using your existing utility app or service centre.",
            "Avoid the supplied callback number.",
        ],
        ["rbi_awareness"],
    ),
    (
        "electricity_bill",
        "Electricity bill pattern #2 — billing APK",
        "A caller claims a paid bill has not updated and requests an app installation or screen sharing to fix it.",
        ["billing APK", "payment not updated", "भुगतान अपडेट नहीं", "APK ಇನ್‌ಸ್ಟಾಲ್"],
        ["App from outside a trusted store", "Remote access request", "OTP to update a bill"],
        [
            "Do not install an app sent by the caller.",
            "Confirm your payment with the utility directly.",
        ],
        ["sbi_security"],
    ),
    (
        "investment_trading",
        "Investment pattern #1 — guaranteed windfall",
        "A trading group promises extraordinary risk-free growth and directs deposits outside a verified investment account.",
        ["money doubles", "guaranteed profit", "पक्का मुनाफा", "ಖಚಿತ ಲಾಭ"],
        ["Guaranteed high returns", "Personal account for investment"],
        [
            "Independently check the firm's registration and contact details.",
            "Do not rely on group testimonials.",
        ],
        ["rbi_awareness"],
    ),
    (
        "investment_trading",
        "Investment pattern #2 — withdrawal tax trap",
        "A dashboard displays profits but the operator repeatedly asks for fees before releasing funds.",
        ["withdrawal tax", "VIP trading", "निकासी से पहले शुल्क", "ಹಣ ತೆಗೆಯಲು ತೆರಿಗೆ"],
        ["Upfront fee to withdraw", "Screenshots substituted for actual withdrawals"],
        ["Stop further transfers.", "Preserve transaction records if reporting a loss."],
        ["rbi_awareness"],
    ),
    (
        "loan_app",
        "Loan app pattern #1 — release fee and permissions",
        "An unverified lender asks for an advance fee and excessive access to contacts or photos through an unfamiliar app.",
        [
            "loan release fee",
            "allow contact and photo access",
            "लोन जारी करने से पहले",
            "ಸಾಲಕ್ಕೆ ಮೊದಲು ಶುಲ್ಕ",
        ],
        ["Fee before disbursal", "Unnecessary phone permissions", "Untrusted APK"],
        ["Verify the lender independently.", "Do not grant access to contacts or photos."],
        ["rbi_awareness", "sbi_security"],
    ),
    (
        "loan_app",
        "Loan app pattern #2 — fabricated debt harassment",
        "Someone alleges an unexplained debt and threatens to humiliate the recipient using their contacts or images.",
        ["photos and contacts", "overdue without a loan", "संपर्कों को भेजेंगे", "ಫೋಟೋಗಳಿಗೆ ಪ್ರವೇಶ"],
        ["Threats to contacts", "Unexplained payment demand"],
        [
            "Save the threats and verify any claimed debt independently.",
            "Seek support from a trusted person.",
        ],
        ["rbi_awareness"],
    ),
    (
        "lottery_prize",
        "Prize pattern #1 — unsolicited winnings",
        "A prize arrives despite no entry, with an advance payment required before it can supposedly be delivered.",
        ["won without entering", "claim registration tax", "बिना भाग लिए", "ಭಾಗವಹಿಸದ ಲಾಟರಿ"],
        ["Unexpected prize", "Fee before release", "Countdown"],
        ["Do not pay a fee to an unsolicited prize sender.", "Verify the organiser independently."],
        ["rbi_awareness"],
    ),
    (
        "lottery_prize",
        "Prize pattern #2 — secret processing tax",
        "The sender describes a personal transfer as tax or processing and insists the recipient keep the windfall secret.",
        ["advance GST", "prize unlock", "इनाम शुल्क", "ಬಹುಮಾನ ಶುಲ್ಕ"],
        ["Tax paid to personal account", "Secrecy about an unexpected prize"],
        ["Do not share documents or pay the sender.", "Block suspicious follow-up requests."],
        ["rbi_awareness"],
    ),
    (
        "sextortion_threat",
        "Sextortion threat pattern #1 — edited image blackmail",
        "A sender claims to hold private or fabricated media and demands money under threat of distributing it.",
        ["edited video", "send it to your contacts", "नकली निजी वीडियो", "ನಕಲಿ ಖಾಸಗಿ ವೀಡಿಯೊ"],
        ["Blackmail", "Deadline for payment", "Threat to reputation"],
        ["Do not send more private material or money.", "Keep evidence and seek trusted support."],
        ["mha_digital_arrest"],
    ),
    (
        "sextortion_threat",
        "Sextortion threat pattern #2 — escalating secrecy",
        "The blackmailer forbids the person from seeking help and repeats payment demands after an earlier transfer.",
        ["do not ask anyone for help", "Police ko mat batana", "चुप रहें", "ಸಹಾಯ ಕೇಳಬೇಡಿ"],
        ["Isolation", "Repeated coercive payment demands"],
        ["Tell someone you trust.", "Preserve messages and report through official channels."],
        ["mha_digital_arrest"],
    ),
    (
        "otp_sharing",
        "OTP sharing pattern #1 — support caller",
        "A supposed support agent asks the recipient to read out or forward a login or transaction secret.",
        ["read out your OTP", "share your OTP", "OTP हमें भेजें", "OTP ನಮಗೆ ಹೇಳಿ"],
        ["Disclosure to a person", "Claim that a secret is needed to secure an account"],
        ["Keep your OTP private.", "End the call and check through the official bank app."],
        ["sbi_security"],
    ),
    (
        "otp_sharing",
        "OTP sharing pattern #2 — override the warning",
        "An impersonator tells the recipient to ignore the safety warning on an otherwise normal OTP notification.",
        ["ignore do not share", "warning ignore karna", "चेतावनी को अनदेखा", "ಎಚ್ಚರಿಕೆಯನ್ನು ಕಡೆಗಣಿಸಿ"],
        ["Request to ignore an anti-fraud warning", "Forwarding a credential"],
        ["Do not forward OTP messages.", "Use the bank's independent contact details if unsure."],
        ["sbi_security"],
    ),
    (
        "impersonation_relative",
        "Relative impersonation pattern #1 — new number",
        "A contact claims a familiar relationship from a new number, avoids calls and asks for immediate money.",
        ["new number", "I cannot take calls", "नए नंबर से", "ಹೊಸ ನಂಬರ್"],
        ["Unverified identity", "Avoiding voice verification", "Emergency transfer"],
        [
            "Call the person's previously saved number.",
            "Confirm the story with another trusted contact.",
        ],
        ["rbi_awareness"],
    ),
    (
        "impersonation_relative",
        "Relative impersonation pattern #2 — private emergency",
        "A hospital or accident story pressures a person into paying a stranger while keeping the request from others.",
        ["urgent hospital money", "keep it secret", "बिना किसी को बताए", "ತುರ್ತು ಹಣ"],
        ["Secrecy", "Different payment recipient", "Emotional urgency"],
        ["Verify the emergency independently before paying.", "Talk to a trusted family member."],
        ["rbi_awareness"],
    ),
    (
        "other",
        "Other pattern #1 — technical support credential trap",
        "A service-expiry or device-warning story asks for remote control, an untrusted installation or account secrets.",
        ["SIM expires", "remote access", "password to restore mail", "ರಿಮೋಟ್ ಪ್ರವೇಶ"],
        ["Unsolicited technical helper", "Credential request", "Untrusted installation"],
        [
            "Use the service's official app or known support channel.",
            "Do not give a caller remote control.",
        ],
        ["sbi_security"],
    ),
]

SOURCES = {
    "rbi_bank_domains": {
        "title": "RBI — Migration to .bank.in domain, 22 April 2025",
        "url": "https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12837&Mode=0",
        "scope": "Restricted bank namespace; syntax is not a live DNS or sender authentication check.",
    },
    "trai_headers": {
        "title": "TRAI — Commercial Communications Customer Preference amendment, February 2025",
        "url": "https://trai.gov.in/sites/default/files/2025-02/Regulation_12022025.pdf",
        "scope": "DLT header category suffixes and format; no individual registration claim.",
    },
    "rbi_awareness": {
        "title": "RBI — Consumer education and protection; awareness booklets",
        "url": "https://www.rbi.org.in/scripts/PublicationsView.aspx?Id=23794",
        "scope": "General financial-fraud awareness themes; not verbatim pattern documents.",
    },
    "mha_digital_arrest": {
        "title": "MHA / PIB — Cases of Digital Arrest Scams, 27 November 2024",
        "url": "https://www.pib.gov.in/Pressreleaseshare.aspx?PRID=2077948&lang=2&reg=48",
        "scope": "Authority impersonation, courier pretexts, blackmail and official reporting.",
    },
    "sbi_security": {
        "title": "SBI — Cyber Security",
        "url": "https://sbi.bank.in/en/web/personal-banking/cyber-security",
        "scope": "OTP/CVV confidentiality, remote-access and digital-banking awareness.",
    },
}


def write_jsonl(filename: str, records: list[dict]) -> None:
    """Write UTF-8 records with a final newline, keeping Indic scripts readable."""
    SEED.joinpath(filename).write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records),
        encoding="utf-8",
    )


def main() -> None:
    """Write exactly 60 scams, 40 legitimate messages and 25 reference patterns."""
    SEED.mkdir(parents=True, exist_ok=True)
    scams = []
    for category, messages in SCAMS.items():
        for language, text in zip(LANGUAGES, messages, strict=True):
            scams.append(
                {
                    "id": f"scam-{len(scams) + 1:03}",
                    "text": text,
                    "label": "scam",
                    "category": category,
                    "language": language,
                    "synthetic": True,
                    "source": SOURCE,
                }
            )
    for category, language, text in EXTRA_SCAMS:
        scams.append(
            {
                "id": f"scam-{len(scams) + 1:03}",
                "text": text,
                "label": "scam",
                "category": category,
                "language": language,
                "synthetic": True,
                "source": SOURCE,
            }
        )
    legit = []
    for language, messages in LEGITIMATE.items():
        for text in messages:
            legit.append(
                {
                    "id": f"legit-{len(legit) + 1:03}",
                    "text": text,
                    "label": "legitimate",
                    "category": "other",
                    "language": language,
                    "synthetic": True,
                    "source": SOURCE,
                }
            )
    patterns = []
    for index, (category, title, description, phrases, flags, actions, refs) in enumerate(
        PATTERNS, 1
    ):
        patterns.append(
            {
                "id": f"pattern-{index:03}",
                "title": title,
                "category": category,
                "description": description,
                "typical_phrases": phrases,
                "red_flags": flags,
                "what_to_do": actions,
                "synthetic": True,
                "source": SOURCE,
                "advisory_refs": refs,
            }
        )
    assert (len(scams), len(legit), len(patterns)) == (60, 40, 25)
    write_jsonl("scam_messages.jsonl", scams)
    write_jsonl("legit_messages.jsonl", legit)
    write_jsonl("scam_patterns.jsonl", patterns)
    SEED.joinpath("sources.json").write_text(
        json.dumps(SOURCES, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print("Wrote 60 synthetic scams, 40 legitimate messages and 25 pattern documents.")


if __name__ == "__main__":
    main()
