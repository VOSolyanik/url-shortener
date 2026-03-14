"""FastAPI application entrypoint."""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.logging_config import configure_logging
from app.middleware.request_id import REQUEST_ID_CTX, RequestIdMiddleware
from app.middleware.limiter import limiter
from app.routes.urls import router as urls_router
from app.config import settings
from app.db.dynamo import DynamoDBClient


def _build_app() -> FastAPI:
    """Create the FastAPI application with middleware and routes."""
    configure_logging(REQUEST_ID_CTX)

    if settings.ENV == "PRD":
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    else:
        app = FastAPI()

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.add_middleware(RequestIdMiddleware)

    db_client = DynamoDBClient()

    @app.get("/health")
    def health() -> dict[str, str]:
        """Health check endpoint with DynamoDB connectivity check."""
        if not db_client.is_healthy():
            raise HTTPException(status_code=503, detail="Database unavailable")
        return {"status": "ok"}

    app.include_router(urls_router)

    return app


app = _build_app()
