from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class AppError(Exception):
    def __init__(self, message: str, *, status_code: int = 400, code: str = "app_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def _clean_validation_message(raw_message: str) -> str:
    prefix = "Value error, "
    if raw_message.startswith(prefix):
        return raw_message[len(prefix) :].strip()
    return raw_message.strip()


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, error: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={
                "detail": error.message,
                "error": {"code": error.code, "message": error.message},
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request,
        error: RequestValidationError,
    ) -> JSONResponse:
        errors = error.errors()
        messages = [
            _clean_validation_message(str(item.get("msg", "")))
            for item in errors
            if item.get("msg")
        ]
        summary_message = (
            " ".join(dict.fromkeys(messages))
            if messages
            else "Dữ liệu đầu vào không hợp lệ."
        )
        sanitized_errors = []
        for item in errors:
            entry = dict(item)
            if "ctx" in entry and isinstance(entry["ctx"], dict):
                entry["ctx"] = {
                    k: (str(v) if isinstance(v, Exception) else v)
                    for k, v in entry["ctx"].items()
                }
            sanitized_errors.append(entry)
        return JSONResponse(
            status_code=422,
            content={
                "detail": sanitized_errors,
                "error": {
                    "code": "validation_error",
                    "message": summary_message,
                },
            },
        )
