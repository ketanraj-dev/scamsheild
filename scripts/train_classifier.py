"""Train A v2 on fixed seeds; report training-only nested CV and its selected threshold."""

import json

from core.classifier import MODEL_PATH, Classifier
from core.config import PROJECT_ROOT, Settings
from core.rag import MultilingualEmbedder
from eval.reporting import write_csv


def main() -> None:
    classifier = Classifier(MultilingualEmbedder(Settings()))
    classifier.train()
    classifier.save()
    report = classifier.metadata["training_cv"]
    output = PROJECT_ROOT / "results/v4"
    output.mkdir(parents=True, exist_ok=True)
    (output / "training_cv.json").write_text(json.dumps(classifier.metadata, indent=2) + "\n")
    write_csv(
        output / "training_cv.csv",
        [
            dict(scope="nested_outer_cv", **report["nested_cv_metrics"]),
            dict(scope="final_oof_threshold_selection", **report["final_oof_selection_metrics"]),
        ],
    )
    print(
        f"Saved {MODEL_PATH}; seeds={classifier.metadata['training_count']}; "
        f"class balance={report['class_balance']}; threshold={classifier.threshold:.6f}"
    )
    print("Nested training CV:", json.dumps(report["nested_cv_metrics"]))
    print(
        "Final OOF selection (not independent):", json.dumps(report["final_oof_selection_metrics"])
    )


if __name__ == "__main__":
    main()
