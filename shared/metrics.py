"""
Prometheus Metrics Exporter

Exports application metrics in Prometheus format for monitoring and alerting.
"""

import time
from typing import Callable

from fastapi import Request, Response
from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
    CONTENT_TYPE_LATEST,
)
from starlette.middleware.base import BaseHTTPMiddleware

from shared.logging_config import get_logger


logger = get_logger(__name__)

# Create custom registry
registry = CollectorRegistry()

# HTTP Request metrics
http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"],
    registry=registry
)

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "endpoint"],
    registry=registry
)

http_requests_in_progress = Gauge(
    "http_requests_in_progress",
    "HTTP requests currently in progress",
    ["method", "endpoint"],
    registry=registry
)

# Application metrics
celery_tasks_total = Counter(
    "celery_tasks_total",
    "Total Celery tasks executed",
    ["task_name", "status"],
    registry=registry
)

celery_tasks_duration_seconds = Histogram(
    "celery_tasks_duration_seconds",
    "Celery task execution duration",
    ["task_name"],
    registry=registry
)

database_queries_total = Counter(
    "database_queries_total",
    "Total database queries",
    ["table", "operation"],
    registry=registry
)

database_query_duration_seconds = Histogram(
    "database_query_duration_seconds",
    "Database query duration",
    ["table", "operation"],
    registry=registry
)

# System metrics
active_workers = Gauge(
    "celery_active_workers",
    "Number of active Celery workers",
    registry=registry
)

pending_tasks = Gauge(
    "celery_pending_tasks",
    "Number of pending Celery tasks",
    ["queue"],
    registry=registry
)


class PrometheusMiddleware(BaseHTTPMiddleware):
    """Middleware to collect HTTP request metrics."""
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """
        Process request and collect metrics.
        
        Args:
            request: Incoming HTTP request.
            call_next: Next middleware or route handler.
            
        Returns:
            Response: HTTP response.
        """
        # Skip metrics endpoint itself
        if request.url.path == "/metrics":
            return await call_next(request)
        
        method = request.method
        endpoint = request.url.path
        
        # Track in-progress requests
        http_requests_in_progress.labels(method=method, endpoint=endpoint).inc()
        
        start_time = time.time()
        
        try:
            response = await call_next(request)
            status_code = response.status_code
        except Exception as e:
            logger.error(f"Request failed: {e}")
            status_code = 500
            raise
        finally:
            # Record metrics
            duration = time.time() - start_time
            
            http_requests_total.labels(
                method=method,
                endpoint=endpoint,
                status=status_code
            ).inc()
            
            http_request_duration_seconds.labels(
                method=method,
                endpoint=endpoint
            ).observe(duration)
            
            http_requests_in_progress.labels(
                method=method,
                endpoint=endpoint
            ).dec()
        
        return response


def metrics_endpoint() -> Response:
    """
    Prometheus metrics endpoint.
    
    Returns metrics in Prometheus text format.
    
    Returns:
        Response: Metrics in Prometheus format.
    """
    metrics = generate_latest(registry)
    return Response(content=metrics, media_type=CONTENT_TYPE_LATEST)


def update_celery_metrics():
    """
    Update Celery-related metrics.
    
    This should be called periodically (e.g., by a background task).
    """
    try:
        from core.celery import celery_app
        
        inspect = celery_app.control.inspect()
        
        # Update active workers
        stats = inspect.stats()
        if stats:
            active_workers.set(len(stats))
        else:
            active_workers.set(0)
        
        # Update pending tasks per queue
        reserved = inspect.reserved()
        if reserved:
            for worker, tasks in reserved.items():
                # Extract queue info from task details
                for task in tasks:
                    queue = task.get("delivery_info", {}).get("routing_key", "default")
                    pending_tasks.labels(queue=queue).set(len(tasks))
    
    except Exception as e:
        logger.error(f"Failed to update Celery metrics: {e}")


def record_task_execution(task_name: str, status: str, duration: float):
    """
    Record Celery task execution metrics.
    
    Args:
        task_name: Name of the task.
        status: Task status (success, failure).
        duration: Task execution duration in seconds.
    """
    celery_tasks_total.labels(task_name=task_name, status=status).inc()
    celery_tasks_duration_seconds.labels(task_name=task_name).observe(duration)


def record_database_query(table: str, operation: str, duration: float):
    """
    Record database query metrics.
    
    Args:
        table: Database table name.
        operation: Query operation (select, insert, update, delete).
        duration: Query duration in seconds.
    """
    database_queries_total.labels(table=table, operation=operation).inc()
    database_query_duration_seconds.labels(table=table, operation=operation).observe(duration)
