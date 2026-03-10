"""
Shared Package

Shared libraries and utilities for all services.
"""

from shared.constants import (
    TABLE_REQUEST,
    TABLE_META_FEED_RESPONSE,
    TABLE_META_AD_RESPONSE,
)
from shared.database import get_supabase_client, get_table, get_client_schema
from shared.logging_config import (
    LogContext,
    get_logger,
    get_trace_id,
    set_trace_id,
    setup_logging,
)
from shared.utils import (
    clean_caption,
    extract_links_from_caption,
    generate_job_id,
)

__all__ = [
    "get_supabase_client",
    "get_table",
    "get_client_schema",
    "TABLE_REQUEST",
    "TABLE_META_FEED_RESPONSE",
    "TABLE_META_AD_RESPONSE",
    "generate_job_id",
    "clean_caption",
    "extract_links_from_caption",
    "setup_logging",
    "get_logger",
    "set_trace_id",
    "get_trace_id",
    "LogContext",
]

__version__ = "1.0.0"
