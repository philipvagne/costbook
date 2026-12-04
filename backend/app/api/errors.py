"""One shape for every error the API answers: {"detail": {"code": "..."}}.

Errors carry a short code, never a sentence. The front end turns each code into a sentence in
the person's language, so no screen shows English text from the server.
"""

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class ApiError(BaseModel):
    code: str


class ErrorResponse(BaseModel):
    detail: ApiError


def error(status_code: int, code: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code})


async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Anything FastAPI itself rejects (a missing field, a number where text is expected, a
    malformed id in the address) also gets the same shape. The details are not sent back."""
    return JSONResponse(status_code=422, content={"detail": {"code": "invalid_request"}})


def register(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, invalid_request)
