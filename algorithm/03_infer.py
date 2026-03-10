"""Step 3: Hybrid inference — fast student model with Ollama teacher fallback.

- Supports both single-text (--text) and batch (--infile) modes.
- Structured JSON output for easy downstream consumption.
- Graceful fallback when models are missing or Ollama is offline.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict

import numpy as np
from joblib import load

from shared.model import (
    MODEL_DIR,
    build_teacher_prompt,
    extract_json_loose,
    jsonl_read,
    jsonl_write,
    ollama_chat,
    thai_tokenizer,  # noqa: F401 — needed for joblib to unpickle the pipeline
)
from shared.logging_config import get_logger


logger = get_logger(__name__)


def _top_contributing_features(
    pipeline, text: str, class_idx: int, top_n: int = 8
) -> list[Dict[str, Any]]:
    """Find which features in *this specific text* contributed most to the predicted class."""
    feature_names = pipeline.named_steps["features"].get_feature_names_out()
    tfidf_vec = pipeline.named_steps["features"].transform([text])
    coef = pipeline.named_steps["clf"].coef_

    if coef.shape[0] == 1:
        row = coef[0]
    else:
        row = coef[class_idx]

    contributions = np.asarray(tfidf_vec.multiply(row).todense()).flatten()
    top_idx = np.argsort(contributions)[::-1][:top_n]

    results = []
    for i in top_idx:
        c = float(contributions[i])
        if c <= 0:
            break
        name = str(feature_names[i])
        clean = name.replace("char__", "").replace("thai_word__", "")
        source = "char_ngram" if name.startswith("char__") else "thai_word"
        results.append({
            "feature": clean,
            "contribution": round(c, 5),
            "source": source,
        })
    return results


def student_predict(level_clf, type_clf, text: str) -> Dict[str, Any]:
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

    top_level_features = _top_contributing_features(level_clf, text, level_idx)
    top_type_features = _top_contributing_features(type_clf, text, type_idx)

    return {
        "risk_level": pred_level,
        "risk_score": round(expected, 3),
        "confidence_level": round(conf_l, 3),
        "scam_type": pred_type,
        "confidence_type": round(conf_t, 3),
        "top_risk_features": top_level_features,
        "top_type_features": top_type_features,
    }


def _needs_teacher(s: Dict[str, Any], conf_thresh: float,
                   bl_low: float, bl_high: float) -> bool:
    return (s["confidence_level"] < conf_thresh
            or bl_low <= s["risk_score"] <= bl_high)


def _run_teacher(text: str, model: str) -> Dict[str, Any]:
    try:
        system_msg, user_msg = build_teacher_prompt(text)
        messages = [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ]
        raw = ollama_chat(messages, model)
        obj = extract_json_loose(raw)
        if obj:
            obj["source"] = "teacher"
            return obj
    except ConnectionError:
        logger.warning("Teacher (Ollama) unavailable — using student result only.")
    return {}


def infer_one(
    text: str,
    level_clf, type_clf,
    model: str,
    conf_thresh: float,
    bl_low: float, bl_high: float,
) -> Dict[str, Any]:
    s = student_predict(level_clf, type_clf, text)

    feature_ranking = {
        "top_risk_features": s.get("top_risk_features", []),
        "top_type_features": s.get("top_type_features", []),
    }

    if not _needs_teacher(s, conf_thresh, bl_low, bl_high):
        return {
            "source": "student",
            "text": text,
            "risk_level": s["risk_level"],
            "risk_score": s["risk_score"],
            "scam_types": [s["scam_type"]],
            "confidence": s["confidence_level"],
            "reasons": ["ประเมินโดยโมเดลเบา (student)"],
            "evidence_spans": [],
            **feature_ranking,
        }

    teacher = _run_teacher(text, model)
    if teacher:
        teacher["text"] = text
        teacher.update(feature_ranking)
        return teacher

    return {
        "source": "student(fallback)",
        "text": text,
        "risk_level": s["risk_level"],
        "risk_score": s["risk_score"],
        "scam_types": [s["scam_type"]],
        "confidence": s["confidence_level"],
        "reasons": ["ประเมินโดยโมเดลเบา — teacher ไม่พร้อมใช้งาน"],
        "evidence_spans": [],
        **feature_ranking,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Hybrid scam inference")
    ap.add_argument("--model", default="qwen2.5:7b-instruct")
    ap.add_argument("--student_level", default=str(MODEL_DIR / "student_level.joblib"))
    ap.add_argument("--student_type", default=str(MODEL_DIR / "student_type.joblib"))
    ap.add_argument("--conf_thresh", type=float, default=0.55)
    ap.add_argument("--borderline_low", type=float, default=2.5)
    ap.add_argument("--borderline_high", type=float, default=3.5)
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--text", help="Single text to classify")
    grp.add_argument("--infile", help="JSONL file for batch inference")
    ap.add_argument("--outfile", help="Output JSONL (batch mode only)")
    args = ap.parse_args()

    level_path = Path(args.student_level)
    type_path = Path(args.student_type)
    if not level_path.exists() or not type_path.exists():
        logger.error("Student models not found. Run 02_train_student.py first.")
        sys.exit(1)

    level_clf = load(level_path)
    type_clf = load(type_path)

    if args.text:
        result = infer_one(
            args.text, level_clf, type_clf, args.model,
            args.conf_thresh, args.borderline_low, args.borderline_high,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        rows = jsonl_read(args.infile)
        if not rows:
            logger.error("No rows in %s", args.infile)
            sys.exit(1)

        results = []
        for r in rows:
            out = infer_one(
                r["text"], level_clf, type_clf, args.model,
                args.conf_thresh, args.borderline_low, args.borderline_high,
            )
            out["id"] = r.get("id")
            results.append(out)

        outpath = args.outfile or args.infile.replace(".jsonl", "_predictions.jsonl")
        jsonl_write(outpath, results)
        logger.info("Batch results → %s (%d rows)", outpath, len(results))


if __name__ == "__main__":
    main()
