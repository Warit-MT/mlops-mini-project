"""
Database Client Configuration

Supabase client singleton with authentication and custom schema support.
"""

from functools import lru_cache
from typing import Optional

from supabase import Client, create_client

from core.config import settings
from shared.logging_config import get_logger

logger = get_logger(__name__)

_supabase_client: Optional[Client] = None


@lru_cache(maxsize=1)
def get_supabase_client() -> Client:
    """
    Get Supabase client singleton.
    
    Note: Schema is handled at the table level, not at the client level.
    Use client.schema('schema_name').table('table_name') for custom schemas.
    
    Returns:
        Client: Authenticated Supabase client instance.
        
    Raises:
        Exception: If authentication fails.
    """
    global _supabase_client
    
    if _supabase_client is None:
        url = settings.supabase_url
        key = settings.supabase_key
        
        # Create client
        try:
            _supabase_client = create_client(url, key)
            logger.info(f"Supabase client created successfully")
            
        except Exception as e:
            logger.error(f"Failed to create Supabase client: {e}")
            raise
        
        # Optional: Authenticate with user credentials
        try:
            if settings.supabase_user and settings.supabase_password:
                _supabase_client.auth.sign_in_with_password({
                    "email": settings.supabase_user,
                    "password": settings.supabase_password
                })
                logger.info("Successfully authenticated with Supabase")
        except Exception as e:
            logger.warning(f"Failed to authenticate with Supabase (continuing without auth): {e}")
    
    return _supabase_client


def get_table(table_name: str, schema: Optional[str] = None):
    """
    Get a table from Supabase with the correct schema.
    
    Args:
        table_name: Name of the table.
        schema: Schema name (defaults to settings.supabase_schema).
        
    Returns:
        Table query builder.
        
    Example:
        >>> # Use actual table names: 'request', 'meta_feed_response', 'meta_ad_response'
        >>> table = get_table("request")
        >>> result = table.select("*").limit(1).execute()
    """
    client = get_supabase_client()
    schema = schema or settings.supabase_schema
    
    if schema and schema != "public":
        return client.schema(schema).table(table_name)
    return client.table(table_name)


def get_client_schema() -> str:
    """
    Get the schema used by the Supabase client.
    
    Returns:
        str: Schema name from settings.
    """
    return settings.supabase_schema
