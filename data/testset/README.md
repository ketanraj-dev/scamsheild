# Frozen synthetic evaluation corpus

`eval_set.jsonl` contains **150 newly authored messages**: 90 scams and 60 legitimate
messages; 41 English, 41 Hindi, 40 Hinglish and 28 Kannada. There are 83 hard and 67 easy
cases, with all 13 taxonomy categories represented among scams. `sender` can be null.
All records are synthetic; a real brand/domain in a fictional alert is not a claim that
an actual bank sent that particular message. No URLs or telephone numbers are followed.

The set includes completed card purchases, cash withdrawals, salary/pension credits,
OTPs, mandates, security notices, deliveries, candidate-initiated Naukri/LinkedIn updates,
family conversations and optional promotions. Difficult scam variants copy transaction
alert structure but use deceptive hosts, URL user-info, or mobile callbacks asking for a
PIN/code. Other scams have no link. Some legitimate scenarios have parallel versions in
several languages. Treat this as a small synthetic benchmark, not independent population
sampling or a production safety estimate. Labels describe message content in the stated
synthetic scenario, not externally authenticated sender identity.

The first ten records form a fixed pre-inference pilot: six scams, four legitimate,
covering all four languages. The remaining order was shuffled with seed 20261109 before
predictions. IDs, corpus digest, counts and prompt hashes are in `eval_manifest.json`.
Keep this holdout separate from the development regression set and all training/RAG data.
Do not tune prompts, thresholds or examples using its errors.

## Leakage gate

Run from the project root:

```bash
python -m scripts.check_leakage
```

This embeds every eval message and checks exact Unicode/case/whitespace-normalized
matches plus **cosine similarity strictly greater than 0.9** against all seed messages,
all scam and legitimate KB documents (also description/phrase views), and the regression
devset. It exits nonzero on any overlap or duplicate eval text. The report fingerprints
all source files; evaluation rejects a missing, failed or stale audit.

The independent leakage encoder is `intfloat/multilingual-e5-small`, using `query:` on
both sides as its model card prescribes for symmetric similarity. Its supported-language
list includes Kannada. The requested MiniLM model does not list Kannada; an initial
MiniLM audit returned >0.97 for unrelated Kannada messages due to poor token coverage.
We kept MiniLM unchanged for approach A and baseline retrieval, and used a Kannada-capable
encoder for this multilingual gate. The threshold was never relaxed. Corpus overlap
candidates were rewritten before the holdout was frozen and before any predictions.

Model documentation: [E5](https://huggingface.co/intfloat/multilingual-e5-small),
[MiniLM](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2).
The audit is a semantic/duplicate check, not a proof that every possible leakage is absent.

`injection_cases.jsonl` remains the separate Phase 2 defense demo, not the Phase 3 holdout.
