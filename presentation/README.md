# ScamShield internals presentation

The deck has 17 slides and speaker notes on every slide. Team, college and guide
placeholders are kept exactly as supplied. The results use the completed v4 run.
The adversarial generator, Scam Drill and integrations are marked as future work.

## Rebuild without any API calls

Run from the `scamshield` project directory:

```sh
uv venv presentation/.venv
uv pip install --python presentation/.venv/bin/python -r presentation/requirements.txt
presentation/.venv/bin/python scripts/make_presentation.py
```

If the presentation environment already exists, only the last command is needed.
The script reads saved results and captured app assets, regenerates the matplotlib
charts and writes `presentation/ScamShield_Internals.pptx`. It does not train a model
or run an evaluation. `scripts/presentation_assets.py` is its companion module.

For team details, edit the constants near the start of the builder. Arial,
Devanagari Sangam MN and Kannada Sangam MN were used for the editable text. These
fonts are available on the current Mac. The PDF preserves the checked rendering.

## Assets and provenance

- `assets/`: real Playwright app screenshots, anonymized screenshot input,
  recorded responses, capture manifest, Mermaid source/PNG and saved-data charts.
- `Number_Sources.md` and `.csv`: every displayed numerical value and its source,
  including chart scales, anonymized message identifiers and live screenshot values.
- `Slide_Sources.json`: the source files for each slide. Sources also appear in notes.
- `scripts/capture_presentation.cjs`: optional live capture workflow, using a
  1600 × 900 viewport at device scale 2. Existing captures are reused. Refreshing
  captures requires the running app and can incur provider API charges.

The optional capture script defaults to Streamlit at `http://127.0.0.1:8503` and
system Chrome. Set `PRESENTATION_UI_URL`, `PRESENTATION_CHROME` and
`PLAYWRIGHT_MODULE` when using other locations. It uses only anonymized dev/test
messages and the reconstructed screenshot fixture.

Mermaid can be regenerated with Mermaid CLI (`mmdc`) from
`assets/architecture.mmd`; the existing PNG is sufficient for rebuilding the deck.

## Verification completed

The PowerPoint was converted with LibreOffice and every slide was inspected as a
full-size image. The package contains editable tables and charts, and all slides
have 3–5 simple-English speaker-note sentences plus source references. Geometry,
font declarations, numerical provenance and package relationships were checked.
Full evaluation rates exclude failed outputs except accuracy, which counts them
as incorrect. The deck explicitly notes that pilot-informed v4 fixes may make
the evaluation slightly optimistic.
