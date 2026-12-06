import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Error yang boleh dilihat klien. Subclass menentukan status HTTP dan kode."""

    status_code: int = 500
    code: str = "internal_error"
    default_message: str = "Terjadi kesalahan pada server"
    headers: dict[str, str] | None = None

    def __init__(
            self, message: str | None = None, *, headers: dict[str, str] | None = None
        ) -> None:
            self.message = message or self.default_message
            if headers is not None:
                self.headers = headers
            super().__init__(self.message)


class ConflictError(AppError):
    status_code = 409
    code = "conflict"
    default_message = "Data sudah ada"


class AuthenticationError(AppError):
    status_code = 401
    code = "authentication_failed"
    default_message = "Autentikasi gagal"
    headers = {"WWW-Authenticate": "Bearer"}


class PermissionDeniedError(AppError):
    status_code = 403
    code = "forbidden"
    default_message = "Akses ditolak"


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"
    default_message = "Data tidak ditemukan"

class ServiceUnavailableError(AppError):
    status_code = 503
    code = "service_unavailable"
    default_message = "Layanan Sementara tidak tersedia"

class TooManyRequestsError(AppError):
    status_code = 429
    code = "rate_limited"
    default_message = "Terlalu banyak percobaan. Coba lagi beberapa saat lagi"

class ValidationFailedError(AppError):
    status_code = 422
    code = "validation_error"
    default_message = "Data tidak valid"


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        # Detail hanya masuk log server; klien menerima pesan generik.
        logger.exception("Unhandled error", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": AppError.code,
                    "message": AppError.default_message,
                }
            },
        )
