from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"


class ErrorBody(BaseModel):
    code: str
    message: str
    requestId: str
    details: dict[str, Any]


class ErrorResponse(BaseModel):
    error: ErrorBody


class AppError(Exception):
    status_code = 500
    code = "INTERNAL_ERROR"
    message = "An unexpected error occurred"

    def __init__(self, message: str | None = None, details: dict[str, Any] | None = None) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message
        self.details = details or {}


class UnsupportedFileTypeError(AppError):
    status_code = 415
    code = "UNSUPPORTED_FILE_TYPE"
    message = "Only .las and .laz files are supported"


class FileTooLargeError(AppError):
    status_code = 413
    code = "FILE_TOO_LARGE"
    message = "The uploaded file exceeds the maximum upload size"


class InvalidPointCloudError(AppError):
    status_code = 422
    code = "INVALID_POINT_CLOUD"
    message = "The uploaded file is not a supported point cloud"


class CrsRequiredError(AppError):
    status_code = 422
    code = "CRS_REQUIRED"
    message = (
        "The file declares no coordinate system (EPSG code), so its place on the "
        "map is unknown. Add one to the file and upload it again"
    )


class ProjectCrsRequiredError(AppError):
    """A position must be converted but neither the request nor the project
    names a CRS (the project has no tiles yet)."""

    status_code = 409
    code = "CRS_REQUIRED"
    message = (
        "The project has no coordinate system yet: upload a tile first, or give "
        "the CRS of the position"
    )


class NotFoundError(AppError):
    status_code = 404
    code = "NOT_FOUND"
    message = "The requested resource was not found"


class GoneError(AppError):
    status_code = 410
    code = "GONE"
    message = "The requested resource existed but is no longer available"


class InvalidRequestError(AppError):
    """A request that is well formed but not acceptable, in the same shape as
    FastAPI's validation errors: `details.fields` lists where and why."""

    status_code = 422
    code = "VALIDATION_ERROR"
    message = "The request is invalid"

    def __init__(self, location: list[str], reason: str) -> None:
        super().__init__(details={"fields": [{"location": location, "reason": reason}]})


class ConflictError(AppError):
    status_code = 409
    code = "CONFLICT"
    message = "The request conflicts with the current state of the resource"


class ObjectStoreUnavailableError(AppError):
    status_code = 503
    code = "OBJECT_STORE_UNAVAILABLE"
    message = "The object storage service is unavailable"


class UnauthenticatedError(AppError):
    status_code = 401
    code = "UNAUTHENTICATED"
    message = "Sign in to use this resource"


class TooManyAttemptsError(AppError):
    status_code = 429
    code = "TOO_MANY_ATTEMPTS"
    message = "Too many failed sign-ins: wait a few minutes and try again"


class InvalidCredentialsError(AppError):
    status_code = 401
    code = "INVALID_CREDENTIALS"
    message = "The username or password is wrong"


class ForbiddenError(AppError):
    status_code = 403
    code = "FORBIDDEN"
    message = "Your role does not allow this action"


class LockedError(AppError):
    """The project is not locked by the caller. `details.heldBy` is the editor
    who holds it, or null when nobody does."""

    status_code = 409
    code = "LOCKED"
    message = "The project is locked by another editor"


class NotLockHolderError(AppError):
    status_code = 403
    code = "NOT_LOCK_HOLDER"
    message = "You do not hold the lock on this project"


_HTTP_STATUS_CODES = {
    400: "BAD_REQUEST",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
}


def get_request_id(request: Request) -> str:
    request_id = getattr(request.state, "request_id", None)
    if request_id is None:
        request_id = f"req_{uuid4().hex}"
        request.state.request_id = request_id
    return request_id


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    request_id = get_request_id(request)
    body = ErrorResponse(
        error=ErrorBody(
            code=code,
            message=message,
            requestId=request_id,
            details=details or {},
        )
    )
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(),
        headers={REQUEST_ID_HEADER: request_id},
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = get_request_id(request)
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return error_response(request, exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields = [
            {"location": [str(part) for part in error["loc"]], "reason": error["msg"]}
            for error in exc.errors()
        ]
        return error_response(
            request,
            422,
            "VALIDATION_ERROR",
            "The request is invalid",
            {"fields": fields},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_STATUS_CODES.get(exc.status_code, "HTTP_ERROR")
        message = exc.detail if isinstance(exc.detail, str) else "Request failed"
        return error_response(request, exc.status_code, code, message)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        request_id = get_request_id(request)
        logger.error("Unhandled error request_id=%s", request_id, exc_info=exc)
        return error_response(request, 500, AppError.code, AppError.message)
