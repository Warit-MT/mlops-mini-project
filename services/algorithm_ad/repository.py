"""
Ad Repository

Database operations for meta ad risk assessment.
"""

from shared.database import get_supabase_client
from shared.logging_config import get_logger


logger = get_logger(__name__)


class AdRepository:
    """Repository for meta ad data in seeker.meta_ad_response."""

    def __init__(self):
        self.supabase = get_supabase_client()
        self.schema_name = "seeker"
        self.table_name = "meta_ad_response"

    def read_pending(self, limit: int = 50) -> list[dict]:
        """
        Read meta ads that need risk assessment (risk_level and risk_reason are null).

        Args:
            limit: Maximum number of records to return.

        Returns:
            List of ad records needing assessment.
        """
        try:
            response = (
                self.supabase.schema(self.schema_name)
                .table(self.table_name)
                .select("id, ad_caption, ad_links, ad_id")
                .is_("ad_risk_level", "null")
                .is_("ad_risk_reason", "null")
                .order("id", desc=False)
                .limit(limit)
                .execute()
            )

            records = [
                {
                    "id": r["id"],
                    "ad_caption": r.get("ad_caption", ""),
                    "ad_links": r.get("ad_links", []),
                    "ad_id": r.get("ad_id", ""),
                }
                for r in response.data
            ]

            if records:
                logger.info(f"Found {len(records)} ads needing assessment")

            return records

        except Exception as e:
            logger.error(f"Error reading pending ads: {e}")
            return []

    def update_risk(
        self,
        ad_id: int,
        risk_level: int,
        risk_reasons: list[str],
        caption_cleaned: str | None = None,
        links: list[str] | None = None,
    ) -> bool:
        """
        Update risk assessment results for a meta ad.

        Args:
            ad_id: Database row ID.
            risk_level: Risk level (1-5).
            risk_reasons: List of risk reason strings.
            caption_cleaned: Cleaned caption text (optional).
            links: Extracted URLs (optional).

        Returns:
            True if successful, False otherwise.
        """
        try:
            update_data = {
                "ad_risk_level": str(risk_level),
                "ad_risk_reason": risk_reasons,
            }

            if caption_cleaned is not None:
                update_data["ad_caption"] = caption_cleaned
            if links is not None:
                update_data["ad_links"] = links

            (
                self.supabase.schema(self.schema_name)
                .table(self.table_name)
                .update(update_data)
                .eq("id", ad_id)
                .execute()
            )

            logger.info(f"Updated ad ID {ad_id} - Risk Level: {risk_level}")
            return True

        except Exception as e:
            logger.error(f"Error updating ad ID {ad_id}: {e}")
            return False
