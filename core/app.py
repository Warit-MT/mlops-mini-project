"""
FastAPI Application Factory

Central app creation and configuration.
"""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from api.v1 import health, monitoring, meta_status
from core.config import Settings
from shared.logging_config import setup_logging, get_logger
from shared.metrics import PrometheusMiddleware, metrics_endpoint


class RootResponse(BaseModel):
    """Root endpoint response model."""
    
    name: str = Field(..., description="API name")
    version: str = Field(..., description="API version")
    docs: str = Field(..., description="Documentation URL path")
    redocs: str = Field(..., description="Redoc documentation URL path")
    health: str = Field(..., description="Health check endpoint path")
    monitoring: str = Field(..., description="Detailed monitoring endpoint path")


def create_app(
    settings: Settings,
    enable_docs: bool = True
) -> FastAPI:
    """
    Create and configure FastAPI application.
    
    Args:
        settings: Application settings
        enable_docs: Enable API documentation endpoints
        
    Returns:
        FastAPI: Configured application instance
    """
    
    # Setup logging
    setup_logging(
        service_name=settings.service_name,
        log_level=settings.log_level,
        json_logs=not settings.debug,
        suppress_httpx=settings.suppress_httpx
    )
    
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        """Handle application lifespan events."""
        logger = get_logger(__name__)
        
        logger.info("Starting application")
        logger.info(f"Service: {settings.service_name}")
        if enable_docs:
            logger.info("API documentation available at /docs")
        
        yield
        
        logger.info("Shutting down application")
    
    # Create app
    app = FastAPI(
        title="[SEEKER]",
        version="2.0.0",
        docs_url="/docs" if enable_docs else None,
        redoc_url="/redoc" if enable_docs else None,
        lifespan=lifespan,
        debug=settings.debug,
        openapi_tags=[
            {"name": "Health", "description": "Health check and readiness endpoints"},
            {"name": "Monitoring", "description": "Service monitoring and metrics"},
            {"name": "Meta Status", "description": "Meta ads and feeds processing"}
        ]
    )
    
    # Add middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if settings.debug else [],  # Restrict in production
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(PrometheusMiddleware)
    
    # Register routers
    app.include_router(health.router, prefix="/api/v1", tags=["Health"])
    app.include_router(monitoring.router, prefix="/api/v1", tags=["Monitoring"])
    app.include_router(meta_status.router, prefix="/api/v1/meta-status", tags=["Meta Status"])
    
    # Metrics endpoint
    @app.get("/metrics", include_in_schema=False)
    async def metrics():
        """Prometheus metrics endpoint."""
        return metrics_endpoint()
    
    # Root endpoint
    @app.get("/", response_model=RootResponse, tags=["Root"])
    async def root() -> RootResponse:
        """
        Root endpoint providing API information and navigation links.
        
        Returns:
            RootResponse: API metadata including name, version, and endpoint paths.
        """
        return RootResponse(
            name="[SEEKER]",
            version="2.0.0",
            docs="/docs",
            redocs="/redoc",
            health="/api/v1/health",
            monitoring="/api/v1/monitoring/detailed"
        )
    
    return app