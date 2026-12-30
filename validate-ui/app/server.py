"""The page and its few requests. It only answers this computer."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from google.api_core.exceptions import Forbidden
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request

from app.calls import Call, Calls, Decision, TranscriptChanged

WEB = Path(__file__).parents[1] / "web"


def no_access(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": f"Your Google account has no access to this: {error}"}, status_code=403)


def create_app(calls: Calls) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    # Other websites can't read the calls through this page.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.add_exception_handler(Forbidden, no_access)

    @app.get("/api/calls")
    def list_calls() -> list[Call]:
        return calls.all()

    @app.get("/api/recording")
    def recording(file_name: str) -> FileResponse:
        try:
            return FileResponse(calls.recording(file_name), media_type="audio/mp4")
        except FileNotFoundError as error:
            raise HTTPException(404, "This recording was not found") from error

    @app.post("/api/decisions", status_code=204)
    def decide(decision: Decision) -> None:
        try:
            calls.decide(decision)
        except TranscriptChanged as error:
            raise HTTPException(409, "This transcript was replaced while you listened. Reload the page.") from error

    app.mount("/", StaticFiles(directory=WEB, html=True))
    _ = list_calls, recording, decide
    return app
