"""
Feed Repository

Database operations for feed risk assessment.
"""

from shared.database import get_supabase_client
from shared.logging_config import get_logger


logger = get_logger(__name__)


class FeedRepository:
    """Repository for feed data in seeker.meta_feed_response."""

    def __init__(self):
        self.supabase = get_supabase_client()
        self.schema_name = "seeker"
        self.table_name = "meta_feed_response"

    def read_pending(self, limit: int = 10) -> list[dict]:
        """
        Read feeds that need risk assessment (risk_level and risk_reason are null).

        Args:
            limit: Maximum number of records to return.

        Returns:
            List of feed records needing assessment.
        """
        try:
            response = (
                self.supabase.schema(self.schema_name)
                .table(self.table_name)
                .select("id, feed_caption, feed_url")
                .is_("feed_risk_level", "null")
                .is_("feed_risk_reason", "null")
                .order("id", desc=False)
                .limit(limit)
                .execute()
            )

            records = [
                {
                    "id": r["id"],
                    "feed_caption": r.get("feed_caption", ""),
                    "feed_url": r.get("feed_url", ""),
                }
                for r in response.data
            ]

            if records:
                logger.info(f"Found {len(records)} feeds needing assessment")

            return records

        except Exception as e:
            logger.error(f"Error reading pending feeds: {e}")
            return []

    def update_risk(
        self,
        feed_id: int,
        risk_level: int,
        risk_reasons: list[str],
        caption_cleaned: str | None = None,
        links: list[str] | None = None,
    ) -> bool:
        """
        Update risk assessment results for a feed.

        Args:
            feed_id: Database row ID.
            risk_level: Risk level (1-5).
            risk_reasons: List of risk reason strings.
            caption_cleaned: Cleaned caption text (optional).
            links: Extracted URLs (optional).

        Returns:
            True if successful, False otherwise.
        """
        try:
            update_data = {
                "feed_risk_level": str(risk_level),
                "feed_risk_reason": risk_reasons if risk_reasons else ["หมวดหมู่โฆษณาทั่วไป"],
            }

            if caption_cleaned is not None:
                update_data["feed_caption"] = caption_cleaned
            if links is not None:
                update_data["feed_links"] = links

            (
                self.supabase.schema(self.schema_name)
                .table(self.table_name)
                .update(update_data)
                .eq("id", feed_id)
                .execute()
            )

            logger.info(f"Updated feed ID {feed_id} - Risk Level: {risk_level}")
            return True

        except Exception as e:
            logger.error(f"Error updating feed ID {feed_id}: {e}")
            return False
