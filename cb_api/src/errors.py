import logging
from collections.abc import Mapping, Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from src.config import ALLOWED_ORIGINS, MAX_REQUEST_BYTES

logger = logging.getLogger(__name__)


class BadRequestError(Exception):
    """The caller sent a request they can fix.

    `code`: the problem for clients that show their own message.
    `details`: the numbers behind it, such as the measured value and the limit.
    """

    def __init__(self, message: str, code: str | None = None, **details: float) -> None:
        super().__init__(message)
        self.code = code
        self.details = details

    def to_content(self) -> dict[str, Any]:
        content: dict[str, Any] = {"error": str(self)}
        if self.code:
            content["code"] = self.code
        return {**content, **self.details}


class RequestTooLargeError(HTTPException):
    """The request body is over MAX_REQUEST_BYTES."""

    def __init__(self) -> None:
        super().__init__(status_code=413)


def describe_validation_error(errors: Sequence[Mapping[str, Any]]) -> str:
    """A specific message naming what is wrong with the request body."""
    by_field = {error["loc"]: error for error in errors}

    geometry = by_field.get(("body", "geometry"))
    if geometry:
        # Missing, null, and {} count as absent
        if geometry.get("type") == "missing" or not geometry.get("input"):
            return "Geometry is required"
        return "Invalid geometry: expected a GeoJSON object"

    if ("body", "environment") in by_field:
        return "Environment must be one of `marine` or `terrestrial`"

    for error in errors:
        loc = error["loc"]
        if error["type"] == "json_invalid":
            return "Request body is not valid JSON"
        if loc == ("body",):
            return "Request body must be a JSON object"
        if len(loc) > 1 and isinstance(loc[1], str):
            field = loc[1]
            if error["type"] == "missing":
                return f"{field.capitalize()} is required"
            return f"Invalid {field}"

    return "Invalid request body"


async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Answer 400 with the standard error body rather than FastAPI's 422.

    The validation detail is logged, not returned.
    """
    logger.warning("Rejected request body: %s", exc.errors())
    return JSONResponse(status_code=400, content={"error": describe_validation_error(exc.errors())})


async def handle_bad_request_error(request: Request, exc: BadRequestError) -> JSONResponse:
    logger.warning("Rejected request", exc_info=exc)
    return JSONResponse(status_code=400, content=exc.to_content())


async def handle_request_too_large(request: Request, exc: RequestTooLargeError) -> JSONResponse:
    logger.warning("Rejected a request body over %d bytes", MAX_REQUEST_BYTES)
    return JSONResponse(
        status_code=413,
        content={
            "error": f"Request body is larger than {MAX_REQUEST_BYTES:,} bytes",
            "code": "request-too-large",
            "limit": MAX_REQUEST_BYTES,
        },
    )


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """Runs outside CORSMiddleware, so it sets the CORS header itself."""
    logger.error("Unhandled error", exc_info=exc)
    headers = {"Vary": "Origin"}
    origin = request.headers.get("origin")
    if origin in ALLOWED_ORIGINS:
        headers["Access-Control-Allow-Origin"] = origin
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error"},
        headers=headers,
    )


def register_error_handlers(app: FastAPI) -> None:
    """Map exceptions in the form: {"error": <message>}, 400
    when the caller can fix it and 500 when they cannot.
    """
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(BadRequestError, handle_bad_request_error)
    app.add_exception_handler(RequestTooLargeError, handle_request_too_large)
    app.add_exception_handler(Exception, handle_unexpected_error)
