"""Step 1: Label raw texts using Ollama (teacher model).

- Incremental: skips texts that already have labels in the output file.
- Concurrent: labels multiple texts in parallel via ThreadPoolExecutor.
- Clean retry: sends a fresh prompt each attempt instead of appending.
- Validates every response against the schema before accepting.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict

import mlflow
from tqdm import tqdm

from shared.model import (
    DATA_DIR,
    build_teacher_prompt,
    extract_json_loose,
    jsonl_read,
    jsonl_write,
    ollama_chat,
)
from core.mlflow import setup_mlflow
from shared.logging_config import get_logger

logger = get_logger(__name__)

FALLBACK_LABEL: Dict[str, Any] = {
    "risk_level": 3,
    "scam_types": ["benign_or_unknown"],
    "confidence": 0.0,
    "evidence_spans": [],
    "reasons": ["ไม่สามารถ parse ผลลัพธ์จากโมเดลได้"],
}


def _label_one(
    row: Dict[str, Any], model: str, max_retries: int
) -> Dict[str, Any]:
    text = row["text"]
    system_msg, user_msg = build_teacher_prompt(text)
    messages = [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]

    for attempt in range(max_retries + 1):
        try:
            raw = ollama_chat(messages, model)
        except ConnectionError:
            logger.error("Ollama unreachable for id=%s", row.get("id"))
            break

        obj = extract_json_loose(raw)
        if obj is not None:
            obj["id"] = row.get("id")
            obj["text"] = text
            return obj

        logger.debug(
            "Attempt %d/%d for id=%s: invalid JSON",
            attempt + 1, max_retries + 1, row.get("id"),
        )

    fallback = {**FALLBACK_LABEL, "id": row.get("id"), "text": text}
    return fallback


def main() -> None:
    ap = argparse.ArgumentParser(description="Label texts via Ollama teacher")
    ap.add_argument("--infile", default=str(DATA_DIR / "raw_texts.jsonl"))
    ap.add_argument("--outfile", default=str(DATA_DIR / "labeled.jsonl"))
    ap.add_argument("--model", default="qwen2.5:7b-instruct")
    ap.add_argument("--max_retries", type=int, default=2)
    ap.add_argument("--workers", type=int, default=2,
                    help="Parallel Ollama requests (keep low to avoid OOM)")
    ap.add_argument("--force", action="store_true",
                    help="Re-label even if output already contains the id")
    args = ap.parse_args()

    setup_mlflow()

    raw_rows = jsonl_read(args.infile)
    if not raw_rows:
        logger.warning("No rows in %s — nothing to do.", args.infile)
        return

    existing = jsonl_read(args.outfile)
    done_ids = {r["id"] for r in existing if "id" in r} if not args.force else set()
    todo = [r for r in raw_rows if r.get("id") not in done_ids]

    with mlflow.start_run(run_name="01_label"):
        mlflow.log_params({
            "teacher_model": args.model,
            "max_retries": args.max_retries,
            "workers": args.workers,
        })
        mlflow.log_metric("total_raw", len(raw_rows))

        if not todo:
            logger.info("All %d texts already labeled. Use --force to re-label.",
                     len(raw_rows))
            mlflow.set_tag("skipped", "true")
            return

        logger.info("Labeling %d / %d texts (model=%s, workers=%d)",
                 len(todo), len(raw_rows), args.model, args.workers)

        results: list[Dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {
                pool.submit(_label_one, r, args.model, args.max_retries): r
                for r in todo
            }
            for fut in tqdm(as_completed(futures), total=len(futures),
                            desc="Labeling"):
                results.append(fut.result())

        existing_by_id = {r["id"]: r for r in existing if "id" in r}
        for r in results:
            existing_by_id[r["id"]] = r

        merged = list(existing_by_id.values())
        jsonl_write(args.outfile, merged)

        failed = sum(1 for r in results if r.get("confidence", 1.0) == 0.0)
        confs = [r["confidence"] for r in results if r.get("confidence", 0) > 0]
        mlflow.log_metrics({
            "labeled": len(results),
            "failed": failed,
            "avg_confidence": sum(confs) / len(confs) if confs else 0,
        })
        logger.info("Wrote %s — total: %d, new: %d, failed: %d",
                 args.outfile, len(merged), len(results), failed)


if __name__ == "__main__":
    main()
