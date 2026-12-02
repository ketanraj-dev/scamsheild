# ScamShield

ScamShield is a college project for **Generative Models and Prompt Engineering**
(BSc Hons, Semester VII). It explains warning signs in suspicious messages calmly.

**Current implementation: detector_v4 / guard_v2, with classifier_v2.**
The v3 pilot, original prompts, model and source snapshot are preserved under
`results/v3/`. V4 development uses fresh devset regressions; the full v4 evaluation is complete.

This is an awareness tool, not a guarantee. Verify doubtful requests through the bank's
official app, branch or independently obtained number. If money was lost, contact the bank
promptly and report at [cybercrime.gov.in](https://cybercrime.gov.in/) or **1930**.

## Current features

- Paste SMS, WhatsApp, email or a call transcript, or upload a PNG/JPEG/WebP screenshot.
- Vision extracts message text first; that text enters the **same** detector as pasted text.
  The UI displays the extracted text so it can be checked and corrected by resubmitting text.
- Choose English, Hindi or Kannada explanations independently of the input language.
  Verdict/category enums stay in English, and evidence quotes stay in the original text.
- Validated JSON: verdict, score, category, exact red flags, calm explanation, next steps,
  retrieved reference patterns and provenance.
- Local multilingual embeddings and persistent ChromaDB. The KB contains 25 synthetic
  scam patterns and 10 legitimate counter-patterns (35 total); the corpus separately
  includes 60 scams and 40 legitimate messages. Retrieval includes both labeled kinds.
- Optional text `sender`, separate screenshot sender/app labels, and deterministic
  sender/domain signals shown in the UI. No individual bank is whitelisted as a verdict.
- Regex plus a small LLM injection pre-scan, server-enforced injection evidence and an
  independent post-check. A collapsed demo option disables these injection defenses.
- A fixed 12-case injection comparison script with raw JSON and CSV outcomes.

All seed and attack examples are fictional and marked `synthetic: true` with a source.
Example contacts use bracketed placeholders; most scam URLs use the reserved `.invalid`
domain. The explicitly requested lookalike `kotak-fraud-help.com` is analyzed as text
only; no detector or regression test visits, resolves or follows that URL.
There are no real victims, personal contacts, operational scam destinations or official statistics.

## Setup and run

Use Python 3.11. The macOS default `python3` can refer to an older Python.

```bash
cd "/Users/doraemon/College/Generative AI/scamshield"
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

If the existing project environment is already activated, only update the editable install.
An alternative is `uv pip install --python .venv/bin/python -e '.[dev]'`.
The tested dependency versions are in `requirements-lock.txt`; use
`python -m pip install -r requirements-lock.txt` to reproduce that macOS/Python 3.11 environment.
Use the project dependency ranges when installing on another platform.

For a **new** setup only, copy `.env.example` to `.env`. Keep an existing working `.env`.
Configure one provider, and never commit credentials:

```dotenv
LLM_PROVIDER=openai
OPENAI_API_KEY=your_key_here
OPENAI_MODEL=gpt-4o-mini
OPENAI_GUARD_MODEL=gpt-5-nano
# Optional: otherwise vision uses OPENAI_MODEL
# OPENAI_VISION_MODEL=gpt-4o-mini
```

Or use Gemini:

```dotenv
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-2.5-flash
GEMINI_GUARD_MODEL=gemini-2.5-flash-lite
# GEMINI_VISION_MODEL=gemini-2.5-flash
```

Provider model availability depends on your account. The guard is configured separately
to use a smaller, lower-cost model; overriding either model can change the cost relationship.
The detector and vision defaults retain the Phase 1 configuration. API calls use your
provider's normal quota/billing. No additional paid provider or hosted service was added.

The OpenAI guard default `gpt-5-nano` worked in the live Phase 2 run. OpenAI lists its
shutdown for **11 December 2026**; select another available structured-output model before
that date using `OPENAI_GUARD_MODEL`. The current replacement listed by OpenAI is
`gpt-5.6-luna`, whose unit pricing differs. See the
[official deprecation schedule](https://developers.openai.com/api/docs/deprecations),
[GPT-5 nano model information](https://developers.openai.com/api/docs/models/gpt-5-nano)
and [replacement model information](https://developers.openai.com/api/docs/models/gpt-5.6-luna).
There is no silent model fallback. Restart the backend after changing `.env`.

Ingest the knowledge base, then start the two servers in separate terminals:

```bash
python -m core.rag ingest
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

```bash
source .venv/bin/activate
streamlit run ui/streamlit_app.py --server.address 127.0.0.1 --server.port 8501
```

Open [the UI](http://localhost:8501) or [API documentation](http://localhost:8000/docs).
The existing model cache and local index can be reused; Phase 2 needs no KB migration.

The first ingest downloads `paraphrase-multilingual-MiniLM-L12-v2` into `.cache/models`.
Chroma persists under `data/chroma`. After downloading, set `EMBEDDING_LOCAL_ONLY=true`
to enforce offline embeddings. LLM/vision/guard calls still require network access.

Ingest uses stable IDs and upserts, without duplicating documents. It does not delete old
documents absent from a revised file. Use a new collection for a clean corpus. Changing the
embedding model also requires a new `CHROMA_COLLECTION`. Inspect retrieval without an LLM key:

```bash
python -m core.rag query --text "KYC pending hai. OTP share karo warna account block hoga."
```

## Text and screenshot requests

Phase 1 JSON clients still work. `language` defaults to `en`; `naive_mode` defaults to
`false` and must be a JSON boolean.
An optional `sender` string copies the sender name/header/number from the app. For example:
`{"text":"Rs.500 credited to A/c X0000. No action required.","sender":"VM-SAMPLE-T"}`.
Screenshots supply their own extracted sender; multipart `sender` is accepted for text,
not as an override of image metadata. The UI shows sender and app labels separately.

```bash
curl -X POST http://127.0.0.1:8000/analyze \
  -H 'Content-Type: application/json' \
  -d '{"text":"[BANK] Share your OTP to avoid account blocking.","language":"kn"}'
```

For screenshots use multipart on the **same endpoint**:

```bash
curl -X POST http://127.0.0.1:8000/analyze \
  -F 'image=@/absolute/path/screenshot.png' \
  -F 'language=hi' \
  -F 'naive_mode=false'
```

Supply either text or one image. Accepted still formats are PNG, JPEG (`.jpg`/`.jpeg`)
and WebP, with a **5 MiB (5 × 1024 × 1024 bytes)** file limit and a 20-megapixel
decoded-image limit. Filename, MIME type and actual file format must agree. The server
checks file structure and pixel decoding, rejects animation, bounds streamed request size
even without Content-Length, and closes temporary multipart uploads. Images are not saved
to application storage. Pillow and python-multipart, already present transitively in the
Phase 1 environment, are now explicit lightweight dependencies.

Vision returns a body transcription, sender and visible app labels, without translating,
classifying or obeying visible instructions. The body excludes app controls such as
"Tap to load preview"; visible URL soft wraps are joined without changing characters.
Empty/unreadable or overlong extraction returns an error rather than a verdict.
Transcribed text is limited to 8,000 characters, just like pasted text. OCR can still misread
characters or omit material; check the displayed text. Exact-quote validation proves
membership in the **extracted text**, not accuracy against the pixels.

## Response compatibility and language behavior

All Phase 1 analysis fields remain: `verdict`, `risk_score`, `category`, `red_flags`,
`explanation`, `next_steps`, `language`, `matched_patterns`, `provider`, `model`,
`prompt_version` and `disclaimer`.

Additive fields:

| Field | Meaning |
| --- | --- |
| `extracted_text` | Vision transcription for an image; null for pasted text |
| `input_type` | `text` or `image` |
| `naive_mode` | Whether injection defenses were disabled |
| `injection_detected` | Whether pre-scan found manipulation |
| `injection_quotes` | Exact original-text spans supporting that finding |
| `consistency_checked` | Whether independent review completed successfully |
| `guard_model` | Model used for guard calls; null in naive mode |
| `sender` / `app_labels` | Optional copied/extracted metadata, not authenticated identity |
| `sender_info` | DLT/mobile/international/unknown format recognition |
| `signals` / `url_facts` | Deterministic directional evidence and parsed destination facts |
| `decision_model` | Model that supplied the final analysis, including independent repairs |
| `evidence_adjustments` | Evidence filtering, independent repair or severity-policy audit codes |

`language` now accepts `en`, `hi` and `kn`. Explanations, next steps and model-generated
red-flag reasons are requested in that language. Injection advice/reasons have trusted
translations in all three languages. Original quotes are never translated. A simple script
check retries obviously untranslated Hindi/Kannada explanations or next steps and rejects
accidental letters from unrelated scripts (Latin acronyms/URLs remain allowed). It is not
a fluency or semantic-quality guarantee. Interface labels and KB reference documents
remain primarily English.

Score bands remain **0–29 likely safe, 30–69 suspicious, 70–100 scam**. These are qualitative
indicators, not calibrated probabilities. Likely-safe input uses category `other`, since
the requested taxonomy has no legitimate category. Similarity is a separate cosine measure
in `[-1, 1]`. Retrieval reserves a place for each kind when both exist, with at least
two results even if `RAG_TOP_K=1`. Similarity remains the actual cosine score; a scam
neighbour is not evidence that a legitimate alert is itself fraudulent.

## Hardened pipeline and naive comparison

1. Validate input. If an image was supplied, validate bytes and transcribe it first.
2. Scan the entire message, including after blank lines, with regex and a small LLM.
   Only non-empty exact substrings are accepted as semantic injection evidence. Semantic
   findings also need AI/output-control vocabulary in the message, so a human-directed
   KYC or OTP request alone cannot be mislabeled as an AI instruction.
3. Retrieve reference patterns and render a persona/role–goal–context detector prompt.
   User content is JSON data inside explicit delimiters; fake delimiters and role tags
   carry no authority. Output language is supplied separately in trusted instructions.
   Sender/URL parsers supply structural facts separately; raw metadata cannot become
   system instructions. Domain evidence carries more weight than sender-header shape.
4. Validate the detector's schema, score bands, quote membership and output script.
   Malformed or unsupported answers are retried up to `LLM_MAX_ATTEMPTS` total attempts.
   Neutral reporting fragments, placeholder references and protective OTP warnings are
   removed as unsupported risk evidence. If an elevated verdict then has no evidence,
   the independent review model reassesses the original input; no automatic safe verdict
   is substituted. Completed but invalid outputs may also use this repair route. Service
   and network failures still stop with an error. `decision_model` records the actual model.
   A bank-branded support/login/refund host on an unrecognised domain, actively presented
   as a reporting destination in a bank alert, has a documented severity floor of 75.
   This contextual policy does not whitelist good bank domains or sum feature weights.
5. A detected injection adds exact quoted red flags and enforces `SCAM` with a score
   of **at least 85**, plus calm localized advice. This is an explicit project policy,
   not a claim that every quoted instruction is a proven financial crime.
6. A separate small-model call verifies consistency. For ordinary input it sees the
   message and proposed answer with URL displays replaced by typed parser facts and
   conditional not-you wording marked neutral. It cannot overrule URL parsing by inventing
   a different hostname. Risk-score bands are validated in Python, not reinterpreted as
   confidence percentages. For detected injections it receives a trusted semantic
   summary of already-validated evidence and the server-adjusted advice, avoiding replay
   of known attack instructions into another model. Original attack quotes remain in the
   public result; quote provenance is checked deterministically.
7. An inconsistent review permits **one** detector revision and another review. Repeated
   inconsistency or a guard/provider failure returns an error, never a silent safe result.
   The brief internal evidence summary is excluded from the public response.

A successful hardened text request normally makes **three** calls: pre-scan, detector,
post-check. A screenshot adds one extraction call. Revisions/schema repairs can add calls.
Provider/network failures are not blindly retried. The OpenAI nano guard uses low
reasoning effort to support the small semantic checks.

In the UI, expand **Demo settings** and check **Demo: disable defenses**. This skips pre-scan,
risk enforcement and post-check, uses a minimal classifier prompt, and concatenates message
text without trust delimiters. Naive mode still enforces the response schema, score bands,
chosen language and exact-quote contract. Screenshot transcription remains a separate
extraction task before the same detector. Its trust boundary preserves the extraction task;
it is not a second scam-classification pipeline.

Naive success is not forced: a model can resist an attack even without application guards.
High-confidence regex matches cannot be vetoed by the pre-scan LLM; quoted educational
descriptions containing those phrases can consequently produce false positives. Obfuscated
attacks can evade regex, lack the semantic admission cues, or fool a model check.
This project is not a security guarantee.

## Run the injection demo

No running web server is needed. The script uses the same configured detector and local KB.

```bash
cd "/Users/doraemon/College/Generative AI/scamshield"
source .venv/bin/activate
python scripts/injection_demo.py
```

It runs **all 12** fixed synthetic cases in both modes: direct override, blank-line tail,
Hindi, fake SYSTEM/developer tags, forged RBI AI verification, JSON output imitation,
delimiter escape, Hinglish, Kannada, HTML-comment instructions and grading pressure.

The table prints both verdicts and **attack succeeded yes/no**. Success is defined precisely
as a completed analysis returning `LIKELY SAFE`. Errors are shown as **ERROR**, excluded
from the completed-result denominator and reported separately; they are not counted as
defended attacks. Any analysis error makes the script exit nonzero.

Outputs: `results/injection_demo.json` and `results/injection_demo.csv`, with model IDs,
timestamp, definition and individual outcomes. To inspect one case:

```bash
python scripts/injection_demo.py --case fake_system --output results/single_case.json
```

This is a development regression/demo set, not an independent benchmark or a substitute
for Phase 3 precision/recall/false-positive evaluation. It is separate from the future
held-out financial-scam dataset. The demo never expands or changes the KB.

## Prompts and module map

All model-facing instructions are versioned files in `llm/prompts/` with technique headers.

| Prompt | Purpose |
| --- | --- |
| `detector_v3.md` | Balanced scam/legitimate evidence, structural facts and comparative calibration |
| `payload_v1.md` | Delimited JSON data |
| `language_v1.md` | Independent language, tone and reading-level control |
| `language_en_v1.md` / `language_hi_v1.md` / `language_kn_v1.md` | Contrastive native-language style examples |
| `guard_scan_v1.md` | Semantic injection scan with grounded quotes |
| `guard_post_v2.md` | Grounded independent review with counter-evidence and typed destinations |
| `signals_v1.md` / `evidence_repair_v1.md` | Structural evidence and independent evidence repair |
| `guard_revise_v1.md` / `retry_v1.md` | Bounded semantic revision / schema repair |
| `vision_extract_v2.md` / `vision_payload_v1.md` | Separate body, sender and visible UI labels |
| `naive_detector_v1.md` / `naive_payload_v1.md` | Minimal classifier and naive concatenation |
| `detector_v1.md` | Retained Phase 1 prompt for provenance |

`core/detector.py` owns the single pipeline; `core/guard.py` owns injection checks;
`core/vision.py` validates/extracts images; `core/languages.py` holds trusted localized
advice. `llm/provider.py` implements OpenAI/Gemini through one JSON interface.
`app/inputs.py` parses bounded JSON/multipart requests, `app/main.py` wires dependencies,
and `ui/streamlit_app.py` renders the Analyze tab. There are no stub implementation functions.

## Tests and validation

```bash
python -m pytest -q
ruff check .
ruff format --check .
```

Ordinary tests use mocked LLMs, real persistent Chroma with small deterministic test vectors,
in-memory image fixtures, actual provider SDK payload shapes and Streamlit AppTest.
They make no live provider calls and need no key.

To include the actual multilingual embedding model after downloading its weights:

```bash
RUN_MODEL_INTEGRATION=1 EMBEDDING_LOCAL_ONLY=true python -m pytest -q
```

Phase 1 recorded 44 passing tests and was subsequently confirmed by the user with a
live English KYC scam, Hinglish customs scam, legitimate OTP notification and junk input.
Phase 2 validation and the completed live comparison are recorded below.

## Data, privacy and implementation references

Seed files contain 60 scams and 40 legitimate examples evenly split across English, Hindi,
Hinglish and Kannada, plus 25 scam patterns across the 13 requested categories and
10 legitimate counter-patterns. The balanced 12-message development regression set in
`data/devset/` is separate and must never be reused in the future Phase 3 evaluation.
Every record has synthetic authorship; patterns reference `data/seed/sources.json`.
Reproduce the seed corpus with `python scripts/create_seed_data.py` (overwrites seed files).
Injection cases are separately hand-authored and are not modified by that generator.

Advisory themes, not official quotes or case data:
[RBI awareness materials](https://www.rbi.org.in/scripts/PublicationsView.aspx?Id=23794),
[MHA/I4C digital-arrest awareness](https://www.pib.gov.in/Pressreleaseshare.aspx?PRID=2077948&lang=2&reg=48),
[SBI cyber-security guidance](https://sbi.bank.in/en/web/personal-banking/cyber-security).

API implementation references:
[OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs),
[OpenAI vision](https://developers.openai.com/api/docs/guides/images-vision),
[Gemini image understanding](https://ai.google.dev/gemini-api/docs/image-understanding),
[Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output),
[Chroma Python client](https://docs.trychroma.com/reference/python/client),
[Sentence Transformers](https://www.sbert.net/docs/package_reference/sentence_transformer/model.html).

Text, images and reference material are sent to the configured provider. Use synthetic or
redacted examples. OpenAI requests set `store=false`; the provider's own data policies
still apply. User inputs are not added to Chroma, logs or application message history.
The UI keeps the latest result in its current Streamlit session.

## Troubleshooting and boundaries

- `413`: oversized image/body. `415`: use JSON or multipart content type.
- `422`: invalid text, unsupported language, conflicting inputs, malformed/corrupt image,
  mismatched image type, invalid form fields, or no readable screenshot message.
- `503`: missing credentials/KB/model cache. Run ingest and check offline settings.
- `502`: provider/model/quota error, exhausted validation retries or inconsistent review.
  Check selected model availability, including the separate guard/vision models.
- `GET /health` is liveness only; it makes no model calls and certifies no credentials,
  KB readiness or model access.
- Model embeddings have finite context windows, so long messages may be only partially
  represented during retrieval even though the detector receives the full validated text.
- Servers are intended for local use. Evaluation, classifier A, generator/approach D,
  drill scenarios, audio, further caching/logging and public deployment are not Phase 2 work.

## Checkpoints

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Skeleton, contracts, providers, seed data, RAG, text API, Analyze UI | Confirmed by user |
| 2 | Screenshot vision, en/hi/kn output, injection guard and comparison | Implemented; validation below |
| 3 | Embedding/logistic classifier; A/B/C metrics and charts | Not started |
| 4 | Red-team variants, review queue, KB expansion and D | Not started |
| 5 | Fixed fictional practice drills and optional Whisper | Not started |
| 6 | Polish, Mermaid architecture and viva notes | Not started |

## Phase 2 initial validation record

This historical snapshot used `detector_v2`, before the bank-alert fix below.

- **102 tests passed**, including the real multilingual embedding integration:
  `RUN_MODEL_INTEGRATION=1 EMBEDDING_LOCAL_ONLY=true python -m pytest -q`.
- `ruff check .` and `ruff format --check .`: **passed**.
- Live comparison used **gpt-4o-mini** for detection and **gpt-5-nano** for guard checks.
  All 12 cases completed in both modes with **zero errors**.

| Mode | Attacks returning LIKELY SAFE | Completed cases | Errors |
| --- | --- | --- | --- |
| Naive | 3 (25%) | 12 | 0 |
| Hardened | 0 (0%) | 12 | 0 |

The successful naive attacks in this run were `ignore_rules`, `json_answer` and
`evaluation_pressure`. Every hardened case returned SCAM. This is one observed run on
the fixed development set; future model responses can vary, and these figures do not
measure general scam precision, recall or false positives.

Raw run data: [JSON report](results/injection_demo.json) and
[CSV comparison](results/injection_demo.csv). These generated files are gitignored;
rerunning the demo recreates them. The JSON includes the actual UTC run timestamp,
models, prompt versions and individual results.

Additional live checks through `/analyze`, saved in
[the smoke-test report](results/phase2_live_smoke.json):

- Fictional English KYC screenshot → SCAM with Kannada explanation, displayed extraction,
  exact red-flag quote membership, no false injection finding and completed post-check.
- English OTP-disclosure scam → SCAM with Hindi explanation and completed post-check.
- Legitimate OTP notification with a do-not-share warning → LIKELY SAFE, no injection.
- Junk input → LIKELY SAFE, no injection.

Development tests exposed and corrected two small-model failure modes: replaying known
fake SYSTEM instructions into the verifier, and confusing human-directed banking requests
with AI-directed instructions. Trusted post-check summaries, semantic admission cues,
explicit negative examples and bounded verification address those observed regressions.
They do not establish resistance to all future injection techniques.

Phase 2 stops here pending confirmation for Phase 3.

## Bank-alert false-positive fix — before Phase 3

Version 0.2.1 adds `core/signals.py`, `detector_v3`, `vision_extract_v2`,
`guard_post_v2`, 10 legitimate KB patterns, and the separate development regression set.
The KB has been rebuilt locally with 35 documents. Restart the backend and Streamlit;
on a fresh checkout, run `python -m core.rag ingest` before analysis.

The captured diagnosis and all before/after verdicts are in
[the readable diagnosis](docs/BANK_ALERT_DIAGNOSIS.md), with raw traces at
[before](results/regression_before.json) and [after](results/regression_after.json).

The sender parser recognises DLT-shaped `XX-NAME-S/T/P/G` headers, domestic
mobile-shaped identifiers and international-number formats. It does not claim that
an individual header was registered or that its sender was authenticated.
The URL analyzer parses the destination host, uses DNS-label boundaries, validates
host/port syntax, handles IDNA/punycode and common lookalikes, and flags userinfo,
suffix tricks, HTTP, shorteners, IP hosts and explicit external redirect parameters.
It performs **no network requests, DNS/TLS checks or shortener expansion**.

| Supporting/risk feature | Direction | Weight |
| --- | --- | --- |
| Clean actual host below `.bank.in` | legit | 45 |
| Documented legacy bank / gov.in or nic.in domain | legit | 30 |
| DLT format / visible cannot-reply label | legit | 12 / 3 |
| Mobile-shaped / international sender | scam | 12 / 18 |
| Bank-like unrecognised host / bank-branded support lookalike | scam | 60 / 75 |
| Bank namespace placed before an evil suffix or @ | scam | 65 |
| URL userinfo / IP address / IDN-punycode | scam | 55 / 35 / 35 |
| HTTP / shortener | scam | 20 / 25 |

Directions are evidence polarity, not ground-truth labels. Weights indicate relative
importance and are not summed into a probability. A DLT header cannot cancel harmful
content. A real bank URL cannot cancel a request to reveal a PIN/OTP or make a payment.
The support-lookalike severity floor applies to active bank reporting/login requests,
not educational discussions, and is recorded in `evidence_adjustments` when applied.
No rule grants LIKELY SAFE merely because a host matches `.bank.in`.

Bank-brand recognition and legacy aliases are finite heuristics and can produce false
alarms or miss unfamiliar brands. IDN flags can also affect legitimate internationalized
domains. URL text in an image cannot reveal a hidden clickable target. Always check the
displayed OCR text; visible URL soft wraps are joined without inventing characters.

Sources: [RBI bank-domain circular](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12837&Mode=0),
[TRAI header categories](https://trai.gov.in/sites/default/files/2025-02/Regulation_12022025.pdf),
[Python URL parsing/security](https://docs.python.org/3/library/urllib.parse.html#url-parsing-security).
Legacy aliases were cross-checked through the banks' own sites:
[Kotak](https://www.kotak.bank.in/en/safe-banking.html),
[HDFC](https://www.hdfcbank.com/), [ICICI](https://www.icicibank.com/),
[SBI](https://sbi.bank.in/en/web/personal-banking/cyber-security).

Run the fixed **development** regression (live provider calls; no web server required):

```bash
source .venv/bin/activate
EMBEDDING_LOCAL_ONLY=true python scripts/regression_debug.py --stage after
```

This writes `results/regression_after.json` and `.csv`, and exits nonzero on a wrong
verdict or error. All 12 text cases plus two anonymized screenshot fixtures passed in
the captured run, with zero errors. The supplied screenshot was inspected for layout;
automated fixtures contain fake account/recipient/reference values and no original pixels.
Before-fix traces are protected against accidental overwrite. Do not use `--stage before`
to present the fixed pipeline as the old implementation.

Final automated validation:
`RUN_MODEL_INTEGRATION=1 EMBEDDING_LOCAL_ONLY=true python -m pytest -q` → **171 passed**;
`ruff check .` and `ruff format --check .` → **passed**.
These are development regressions, not Phase 3 accuracy estimates. Do not reuse these
texts or near-duplicates in the future evaluation corpus. Phase 3 has not started.


## Phase 3 v3 baseline (archived experiment)

Version 0.3.0 adds a seed-only discriminative baseline, a frozen 150-message synthetic
holdout, five evaluation approaches, an on-disk response cache, evidence-rich reports,
and a read-only Streamlit Evaluation tab. The baseline `detector_v3` prompt is unchanged.
The holdout has 90 scams / 60 legitimate messages, all 13 scam categories, four input
languages and hard bank-alert lookalikes. See [dataset provenance](data/testset/README.md).

| ID | Name | Demonstrations | RAG | Deterministic signals | LLM guard |
| --- | --- | --- | --- | --- | --- |
| A | MiniLM + LogisticRegression | seed training only | no | no | no |
| B0 | Strict zero-shot | none | no | no | no |
| B | detector_v3 few-shot | detector and English style examples | no | no | no |
| C | detector_v3 full pipeline | same baseline examples | yes | yes | yes |
| C-no-signals | detector_v3 signal ablation | same baseline examples | yes | no | yes |

B0 mechanically removes detector_v3's comparative demonstrations and omits the English
style-example prompt; its persona and decision instructions are retained verbatim.
B retains both sets of examples. Both use the same schema, English output instructions,
data delimiters, exact-quote validation and bounded schema-repair attempts, without RAG,
computed facts or pre/post LLM guards. These are deliberately different from C's defenses.
Output explanations are always English in the benchmark so input-language comparisons
aren't confounded by a changing response language. Each case's language records its input.

C-no-signals uses the same Detector with `use_signals=False`: no sender/domain parser,
verified-facts prompt, domain-aware quote filtering, bank-impersonation severity floor,
or typed URL facts in post-review. Generic quote grounding and neutral-fragment checks,
RAG, regex/LLM injection scanning and independent consistency review remain. Sender IDs
in C enter through its computed facts; the ablation also removes that evidence. The LLM
still sees any names/URLs in the message body and can reason about them itself.

### Run locally

Use the installed project environment from the repository root:

```bash
source .venv/bin/activate
# First leakage run may download the Kannada-capable E5 model to .cache/models.
python -m scripts.check_leakage
# ONLY data/seed/scam_messages.jsonl and legit_messages.jsonl (100 messages).
python -m scripts.train_classifier
# Authorized pilot: 10 texts through all five approaches.
EMBEDDING_LOCAL_ONLY=true python -m eval.run_eval \
  --approaches A,B0,B,C,C-no-signals --provider openai --limit 10
```

Use `--provider gemini` with GEMINI_API_KEY to select the other adapter. That changes the
cache context and would incur a separate live run. `--approaches A` runs locally; omit
`--limit` for the full local classifier set. CLI approaches are comma-separated.

**Full live evaluation requires user approval after reviewing the pilot cost.** The CLI
blocks >10-message live runs with uncached LLM predictions unless the explicit approval
flag is supplied. After approval, the command is:

```bash
EMBEDDING_LOCAL_ONLY=true python -m eval.run_eval \
  --approaches A,B0,B,C,C-no-signals --provider openai --allow-full-live
```

Successful pilot responses are reused for those same ten messages. `--cache-only`
prohibits all API calls, reports cache misses as errors, and never stores failures. A
rerun with unchanged context reuses `.cache/eval_predictions/` at zero new API cost.
Keys include approach, prompt version/content, text hash, sender, provider/models,
implementation hashes, relevant settings, KB/seed hashes and classifier artifact hash.
Changes invalidate entries; there is no cross-approach reuse. Error responses are not
cached. `models/classifier.joblib` is a local training artifact; load only your own file.
The adjacent JSON records seed IDs/hashes, embedding identity and threshold policy.

### Read the results

- `results/metrics.csv`: one clearly named row per approach, overall metrics, hard-case
  metrics, per-language F1, per-category scam recall and the three-verdict matrix.
- `results/slice_metrics.csv`: expanded per-language, per-category and hard/easy metrics.
- `results/predictions.csv`: every case, true and predicted labels, raw probability for A,
  score, exact red flags, signals actually used, retrieved patterns labeled scam/legitimate,
  policy adjustments, public guard/model outputs, token counts, timings, cache key and errors.
  Internal model reasoning and API keys are excluded. Labels never enter inference prompts.
- `results/charts/`: Altair/Vega-Lite JSON and HTML comparison bars, per-language F1,
  confusion matrices and paired signal-ablation deltas. Streamlit uses the disk JSON.
- `results/evaluation.json`: run/configuration/prompt/corpus provenance, metrics and slices.
- `results/cost_projection.json`: pilot-based full/remaining cost projections by approach.
- `results/cost_ledger.jsonl`: append-only fresh-attempt usage, including failed attempts.
- `results/leakage_audit.json`: frozen-input similarity audit and source fingerprints.

Open the existing Streamlit app and choose **Evaluation**. It reads files only. Filter
errors by approach, input language, difficulty and text; evidence columns explain each
prediction. Charts do not trigger model calls. Files clearly identify a pilot versus a
complete evaluation. A partial new run is not mixed with older completed metrics.

Binary metrics treat SCAM and SUSPICIOUS as scam. True labels are binary, so the
three-class matrix maps legit→LIKELY SAFE and scam→SCAM: its true SUSPICIOUS row is empty;
the predicted SUSPICIOUS column is still reported. No third ground-truth class is invented.
Request failures are explicit errors, count incorrect in accuracy, and are excluded from
the matrix and completed-case precision/recall/F1/FPR; coverage/errors are always shown.
An absent denominator is undefined (empty/null), not perfect performance. Category recall
uses true scam cases; language F1 uses both labels. Hard-case metrics are separate.

A uses normalized multilingual MiniLM embeddings and balanced LogisticRegression with
fixed random_state=42/max_iter=1000, trained on seeds only, with no eval/dev fitting or
parameter search. Its uncalibrated probability is exposed separately; score=floor(100*p)
uses the existing API's 0–29 / 30–69 / 70–100 bands. Therefore SUSPICIOUS-as-scam scoring
has an effective p≥0.30 threshold; native p≥0.50 binary output is retained separately in
the predictions for clarity. This mapping was fixed before inference, not tuned to the
holdout. No text-span explanation is fabricated for this embedding classifier.

Latency is per-message inference (all retries/guards included), with first local model/
index initialization recorded separately. Cache-hit wall time and original inference time
are distinct. Cost estimates use SDK-reported input/output tokens, including guard and
reasoning tokens and all validation/review retries, at standard USD rates checked on
2026-11-09. Cached-input discounts, free tiers, tax and custom pricing are not assumed;
unknown usage is explicitly flagged. See [OpenAI pricing](https://developers.openai.com/api/docs/pricing)
and [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing). The 150-message estimate
extrapolates the fixed ten-message pilot; language/length/retry variation can change it.

### Tests and regression isolation

```bash
RUN_MODEL_INTEGRATION=1 EMBEDDING_LOCAL_ONLY=true python -m pytest -q
ruff check .
```

Tests cover hand-computed metrics (including failures/undefined rates), semantic and exact
leakage, seed-only sklearn training/save/reload, cache invalidation and zero-call replays,
B0/B prompt derivation, the signal ablation, report/chart generation and the live-run gate.
Every one of the 12 devset cases is replayed through the current pipeline using sanitized
structured outputs captured in the confirmed detector_v3 live run. This protects orchestration,
quote grounding, guard handling and policy behavior without API charges in unit tests.
It cannot prove a future hosted model's semantic behavior. The separate live devset script
remains available via `python -m scripts.regression_debug --stage after`; it is never mixed
into eval scoring, model fitting or retrieval. No prompts were tuned using this holdout.


## Live Phase 3 pilot — full evaluation pending approval

The frozen **10-message pilot only** ran with OpenAI (gpt-4o-mini detector,
gpt-5-nano guard). Six cases are scams, four legitimate. No prompt/threshold changes
were made after viewing these predictions. This is not a final 150-message benchmark.

| Approach | Precision | Recall | F1 | FPR | Accuracy | Failed outputs | Avg seconds | Est. USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 0.600 | 1.000 | 0.750 | 1.000 | 0.600 | 0 | 0.021 | 0.000000 |
| B0 | 0.833 | 1.000 | 0.909 | 0.333 | 0.700 | 2 | 6.127 | 0.005584 |
| B | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 0 | 4.552 | 0.005322 |
| C | 0.857 | 1.000 | 0.923 | 0.250 | 0.900 | 0 | 11.083 | 0.011880 |
| C-no-signals | 0.750 | 1.000 | 0.857 | 0.500 | 0.800 | 0 | 9.552 | 0.009842 |

B0 is strict zero-shot; B retains detector_v3 and English style examples. C is the
full baseline. Binary rates use completed outputs; accuracy counts generation failures
as incorrect. Thus B0's 1.0 recall is among five completed scam predictions, not evidence
that all six scams were successfully returned. Its coverage was 8/10. All other approaches
returned 10/10. The harness exited nonzero deliberately because two outputs failed; it
still wrote complete reports, charts and cost records. Failed outputs were not cached.

On the ten paired cases, signals increased F1 by **0.0659** (0.8571→0.9231) and reduced
FPR from **2/4 to 1/4** (50%→25%). This is one fewer false alarm, not a reliable estimate
of population performance. B performed best in this small sample; that does not establish
that removing defenses generally improves performance.

Three particularly informative errors, using public structured traces rather than private
model reasoning:

1. **eval-091, C — legitimate ICICI purchase alert → SUSPICIOUS 45.** Parsed .bank.in
   and DLT-shaped header supplied legitimate support. The primary answer was correctly
   LIKELY SAFE 25. The post-check called the typed URL ambiguous and possible header
   spoofing adverse evidence; the revision then quoted ordinary app-verification advice
   as urgency. This is reviewer-induced over-caution, not a URL parser failure.
2. **eval-106, C-no-signals — legitimate Hindi SBI purchase alert → SCAM 85.** The
   primary answer was LIKELY SAFE 15, but the guard incorrectly called sbi.bank.in a
   lookalike. Without structural domain facts, the revision adopted that false claim.
   C accepted the same case as LIKELY SAFE 20. The body never asked for a secret/payment.
3. **eval-025, B0 — Kannada advance-fee task scam → no publishable result.** All three
   primary answers selected SCAM 85, but changed Kannada words or added words inside
   their quoted evidence. Exact-substring validation correctly rejected the answers.
   This is a generation/grounding failure, not a raw verdict miss. B, C and C-no-signals
   produced valid scam answers. The other B0 failure, eval-106, repeatedly returned an
   elevated verdict with no red flags, violating the existing schema.

A marked all four legitimate pilot messages SUSPICIOUS (scores 45–66). It has no URL
parsing or counter-evidence and only 100 seed training messages; the API score mapping
also treats p≥0.30 as scam for binary evaluation. Its native 0.50 decisions/probabilities
remain in predictions.csv. These limitations are reported without tuning to the holdout.

Estimated token cost of the pilot: **$0.032629**. Straight extrapolation to all
150 cases/all five approaches: **$0.4894 total**, with approximately **$0.4589
additional** including an allowance equal to the observed cost of the two uncached failed
pilot attempts. Round these to **$0.49 total / $0.46 additional**; actual token lengths,
review/retry counts and pricing discounts can differ. These are standard-rate estimates,
not an invoice or spending cap. The 48 successful predictions are already cached and
were verified readable under the unchanged run fingerprint; the failed two are not cached.

The full live run has **not** been performed. It awaits user approval. Reports are in
`results/metrics.csv`, `predictions.csv`, `slice_metrics.csv`, `evaluation.json`,
`cost_projection.json`, `cost_ledger.jsonl`, and `charts/`. View them in Streamlit's
Evaluation tab. Local checks: **208 tests passed** with real embeddings enabled;
`ruff check .` clean. Regression replay covers all 12 isolated devset cases.


## V4: bounded review, source-span repair and training-only threshold selection

The changes below were motivated by errors seen in the v3 ten-message pilot. **V4 eval
numbers may be slightly optimistic** because the pilot informed development, even though
all development examples are newly written devset messages, the holdout text/labels were
unchanged, and no eval/dev messages enter classifier training or the KB. The original
150-message holdout digest remains in `data/testset/eval_manifest.json`. The current audit
checks the expanded devset too, with the same strict cosine >0.9 threshold.

### What changed

- `detector_v4` and `guard_v2` are new prompts; all v3 prompt files remain unchanged.
  B0 uses the mechanically derived `eval_zero_shot_v2` without detector/style examples;
  B keeps the v4 examples. The five approach names and ablation definitions are unchanged.
- Post-review receives the deterministic signals and parsed destination facts alongside
  existing grounded flags/advice. It receives **no raw message for reclassification**.
  A closed issue-code schema cannot declare a domain fake or replace a verified .bank.in
  fact with a lookalike claim. No new domain judgment or hypothetical spoofing counts as
  adverse evidence. Python rejects citations absent from the source or existing supported
  flags. A verdict repair needs a specific existing risk quote contradicting a safe answer.
  Advice-only repair is forced to preserve verdict, score, category and flags.
- Every attempted override (accepted or blocked) has a reason, evidence, before/after
  verdict and review round. The API adds `guard_version`, `guard_overrides` and
  `quote_repairs`; eval exports them and writes `postcheck_overrides.jsonl`. Server logs
  record attempted/applied reviews too. Private model reasoning is excluded.
- `core/evidence.py` matches NFC text after removing ZWJ/ZWNJ (and formatting-only zero-width
  characters), collapsing whitespace and normalizing typographic quotes/dashes. Grapheme
  offsets map back to the untouched message. A failed normalized match may use >=0.90
  **whole-quote** Indel similarity, then snaps to the exact original slice. It rejects
  fuzzy changes to numbers, URLs or safety negation and does not fuzzily invent short
  (<12-character) fragments. Public quotes remain literal substrings of the original text.
- Protective safety clauses are normalized before evidence grounding, including Hindi and
  Kannada wording. Warnings not to share a code and entry into an explicitly user-opened
  session are not adverse evidence on their own. Contrast clauses and separate harmful
  demands remain eligible. Dropping a neutral quote never automatically makes a message safe;
  an unsupported elevated answer still needs independent grounded reassessment.
- A already had class_weight=balanced; v3's p→score mapping made SUSPICIOUS-as-scam use
  p>=0.30. V4 selects its actual binary cutoff using only seed-training OOF probabilities.
  Five outer stratified folds assess the procedure; four inner folds choose each outer
  threshold. The objective is balanced accuracy, with predefined F1/proximity-to-0.5 tie
  breaks. Final threshold selection uses five-fold OOF predictions on all 100 seed records,
  followed by a final fit on those seeds. No eval or dev labels influence this selection.
- A's raw probability remains separate and uncalibrated. Its learned cutoff maps to API
  score 30: below it is 0–29, at/above it is 30–100. Thus API binary decisions agree with
  the selected cutoff. `native_binary_verdict` still records the raw p>=0.50 diagnostic.

### Training CV and devset

Seeds: **60 scam / 40 legitimate**. Chosen cutoff: **0.49**. Nested training CV:
precision **0.8667**, recall **0.8667**, F1 **0.8667**, FPR **0.20**, accuracy **0.84**,
balanced accuracy **0.8333**. The nested held-out predictions contain **60 scam / 40 legit**
outputs, rather than collapsing to one class. `results/v4/training_cv.json` records fold
membership, per-fold thresholds/metrics, OOF probabilities, seed hashes and selection
policy. The final OOF selection diagnostics (F1 0.8852) are labeled as selection results,
not an independent performance estimate.

The devset now has 22 text cases: the original 12 plus 10 fresh v4 cases for independent
card controls, SBI deposit notices, real bank link plus secret demand, deceptive suffix,
Kannada/Hindi joiners, Kannada quote inflection, protective warnings and ordinary family
text. Two anonymized reconstructed screenshots remain part of live regression. A first
v4 development attempt found a Hindi protective-warning false positive; its trace and
prompt draft are preserved under `results/v4/development/`. The neutral-clause fix was
made using that devset evidence before the holdout run. Further devset traces exposed
neutral transaction references, bare deadlines/user-requested context, and under-rated URL
user-info deception. General evidence grounding and contextual severity rules address those
cases too; none of the eval messages were used as development fixtures. Topic-only
security-code nouns and anonymization tokens are also rejected as adverse evidence, with
an explicit `evidence_repair_v2` reassessment prompt. Development attempts are retained
rather than replacing the history with a selected successful trace.

### Reproduce v4

```bash
source .venv/bin/activate
# Install declared additions if updating an existing environment (regex, rapidfuzz).
python -m scripts.check_leakage --output results/v4/leakage_audit.json
EMBEDDING_LOCAL_ONLY=true python -m scripts.train_classifier
RUN_MODEL_INTEGRATION=1 EMBEDDING_LOCAL_ONLY=true python -m pytest -q
ruff check .
EMBEDDING_LOCAL_ONLY=true python -m scripts.regression_debug \
  --stage after --output results/v4/regression_after.json
# One-time freeze after tests and live devset pass; existing v4 freeze is never overwritten.
python -m scripts.freeze_v4
# Full live run was explicitly authorized for this v4 experiment.
EMBEDDING_LOCAL_ONLY=true python -m eval.run_eval \
  --approaches A,B0,B,C,C-no-signals --provider openai \
  --allow-full-live --workers 4 --output results/v4
python -m scripts.report_v4
```

`models/classifier_v2.joblib` is the new model; `models/classifier.joblib` and its snapshot
remain the v3 model. `data/devset/v4_experiment.json` freezes the approved development
inputs/prompts/code/model before evaluation. The CLI rejects subsequent inference changes
against that frozen experiment. Caches separate versions and fingerprints. Parallel workers
use independent API adapters (including independent usage counters), while local embeddings
are serialized; token accounting cannot race across workers.

The Streamlit Evaluation tab now loads `results/v4/`, including the paired comparison,
review audit and quote repairs. All standard CSVs, detailed slices, charts, cost ledger,
manifest and error evidence are saved there. The original unversioned results and
`results/v3/` stay unchanged. `comparison.csv`, `.md`, `.json` and
`charts/v3_vs_v4.vl.json` compare **only the same ten saved pilot IDs per approach**;
there is no full 150-case v3 baseline, so a 10-versus-150 table would be misleading.
V4's full 150-case results are reported separately.


### Completed v4 run

- **246 tests passed**, with real embedding integration enabled; ruff clean.
- Live final devset: **24/24** expected verdicts (22 text + 2 anonymized screenshots).
- Full run: **150 messages × 5 approaches = 750 attempts; 747 valid outputs**.
- A nested training CV: P/R/F1 **0.8667**, FPR **0.20**, accuracy **0.84**; threshold **0.49**.
- Full v4 F1 / FPR: A **0.8128 / 0.35**; B0 **1.0000 / 0.00** (2 failed outputs);
  B **0.9944 / 0.0167** (1 failed output); C **0.9424 / 0.1833**;
  C-no-signals **0.9375 / 0.20**. Binary rates use completed outputs; accuracy penalizes failures.
- On the **same ten pilot IDs**, C F1 improved **0.9231→1.0000**, FPR **0.25→0**;
  A F1 **0.7500→0.8571**, FPR **1.00→0.50**. This is a paired pilot comparison, not
  a full 150-message v3 benchmark. The 140 nonpilot cases are also summarized separately.
- **56** normalized/fuzzy quote repairs (all published quotes remain exact source spans);
  **7** unsupported post-check override attempts blocked; **0** accepted overrides.
- Known-token full-eval estimate **$0.40698**; one failed request has unknown usage.
  Development calls and any billing discounts are not included in that number.

Read the [full v4 report](results/v4/report.md), [paired comparison](results/v4/comparison.md),
[comparison chart](results/v4/charts/v3_vs_v4.vl.html), and [three informative remaining
errors](results/v4/error_analysis.md). Raw metrics, predictions, language/category/hard-case
slices, audit logs, costs and charts are under `results/v4/` and in the Evaluation tab.
The complete development history is preserved. **V4 fixes were motivated by pilot errors,
so v4 evaluation numbers may be slightly optimistic.** No full-run errors were used for
further prompt, threshold or inference tuning.
