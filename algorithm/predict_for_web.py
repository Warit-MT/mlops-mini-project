"""Predict on Dataset.jsonl using student models and save results as JSON for the web dashboard."""

import json
import sys
from pathlib import Path

import numpy as np
from joblib import load

ROOT = Path(__file__).resolve().parent
MODEL_DIR = ROOT / "models"
DATA_DIR = ROOT / "data"

sys.path.insert(0, str(ROOT))
from shared.model import thai_tokenizer  # noqa: E402, F401 — needed for joblib unpickle


def student_predict(level_clf, type_clf, text: str) -> dict:
    proba_l = level_clf.predict_proba([text])[0]
    classes_l = level_clf.named_steps["clf"].classes_
    expected = float(np.dot(proba_l, classes_l))
    conf_l = float(np.max(proba_l))
    level_idx = int(np.argmax(proba_l))
    pred_level = int(classes_l[level_idx])

    proba_t = type_clf.predict_proba([text])[0]
    classes_t = type_clf.named_steps["clf"].classes_
    conf_t = float(np.max(proba_t))
    type_idx = int(np.argmax(proba_t))
    pred_type = str(classes_t[type_idx])

    return {
        "risk_level": pred_level,
        "risk_score": round(expected, 3),
        "confidence_level": round(conf_l, 3),
        "scam_type": pred_type,
        "confidence_type": round(conf_t, 3),
    }


def main():
    level_path = MODEL_DIR / "student_level.joblib"
    type_path = MODEL_DIR / "student_type.joblib"

    if not level_path.exists() or not type_path.exists():
        print("ERROR: Student models not found. Run 02_train_student.py first.")
        sys.exit(1)

    print("Loading models...")
    level_clf = load(level_path)
    type_clf = load(type_path)

    dataset_path = DATA_DIR / "Dataset.jsonl"
    if not dataset_path.exists():
        print(f"ERROR: {dataset_path} not found.")
        sys.exit(1)

    rows = []
    with dataset_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))

    print(f"Predicting on {len(rows)} rows...")
    results = []
    for i, row in enumerate(rows):
        text = row.get("text", "")
        pred = student_predict(level_clf, type_clf, text)
        results.append({
            "id": row.get("id", i + 1),
            "text": text[:200],
            "text_full": text,
            "risk_level": pred["risk_level"],
            "risk_score": pred["risk_score"],
            "confidence_level": pred["confidence_level"],
            "scam_type": pred["scam_type"],
            "confidence_type": pred["confidence_type"],
        })
        if (i + 1) % 500 == 0:
            print(f"  {i + 1}/{len(rows)} done")

    out_path = ROOT / "templates" / "predictions.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    level_counts = {}
    type_counts = {}
    for r in results:
        lv = r["risk_level"]
        level_counts[lv] = level_counts.get(lv, 0) + 1
        st = r["scam_type"]
        type_counts[st] = type_counts.get(st, 0) + 1

    summary = {
        "total": len(results),
        "risk_level_distribution": dict(sorted(level_counts.items())),
        "scam_type_distribution": dict(sorted(type_counts.items())),
    }
    summary_path = ROOT / "templates" / "summary.json"
    with summary_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"Done! {len(results)} predictions saved to {out_path}")
    print(f"Summary saved to {summary_path}")


if __name__ == "__main__":
    main()
