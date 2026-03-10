"""
Celery Application Configuration

Celery task queue configuration with Redis broker and periodic task scheduling.
"""

import shared.logging_config as logging

from celery import Celery

from core.config import settings


logger = logging.get_logger(__name__)

celery_app = Celery(
    settings.service_name,
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    result_expires=300,
    task_track_started=True,
    task_time_limit=600,
    worker_prefetch_multiplier=1, # for long running tasks
)

celery_app.conf.beat_schedule = {
    "process-pending-feeds": {
        "task": "services.algorithm_feed.process_pending_feeds",
        "schedule": 60.0,
        "options": {"queue": "algorithm_feed"},
        "args": [],
    },
    "process-pending-ads": {
        "task": "services.algorithm_ad.process_pending_ads",
        "schedule": 60.0,
        "options": {"queue": "algorithm_ad"},
        "args": [],
    },
}

celery_app.autodiscover_tasks([
    "services.algorithm_ad",
    "services.algorithm_feed",
])

logger.info("Celery app configured successfully")
logger.info("Registered queues: algorithm_ad, algorithm_feed")

