"""Request ID middleware and logging helpers."""

import uuid
from contextvars import ContextVar

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from app.logger import logger

REQUEST_ID_CTX: ContextVar[str] = ContextVar("request_id", default="-")


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Ensure every request has an ID and include it in logs and response headers."""

    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
        REQUEST_ID_CTX.set(request_id)

        logger.info(
            "request started",
            extra={"method": request.method, "path": request.url.path},
        )

        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id

        logger.info(
            "request completed",
            extra={
                "status_code": response.status_code,
                "method": request.method,
                "path": request.url.path,
            },
        )
        return response
