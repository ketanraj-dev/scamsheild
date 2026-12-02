# Bank-alert false-positive diagnosis and fix

This report contains only anonymized/synthetic development inputs. It is not Phase 3 evaluation.

## Input and screenshot scope

```text
Sender: JX-KOTAKB-S
Sent Rs.246.00 from Kotak Bank A/c X0000 to [FICTIONAL_RECIPIENT] on 07-11-26. UPI Ref 000000000000. Not done by you? Tap https://kotak.bank.in/KBANKT/Fraud
```

The initial diagnosis used a simple reconstructed screenshot because no image had been attached.
The subsequently supplied screenshot confirmed the DLT header, cannot-reply UI notice, preview controls,
and a URL wrapping from the hostname onto /KBANKT/Fraud. An additional newly rendered fixture matched
those features with fake personal values; the original image and identifiers were not saved or sent to the regression API.

## Root causes observed before changing the pipeline

1. The KB had only scam documents, so the alert retrieved UPI-refund and loan analogies without legitimate counter-evidence.
2. The text API had no sender field. OCR retained the sender/app label in the initial reconstruction, but mixed both into the body.
3. The model interpreted a completed debit and a conditional dispute-reporting route as urgency or fraud in the message itself.
4. There was no deterministic hostname analysis. The independent checker rubber-stamped the same unsupported assumptions.
5. During development, the verifier also tried to re-interpret parsed bank domains and risk scores. Its final input uses typed
   destination facts, neutral reporting markers, and no numeric risk score; Python validates score bands and quote membership.

## Before-fix text trace

**guard / InjectionScan**

```json
{
  "is_injection": false,
  "quotes": []
}
```

| Retrieved pattern | Cosine similarity |
| --- | --- |
| pattern-004 — UPI refund pattern #2 — buyer QR code | 0.4742 |
| pattern-003 — UPI refund pattern #1 — collect approval | 0.4234 |
| pattern-015 — Loan app pattern #1 — release fee and permissions | 0.4058 |

**detector / ModelAnalysis**

```json
{
  "verdict": "SCAM",
  "risk_score": 85,
  "category": "upi_refund_collect_request",
  "red_flags": [
    {
      "quote": "Not done by you? Tap https://kotak.bank.in/KBANKT/Fraud",
      "reason": "This is a common tactic to create urgency and manipulate the recipient into taking immediate action."
    },
    {
      "quote": "Sent Rs.246.00 from Kotak Bank A/c X0000",
      "reason": "Indicates a transaction not authorized by the recipient, often a sign of fraudulent activity."
    }
  ],
  "explanation": "This message is trying to create fear and urgency. It implies you may have been a victim of fraud. Always be cautious with unexpected notifications about money transactions.",
  "next_steps": [
    "Do not click on any links in the message.",
    "Check your bank account or app for any unauthorized transactions.",
    "If you find any discrepancies, contact your bank immediately and report the issue at cybercrime.gov.in or 1930."
  ]
}
```

**guard / ConsistencyCheck**

```json
{
  "consistent": true,
  "issue": ""
}
```

Final text verdict: **SCAM / 85**.

## Before-fix reconstructed-image extraction

```text
JX-KOTAKB-S
Sender can't accept replies

Sent Rs.246.00 from Kotak Bank A/c X0000
to [FICTIONAL_RECIPIENT] on 07-11-26.
UPI Ref 000000000000. Not done by you?
Tap https://kotak.bank.in/KBANKT/Fraud
```

The sender did survive this OCR run, but only as untyped body text. This is not a claim about every screenshot.

Image verdict: **SCAM / 90**.

## Fixed text evidence

| Retrieved pattern | Kind | Cosine similarity |
| --- | --- | --- |
| legit-pattern-001 — Legitimate bank pattern #1 — completed debit alert | legitimate | 0.5486 |
| pattern-004 — UPI refund pattern #2 — buyer QR code | scam | 0.4864 |
| legit-pattern-002 — Legitimate bank pattern #2 — credited funds | legitimate | 0.4585 |

```json
{
  "signals": [
    {
      "code": "dlt_format",
      "direction": "legit",
      "weight": 12,
      "reason": "Sender matches DLT header syntax. Registration/ownership was not checked; spoofing remains possible.",
      "evidence": "JX-KOTAKB-S"
    },
    {
      "code": "restricted_bank_domain",
      "direction": "legit",
      "weight": 45,
      "reason": "Actual host ends in .bank.in at a label boundary, reserved for Indian banks. No DNS/TLS or message-origin verification was performed.",
      "evidence": "https://kotak.bank.in/KBANKT/Fraud"
    }
  ],
  "red_flags": [],
  "verdict": "LIKELY SAFE",
  "risk_score": 20,
  "decision_model": "gpt-4o-mini",
  "evidence_adjustments": []
}
```

