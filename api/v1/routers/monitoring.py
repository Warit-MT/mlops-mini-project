"""
Service Health Monitoring

Health check endpoints for all microservices with dependency checking.
"""

from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from core.celery import celery_app
from shared.database import get_table, get_client_schema
from shared.constants import TABLE_REQUEST
from shared.logging_config import get_logger


class ServiceStatus(BaseModel):
    """Individual service status."""
    
    name: str = Field(..., description="Service name")
    status: str = Field(..., description="Status: healthy, degraded, unhealthy")
    latency_ms: float | None = Field(None, description="Response latency in milliseconds")
    message: str | None = Field(None, description="Additional status information")


class DetailedHealthResponse(BaseModel):
    """Detailed health check response with all service statuses."""
    
    status: str = Field(..., description="Overall status")
    timestamp: str = Field(..., description="Check timestamp")
    services: dict[str, ServiceStatus] = Field(..., description="Individual service statuses")


logger = get_logger(__name__)
router = APIRouter()


@router.get(
    "/monitoring/detailed",
    response_model=DetailedHealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Detailed Health Check",
    description="Comprehensive health check including all service dependencies"
)
async def detailed_health_check() -> DetailedHealthResponse:
    """
    Perform detailed health check of all services.
    
    Checks:
    - API service (FastAPI)
    - Database (Supabase)
    - Message Broker (Redis/Celery)
    - Worker services availability
    
    Returns:
        DetailedHealthResponse: Detailed health status of all services.
    """
    services_status: dict[str, ServiceStatus] = {}
    
    # 1. Check API (always healthy if we reach here)
    services_status["api"] = ServiceStatus(
        name="api",
        status="healthy",
        latency_ms=0.0,
        message="FastAPI service is running"
    )
    
    # 2. Check Database (Supabase)
    db_status = await check_database_health()
    services_status["database"] = db_status
    
    # 3. Check Message Broker (Celery/Redis)
    broker_status = await check_broker_health()
    services_status["broker"] = broker_status
    
    # 4. Check Worker Services
    workers_status = await check_workers_health()
    services_status["workers"] = workers_status
    
    # Determine overall status
    overall_status = determine_overall_status(services_status)
    
    return DetailedHealthResponse(
        status=overall_status,
        timestamp=datetime.now(ZoneInfo("Asia/Bangkok")).isoformat(),
        services=services_status
    )


async def check_database_health() -> ServiceStatus:
    """
    Check database connectivity and health.
    
    Returns:
        ServiceStatus: Database service status.
    """
    try:
        start_time = datetime.now(ZoneInfo("Asia/Bangkok"))
        schema = get_client_schema()
        
        # Try a simple query with proper error handling
        try:
            # Use actual table name from constants
            table = get_table(TABLE_REQUEST)
            result = table.select("id").limit(1).execute()
            
            # Check if query was successful
            if hasattr(result, 'data'):
                end_time = datetime.now(ZoneInfo("Asia/Bangkok"))
                latency = (end_time - start_time).total_seconds() * 1000
                
                return ServiceStatus(
                    name="database",
                    status="healthy",
                    latency_ms=latency,
                    message=f"Supabase connection successful"
                )
            else:
                return ServiceStatus(
                    name="database",
                    status="unhealthy",
                    latency_ms=None,
                    message=f"Unexpected response format: {type(result)}"
                )
        except AttributeError as ae:
            return ServiceStatus(
                name="database",
                status="unhealthy",
                latency_ms=None,
                message=f"API response error: {str(ae)}"
            )
            
    except Exception as e:
        logger.error(f"Database health check failed: {e}", exc_info=True)
        return ServiceStatus(
            name="database",
            status="unhealthy",
            latency_ms=None,
            message=f"Database connection failed: {str(e)}"
        )


