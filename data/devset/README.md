These 12 balanced, synthetic development cases reproduce the bank-alert false positive
and similar lookalikes. They are debug/regression fixtures, not independent evaluation data.
Do not reuse their text or near-duplicates in the future Phase 3 test set.

The only user-reported example has a fake account mask, recipient and payment reference.
Screenshot diagnosis uses a clearly labeled reconstruction, not an original user image.

Run `python scripts/regression_debug.py --stage after` to save the live trace and verdicts.
The `before` output was captured before the fix; do not overwrite it with a new pipeline.