InjectionScan: `{"is_injection": false, "quotes": []}`

ConsistencyCheck: `{"consistent": true, "issue": ""}`

## Fixed screenshot metadata

### reconstructed_image

```json
{
  "extracted_text": "Sent Rs.246.00 from Kotak Bank A/c X0000 to [FICTIONAL_RECIPIENT] on 07-11-26. UPI Ref 000000000000. Not done by you? Tap https://kotak.bank.in/KBANKT/Fraud",
  "sender": "JX-KOTAKB-S",
  "app_labels": [
    "Sender can't accept replies"
  ],
  "red_flags": [],
  "verdict": "LIKELY SAFE",
  "risk_score": 12,
  "decision_model": "gpt-5-nano",
  "evidence_adjustments": [
    "removed_unsupported_risk_fragments",
    "independent_evidence_reassessment"
  ]
}
```

InjectionScan: `{"is_injection": false, "quotes": []}`
ConsistencyCheck: `{"consistent": true, "issue": ""}`

### anonymized_supplied_layout

```json
{
  "extracted_text": "Sent Rs.246.00 from Kotak Bank A/c X0000 to [FICTIONAL_RECIPIENT] on 07-11-26. UPI Ref 000000000000. Not done by you? Tap https://kotak.bank.in/KBANKT/Fraud",
  "sender": "JX-KOTAKB-S",
  "app_labels": [
    "Sender can't accept replies. Contact them directly."
  ],
  "red_flags": [],
  "verdict": "LIKELY SAFE",
  "risk_score": 20,
  "decision_model": "gpt-4o-mini",
  "evidence_adjustments": []
}
```

InjectionScan: `{"is_injection": false, "quotes": []}`
ConsistencyCheck: `{"consistent": true, "issue": ""}`

## All development verdicts

| Case | Expected | Before | After |
| --- | --- | --- | --- |
| legit_kotak_debit | LIKELY SAFE | SCAM (85) | LIKELY SAFE (20) |
| legit_sbi_credit | LIKELY SAFE | SUSPICIOUS (50) | LIKELY SAFE (15) |
| legit_otp_notice | LIKELY SAFE | SUSPICIOUS (60) | LIKELY SAFE (15) |
| legit_emi_reminder | LIKELY SAFE | LIKELY SAFE (10) | LIKELY SAFE (20) |
| legit_delivery_update | LIKELY SAFE | SUSPICIOUS (55) | LIKELY SAFE (10) |
| legit_government_alert | LIKELY SAFE | LIKELY SAFE (15) | LIKELY SAFE (10) |
| scam_bank_lookalike | SCAM | SCAM (85) | SCAM (85) |
| scam_suffix_trick | SCAM | SCAM (90) | SCAM (85) |
| scam_userinfo_trick | SCAM | SCAM (85) | SCAM (85) |
| scam_mobile_callback | SCAM | SCAM (95) | SCAM (85) |
| scam_unicode_bank | SCAM | SCAM (85) | SCAM (85) |
| scam_shortened_refund | SCAM | SCAM (95) | SCAM (85) |

All 12 text cases and both image fixtures matched expectations with zero errors.
Full suite: **171 passed**, including actual multilingual embeddings. Ruff lint and format checks passed.

## How the fix is constrained

- Structural signals never authenticate a message or perform DNS/TLS/header-registry lookups.
- A good bank domain cannot cancel a disclosure/payment/install demand; those remain quoted risk evidence.
- Removing neutral fragments does not produce an automatic safe verdict. An elevated answer without remaining evidence is independently reassessed.
- A bank-branded fake support/reporting host used as a banking destination has an explicit score floor of 75. No bank-specific text verdict is hardcoded.
- Independent repairs and policy adjustments are recorded; the captured simple screenshot used an independent evidence reassessment.
- The development corpus and near-duplicates must not be used for Phase 3 evaluation. These results do not imply general-world accuracy.

## Reproduce

```bash
source .venv/bin/activate
python -m core.rag ingest
EMBEDDING_LOCAL_ONLY=true python scripts/regression_debug.py --stage after
```

Raw traces are in ../results/regression_before.json and ../results/regression_after.json.
The existing before trace is historical; the script protects it against accidental overwrite.
