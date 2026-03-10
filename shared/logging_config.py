"""
Structured Logging Configuration

Setup and configuration for structured logging with JSON support and distributed tracing.
"""

import logging
import sys
from contextvars import ContextVar
from typing import Optional

from pythonjsonlogger import jsonlogger


trace_id_var: ContextVar[Optional[str]] = ContextVar('trace_id', default=None)


def setup_logging(
    service_name: str,
    log_level: str,
    json_logs: bool,
    suppress_httpx: bool,
) -> None:
    """
    Setup structured logging for service.
    
    Args:
        service_name: Name of the service.
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        json_logs: Whether to use JSON format (True for production).
        suppress_httpx: Whether to suppress httpx HTTP logs.
    """
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)
    
    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)
    root_logger.handlers = []
    
    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(numeric_level)
    
    if json_logs:
        formatter = jsonlogger.JsonFormatter(
            fmt='%(asctime)s %(name)s %(levelname)s %(message)s',
            rename_fields={
                'asctime': 'timestamp',
                'name': 'logger',
                'levelname': 'level'
            }
        )
    else:
        formatter = logging.Formatter(
            fmt='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
    
    handler.setFormatter(formatter)
    root_logger.addHandler(handler)
    
    # Suppress httpx HTTP request logs (security best practice)
    if suppress_httpx:
        logging.getLogger('httpx').setLevel(logging.WARNING)
        logging.getLogger('httpcore').setLevel(logging.WARNING)
    
    old_factory = logging.getLogRecordFactory()
    
    def record_factory(*args, **kwargs):
        record = old_factory(*args, **kwargs)
        record.service = service_name
        return record
    
    logging.setLogRecordFactory(record_factory)
    
    logger = logging.getLogger(__name__)
    #logger.info(f"Logging configured for {service_name} (level: {log_level}, json: {json_logs})")


def get_logger(name: str) -> logging.Logger:
    """
    Get logger instance.
    
    Args:
        name: Logger name (usually __name__).
        
    Returns:
        logging.Logger: Logger instance.
    """
    return logging.getLogger(name)


def set_trace_id(trace_id: str) -> None:
    """Set trace ID for current context."""
    trace_id_var.set(trace_id)


def get_trace_id() -> Optional[str]:
    """Get trace ID from current context."""
    return trace_id_var.get()


class LogContext:
    """Context manager for adding trace_id to logs."""
    
    def __init__(self, trace_id: str):
        self.trace_id = trace_id
        self.token = None
    
    def __enter__(self):
        self.token = trace_id_var.set(self.trace_id)
        return self
    
    def __exit__(self, *args):
        trace_id_var.reset(self.token)
