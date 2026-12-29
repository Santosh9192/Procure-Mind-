"""Request ID propagation and structured request logging."""

from __future__ import annotations

import logging
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings
from app.core.logging import request_id_ctx

logger = logging.getLogger("procuremind.http")

_HEADER = "X-Request-ID"


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get(_HEADER, "").strip()[:64]
        request_id = incoming or uuid.uuid4().hex
        token = request_id_ctx.set(request_id)
        request.state.request_id = request_id
        client_ip = request.client.host if request.client else None

        # Reject obviously oversized bodies before reading them.
        limit = get_settings().max_request_size_mb * 1024 * 1024
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            request_id_ctx.reset(token)
            return JSONResponse(
                status_code=413,
                content={
                    "error": {
                        "code": "request_too_large",
                        "message": "The request body is too large.",
                        "request_id": request_id,
                    }
                },
                headers={_HEADER: request_id},
            )
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers[_HEADER] = request_id
            return response
        except Exception:
            logger.exception(
                "request.failed",
                extra={
                    "event": "request.failed",
                    "http_method": request.method,
                    "http_path": request.url.path,
                    "status_code": 500,
                    "client_ip": client_ip,
                },
            )
            raise
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 3)
            logger.info(
                "request.completed",
                extra={
                    "event": "request.completed",
                    "http_method": request.method,
                    "http_path": request.url.path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                    "client_ip": client_ip,
                },
            )
            request_id_ctx.reset(token)
