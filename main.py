"""
FastAPI Main Application Entry Point
"""

from core.app import create_app
from core.config import settings


# Create app instance
app = create_app(settings=settings)

if __name__ == "__main__":
    import uvicorn
    
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.debug
    )