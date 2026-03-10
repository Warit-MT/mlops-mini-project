"""
Feed Risk Assessment Pipeline

Celery task that polls pending feeds, assesses risk, and saves results.
"""

import uuid

from core.celery import celery_app
from services.algorithm_feed.algorithm import assess_feed_risk
from services.algorithm_feed.repository import FeedRepository
from shared.logging_config import get_logger
from shared.utils import clean_caption, extract_links_from_caption


logger = get_logger(__name__)
repo = FeedRepository()


@celery_app.task(name="services.algorithm_feed.process_pending_feeds", queue="algorithm_feed")
def process_pending_feeds() -> dict:
    """
    Poll pending feeds, assess risk, and save results.

    Periodic task (triggered by Celery Beat) that:
    1. Reads feeds needing risk assessment from database
    2. Extracts URLs and cleans captions
    3. Assesses risk using rule-based algorithm
    4. Updates results back to database

    Returns:
        dict: Processing status and counts.
    """
    trace_id = str(uuid.uuid4())

    try:
        pending_feeds = repo.read_pending(limit=10)

        if not pending_feeds:
            return {"status": "success", "message": "No feeds needing assessment", "processed": 0}

        logger.info(f"Processing {len(pending_feeds)} feeds, trace_id: {trace_id}")

        success_count = 0
        error_count = 0

        for feed in pending_feeds:
            feed_id = feed["id"]
            caption = feed.get("feed_caption", "")

            try:
                caption_no_urls, extracted_urls = extract_links_from_caption(caption) if caption else ("", [])

                caption_cleaned = clean_caption(caption_no_urls) if caption_no_urls else ""

                if caption_cleaned:
                    result = assess_feed_risk(caption_cleaned)
                    risk_level = result["risk_level"]
                    risk_reasons = result["risk_reasons"]
                    if risk_level == 1 and not risk_reasons:
                        risk_reasons = ["หมวดหมู่โฆษณาทั่วไป"]
                else:
                    risk_level = 1
                    risk_reasons = ["ไม่พบข้อความ"]

                saved = repo.update_risk(
                    feed_id=feed_id,
                    risk_level=risk_level,
                    risk_reasons=risk_reasons,
                    caption_cleaned=caption_cleaned,
                    links=extracted_urls,
                )

                if saved:
                    success_count += 1
                else:
                    error_count += 1

            except Exception as e:
                logger.error(f"Error processing feed ID {feed_id}: {e}")
                repo.update_risk(
                    feed_id=feed_id,
                    risk_level=1,
                    risk_reasons=["ข้อผิดพลาดในการประเมิน"],
                    caption_cleaned="",
                    links=[],
                )
                error_count += 1

        logger.info(f"Feed pipeline done - Success: {success_count}, Errors: {error_count}, trace_id: {trace_id}")

        return {
            "status": "success",
            "processed": success_count + error_count,
            "success_count": success_count,
            "error_count": error_count,
            "trace_id": trace_id,
        }

    except Exception as e:
        logger.error(f"Feed pipeline failed: {e}, trace_id: {trace_id}")
        return {"status": "error", "message": str(e), "trace_id": trace_id}
