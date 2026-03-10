"""Step 2: Train lightweight student classifiers from teacher labels.

Features:
- pythainlp word_tokenize for proper Thai word segmentation.
- Combined char + Thai-word TF-IDF via FeatureUnion.
- Graceful handling of tiny datasets (cross-val instead of hold-out).
- Automatically creates the models/ directory.
- Saves metadata alongside models for reproducibility.
"""

import argparse
import json
from datetime import datetime, timezone

import mlflow
import mlflow.sklearn
import numpy as np
import pandas as pd
from joblib import dump
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from sklearn.pipeline import FeatureUnion, Pipeline

from shared.model import DATA_DIR, MODEL_DIR, ensure_dirs, jsonl_read, thai_tokenizer
from shared.logging_config import get_logger
from core.mlflow import log_classification_metrics, setup_mlflow

logger = get_logger(__name__)

MIN_SAMPLES_HOLDOUT = 20


def _pick_primary(types: list) -> str:
    if not isinstance(types, list) or len(types) == 0:
        return "benign_or_unknown"
    non_benign = [x for x in types if x != "benign_or_unknown"]
    return non_benign[0] if non_benign else "benign_or_unknown"


def _build_pipeline() -> Pipeline:
    features = FeatureUnion([
        ("char", TfidfVectorizer(
            analyzer="char_wb", ngram_range=(3, 5),
            min_df=1, max_features=30_000, sublinear_tf=True,
        )),
        ("thai_word", TfidfVectorizer(
            tokenizer=thai_tokenizer, ngram_range=(1, 2),
            min_df=1, max_features=20_000, sublinear_tf=True,
        )),
    ])
    return Pipeline([
        ("features", features),
        ("clf", LogisticRegression(
            max_iter=500, C=1.0, solver="lbfgs", n_jobs=-1,
        )),
    ])


def _evaluate(name: str, y_true, y_pred) -> None:
    logger.info("=== %s ===", name)
    report = classification_report(y_true, y_pred, zero_division=0)
    for line in report.strip().split("\n"):
        logger.info("  %s", line)


def _log_top_features(pipeline: Pipeline, label: str, top_n: int = 5) -> None:
    feature_names = pipeline.named_steps["features"].get_feature_names_out()
    clf = pipeline.named_steps["clf"]
    classes = clf.classes_
    coef = clf.coef_

    if coef.shape[0] == 1:
        coef = np.vstack([coef, -coef])

    logger.info("=== Feature Importance: %s (top %d per class) ===", label, top_n)
    for idx, cls in enumerate(classes):
        top_idx = np.argsort(coef[idx])[::-1][:top_n]
        parts = []
        for i in top_idx:
            name = str(feature_names[i]).replace("char__", "").replace("thai_word__", "")
            parts.append(f"{name}({coef[idx][i]:.3f})")
        logger.info("  %s: %s", cls, ", ".join(parts))


def main() -> None:
    ap = argparse.ArgumentParser(description="Train student models")
    ap.add_argument("--infile", default=str(DATA_DIR / "labeled.jsonl"))
    ap.add_argument("--out_level", default=str(MODEL_DIR / "student_level.joblib"))
    ap.add_argument("--out_type", default=str(MODEL_DIR / "student_type.joblib"))
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    ensure_dirs()
    setup_mlflow()

    rows = jsonl_read(args.infile)
    if not rows:
        logger.error("No data in %s — run 01_label_with_ollama.py first.", args.infile)
        return

    df = pd.DataFrame(rows)
    df["risk_level"] = df["risk_level"].astype(int)
    df["primary_type"] = df["scam_types"].apply(_pick_primary)

    X = df["text"].values
    y_level = df["risk_level"].values
    y_type = df["primary_type"].values

    use_holdout = len(df) >= MIN_SAMPLES_HOLDOUT

    level_clf = _build_pipeline()
    type_clf = _build_pipeline()

    with mlflow.start_run(run_name="02_train"):
        # --- params ---
        mlflow.log_params({
            "n_samples": len(df),
            "seed": args.seed,
            "eval_method": "hold-out" if use_holdout else "cv",
            "char_ngram": "3-5",
            "char_max_features": 30_000,
            "thai_ngram": "1-2",
            "thai_max_features": 20_000,
            "lr_C": 1.0,
            "lr_max_iter": 500,
            "lr_solver": "lbfgs",
        })

        # --- train & evaluate ---
        if use_holdout:
            X_tr, X_te, yL_tr, yL_te, yT_tr, yT_te = train_test_split(
                X, y_level, y_type, test_size=0.25, random_state=args.seed,
            )
            level_clf.fit(X_tr, yL_tr)
            type_clf.fit(X_tr, yT_tr)

            _evaluate("risk_level (hold-out)", yL_te, level_clf.predict(X_te))
            _evaluate("scam_type (hold-out)", yT_te, type_clf.predict(X_te))

            log_classification_metrics(
                yL_te.tolist(), level_clf.predict(X_te).tolist(),
                prefix="risk_level",
            )
            log_classification_metrics(
                yT_te.tolist(), type_clf.predict(X_te).tolist(),
                prefix="scam_type",
            )
        else:
            n_splits = min(max(2, len(df)), 5)
            cv = StratifiedKFold(n_splits=n_splits, shuffle=True,
                                 random_state=args.seed)
            mlflow.log_param("cv_folds", n_splits)

            logger.info("Dataset too small (%d rows) — %d-fold CV then refit.",
                     len(df), n_splits)

            try:
                preds_level = cross_val_predict(level_clf, X, y_level, cv=cv)
                _evaluate("risk_level (CV)", y_level, preds_level)
                log_classification_metrics(
                    y_level.tolist(), preds_level.tolist(),
                    prefix="risk_level",
                )
            except ValueError as e:
                logger.warning("CV for risk_level skipped: %s", e)

            try:
                preds_type = cross_val_predict(type_clf, X, y_type, cv=cv)
                _evaluate("scam_type (CV)", y_type, preds_type)
                log_classification_metrics(
                    y_type.tolist(), preds_type.tolist(),
                    prefix="scam_type",
                )
            except ValueError as e:
                logger.warning("CV for scam_type skipped: %s", e)

            level_clf.fit(X, y_level)
            type_clf.fit(X, y_type)

        # --- save models ---
        dump(level_clf, args.out_level)
        dump(type_clf, args.out_type)
        logger.info("Saved models → %s, %s", args.out_level, args.out_type)

        _log_top_features(type_clf, "scam_type", top_n=5)
        _log_top_features(level_clf, "risk_level", top_n=5)

        # --- log models to mlflow ---
        mlflow.sklearn.log_model(level_clf, "risk_level_model")
        mlflow.sklearn.log_model(type_clf, "scam_type_model")

        # --- metadata ---
        meta = {
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "n_samples": len(df),
            "risk_levels": sorted(int(x) for x in np.unique(y_level)),
            "scam_types": sorted(np.unique(y_type).tolist()),
            "evaluation": "hold-out" if use_holdout else f"{n_splits}-fold CV",
        }
        meta_path = MODEL_DIR / "metadata.json"
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                             encoding="utf-8")
        logger.info("Metadata → %s", meta_path)


if __name__ == "__main__":
    main()
