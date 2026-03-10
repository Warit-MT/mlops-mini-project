"""
Health Check Router

Provides health check and readiness endpoints for monitoring the API service.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from shared.logging_config import get_logger


class HealthResponse(BaseModel):
    """Health check response model."""
    
    status: str = Field(..., description="Current health status of the service")
    timestamp: str = Field(..., description="ISO 8601 timestamp of the check")
    service: str = Field(..., description="Service name")


logger = get_logger(__name__)
router = APIRouter()


@router.get(
    "/health",
    status_code=status.HTTP_200_OK,
    response_model=HealthResponse,
    summary="Health Check",
    description="Simple health check endpoint to verify API is running",
)
async def health_check() -> HealthResponse:
    """
    Perform a basic health check of the service.
    
    Returns:
        HealthResponse: Current health status with timestamp.
        
    Example:
        >>> GET /health
        {
            "status": "healthy",
            "timestamp": "2026-01-29T10:30:00.000000",
            "service": "health"
        }
    """
    logger.debug("Health check requested")
    
    return HealthResponse(
        status="healthy",
        timestamp=datetime.now(ZoneInfo("Asia/Bangkok")).isoformat(),
        service="health"
    )