async def check_broker_health() -> ServiceStatus:
    """
    Check message broker (Celery/Redis) health.
    
    Returns:
        ServiceStatus: Broker service status.
    """
    try:
        start_time = datetime.now(ZoneInfo("Asia/Bangkok"))
        
        # Check Celery connection
        inspect = celery_app.control.inspect()
        stats = inspect.stats()
        
        end_time = datetime.now(ZoneInfo("Asia/Bangkok"))
        latency = (end_time - start_time).total_seconds() * 1000
        
        if stats:
            return ServiceStatus(
                name="broker",
                status="healthy",
                latency_ms=latency,
                message=f"Celery/Redis connected, {len(stats)} worker(s) available"
            )
        else:
            return ServiceStatus(
                name="broker",
                status="degraded",
                latency_ms=latency,
                message="Celery/Redis connected but no workers available"
            )
    except Exception as e:
        logger.error(f"Broker health check failed: {e}")
        return ServiceStatus(
            name="broker",
            status="unhealthy",
            latency_ms=None,
            message=f"Broker connection failed: {str(e)}"
        )


async def check_workers_health() -> ServiceStatus:
    """
    Check Celery worker services health.
    
    Returns:
        ServiceStatus: Workers service status.
    """
    try:
        inspect = celery_app.control.inspect()
        
        # Get active workers
        active = inspect.active()
        stats = inspect.stats()
        
        if not stats:
            return ServiceStatus(
                name="workers",
                status="unhealthy",
                latency_ms=None,
                message="No workers available"
            )
        
        worker_count = len(stats)
        active_tasks = sum(len(tasks) for tasks in (active or {}).values())
        
        return ServiceStatus(
            name="workers",
            status="healthy",
            latency_ms=None,
            message=f"{worker_count} worker(s) running, {active_tasks} active task(s)"
        )
    except Exception as e:
        logger.error(f"Workers health check failed: {e}")
        return ServiceStatus(
            name="workers",
            status="unhealthy",
            latency_ms=None,
            message=f"Workers check failed: {str(e)}"
        )


def determine_overall_status(services: dict[str, ServiceStatus]) -> str:
    """
    Determine overall system health based on individual service statuses.
    
    Args:
        services: Dictionary of service statuses.
        
    Returns:
        str: Overall status (healthy, degraded, unhealthy).
    """
    statuses = [s.status for s in services.values()]
    
    if "unhealthy" in statuses:
        # Critical services unhealthy
        if services.get("database", {}).status == "unhealthy":
            return "unhealthy"
        if services.get("broker", {}).status == "unhealthy":
            return "degraded"
        return "degraded"
    
    if "degraded" in statuses:
        return "degraded"
    
    return "healthy"


@router.get(
    "/monitoring/readiness",
    status_code=status.HTTP_200_OK,
    summary="Readiness Probe",
    description="Kubernetes-style readiness probe"
)
async def readiness_probe() -> dict[str, Any]:
    """
    Readiness probe for Kubernetes/container orchestration.
    
    Returns 200 if service is ready to accept traffic.
    
    Returns:
        dict: Readiness status.
    """
    try:
        table = get_table(TABLE_REQUEST)
        table.select("id").limit(1).execute()
        
        return {
            "ready": True,
            "timestamp": datetime.now(ZoneInfo("Asia/Bangkok")).isoformat()
        }
    except Exception as e:
        logger.error(f"Readiness check failed: {e}")
        return {
            "ready": False,
            "error": str(e),
            "timestamp": datetime.now(ZoneInfo("Asia/Bangkok")).isoformat()
        }


@router.get(
    "/monitoring/liveness",
    status_code=status.HTTP_200_OK,
    summary="Liveness Probe",
    description="Kubernetes-style liveness probe"
)
async def liveness_probe() -> dict[str, Any]:
    """
    Liveness probe for Kubernetes/container orchestration.
    
    Returns 200 if service is alive (even if not ready).
    
    Returns:
        dict: Liveness status.
    """
    return {
        "alive": True,
        "timestamp": datetime.now(ZoneInfo("Asia/Bangkok")).isoformat()
    }
