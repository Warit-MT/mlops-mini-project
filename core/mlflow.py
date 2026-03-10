"""Minimal MLflow helpers for experiment tracking."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import mlflow

from shared.logging_config import get_logger

logger = get_logger(__name__)

DEFAULT_TRACKING_URI = "sqlite:///mlflow.db"
DEFAULT_EXPERIMENT = "seeker-ollama"


def setup_mlflow(
    tracking_uri: Optional[str] = None,
    experiment_name: str = DEFAULT_EXPERIMENT,
) -> str:
    uri = tracking_uri or DEFAULT_TRACKING_URI
    mlflow.set_tracking_uri(uri)

    client = mlflow.MlflowClient()
    experiment = client.get_experiment_by_name(experiment_name)

    if experiment is None:
        eid = client.create_experiment(experiment_name)
    elif experiment.lifecycle_stage == "deleted":
        client.restore_experiment(experiment.experiment_id)
        eid = experiment.experiment_id
    else:
        eid = experiment.experiment_id

    mlflow.set_experiment(experiment_name)
    logger.info("MLflow ready  experiment=%s  id=%s", experiment_name, eid)
    return eid


def log_classification_metrics(
    y_true: List[Any],
    y_pred: List[Any],
    prefix: str = "test",
) -> Dict[str, float]:
    """Log accuracy / precision / recall / f1 (macro & weighted)."""
    from sklearn.metrics import (
        accuracy_score,
        precision_recall_fscore_support,
    )

    acc = accuracy_score(y_true, y_pred)
    p_m, r_m, f1_m, _ = precision_recall_fscore_support(
        y_true, y_pred, average="macro", zero_division=0,
    )
    p_w, r_w, f1_w, _ = precision_recall_fscore_support(
        y_true, y_pred, average="weighted", zero_division=0,
    )

    metrics = {
        f"{prefix}_accuracy": acc,
        f"{prefix}_f1_macro": f1_m,
        f"{prefix}_f1_weighted": f1_w,
        f"{prefix}_precision_macro": p_m,
        f"{prefix}_recall_macro": r_m,
    }
    mlflow.log_metrics(metrics)
    logger.info("%s — acc=%.4f  f1_macro=%.4f  f1_weighted=%.4f", prefix, acc, f1_m, f1_w)
    return metrics
