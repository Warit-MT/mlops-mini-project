"""
Ad Risk Assessment Pipeline

Celery task that polls pending meta ads, assesses risk, and saves results.
"""

import uuid

from core.celery import celery_app
from services.algorithm_ad.algorithm import assess_ad_risk
from services.algorithm_ad.repository import AdRepository
from shared.logging_config import get_logger
from shared.utils import clean_caption, extract_links_from_caption


logger = get_logger(__name__)
repo = AdRepository()


@celery_app.task(name="services.algorithm_ad.process_pending_ads", queue="algorithm_ad")
def process_pending_ads() -> dict:
    """
    Poll pending meta ads, assess risk, and save results.

    Periodic task (triggered by Celery Beat) that:
    1. Reads meta ads needing risk assessment from database
    2. Extracts URLs and cleans captions
    3. Assesses risk using rule-based algorithm
    4. Updates results back to database

    Returns:
        dict: Processing status and counts.
    """
    trace_id = str(uuid.uuid4())

    try:
        pending_ads = repo.read_pending(limit=50)

        if not pending_ads:
            return {"status": "success", "message": "No ads needing assessment", "processed": 0}

        logger.info(f"Processing {len(pending_ads)} ads, trace_id: {trace_id}")

        success_count = 0
        error_count = 0

        for ad in pending_ads:
            ad_id = ad["id"]
            caption = ad.get("ad_caption", "")

            try:
                caption_no_urls, extracted_urls = extract_links_from_caption(caption) if caption else ("", [])

                caption_cleaned = clean_caption(caption_no_urls) if caption_no_urls else ""

                if caption_cleaned:
                    result = assess_ad_risk(caption_cleaned)
                    risk_level = result["risk_level"]
                    risk_reasons = result["risk_reasons"]
                    if risk_level == 1 and not risk_reasons:
                        risk_reasons = ["หมวดหมู่โฆษณาทั่วไป"]
                else:
                    risk_level = 1
                    risk_reasons = ["ไม่มีข้อความในโฆษณา"]

                saved = repo.update_risk(
                    ad_id=ad_id,
                    risk_level=risk_level,
                    risk_reasons=risk_reasons,
                    caption_cleaned=caption_cleaned,
                    links=extracted_urls if extracted_urls else ad.get("ad_links", []),
                )

                if saved:
                    success_count += 1
                else:
                    error_count += 1

            except Exception as e:
                logger.error(f"Error processing ad ID {ad_id}: {e}")
                repo.update_risk(
                    ad_id=ad_id,
                    risk_level=1,
                    risk_reasons=["ข้อผิดพลาดในการประเมิน"],
                    caption_cleaned="",
                    links=ad.get("ad_links", []),
                )
                error_count += 1

        logger.info(f"Ad pipeline done - Success: {success_count}, Errors: {error_count}, trace_id: {trace_id}")

        return {
            "status": "success",
            "processed": success_count + error_count,
            "success_count": success_count,
            "error_count": error_count,
            "trace_id": trace_id,
        }

    except Exception as e:
        logger.error(f"Ad pipeline failed: {e}, trace_id: {trace_id}")
        return {"status": "error", "message": str(e), "trace_id": trace_id}
